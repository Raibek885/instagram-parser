from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from instagram_pipeline.cleaning_pipeline import DEFAULT_RESULT_KEYWORDS
from instagram_pipeline.candidate_llm_runner import (
    DEFAULT_CANDIDATE_INPUT_PATH,
    DEFAULT_WINNER_RECORDS_OUTPUT_PATH,
    run_candidate_llm_pipeline,
)
from instagram_pipeline.env_utils import env_int, env_str, load_local_env
from instagram_pipeline.parsing_cleaning_runner import (
    DEFAULT_CANDIDATES_OUTPUT_PATH,
    DEFAULT_RAW_OUTPUT_PATH,
    DEFAULT_TARGETS_FILE,
    run_parsing_and_cleaning_pipeline,
)
from instagram_pipeline.perplexity_contacts import (
    DEFAULT_CONTACTS_OUTPUT_PATH,
    DEFAULT_NAME_COLUMN,
    DEFAULT_PERPLEXITY_MODEL,
    DEFAULT_WINNER_RECORDS_PATH,
    WinnerContactResult,
    WinnerLookupInput,
    build_lookup_inputs_from_names,
    load_winner_lookup_inputs,
    lookup_contacts_batch,
    save_contact_results_to_csv,
)


load_local_env()
DEFAULT_API_MODEL = os.getenv("PERPLEXITY_MODEL") or DEFAULT_PERPLEXITY_MODEL
DEFAULT_LLM_PROVIDER = env_str("LLM_PROVIDER", "gemini") or "gemini"
DEFAULT_LLM_PROGRESS_EVERY = env_int("LLM_PROGRESS_EVERY", 1)

app = FastAPI(
    title="Instagram Pipeline API",
    version="1.0.0",
    description=(
        "API for running Instagram parsing and cleaning workflows and for "
        "looking up public winner contacts via Perplexity."
    ),
)


class WinnerContactsRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "csv_path": "outputs/winner_records.csv",
                    "name_column": "winner_name_or_team",
                    "model": "sonar",
                    "limit": 5,
                }
            ]
        }
    )
    names: list[str] | None = Field(
        default=None,
        description=(
            "Optional explicit names list. If omitted, the API reads names from csv_path. "
            "Do not pass Swagger placeholders like ['string'] here."
        ),
    )
    csv_path: str = Field(
        default=str(DEFAULT_WINNER_RECORDS_PATH),
        description="Path to winner records CSV.",
    )
    name_column: str = Field(
        default=DEFAULT_NAME_COLUMN,
        description="Column containing winner names.",
    )
    model: str = Field(
        default=DEFAULT_API_MODEL,
        description="Perplexity model name.",
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        description="Optional limit for the number of unique names to search.",
    )


class WinnerContactsResponse(BaseModel):
    source: str
    csv_path: str | None = None
    total_requested: int
    total_results: int
    model: str
    results: list[WinnerContactResult]


class WinnerContactsSaveRequest(WinnerContactsRequest):
    output_path: str = Field(
        default=str(DEFAULT_CONTACTS_OUTPUT_PATH),
        description="Path where the contacts CSV will be saved.",
    )


class WinnerContactsSaveResponse(WinnerContactsResponse):
    output_path: str


class ParseCleanPipelineRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "start_date": "2026-03-15",
                    "target_urls": ["https://www.instagram.com/quadrat.kz/"],
                    "candidates_output_path": "outputs/candidate_posts.csv",
                }
            ]
        }
    )
    start_date: str = Field(
        description="Inclusive lower bound in YYYY-MM-DD format.",
    )
    target_urls: list[str] = Field(
        default_factory=list,
        description="Optional list of Instagram profile or hashtag URLs.",
    )
    targets_file: str = Field(
        default=str(DEFAULT_TARGETS_FILE),
        description="Text file with one Instagram target URL per line.",
    )
    raw_output_path: str = Field(
        default=str(DEFAULT_RAW_OUTPUT_PATH),
        description="Where to save the raw parser CSV.",
    )
    candidates_output_path: str = Field(
        default=str(DEFAULT_CANDIDATES_OUTPUT_PATH),
        description="Where to save the final candidate CSV after cleaning and keyword filtering.",
    )
    keywords: list[str] = Field(
        default_factory=lambda: list(DEFAULT_RESULT_KEYWORDS),
        description="Keywords used to keep posts in the candidate set.",
    )
    session_cookies: str | None = Field(
        default=None,
        description="Optional path to exported browser cookies JSON.",
    )
    auth_token: str | None = Field(
        default=None,
        description="Optional Instagram sessionid cookie value.",
    )
    storage_state_path: str | None = Field(
        default=None,
        description="Optional Playwright storage-state JSON file.",
    )
    headful: bool = Field(
        default=False,
        description="Launch Chromium with a visible window.",
    )
    max_posts_per_target: int | None = Field(
        default=None,
        ge=1,
        description="Optional cap per target for debugging. Omit this field to parse all posts until the start_date cutoff.",
    )


