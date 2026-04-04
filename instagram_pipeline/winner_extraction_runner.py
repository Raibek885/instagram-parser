from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

import pandas as pd

try:
    from .export_utils import NO_INFO_PLACEHOLDER, save_dataframe_csv
    from .env_utils import env_int, env_str, load_local_env
    from .gemini_winner_extraction import build_gemini_client, extract_winners_with_gemini
    from .llm_winner_extraction import build_openai_client, extract_winners_with_llm
except ImportError:
    from export_utils import NO_INFO_PLACEHOLDER, save_dataframe_csv
    from env_utils import env_int, env_str, load_local_env
    from gemini_winner_extraction import build_gemini_client, extract_winners_with_gemini
    from llm_winner_extraction import build_openai_client, extract_winners_with_llm


load_local_env()

RESULT_COLUMNS = [
    "source_row",
    "source_id",
    "ownerUsername",
    "post_url",
    "competition_name",
    "winner_name_or_team",
    "place",
    "age",
    "school",
    "award",
]


def _has_meaningful_text(value: object) -> bool:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return False
    text = str(value).strip()
    return bool(text and text.casefold() != NO_INFO_PLACEHOLDER)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the LLM extraction step on already prepared candidate posts.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="CSV with candidate posts that should be sent to the LLM.",
    )
    parser.add_argument(
        "--provider",
        choices=("gemini", "openai"),
        default=env_str("LLM_PROVIDER", "gemini"),
        help="LLM backend used for extraction.",
    )
    parser.add_argument(
        "--output-records",
        default="winner_records.csv",
        help="Where to save structured winner records.",
    )
    parser.add_argument(
        "--output-merged",
        default=None,
        help="Optional path for winner records merged back with the candidate posts.",
    )
    parser.add_argument(
        "--caption-col",
        default="caption",
        help="Caption column name in the input CSV.",
    )
    parser.add_argument(
        "--owner-col",
        default="ownerUsername",
        help="Owner username column name in the input CSV.",
    )
    parser.add_argument(
        "--url-col",
        default="url",
        help="Post URL column name in the input CSV.",
    )
    parser.add_argument(
        "--source-id-col",
        default="post_id",
        help="Stable post identifier used to join LLM results back to the posts CSV.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional model override. Provider defaults are used when omitted.",
    )
    parser.add_argument(
        "--reasoning-effort",
        default="low",
        help="OpenAI reasoning effort. Ignored for Gemini.",
    )
    parser.add_argument(
        "--progress-every",
        type=int,
        default=env_int("LLM_PROGRESS_EVERY", 1),
        help="Print progress every N processed captions.",
    )
    return parser.parse_args()


def _run_gemini(
    posts_df: pd.DataFrame,
    *,
    caption_col: str,
    owner_col: str,
    url_col: str,
    source_id_col: str,
    model: str | None,
    progress_every: int,
) -> pd.DataFrame:
    client = build_gemini_client()
    model_name = model or env_str("GEMINI_MODEL", "gemini-2.5-flash")
    return extract_winners_with_gemini(
        client=client,
        posts_df=posts_df,
        caption_col=caption_col,
        owner_col=owner_col,
        url_col=url_col,
        source_id_col=source_id_col,
        model=model_name,
        progress_every=progress_every,
    )


def _run_openai(
    posts_df: pd.DataFrame,
    *,
    caption_col: str,
    owner_col: str,
    url_col: str,
    source_id_col: str,
    model: str | None,
    reasoning_effort: str,
    progress_every: int,
) -> pd.DataFrame:
    client = build_openai_client()
    model_name = model or env_str("OPENAI_MODEL", "gpt-5-mini")
    return extract_winners_with_llm(
        client=client,
        posts_df=posts_df,
        caption_col=caption_col,
        owner_col=owner_col,
        url_col=url_col,
        source_id_col=source_id_col,
        model=model_name,
        reasoning_effort=reasoning_effort,
        progress_every=progress_every,
    )


