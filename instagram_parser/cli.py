from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .scraper import instagram_scraper

DEFAULT_TARGETS_FILE = Path("inputs/targets.txt")
DEFAULT_OUTPUT_FILE = Path("outputs/instagram_posts.csv")
DEFAULT_COOKIES_FILE = Path("inputs/cookies.json")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scrape Instagram posts into an Apify-style flattened CSV.")
    parser.add_argument("--target-url", action="append", dest="target_urls", default=[], help="Instagram profile or hashtag URL. Repeat for multiple targets.")
    parser.add_argument("--targets-file", default=str(DEFAULT_TARGETS_FILE), help="Text file with one target URL per line.")
    parser.add_argument("--start-date", required=True, help="Inclusive lower bound in YYYY-MM-DD format.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_FILE), help="CSV output path.")
    parser.add_argument("--session-cookies", help="Path to exported browser cookies JSON.")
    parser.add_argument("--auth-token", help="Instagram sessionid cookie value.")
    parser.add_argument("--storage-state", help="Optional Playwright storage-state JSON file.")
    parser.add_argument("--headful", action="store_true", help="Launch Chromium with a visible window.")
    parser.add_argument("--max-posts-per-target", type=int, help="Optional cap per target for debugging.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="Logging verbosity.")
    return parser.parse_args()


def load_targets_from_args(args: argparse.Namespace) -> list[str]:
    targets = list(args.target_urls)
    if args.targets_file:
        targets_file = Path(args.targets_file)
        if targets_file.exists():
            targets.extend(
                line.strip()
                for line in targets_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            )
        elif not targets:
            raise FileNotFoundError(
                f"Targets file not found: {targets_file}. "
                f"Create it and add one Instagram URL per line."
            )
    return targets


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    targets = load_targets_from_args(args)
    session_cookies = args.session_cookies
    if not session_cookies and DEFAULT_COOKIES_FILE.exists():
        session_cookies = str(DEFAULT_COOKIES_FILE)
        logging.info("Using default cookies file: %s", DEFAULT_COOKIES_FILE)
    dataframe = instagram_scraper(
        targets=targets,
        start_date=args.start_date,
        output_path=args.output,
        session_cookies=session_cookies,
        auth_token=args.auth_token,
        storage_state_path=args.storage_state,
        headless=not args.headful,
        max_posts_per_target=args.max_posts_per_target,
    )
    print(f"Saved {len(dataframe)} rows to {Path(args.output).resolve()}")
