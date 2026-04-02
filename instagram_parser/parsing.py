from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

import pandas as pd

from .constants import (
    COUNT_RE,
    HASHTAG_RE,
    MENTION_RE,
    OWNER_FULL_NAME_RE,
    USERNAME_FROM_OG_URL_RE,
    USERNAME_PATH_RE,
)
from .utils import normalize_spaces


def build_post_record(raw_post: dict[str, Any], *, input_url: str) -> dict[str, Any]:
    meta = raw_post.get("meta", {}) or {}
    description = meta.get("description", "")
    og_title = html.unescape(meta.get("og:title", "") or "")
    og_url = meta.get("og:url") or raw_post.get("currentUrl") or ""
    al_ios_url = meta.get("al:ios:url", "") or ""
    owner_username = parse_owner_username(raw_post, description, og_url)
    owner_full_name = parse_owner_full_name(og_title)
    caption_candidate = choose_caption_candidate(
        raw_post.get("captionCandidates", []),
        owner_username=owner_username,
        time_label=raw_post.get("timeLabel", "") or "",
    )
    caption = parse_caption(
        caption_candidate.get("text", ""),
        owner_username=owner_username,
        time_label=raw_post.get("timeLabel", "") or "",
        fallback_text=parse_caption_from_meta(description, og_title),
    )

    hashtags = sorted(
        collect_hashtags(caption, caption_candidate.get("links", [])),
        key=str.casefold,
    )
    mentions = sorted(
        collect_mentions(caption, caption_candidate.get("links", []), owner_username),
        key=str.casefold,
    )

    likes_count, comments_count = parse_engagement_counts(description)
    location_href = raw_post.get("locationHref", "") or ""

    return {
        "alt": choose_alt_text(raw_post.get("altCandidates", [])),
        "caption": caption or pd.NA,
        "hashtags": hashtags,
        "id": parse_media_id(al_ios_url) or pd.NA,
        "inputUrl": input_url,
        "locationName": raw_post.get("locationName") or pd.NA,
        "mentions": mentions,
        "ownerFullName": owner_full_name or pd.NA,
        "ownerUsername": owner_username or pd.NA,
        "timestamp": normalize_timestamp(raw_post.get("postDatetime")) or pd.NA,
        "url": og_url or raw_post.get("currentUrl") or pd.NA,
    }


