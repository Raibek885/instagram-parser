from __future__ import annotations

import os
from typing import Literal, Optional

import pandas as pd
from openai import OpenAI
from pydantic import BaseModel, Field

try:
    from .export_utils import NO_INFO_PLACEHOLDER
    from .env_utils import load_local_env
except ImportError:
    from export_utils import NO_INFO_PLACEHOLDER
    from env_utils import load_local_env


SYSTEM_PROMPT = """
You extract competition results from Instagram captions.

Return only the structured data that fits the schema.

Rules:
- Analyze only the provided caption text.
- Extract every distinct person, team, or project explicitly mentioned as a winner, medalist, finalist, award recipient, or place holder.
- If the same result is repeated in multiple languages inside one caption, return it only once.
- Do not invent or infer facts from the account name, URL, hashtags, or outside knowledge.
- If a field is missing, return null.
- `competition_name`: the exact competition, olympiad, championship, challenge, hackathon, contest, or event name if explicitly present.
- `winner_name_or_team`: the explicit name of the person, team, or project. If the caption does not explicitly name them, return null.
- `place`: return only "1", "2", or "3" when the caption explicitly states first/second/third place or gold/silver/bronze. Otherwise return null.
- `age`: integer if explicitly present, otherwise null.
- `school`: exact school, club, academy, team affiliation, or @handle if explicitly linked to the winner. Otherwise null.
- `award`: award title such as "Inspire Award" or "Dean's List Finalist" if explicitly present. Otherwise null.
- If the caption contains no actual result information, return an empty list.
""".strip()


class WinnerRecord(BaseModel):
    competition_name: Optional[str] = None
    winner_name_or_team: Optional[str] = None
    place: Optional[Literal["1", "2", "3"]] = None
    age: Optional[int] = None
    school: Optional[str] = None
    award: Optional[str] = None


class CaptionExtraction(BaseModel):
    records: list[WinnerRecord] = Field(default_factory=list)


def build_openai_client(api_key: Optional[str] = None, base_url: Optional[str] = None) -> OpenAI:
    load_local_env()
    api_key = api_key or os.getenv("OPENAI_API_KEY")
    base_url = base_url or os.getenv("OPENAI_BASE_URL")

    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Set it in the environment or assign it in the notebook before running extraction."
        )

    client_kwargs = {"api_key": api_key}
    if base_url:
        client_kwargs["base_url"] = base_url
    return OpenAI(**client_kwargs)


def _clean_value(value: object) -> Optional[object]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value or value.casefold() == NO_INFO_PLACEHOLDER:
            return None
        return value or None
    return value


def _dedupe_records(records: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    unique_records: list[dict] = []

    for record in records:
        normalized = {
            key: _clean_value(value)
            for key, value in record.items()
        }
        dedupe_key = tuple(normalized.get(field) for field in (
            "competition_name",
            "winner_name_or_team",
            "place",
            "age",
            "school",
            "award",
        ))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        unique_records.append(normalized)

    return unique_records


def extract_caption_with_llm(
    client: OpenAI,
    caption: str,
    model: str = "gpt-5-mini",
    reasoning_effort: str = "low",
) -> list[dict]:
    response = client.responses.parse(
        model=model,
        reasoning={"effort": reasoning_effort},
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": caption},
        ],
        text_format=CaptionExtraction,
        max_output_tokens=1200,
    )

    parsed = response.output_parsed
    if not parsed:
        return []

    records = [item.model_dump() for item in parsed.records]
    return _dedupe_records(records)


def extract_winners_with_llm(
    client: OpenAI,
    posts_df: pd.DataFrame,
    caption_col: str = "caption",
    owner_col: Optional[str] = "ownerUsername",
    url_col: Optional[str] = "url",
    source_id_col: Optional[str] = "post_id",
    model: str = "gpt-5-mini",
    reasoning_effort: str = "low",
    progress_every: int = 5,
) -> pd.DataFrame:
    output_rows: list[dict] = []
    total_rows = len(posts_df)
    processed_captions = 0
    skipped_rows = 0
    extracted_records = 0
    total_captions = sum(
        1
        for _, row in posts_df.iterrows()
        if _clean_value(row.get(caption_col))
    )

    print(
        f"[LLM] OpenAI extraction started: {total_rows} candidate rows, "
        f"{total_captions} captions to process"
    )

    for position, (row_index, row) in enumerate(posts_df.iterrows(), start=1):
        caption = _clean_value(row.get(caption_col))
        if not caption:
            skipped_rows += 1
            continue

        processed_captions += 1
        source_id = row.get(source_id_col) if source_id_col else row_index

        parsed_records = extract_caption_with_llm(
            client=client,
            caption=str(caption),
            model=model,
            reasoning_effort=reasoning_effort,
        )
        extracted_records += len(parsed_records)

        for parsed in parsed_records:
            output_rows.append(
                {
                    "source_row": row_index,
                    "source_id": source_id,
                    "ownerUsername": row.get(owner_col) if owner_col else None,
                    "post_url": row.get(url_col) if url_col else None,
                    "competition_name": parsed.get("competition_name"),
                    "winner_name_or_team": parsed.get("winner_name_or_team"),
                    "place": parsed.get("place"),
                    "age": parsed.get("age"),
                    "school": parsed.get("school"),
                    "award": parsed.get("award"),
                }
            )

        if progress_every and (
            processed_captions % progress_every == 0 or processed_captions == total_captions
        ):
            print(
                f"[LLM] Processed {processed_captions}/{total_captions} captions "
                f"(rows seen: {position}/{total_rows}, extracted records: {extracted_records})"
            )

    result = pd.DataFrame(
        output_rows,
        columns=[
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
        ],
    )

    if result.empty:
        print(
            f"[LLM] OpenAI extraction finished: processed {processed_captions}/{total_captions} "
            f"captions, skipped {skipped_rows} empty rows, extracted 0 records"
        )
        return result

    result = result.where(pd.notna(result), None)
    result = result.drop_duplicates().reset_index(drop=True)
    print(
        f"[LLM] OpenAI extraction finished: processed {processed_captions}/{total_captions} "
        f"captions, skipped {skipped_rows} empty rows, extracted {len(result)} unique records"
    )
    return result
