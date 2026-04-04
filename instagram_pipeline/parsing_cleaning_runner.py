from __future__ import annotations

from pathlib import Path
from typing import Sequence

from instagram_parser.scraper import instagram_scraper

try:
    from .cleaning_pipeline import DEFAULT_RESULT_KEYWORDS, run_cleaning_pipeline_on_dataframe
    from .env_utils import load_local_env
    from .export_utils import save_dataframe_csv
except ImportError:
    from cleaning_pipeline import DEFAULT_RESULT_KEYWORDS, run_cleaning_pipeline_on_dataframe
    from env_utils import load_local_env
    from export_utils import save_dataframe_csv


DEFAULT_TARGETS_FILE = Path("inputs/targets.txt")
DEFAULT_COOKIES_FILE = Path("inputs/cookies.json")
DEFAULT_RAW_OUTPUT_PATH = Path("outputs/instagram_posts.csv")
DEFAULT_CANDIDATES_OUTPUT_PATH = Path("outputs/candidate_posts.csv")


def load_targets(
    *,
    target_urls: Sequence[str] | None = None,
    targets_file: str | Path = DEFAULT_TARGETS_FILE,
) -> list[str]:
    targets = [str(url).strip() for url in (target_urls or []) if str(url).strip()]
    targets_path = Path(targets_file)

    if targets_path.exists():
        targets.extend(
            line.strip()
            for line in targets_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
    elif not targets:
        raise FileNotFoundError(
            f"Targets file not found: {targets_path}. "
            "Provide target_urls or create the targets file."
        )

    if not targets:
        raise ValueError("No Instagram targets were provided.")

    unique_targets: list[str] = []
    seen_targets: set[str] = set()
    for target in targets:
        if target in seen_targets:
            continue
        seen_targets.add(target)
        unique_targets.append(target)

    return unique_targets


def run_parsing_and_cleaning_pipeline(
    *,
    start_date: str,
    target_urls: Sequence[str] | None = None,
    targets_file: str | Path = DEFAULT_TARGETS_FILE,
    raw_output_path: str | Path = DEFAULT_RAW_OUTPUT_PATH,
    candidates_output_path: str | Path = DEFAULT_CANDIDATES_OUTPUT_PATH,
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
    session_cookies: str | Path | None = None,
    auth_token: str | None = None,
    storage_state_path: str | Path | None = None,
    headless: bool = True,
    max_posts_per_target: int | None = None,
    scroll_pause: float = 2.5,
    max_scrolls: int = 200,
) -> dict[str, object]:
    load_local_env()
    targets = load_targets(target_urls=target_urls, targets_file=targets_file)

    session_cookies_value = session_cookies
    used_default_cookies = False
    if not session_cookies_value and DEFAULT_COOKIES_FILE.exists():
        session_cookies_value = str(DEFAULT_COOKIES_FILE)
        used_default_cookies = True

    raw_output = Path(raw_output_path)
    candidates_output = Path(candidates_output_path)

    raw_df = instagram_scraper(
        targets=targets,
        start_date=start_date,
        output_path=raw_output,
        session_cookies=session_cookies_value,
        auth_token=auth_token,
        storage_state_path=storage_state_path,
        headless=headless,
        max_posts_per_target=max_posts_per_target,
        scroll_pause=scroll_pause,
        max_scrolls=max_scrolls,
    )
    cleaned_df, candidate_df = run_cleaning_pipeline_on_dataframe(
        raw_df=raw_df,
        keywords=keywords,
    )

    save_dataframe_csv(candidate_df, candidates_output)

    return {
        "targets": targets,
        "raw_output_path": str(raw_output),
        "candidates_output_path": str(candidates_output),
        "raw_rows": len(raw_df),
        "cleaned_rows": len(cleaned_df),
        "candidate_rows": len(candidate_df),
        "used_default_cookies": used_default_cookies,
        "session_cookies_path": str(session_cookies_value) if session_cookies_value else None,
        "keywords": list(keywords),
    }