def build_post_record_from_api_item(item: dict[str, Any], *, input_url: str) -> dict[str, Any]:
    caption = ((item.get("caption") or {}).get("text") or "").strip()
    owner = item.get("user") or {}
    owner_username = owner.get("username")
    media_type = parse_media_type_from_api_item(item)
    url = (
        f"https://www.instagram.com/{owner_username}/{media_type}/{item.get('code')}/"
        if owner_username and media_type and item.get("code")
        else pd.NA
    )
    return {
        "alt": extract_api_alt(item) or pd.NA,
        "caption": caption or pd.NA,
        "hashtags": sorted(collect_hashtags(caption, []), key=str.casefold),
        "id": str(item.get("pk")) if item.get("pk") else pd.NA,
        "inputUrl": input_url,
        "locationName": ((item.get("location") or {}).get("name")) or pd.NA,
        "mentions": sorted(collect_mentions(caption, [], owner_username), key=str.casefold),
        "ownerFullName": owner.get("full_name") or pd.NA,
        "ownerUsername": owner_username or pd.NA,
        "timestamp": datetime.fromtimestamp(int(item["taken_at"]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "url": url,
    }


def parse_owner_username(raw_post: dict[str, Any], description: str, og_url: str) -> str | None:
    for candidate in raw_post.get("captionCandidates", []):
        for link in candidate.get("links", []):
            href = link.get("href", "")
            match = USERNAME_PATH_RE.match(urlparse(urljoin("https://www.instagram.com", href)).path)
            if match:
                return match.group(1)

    description_match = COUNT_RE.search(description or "")
    if description_match:
        return description_match.group("username")

    og_url_match = USERNAME_FROM_OG_URL_RE.match(og_url or "")
    if og_url_match:
        username = og_url_match.group(1)
        if username not in {"p", "reel", "tv"}:
            return username
    return None


def parse_owner_full_name(og_title: str) -> str | None:
    if not og_title:
        return None
    match = OWNER_FULL_NAME_RE.match(og_title.strip())
    return match.group("name").strip() if match else None


def choose_caption_candidate(
    candidates: list[dict[str, Any]],
    *,
    owner_username: str | None,
    time_label: str,
) -> dict[str, Any]:
    best_candidate: dict[str, Any] | None = None
    best_score = -1
    fallback: dict[str, Any] = {"text": "", "links": []}
    for candidate in candidates:
        text = normalize_spaces(candidate.get("text", ""))
        if not text:
            continue
        cleaned = strip_caption_prefix(text, owner_username=owner_username, time_label=time_label)
        has_extra_links = any(
            normalize_spaces(link.get("text", "")) not in {
                f"@{owner_username}",
                owner_username,
                f"{owner_username}Verified",
                "Verified",
                "",
            }
            for link in candidate.get("links", [])
        )
        if cleaned and cleaned != time_label and "Load more comments" not in cleaned:
            score = len(cleaned) + (1000 if has_extra_links else 0)
            if score > best_score:
                best_candidate = {"text": cleaned, "links": candidate.get("links", [])}
                best_score = score
        if not fallback["text"]:
            fallback = {"text": text, "links": candidate.get("links", [])}
    return best_candidate or fallback


def parse_caption(
    candidate_text: str,
    *,
    owner_username: str | None,
    time_label: str,
    fallback_text: str | None,
) -> str | None:
    cleaned = strip_caption_prefix(candidate_text, owner_username=owner_username, time_label=time_label)
    cleaned = cleaned.strip() if cleaned else ""
    if cleaned == time_label:
        cleaned = ""
    if cleaned:
        return cleaned
    fallback = (fallback_text or "").strip()
    return fallback or None


def strip_caption_prefix(text: str, *, owner_username: str | None, time_label: str) -> str:
    cleaned = normalize_spaces(text)
    if not cleaned:
        return ""
    if "Load more comments" in cleaned:
        cleaned = cleaned.split("Load more comments", 1)[0].strip()
    if owner_username and time_label:
        prefix_pattern = re.compile(
            rf"^{re.escape(owner_username)}(?:\s*Verified)?\s*{re.escape(time_label)}\s*",
            re.IGNORECASE,
        )
        cleaned = prefix_pattern.sub("", cleaned).strip()
    return cleaned


def parse_caption_from_meta(description: str, og_title: str) -> str | None:
    for source in (description, og_title):
        if not source:
            continue
        source = html.unescape(source)
        if ":" not in source:
            continue
        tail = source.split(":", 1)[1].strip()
        if tail.startswith('"') and tail.endswith('".'):
            return tail[1:-2].strip()
        if tail.startswith('"') and tail.endswith('"'):
            return tail[1:-1].strip()
    return None


def collect_hashtags(caption: str | None, links: Iterable[dict[str, Any]]) -> set[str]:
    hashtags = set(HASHTAG_RE.findall(caption or ""))
    for link in links:
        href = link.get("href", "")
        text = link.get("text", "")
        if "/explore/tags/" in href and text:
            hashtags.add(text.lstrip("#"))
    return {item for item in hashtags if item}


def collect_mentions(
    caption: str | None,
    links: Iterable[dict[str, Any]],
    owner_username: str | None,
) -> set[str]:
    mentions = set(MENTION_RE.findall(caption or ""))
    for link in links:
        href = link.get("href", "")
        match = USERNAME_PATH_RE.match(urlparse(urljoin("https://www.instagram.com", href)).path)
        if not match:
            continue
        username = match.group(1)
        if username == owner_username:
            continue
        mentions.add(username)
    return {item for item in mentions if item}


def choose_alt_text(alt_candidates: list[str]) -> str | None:
    for alt_text in alt_candidates:
        if "profile picture" not in alt_text.lower():
            return alt_text
    return alt_candidates[0] if alt_candidates else None


def parse_media_id(al_ios_url: str) -> str | None:
    match = re.search(r"media\?id=(\d+)", al_ios_url or "")
    return match.group(1) if match else None


def parse_shortcode(url: str) -> str | None:
    path_parts = [part for part in urlparse(url or "").path.split("/") if part]
    if not path_parts:
        return None
    if path_parts[-2:-1] and path_parts[-2] in {"p", "reel", "tv"}:
        return path_parts[-1]
    if len(path_parts) >= 2 and path_parts[-2] in {"p", "reel", "tv"}:
        return path_parts[-1]
    if path_parts[-1] in {"p", "reel", "tv"}:
        return None
    for index, part in enumerate(path_parts[:-1]):
        if part in {"p", "reel", "tv"}:
            return path_parts[index + 1]
    return None


def parse_media_type(url: str) -> str | None:
    path_parts = [part for part in urlparse(url or "").path.split("/") if part]
    for part in path_parts:
        if part in {"p", "reel", "tv"}:
            return part
    return None


def parse_media_type_from_api_item(item: dict[str, Any]) -> str:
    product_type = item.get("product_type")
    if product_type == "clips":
        return "reel"
    if product_type == "igtv":
        return "tv"
    return "p"


def parse_location_id(location_href: str) -> str | None:
    match = re.search(r"/explore/locations/(\d+)", location_href or "")
    return match.group(1) if match else None


def extract_api_alt(item: dict[str, Any]) -> str | None:
    if item.get("accessibility_caption"):
        return str(item["accessibility_caption"])
    carousel = item.get("carousel_media") or []
    for media in carousel:
        if media.get("accessibility_caption"):
            return str(media["accessibility_caption"])
    return None


def normalize_timestamp(value: str | None) -> str | None:
    if not value:
        return None
    timestamp = value.strip()
    if timestamp.endswith("Z"):
        return timestamp
    parsed = datetime.fromisoformat(timestamp)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_engagement_counts(description: str) -> tuple[int | pd.NA, int | pd.NA]:
    match = COUNT_RE.search(description or "")
    if not match:
        return pd.NA, pd.NA
    likes = parse_abbreviated_count(match.group("likes"))
    comments = parse_abbreviated_count(match.group("comments"))
    return likes, comments


def parse_abbreviated_count(value: str) -> int | pd.NA:
    raw = (value or "").strip().replace(",", "")
    if not raw:
        return pd.NA
    match = re.match(r"^(?P<number>\d+(?:\.\d+)?)(?P<suffix>[KMB]?)$", raw, re.IGNORECASE)
    if not match:
        return pd.NA
    multiplier = {
        "": 1,
        "K": 1_000,
        "M": 1_000_000,
        "B": 1_000_000_000,
    }[match.group("suffix").upper()]
    return int(float(match.group("number")) * multiplier)
