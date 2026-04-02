from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext


def new_browser_context(
    *,
    browser_context_owner: Any,
    session_cookies: str | Path | list[dict[str, Any]] | dict[str, Any] | None,
    auth_token: str | None,
    storage_state_path: str | Path | None,
) -> BrowserContext:
    context_kwargs: dict[str, Any] = {
        "locale": "en-US",
        "viewport": {"width": 1440, "height": 2400},
    }
    if storage_state_path:
        context_kwargs["storage_state"] = str(storage_state_path)

    context = browser_context_owner.new_context(**context_kwargs)
    context.set_default_timeout(30_000)

    cookies = load_session_cookies(session_cookies)
    if auth_token:
        cookies.append(
            {
                "name": "sessionid",
                "value": auth_token,
                "domain": ".instagram.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            }
        )
    if cookies:
        context.add_cookies(cookies)

    return context


def load_session_cookies(
    session_cookies: str | Path | list[dict[str, Any]] | dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not session_cookies:
        return []

    if isinstance(session_cookies, (str, Path)):
        raw_data = json.loads(Path(session_cookies).read_text(encoding="utf-8"))
    else:
        raw_data = session_cookies

    if isinstance(raw_data, dict) and "cookies" in raw_data:
        raw_data = raw_data["cookies"]
    if not isinstance(raw_data, list):
        raise ValueError("session_cookies must be a cookie list, a {'cookies': [...]} dict, or a JSON path.")

    normalized: list[dict[str, Any]] = []
    for cookie in raw_data:
        if not isinstance(cookie, dict) or "name" not in cookie or "value" not in cookie:
            continue
        normalized_cookie = {
            "name": cookie["name"],
            "value": cookie["value"],
            "domain": cookie.get("domain", ".instagram.com"),
            "path": cookie.get("path", "/"),
        }
        if "expires" in cookie:
            normalized_cookie["expires"] = float(cookie["expires"])
        elif "expirationDate" in cookie:
            normalized_cookie["expires"] = float(cookie["expirationDate"])
        if "httpOnly" in cookie:
            normalized_cookie["httpOnly"] = bool(cookie["httpOnly"])
        if "secure" in cookie:
            normalized_cookie["secure"] = bool(cookie["secure"])

        same_site = normalize_same_site(cookie.get("sameSite"))
        if same_site:
            normalized_cookie["sameSite"] = same_site
        normalized.append(normalized_cookie)

    return normalized


def normalize_same_site(value: Any) -> str | None:
    if value is None:
        return None
    value_str = str(value).strip().lower()
    mapping = {
        "lax": "Lax",
        "strict": "Strict",
        "none": "None",
        "no_restriction": "None",
        "unspecified": None,
    }
    return mapping.get(value_str, None)
