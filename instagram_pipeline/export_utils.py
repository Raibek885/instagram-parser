from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


NO_INFO_PLACEHOLDER = "no info"


def _normalize_export_value(value: object) -> object:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or NO_INFO_PLACEHOLDER

    if isinstance(value, dict):
        if not value:
            return NO_INFO_PLACEHOLDER
        return json.dumps(value, ensure_ascii=False)

    if isinstance(value, (list, tuple, set)):
        if not value:
            return NO_INFO_PLACEHOLDER
        return json.dumps(list(value), ensure_ascii=False)

    if value is None:
        return NO_INFO_PLACEHOLDER

    try:
        if pd.isna(value):
            return NO_INFO_PLACEHOLDER
    except TypeError:
        pass

    if isinstance(value, float) and value.is_integer():
        return int(value)

    return value


def prepare_dataframe_for_export(dataframe: pd.DataFrame) -> pd.DataFrame:
    export_df = dataframe.copy()
    return export_df.apply(lambda column: column.map(_normalize_export_value))


def load_csv_with_fallback(csv_path: str | Path) -> pd.DataFrame:
    resolved_path = Path(csv_path)
    encodings = ("utf-8-sig", "utf-8", "cp1251")
    last_error: Exception | None = None

    for encoding in encodings:
        try:
            return pd.read_csv(resolved_path, encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc

    if last_error:
        raise last_error
    return pd.read_csv(resolved_path)


def save_dataframe_csv(
    dataframe: pd.DataFrame,
    output_path: str | Path,
    *,
    index: bool = False,
) -> pd.DataFrame:
    export_df = prepare_dataframe_for_export(dataframe)
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    export_df.to_csv(output_file, index=index, encoding="utf-8-sig")
    return export_df
