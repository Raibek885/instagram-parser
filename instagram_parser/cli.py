from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .scraper import instagram_scraper

DEFAULT_TARGETS_FILE = Path("inputs/targets.txt")
DEFAULT_OUTPUT_FILE = Path("outputs/instagram_posts.csv")
DEFAULT_COOKIES_FILE = Path("inputs/cookies.json")
WORKFLOW_ROOT = Path(__file__).resolve().parents[2]

if str(WORKFLOW_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKFLOW_ROOT))

from instagram_pipeline.cleaning_pipeline import (
    DEFAULT_RESULT_KEYWORDS,
    save_candidate_posts_from_dataframe,
)
from instagram_pipeline.env_utils import env_int, env_str, load_local_env
from instagram_pipeline.winner_extraction_runner import run_winner_extraction


load_local_env()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape Instagram posts into a raw flattened CSV and immediately prepare the final candidate CSV for the LLM step.",
    )
    parser.add_argument("--target-url", action="append", dest="target_urls", default=[], help="Instagram profile or hashtag URL. Repeat for multiple targets.")
    parser.add_argument("--targets-file", default=str(DEFAULT_TARGETS_FILE), help="Text file with one target URL per line.")
    parser.add_argument("--start-date", required=True, help="Inclusive lower bound in YYYY-MM-DD format.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_FILE), help="CSV output path.")
    parser.add_argument("--session-cookies", help="Path to exported browser cookies JSON.")
    parser.add_argument("--auth-token", help="Instagram sessionid cookie value.")
    parser.add_argument("--storage-state", help="Optional Playwright storage-state JSON file.")
    parser.add_argument(
        "--candidates-output",
        default=None,
        help="Optional path for the final candidate CSV. Defaults to candidate_posts.csv next to the raw parser output.",
    )
    parser.add_argument(
        "--keywords",
        nargs="*",
        default=list(DEFAULT_RESULT_KEYWORDS),
        help="Keywords used to keep only posts worth sending to the LLM step.",
    )
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="Skip the automatic LLM extraction step after candidate_posts.csv is created.",
    )
    parser.add_argument(
        "--llm-provider",
        choices=("gemini", "openai"),
        default=env_str("LLM_PROVIDER", "gemini"),
        help="Provider used for the automatic LLM step.",
    )
    parser.add_argument(
        "--llm-model",
        default=None,
        help="Optional model override for the automatic LLM step.",
    )
    parser.add_argument(
        "--llm-output-records",
        default=None,
        help="Optional path for the structured LLM output. Defaults to winner_records.csv next to candidate_posts.csv.",
    )
    parser.add_argument(
        "--llm-progress-every",
        type=int,
        default=env_int("LLM_PROGRESS_EVERY", 1),
        help="Show LLM progress every N processed captions.",
    )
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
    raw_output = Path(args.output)
    candidates_output = Path(args.candidates_output) if args.candidates_output else raw_output.with_name("candidate_posts.csv")
    llm_output_records = (
        Path(args.llm_output_records)
        if args.llm_output_records
        else candidates_output.with_name("winner_records.csv")
    )
    session_cookies = args.session_cookies
    if not session_cookies and DEFAULT_COOKIES_FILE.exists():
        session_cookies = str(DEFAULT_COOKIES_FILE)
        logging.info("Using default cookies file: %s", DEFAULT_COOKIES_FILE)
    dataframe = instagram_scraper(
        targets=targets,
        start_date=args.start_date,
        output_path=raw_output,
        session_cookies=session_cookies,
        auth_token=args.auth_token,
        storage_state_path=args.storage_state,
        headless=not args.headful,
        max_posts_per_target=args.max_posts_per_target,
    )
    candidate_df = save_candidate_posts_from_dataframe(
        raw_df=dataframe,
        output_path=candidates_output,
        keywords=args.keywords,
    )
    print(f"Saved raw parser output: {len(dataframe)} rows to {raw_output.resolve()}")
    print(f"Saved candidate posts: {len(candidate_df)} rows to {candidates_output.resolve()}")

    if args.skip_llm:
        print("Skipped LLM extraction step by request.")
        return

    winners_df, _ = run_winner_extraction(
        posts_df=candidate_df,
        provider=args.llm_provider,
        output_records=llm_output_records,
        model=args.llm_model,
        progress_every=args.llm_progress_every,
    )
    print(f"Saved final LLM output: {len(winners_df)} rows to {llm_output_records.resolve()}")
