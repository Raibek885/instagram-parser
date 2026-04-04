from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal, Optional

import pandas as pd
from openai import OpenAI
from pydantic import BaseModel, Field

try:
    from .export_utils import NO_INFO_PLACEHOLDER, load_csv_with_fallback, save_dataframe_csv
    from .env_utils import load_local_env
except ImportError:
    from export_utils import NO_INFO_PLACEHOLDER, load_csv_with_fallback, save_dataframe_csv
    from env_utils import load_local_env


DEFAULT_WINNER_RECORDS_PATH = Path("outputs/winner_records.csv")
DEFAULT_CONTACTS_OUTPUT_PATH = Path("outputs/winner_contacts.csv")
DEFAULT_NAME_COLUMN = "winner_name_or_team"
DEFAULT_PERPLEXITY_BASE_URL = "https://api.perplexity.ai"
DEFAULT_PERPLEXITY_MODEL = "sonar"

PUBLIC_CONTACT_SYSTEM_PROMPT = """
You search the public web for winner contact channels.

Rules:
- Return only publicly listed contact channels from official or clearly public sources.
- Prefer professional or institutional contacts: official website, public social profiles, public business email, public school/team page.
- Never guess, infer, or fabricate contact data.
- Never synthesize hidden or private data.
- If the person appears to be a private individual or a minor, return "no_info" unless there is an official public contact channel that is clearly intended for contact.
- If you cannot verify a contact method from public sources, do not include it.
- If no reliable public contact details are available, return status "no_info" and summary exactly "no info".
- Include sources only when they directly support a returned contact method.
- Do not include irrelevant search results, citation numbers, or generic pages.
- Return JSON only.
""".strip()

CONTACT_LOOKUP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "status": {
            "type": "string",
            "enum": ["found", "no_info"],
        },
        "summary": {
            "type": "string",
        },
        "contacts": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "emails": {"type": "array", "items": {"type": "string"}},
                "phones": {"type": "array", "items": {"type": "string"}},
                "websites": {"type": "array", "items": {"type": "string"}},
                "socials": {"type": "array", "items": {"type": "string"}},
                "institutional_contacts": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "emails",
                "phones",
                "websites",
                "socials",
                "institutional_contacts",
            ],
        },
        "sources": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["status", "summary", "contacts", "sources"],
}


class ContactChannels(BaseModel):
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    websites: list[str] = Field(default_factory=list)
    socials: list[str] = Field(default_factory=list)
    institutional_contacts: list[str] = Field(default_factory=list)


class WinnerLookupInput(BaseModel):
    winner_name: str
    competition_name: Optional[str] = None
    school: Optional[str] = None
    owner_username: Optional[str] = None
    post_url: Optional[str] = None


class WinnerContactResult(BaseModel):
    winner_name: str
    status: Literal["found", "no_info", "error"]
    summary: str
    contacts: ContactChannels = Field(default_factory=ContactChannels)
    sources: list[str] = Field(default_factory=list)
    competition_name: Optional[str] = None
    school: Optional[str] = None
    owner_username: Optional[str] = None
    post_url: Optional[str] = None
    error: Optional[str] = None


def build_perplexity_client(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> OpenAI:
    load_local_env()
    api_key = api_key or os.getenv("PERPLEXITY_API_KEY")
    base_url = base_url or os.getenv("PERPLEXITY_BASE_URL") or DEFAULT_PERPLEXITY_BASE_URL

    if not api_key:
        raise RuntimeError(
            "PERPLEXITY_API_KEY is not set. Add it to the environment or your .env file."
        )

    return OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=90.0,
    )