class ParseCleanPipelineResponse(BaseModel):
    start_date: str
    targets: list[str]
    raw_output_path: str
    candidates_output_path: str
    raw_rows: int
    cleaned_rows: int
    candidate_rows: int
    used_default_cookies: bool
    session_cookies_path: str | None = None
    keywords: list[str]


class CandidateLlmRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "input_path": "outputs/candidate_posts.csv",
                    "provider": "gemini",
                    "output_records_path": "outputs/winner_records.csv",
                }
            ]
        }
    )
    input_path: str = Field(
        default=str(DEFAULT_CANDIDATE_INPUT_PATH),
        description="Path to the candidate CSV that should be sent to the LLM.",
    )
    provider: Literal["gemini", "openai"] = Field(
        default=DEFAULT_LLM_PROVIDER,
        description="LLM backend used for winner extraction.",
    )
    output_records_path: str = Field(
        default=str(DEFAULT_WINNER_RECORDS_OUTPUT_PATH),
        description="Where to save structured winner records.",
    )
    output_merged_path: str | None = Field(
        default=None,
        description="Optional path for records merged back with the candidate posts.",
    )
    caption_col: str = Field(default="caption", description="Caption column in the candidate CSV.")
    owner_col: str = Field(default="ownerUsername", description="Owner username column in the candidate CSV.")
    url_col: str = Field(default="url", description="Post URL column in the candidate CSV.")
    source_id_col: str = Field(default="post_id", description="Stable post identifier column in the candidate CSV.")
    model: str | None = Field(
        default=None,
        description="Optional model override. Provider defaults are used when omitted.",
    )
    reasoning_effort: str = Field(
        default="low",
        description="OpenAI reasoning effort. Ignored for Gemini.",
    )
    progress_every: int = Field(
        default=DEFAULT_LLM_PROGRESS_EVERY,
        ge=1,
        description="Show extraction progress every N processed captions.",
    )


class CandidateLlmResponse(BaseModel):
    input_path: str
    provider: Literal["gemini", "openai"] | str
    output_records_path: str
    output_merged_path: str | None = None
    input_rows: int
    winner_rows: int
    merged_rows: int | None = None
    caption_col: str
    owner_col: str
    url_col: str
    source_id_col: str
    reasoning_effort: str
    progress_every: int
    model: str | None = None


def _sanitize_placeholder_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.casefold() in {"string", "null", "none"}:
        return None
    return cleaned


def _sanitize_names(names: list[str] | None) -> list[str]:
    sanitized_names: list[str] = []
    seen_names: set[str] = set()

    for raw_name in names or []:
        cleaned_name = _sanitize_placeholder_text(raw_name)
        if not cleaned_name:
            continue
        normalized = cleaned_name.casefold()
        if normalized in seen_names:
            continue
        seen_names.add(normalized)
        sanitized_names.append(cleaned_name)

    return sanitized_names


def _sanitize_strings(values: list[str] | None) -> list[str]:
    sanitized_values: list[str] = []
    seen_values: set[str] = set()

    for raw_value in values or []:
        cleaned_value = _sanitize_placeholder_text(raw_value)
        if not cleaned_value:
            continue
        normalized = cleaned_value.casefold()
        if normalized in seen_values:
            continue
        seen_values.add(normalized)
        sanitized_values.append(cleaned_value)

    return sanitized_values


def _build_lookup_inputs(
    payload: WinnerContactsRequest,
) -> tuple[list[WinnerLookupInput], str, str | None]:
    sanitized_names = _sanitize_names(payload.names)
    sanitized_csv_path = _sanitize_placeholder_text(payload.csv_path) or str(DEFAULT_WINNER_RECORDS_PATH)
    sanitized_name_column = _sanitize_placeholder_text(payload.name_column) or DEFAULT_NAME_COLUMN

    if sanitized_names:
        lookup_inputs = build_lookup_inputs_from_names(
            sanitized_names,
            limit=payload.limit,
        )
        source = "request_names"
        csv_path = None
    else:
        lookup_inputs = load_winner_lookup_inputs(
            csv_path=sanitized_csv_path,
            name_column=sanitized_name_column,
            limit=payload.limit,
        )
        source = "winner_records_csv"
        csv_path = str(Path(sanitized_csv_path))

    if not lookup_inputs:
        raise HTTPException(status_code=400, detail="No winner names were found to search.")

    return lookup_inputs, source, csv_path


def _lookup_contacts_response(payload: WinnerContactsRequest) -> WinnerContactsResponse:
    lookup_inputs, source, csv_path = _build_lookup_inputs(payload)
    model_name = _sanitize_placeholder_text(payload.model) or DEFAULT_API_MODEL
    results = lookup_contacts_batch(
        lookup_inputs=lookup_inputs,
        model=model_name,
    )

    return WinnerContactsResponse(
        source=source,
        csv_path=csv_path,
        total_requested=len(lookup_inputs),
        total_results=len(results),
        model=model_name,
        results=results,
    )