def _merge_back(
    posts_df: pd.DataFrame,
    winners_df: pd.DataFrame,
    source_id_col: str,
) -> pd.DataFrame:
    if winners_df.empty:
        return winners_df

    return winners_df.merge(
        posts_df,
        left_on="source_id",
        right_on=source_id_col,
        how="inner",
    )


def _resolve_source_id_col(posts_df: pd.DataFrame, requested_column: str) -> str:
    if requested_column in posts_df.columns:
        return requested_column
    if requested_column == "post_id" and "id" in posts_df.columns:
        return "id"
    raise KeyError(
        f"Column '{requested_column}' is missing from the input CSV."
    )


def run_winner_extraction(
    posts_df: pd.DataFrame,
    *,
    provider: str = "gemini",
    output_records: str | Path | None = None,
    output_merged: str | Path | None = None,
    caption_col: str = "caption",
    owner_col: str = "ownerUsername",
    url_col: str = "url",
    source_id_col: str = "post_id",
    model: Optional[str] = None,
    reasoning_effort: str = "low",
    progress_every: int = 1,
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    load_local_env()
    resolved_source_id_col = _resolve_source_id_col(posts_df, source_id_col)
    if caption_col not in posts_df.columns:
        raise KeyError(f"Column '{caption_col}' is missing from the input data.")

    processable_captions = posts_df[caption_col].map(_has_meaningful_text).sum()

    print(
        f"[LLM] Running provider={provider} on {len(posts_df)} candidate rows "
        f"using source id column '{resolved_source_id_col}'"
    )

    if processable_captions == 0:
        winners_df = pd.DataFrame(columns=RESULT_COLUMNS)
        merged_df = _merge_back(
            posts_df=posts_df,
            winners_df=winners_df,
            source_id_col=resolved_source_id_col,
        ) if output_merged else None

        if output_records:
            output_records_path = Path(output_records)
            save_dataframe_csv(winners_df, output_records_path)
            print(f"Saved winner records: {output_records_path} (0 rows)")

        if output_merged:
            output_merged_path = Path(output_merged)
            save_dataframe_csv(merged_df, output_merged_path)
            print(f"Saved merged output: {output_merged_path} ({len(merged_df)} rows)")

        print("[LLM] No non-empty captions found, skipping model calls.")
        return winners_df, merged_df

    if provider == "gemini":
        winners_df = _run_gemini(
            posts_df,
            caption_col=caption_col,
            owner_col=owner_col,
            url_col=url_col,
            source_id_col=resolved_source_id_col,
            model=model,
            progress_every=progress_every,
        )
    else:
        winners_df = _run_openai(
            posts_df,
            caption_col=caption_col,
            owner_col=owner_col,
            url_col=url_col,
            source_id_col=resolved_source_id_col,
            model=model,
            reasoning_effort=reasoning_effort,
            progress_every=progress_every,
        )

    merged_df = None

    if output_records:
        output_records_path = Path(output_records)
        save_dataframe_csv(winners_df, output_records_path)
        print(f"Saved winner records: {output_records_path} ({len(winners_df)} rows)")

    if output_merged:
        merged_df = _merge_back(
            posts_df=posts_df,
            winners_df=winners_df,
            source_id_col=resolved_source_id_col,
        )
        output_merged_path = Path(output_merged)
        save_dataframe_csv(merged_df, output_merged_path)
        print(f"Saved merged output: {output_merged_path} ({len(merged_df)} rows)")

    return winners_df, merged_df


def main() -> None:
    args = parse_args()
    load_local_env()
    posts_df = pd.read_csv(args.input)
    run_winner_extraction(
        posts_df=posts_df,
        provider=args.provider,
        output_records=args.output_records,
        output_merged=args.output_merged,
        caption_col=args.caption_col,
        owner_col=args.owner_col,
        url_col=args.url_col,
        source_id_col=args.source_id_col,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        progress_every=args.progress_every,
    )


if __name__ == "__main__":
    main()