def _clean_text(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.casefold() == NO_INFO_PLACEHOLDER:
            return None
        return cleaned or None
    cleaned = str(value).strip()
    if cleaned.casefold() == NO_INFO_PLACEHOLDER:
        return None
    return cleaned or None


def _clean_list(values: object) -> list[str]:
    if not isinstance(values, list):
        return []

    cleaned_values: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = _clean_text(value)
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned_values.append(cleaned)
    return cleaned_values


def load_winner_lookup_inputs(
    csv_path: str | Path = DEFAULT_WINNER_RECORDS_PATH,
    *,
    name_column: str = DEFAULT_NAME_COLUMN,
    limit: int | None = None,
) -> list[WinnerLookupInput]:
    resolved_csv_path = Path(csv_path)
    if not resolved_csv_path.exists():
        raise FileNotFoundError(f"Winner records CSV not found: {resolved_csv_path}")

    dataframe = load_csv_with_fallback(resolved_csv_path)
    if name_column not in dataframe.columns:
        raise KeyError(f"Column '{name_column}' is missing from {resolved_csv_path}")

    lookup_inputs: list[WinnerLookupInput] = []
    seen_names: set[str] = set()

    for _, row in dataframe.iterrows():
        winner_name = _clean_text(row.get(name_column))
        if not winner_name:
            continue

        dedupe_key = winner_name.casefold()
        if dedupe_key in seen_names:
            continue

        seen_names.add(dedupe_key)
        lookup_inputs.append(
            WinnerLookupInput(
                winner_name=winner_name,
                competition_name=_clean_text(row.get("competition_name")),
                school=_clean_text(row.get("school")),
                owner_username=_clean_text(row.get("ownerUsername")),
                post_url=_clean_text(row.get("post_url")),
            )
        )

        if limit and len(lookup_inputs) >= limit:
            break

    return lookup_inputs


def build_lookup_inputs_from_names(
    names: list[str],
    *,
    limit: int | None = None,
) -> list[WinnerLookupInput]:
    lookup_inputs: list[WinnerLookupInput] = []
    seen_names: set[str] = set()

    for raw_name in names:
        winner_name = _clean_text(raw_name)
        if not winner_name:
            continue

        dedupe_key = winner_name.casefold()
        if dedupe_key in seen_names:
            continue

        seen_names.add(dedupe_key)
        lookup_inputs.append(WinnerLookupInput(winner_name=winner_name))

        if limit and len(lookup_inputs) >= limit:
            break

    return lookup_inputs


def _extract_json_object(content: str) -> str:
    stripped = content.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped

    start = stripped.find("{")
    if start < 0:
        raise ValueError("Perplexity response did not contain a JSON object.")

    depth = 0
    for index in range(start, len(stripped)):
        char = stripped[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return stripped[start:index + 1]

    raise ValueError("Perplexity response contained incomplete JSON.")


def _normalize_sources(payload_sources: list[str], response: Any) -> list[str]:
    normalized_sources: list[str] = []
    seen_sources: set[str] = set()

    def is_valid_source(value: str) -> bool:
        return value.startswith("http://") or value.startswith("https://")

    def add_source(value: object) -> None:
        source = _clean_text(value)
        if not source:
            return
        if not is_valid_source(source):
            return
        key = source.casefold()
        if key in seen_sources:
            return
        seen_sources.add(key)
        normalized_sources.append(source)

    for source in payload_sources:
        add_source(source)

    for citation in getattr(response, "citations", []) or []:
        add_source(citation)

    for result in getattr(response, "search_results", []) or []:
        if isinstance(result, dict):
            add_source(result.get("url"))
        else:
            add_source(getattr(result, "url", None))

    return normalized_sources


def _has_any_contacts(channels: ContactChannels) -> bool:
    return any(
        (
            channels.emails,
            channels.phones,
            channels.websites,
            channels.socials,
            channels.institutional_contacts,
        )
    )


def _build_lookup_prompt(lookup_input: WinnerLookupInput) -> str:
    return (
        "Find public contact channels for the following competition winner.\n\n"
        f"Winner name: {lookup_input.winner_name}\n"
        f"Competition: {lookup_input.competition_name or 'unknown'}\n"
        f"School or affiliation: {lookup_input.school or 'unknown'}\n"
        f"Source Instagram account: {lookup_input.owner_username or 'unknown'}\n"
        f"Source post URL: {lookup_input.post_url or 'unknown'}\n\n"
        "Return only public and verifiable contact details. "
        "If nothing reliable is found, return status no_info and summary no info."
    )


def lookup_public_contacts(
    client: OpenAI,
    lookup_input: WinnerLookupInput,
    *,
    model: str | None = None,
) -> WinnerContactResult:
    model_name = model or os.getenv("PERPLEXITY_MODEL") or DEFAULT_PERPLEXITY_MODEL
    response = client.chat.completions.create(
        model=model_name,
        temperature=0,
        max_tokens=700,
        messages=[
            {"role": "system", "content": PUBLIC_CONTACT_SYSTEM_PROMPT},
            {"role": "user", "content": _build_lookup_prompt(lookup_input)},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "winner_public_contacts",
                "schema": CONTACT_LOOKUP_SCHEMA,
            },
        },
        extra_body={
            "search_mode": "web",
            "return_related_questions": False,
        },
    )

    content = response.choices[0].message.content or ""
    payload = json.loads(_extract_json_object(content))
    contacts = ContactChannels(
        emails=_clean_list((payload.get("contacts") or {}).get("emails")),
        phones=_clean_list((payload.get("contacts") or {}).get("phones")),
        websites=_clean_list((payload.get("contacts") or {}).get("websites")),
        socials=_clean_list((payload.get("contacts") or {}).get("socials")),
        institutional_contacts=_clean_list(
            (payload.get("contacts") or {}).get("institutional_contacts")
        ),
    )
    sources = _normalize_sources(_clean_list(payload.get("sources")), response)

    status = payload.get("status")
    summary = _clean_text(payload.get("summary")) or "no info"

    if not _has_any_contacts(contacts):
        status = "no_info"
        summary = "no info"
        sources = []
    elif status not in {"found", "no_info"}:
        status = "found"

    return WinnerContactResult(
        winner_name=lookup_input.winner_name,
        status=status if status in {"found", "no_info"} else "no_info",
        summary=summary,
        contacts=contacts,
        sources=sources,
        competition_name=lookup_input.competition_name,
        school=lookup_input.school,
        owner_username=lookup_input.owner_username,
        post_url=lookup_input.post_url,
    )


def lookup_contacts_batch(
    lookup_inputs: list[WinnerLookupInput],
    *,
    model: str | None = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> list[WinnerContactResult]:
    client = build_perplexity_client(api_key=api_key, base_url=base_url)
    results: list[WinnerContactResult] = []
    model_name = model or os.getenv("PERPLEXITY_MODEL") or DEFAULT_PERPLEXITY_MODEL

    for lookup_input in lookup_inputs:
        try:
            results.append(
                lookup_public_contacts(
                    client=client,
                    lookup_input=lookup_input,
                    model=model_name,
                )
            )
        except Exception as exc:
            results.append(
                WinnerContactResult(
                    winner_name=lookup_input.winner_name,
                    status="error",
                    summary="lookup failed",
                    competition_name=lookup_input.competition_name,
                    school=lookup_input.school,
                    owner_username=lookup_input.owner_username,
                    post_url=lookup_input.post_url,
                    error=str(exc),
                )
            )

    return results


def _join_values(values: list[str]) -> str:
    return " | ".join(values)


def winner_contact_result_to_row(result: WinnerContactResult) -> dict[str, object]:
    return {
        "winner_name": result.winner_name,
        "status": result.status,
        "summary": result.summary,
        "competition_name": result.competition_name,
        "school": result.school,
        "owner_username": result.owner_username,
        "post_url": result.post_url,
        "emails": _join_values(result.contacts.emails),
        "phones": _join_values(result.contacts.phones),
        "websites": _join_values(result.contacts.websites),
        "socials": _join_values(result.contacts.socials),
        "institutional_contacts": _join_values(result.contacts.institutional_contacts),
        "sources": _join_values(result.sources),
        "error": result.error,
    }


def save_contact_results_to_csv(
    results: list[WinnerContactResult],
    output_path: str | Path = DEFAULT_CONTACTS_OUTPUT_PATH,
) -> Path:
    resolved_output_path = Path(output_path)
    resolved_output_path.parent.mkdir(parents=True, exist_ok=True)

    dataframe = pd.DataFrame(
        [winner_contact_result_to_row(result) for result in results],
        columns=[
            "winner_name",
            "status",
            "summary",
            "competition_name",
            "school",
            "owner_username",
            "post_url",
            "emails",
            "phones",
            "websites",
            "socials",
            "institutional_contacts",
            "sources",
            "error",
        ],
    )
    save_dataframe_csv(dataframe, resolved_output_path)
    return resolved_output_path