@app.get("/")
def root() -> dict[str, object]:
    return {
        "service": "Instagram Pipeline API",
        "version": "1.0.0",
        "endpoints": {
            "health": "/health",
            "parse_clean_pipeline": "/pipeline/parse-clean",
            "candidate_llm_pipeline": "/pipeline/candidate-llm",
            "winner_contacts_save": "/winner-contacts/save",
        },
    }


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "perplexity_configured": bool(os.getenv("PERPLEXITY_API_KEY")),
        "default_csv_path": str(DEFAULT_WINNER_RECORDS_PATH),
        "default_model": DEFAULT_API_MODEL,
    }


@app.post("/pipeline/parse-clean", response_model=ParseCleanPipelineResponse)
def run_parse_clean_pipeline(payload: ParseCleanPipelineRequest) -> ParseCleanPipelineResponse:
    try:
        target_urls = _sanitize_strings(payload.target_urls)
        keywords = _sanitize_strings(payload.keywords) or list(DEFAULT_RESULT_KEYWORDS)
        targets_file = _sanitize_placeholder_text(payload.targets_file) or str(DEFAULT_TARGETS_FILE)
        raw_output_path = _sanitize_placeholder_text(payload.raw_output_path) or str(DEFAULT_RAW_OUTPUT_PATH)
        candidates_output_path = _sanitize_placeholder_text(payload.candidates_output_path) or str(DEFAULT_CANDIDATES_OUTPUT_PATH)
        session_cookies = _sanitize_placeholder_text(payload.session_cookies)
        auth_token = _sanitize_placeholder_text(payload.auth_token)
        storage_state_path = _sanitize_placeholder_text(payload.storage_state_path)

        result = run_parsing_and_cleaning_pipeline(
            start_date=payload.start_date,
            target_urls=target_urls,
            targets_file=targets_file,
            raw_output_path=raw_output_path,
            candidates_output_path=candidates_output_path,
            keywords=keywords,
            session_cookies=session_cookies,
            auth_token=auth_token,
            storage_state_path=storage_state_path,
            headless=not payload.headful,
            max_posts_per_target=payload.max_posts_per_target,
        )
        return ParseCleanPipelineResponse(
            start_date=payload.start_date,
            targets=result["targets"],
            raw_output_path=result["raw_output_path"],
            candidates_output_path=result["candidates_output_path"],
            raw_rows=result["raw_rows"],
            cleaned_rows=result["cleaned_rows"],
            candidate_rows=result["candidate_rows"],
            used_default_cookies=result["used_default_cookies"],
            session_cookies_path=result["session_cookies_path"],
            keywords=result["keywords"],
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc


@app.post("/pipeline/candidate-llm", response_model=CandidateLlmResponse)
def run_candidate_llm_endpoint(payload: CandidateLlmRequest) -> CandidateLlmResponse:
    try:
        input_path = _sanitize_placeholder_text(payload.input_path) or str(DEFAULT_CANDIDATE_INPUT_PATH)
        output_records_path = _sanitize_placeholder_text(payload.output_records_path) or str(DEFAULT_WINNER_RECORDS_OUTPUT_PATH)
        output_merged_path = _sanitize_placeholder_text(payload.output_merged_path)
        caption_col = _sanitize_placeholder_text(payload.caption_col) or "caption"
        owner_col = _sanitize_placeholder_text(payload.owner_col) or "ownerUsername"
        url_col = _sanitize_placeholder_text(payload.url_col) or "url"
        source_id_col = _sanitize_placeholder_text(payload.source_id_col) or "post_id"
        model_name = _sanitize_placeholder_text(payload.model)
        reasoning_effort = _sanitize_placeholder_text(payload.reasoning_effort) or "low"

        result = run_candidate_llm_pipeline(
            input_path=input_path,
            provider=payload.provider,
            output_records_path=output_records_path,
            output_merged_path=output_merged_path,
            caption_col=caption_col,
            owner_col=owner_col,
            url_col=url_col,
            source_id_col=source_id_col,
            model=model_name,
            reasoning_effort=reasoning_effort,
            progress_every=payload.progress_every,
        )
        return CandidateLlmResponse(**result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc


@app.post("/winner-contacts/save", response_model=WinnerContactsSaveResponse)
def save_winner_contacts(payload: WinnerContactsSaveRequest) -> WinnerContactsSaveResponse:
    try:
        response = _lookup_contacts_response(payload)
        output_path = _sanitize_placeholder_text(payload.output_path) or str(DEFAULT_CONTACTS_OUTPUT_PATH)
        saved_path = save_contact_results_to_csv(
            results=response.results,
            output_path=output_path,
        )
        return WinnerContactsSaveResponse(
            source=response.source,
            csv_path=response.csv_path,
            total_requested=response.total_requested,
            total_results=response.total_results,
            model=response.model,
            results=response.results,
            output_path=str(saved_path),
        )
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc
