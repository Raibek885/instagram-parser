from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
from playwright.sync_api import BrowserContext, Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from .auth import new_browser_context
from .flattening import flatten_records
from .parsing import build_post_record
from .profile_api import is_profile_target, scrape_profile_via_api
from .utils import dedupe_preserve_order, normalize_input_url, parse_start_date
from instagram_pipeline.export_utils import save_dataframe_csv


LOGGER = logging.getLogger("instagram_scraper")


def instagram_scraper(
    targets: list[str],
    start_date: str,
    *,
    output_path: str | Path = "instagram_posts.csv",
    session_cookies: str | Path | list[dict[str, Any]] | dict[str, Any] | None = None,
    auth_token: str | None = None,
    storage_state_path: str | Path | None = None,
    headless: bool = False,
    scroll_pause: float = 2.5,
    max_scrolls: int = 200,
    max_posts_per_target: int | None = None,
) -> pd.DataFrame:
    target_urls = [normalize_input_url(url) for url in targets if str(url).strip()]
    if not target_urls:
        raise ValueError("At least one target URL is required.")

    start_dt = parse_start_date(start_date)
    output_file = Path(output_path)
    records: list[dict[str, Any]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        context = new_browser_context(
            browser_context_owner=browser,
            session_cookies=session_cookies,
            auth_token=auth_token,
            storage_state_path=storage_state_path,
        )
        try:
            for target_url in target_urls:
                LOGGER.info("Scraping target: %s", target_url)
                if is_profile_target(target_url):
                    target_records = scrape_profile_via_api(
                        target_url=target_url,
                        start_dt=start_dt,
                        max_posts_per_target=max_posts_per_target,
                    )
                else:
                    target_records = scrape_target(
                        context=context,
                        target_url=target_url,
                        start_dt=start_dt,
                        scroll_pause=scroll_pause,
                        max_scrolls=max_scrolls,
                        max_posts_per_target=max_posts_per_target,
                    )
                records.extend(target_records)
        finally:
            context.close()
            browser.close()

    dataframe = flatten_records(records)
    save_dataframe_csv(dataframe, output_file)
    LOGGER.info("Wrote %s rows to %s", len(dataframe), output_file.resolve())
    return dataframe


def scrape_target(
    *,
    context: BrowserContext,
    target_url: str,
    start_dt: datetime,
    scroll_pause: float,
    max_scrolls: int,
    max_posts_per_target: int | None,
) -> list[dict[str, Any]]:
    listing_page = context.new_page()
    detail_page = context.new_page()
    target_records: list[dict[str, Any]] = []
    seen_links: set[str] = set()
    old_post_found = False
    empty_scrolls = 0

    try:
        listing_page.goto(target_url, wait_until="domcontentloaded", timeout=60_000)
        wait_for_post_links(listing_page, timeout_ms=max(10_000, int(scroll_pause * 4000)))
        maybe_use_public_hashtag_fallback(listing_page, target_url, scroll_pause=scroll_pause)
        maybe_warn_for_login_or_redirect(listing_page, target_url)

        for scroll_index in range(max_scrolls):
            candidate_entries = extract_post_entries(listing_page)
            new_entries = [entry for entry in candidate_entries if entry["url"] not in seen_links]

            if not new_entries:
                empty_scrolls += 1
                if empty_scrolls >= 3:
                    LOGGER.info("No new post links after %s scroll attempts: %s", scroll_index + 1, target_url)
                    break
            else:
                empty_scrolls = 0

            for entry in new_entries:
                post_url = str(entry["url"])
                is_pinned = bool(entry.get("is_pinned"))
                seen_links.add(post_url)
                raw_post = extract_raw_post(detail_page, post_url)
                if not raw_post:
                    continue

                record = build_post_record(raw_post, input_url=target_url)
                timestamp = record.get("timestamp")
                if not timestamp:
                    LOGGER.warning("Skipping post without timestamp: %s", post_url)
                    continue

                post_dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
                if post_dt < start_dt:
                    if is_pinned:
                        LOGGER.info(
                            "Skipping older pinned post for %s (%s < %s): %s",
                            target_url,
                            timestamp,
                            start_dt.isoformat(),
                            post_url,
                        )
                        continue
                    old_post_found = True
                    LOGGER.info(
                        "Encountered older post for %s (%s < %s), stopping target.",
                        target_url,
                        timestamp,
                        start_dt.isoformat(),
                    )
                    break

                target_records.append(record)
                if max_posts_per_target and len(target_records) >= max_posts_per_target:
                    old_post_found = True
                    break

            if old_post_found:
                break

            if not scroll_for_more(listing_page, pause_seconds=scroll_pause):
                LOGGER.info("Reached the end of the current feed for %s", target_url)
                break

        return target_records
    finally:
        detail_page.close()
        listing_page.close()


def extract_post_links(page: Page) -> list[str]:
    return [entry["url"] for entry in extract_post_entries(page)]


def extract_post_entries(page: Page) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = page.evaluate(
        """
        () => {
          const matches = [];
          const pattern = /^\\/(?:[^/]+\\/)?(?:p|reel|tv)\\/[^/]+\\/?$/;
          for (const anchor of document.querySelectorAll('a[href]')) {
            const href = anchor.getAttribute('href');
            if (!href) continue;
            const absolute = new URL(href, window.location.origin);
            if (!pattern.test(absolute.pathname)) continue;
            absolute.search = '';
            absolute.hash = '';
            const text = (anchor.textContent || '').replace(/\\s+/g, ' ').trim();
            const html = anchor.innerHTML || '';
            matches.push({
              url: absolute.toString(),
              is_pinned: text.includes('Pinned post icon') || html.includes('Pinned post icon')
            });
          }
          return matches;
        }
        """
    )
    deduped: list[dict[str, object]] = []
    seen: dict[str, int] = {}
    for entry in entries:
        url = str(entry["url"])
        is_pinned = bool(entry.get("is_pinned"))
        if url in seen:
            deduped[seen[url]]["is_pinned"] = bool(deduped[seen[url]].get("is_pinned")) or is_pinned
            continue
        seen[url] = len(deduped)
        deduped.append({"url": url, "is_pinned": is_pinned})
    return deduped


def wait_for_post_links(page: Page, *, timeout_ms: int = 15_000, poll_ms: int = 500) -> list[str]:
    elapsed = 0
    links = extract_post_links(page)
    while not links and elapsed < timeout_ms:
        page.wait_for_timeout(poll_ms)
        elapsed += poll_ms
        links = extract_post_links(page)
    return links


def scroll_for_more(page: Page, *, pause_seconds: float) -> bool:
    previous_height = page.evaluate("() => document.documentElement.scrollHeight")
    page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(int(pause_seconds * 1000))
    new_height = page.evaluate("() => document.documentElement.scrollHeight")
    return new_height > previous_height


def extract_raw_post(page: Page, post_url: str) -> dict[str, Any] | None:
    try:
        page.goto(post_url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector("main", timeout=30_000)
        page.wait_for_timeout(1_500)
    except PlaywrightTimeoutError:
        LOGGER.warning("Timed out while loading post: %s", post_url)
        return None

    return page.evaluate(
        """
        () => {
          const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
          const meta = {};
          for (const node of document.querySelectorAll('meta[property], meta[name]')) {
            const key = node.getAttribute('property') || node.getAttribute('name');
            meta[key] = node.getAttribute('content') || '';
          }

          const timeNode = document.querySelector('main time[datetime]');
          const captionCandidates = [];
          let current = timeNode;
          for (let index = 0; index < 8 && current; index += 1) {
            captionCandidates.push({
              text: normalize(current.textContent),
              links: [...current.querySelectorAll('a[href]')].map((anchor) => ({
                href: anchor.getAttribute('href') || '',
                text: normalize(anchor.textContent),
              })),
            });
            current = current.parentElement;
          }

          const altCandidates = [...document.querySelectorAll('img[alt]')]
            .map((node) => normalize(node.getAttribute('alt')))
            .filter(Boolean);

          const locationAnchor = document.querySelector("main a[href*='/explore/locations/']");

          return {
            currentUrl: window.location.href,
            pageTitle: document.title,
            meta,
            postDatetime: timeNode ? timeNode.getAttribute('datetime') : '',
            timeLabel: normalize(timeNode ? timeNode.textContent : ''),
            captionCandidates,
            altCandidates,
            locationName: normalize(locationAnchor ? locationAnchor.textContent : ''),
            locationHref: locationAnchor ? locationAnchor.getAttribute('href') || '' : '',
          };
        }
        """
    )


def maybe_warn_for_login_or_redirect(page: Page, target_url: str) -> None:
    final_url = page.url
    if final_url.rstrip("/") != target_url.rstrip("/"):
        LOGGER.warning("Target redirected from %s to %s", target_url, final_url)
    main_text = page.locator("main").inner_text() if page.locator("main").count() else ""
    if "Sign up for Instagram to stay in the loop." in main_text:
        LOGGER.warning(
            "Instagram is showing a logged-out prompt. Exported session cookies are strongly recommended for %s",
            target_url,
        )


def maybe_use_public_hashtag_fallback(page: Page, target_url: str, *, scroll_pause: float) -> None:
    fallback_url = build_public_hashtag_fallback_url(target_url)
    if not fallback_url:
        return
    if "/accounts/login" not in page.url:
        return
    LOGGER.warning("Retrying hashtag target through public fallback: %s", fallback_url)
    page.goto(fallback_url, wait_until="domcontentloaded", timeout=60_000)
    wait_for_post_links(page, timeout_ms=max(10_000, int(scroll_pause * 4000)))


def build_public_hashtag_fallback_url(target_url: str) -> str | None:
    path_parts = [part for part in urlparse(target_url).path.split("/") if part]
    if len(path_parts) >= 3 and path_parts[0] == "explore" and path_parts[1] == "tags":
        tag_name = path_parts[2]
        return f"https://www.instagram.com/popular/{tag_name}/?utm_source=explore_tag"
    return None
