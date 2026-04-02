from __future__ import annotations

import re


POST_PATH_RE = re.compile(r"^/(?:[^/]+/)?(?:p|reel|tv)/[^/]+/?$")
USERNAME_PATH_RE = re.compile(r"^/([A-Za-z0-9._]{1,30})/?$")
COUNT_RE = re.compile(
    r"^\s*(?P<likes>[0-9.,]+(?:[KMB])?)\s+likes,\s*"
    r"(?P<comments>[0-9.,]+(?:[KMB])?)\s+comments\s*-\s*"
    r"(?P<username>[A-Za-z0-9._]{1,30})\s+on\b",
    re.IGNORECASE | re.DOTALL,
)
USERNAME_FROM_OG_URL_RE = re.compile(r"https://www\.instagram\.com/([^/]+)/")
OWNER_FULL_NAME_RE = re.compile(r"^(?P<name>.+?)\s+on Instagram", re.IGNORECASE | re.DOTALL)
MENTION_RE = re.compile(r"(?<![\w.])@([A-Za-z0-9._]{1,30})")
HASHTAG_RE = re.compile(r"(?<!\w)#([A-Za-z0-9_]+)")

INTERNAL_COLUMNS = [
    "alt",
    "caption",
    "id",
    "inputUrl",
    "locationName",
    "ownerFullName",
    "ownerUsername",
    "timestamp",
    "url",
]

OUTPUT_PREFIX_COLUMNS = [
    "alt",
    "caption",
]

OUTPUT_MIDDLE_COLUMNS = [
    "id",
    "inputUrl",
    "locationName",
]

OUTPUT_SUFFIX_COLUMNS = [
    "ownerFullName",
    "ownerUsername",
    "timestamp",
    "url",
]

MIN_OUTPUT_COLUMNS = [
    "alt",
    "caption",
    "hashtags/0",
    "id",
    "inputUrl",
    "locationName",
    "mentions/0",
    "ownerFullName",
    "ownerUsername",
    "timestamp",
    "url",
]
