from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlparse
import urllib.request

from .parsing import build_post_record_from_api_item


LOGGER = logging.getLogger("instagram_scraper")

API_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "x-ig-app-id": "936619743392459",
    "x-requested-with": "XMLHttpRequest",
}

PROFILE_PATH_EXCLUSIONS = {"accounts", "explore", "popular", "p", "reel", "tv"}


def is_profile_target(target_url: str) -> bool:
    path_parts = [part for part in urlparse(target_url).path.split("/") if part]
    return len(path_parts) == 1 and path_parts[0] not in PROFILE_PATH_EXCLUSIONS


def extract_profile_username(target_url: str) -> str | None:
    path_parts = [part for part in urlparse(target_url).path.split("/") if part]
    if len(path_parts) != 1:
        return None
    username = path_parts[0]
    if username in PROFILE_PATH_EXCLUSIONS:
        return None
    return username


def scrape_profile_via_api(
    *,
    target_url: str,
    start_dt: datetime,
    max_posts_per_target: int | None,
    page_size: int = 12,
    max_pages: int = 50,
) -> list[dict[str, Any]]:
    username = extract_profile_username(target_url)
    if not username:
        return []

    records: list[dict[str, Any]] = []
    next_max_id: str | None = None

    for _ in range(max_pages):
        payload = fetch_profile_page(username=username, referer=target_url, count=page_size, max_id=next_max_id)
        items = payload.get("items", []) or []
        if not items:
            break

        for item in items:
            timestamp = datetime.fromtimestamp(int(item["taken_at"]), tz=timezone.utc)
            is_pinned = bool(item.get("timeline_pinned_user_ids"))
            if timestamp < start_dt:
                if is_pinned:
                    LOGGER.info(
                        "Skipping older pinned post for %s (%s < %s): %s",
                        target_url,
                        timestamp.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                        start_dt.isoformat(),
                        item.get("code"),
                    )
                    continue
                LOGGER.info(
                    "Encountered older post for %s (%s < %s), stopping target.",
                    target_url,
                    timestamp.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                    start_dt.isoformat(),
                )
                return records

            records.append(build_post_record_from_api_item(item, input_url=target_url))
            if max_posts_per_target and len(records) >= max_posts_per_target:
                return records

        next_max_id = payload.get("next_max_id")
        if not payload.get("more_available") or not next_max_id:
            break

    return records


def fetch_profile_page(
    *,
    username: str,
    referer: str,
    count: int = 12,
    max_id: str | None = None,
) -> dict[str, Any]:
    params = {"count": count}
    if max_id:
        params["max_id"] = max_id
    url = (
        f"https://www.instagram.com/api/v1/feed/user/{username}/username/?"
        f"{urlencode(params)}"
    )
    headers = dict(API_HEADERS)
    headers["referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))
