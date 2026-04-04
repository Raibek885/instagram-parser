from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

try:
    from .env_utils import env_int, env_str, load_local_env
    from .export_utils import load_csv_with_fallback
    from .winner_extraction_runner import run_winner_extraction
except ImportError:
    from env_utils import env_int, env_str, load_local_env
    from export_utils import load_csv_with_fallback
    from winner_extraction_runner import run_winner_extraction


DEFAULT_CANDIDATE_INPUT_PATH = Path("outputs/candidate_posts.csv")
DEFAULT_WINNER_RECORDS_OUTPUT_PATH = Path("outputs/winner_records.csv")


def run_candidate_llm_pipeline(
    *,
    input_path: str | Path = DEFAULT_CANDIDATE_INPUT_PATH,
    provider: Literal["gemini", "openai"] | str = "gemini",
    output_records_path: str | Path = DEFAULT_WINNER_RECORDS_OUTPUT_PATH,
    output_merged_path: str | Path | None = None,
    caption_col: str = "caption",
    owner_col: str = "ownerUsername",
    url_col: str = "url",
    source_id_col: str = "post_id",
    model: Optional[str] = None,
    reasoning_effort: str = "low",
    progress_every: int | None = None,
) -> dict[str, object]:
    load_local_env()
    input_file = Path(input_path)
    if not input_file.exists():
        raise FileNotFoundError(f"Candidate CSV not found: {input_file}")

    posts_df = load_csv_with_fallback(input_file)
    resolved_progress_every = progress_every or env_int("LLM_PROGRESS_EVERY", 1)
    resolved_provider = provider or env_str("LLM_PROVIDER", "gemini")

    winners_df, merged_df = run_winner_extraction(
        posts_df=posts_df,
        provider=resolved_provider,
        output_records=output_records_path,
        output_merged=output_merged_path,
        caption_col=caption_col,
        owner_col=owner_col,
        url_col=url_col,
        source_id_col=source_id_col,
        model=model,
        reasoning_effort=reasoning_effort,
        progress_every=resolved_progress_every,
    )

    return {
        "input_path": str(input_file),
        "provider": resolved_provider,
        "output_records_path": str(Path(output_records_path)),
        "output_merged_path": str(Path(output_merged_path)) if output_merged_path else None,
        "input_rows": len(posts_df),
        "winner_rows": len(winners_df),
        "merged_rows": len(merged_df) if merged_df is not None else None,
        "caption_col": caption_col,
        "owner_col": owner_col,
        "url_col": url_col,
        "source_id_col": source_id_col,
        "reasoning_effort": reasoning_effort,
        "progress_every": resolved_progress_every,
        "model": model,
    }
