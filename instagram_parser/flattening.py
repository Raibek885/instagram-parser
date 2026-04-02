from __future__ import annotations

import pandas as pd

from .constants import (
    INTERNAL_COLUMNS,
    MIN_OUTPUT_COLUMNS,
    OUTPUT_MIDDLE_COLUMNS,
    OUTPUT_PREFIX_COLUMNS,
    OUTPUT_SUFFIX_COLUMNS,
)
from .utils import sort_indexed_columns


def flatten_records(records: list[dict[str, object]]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame(columns=MIN_OUTPUT_COLUMNS)

    df = pd.json_normalize(records, sep="/")
    for list_column in ("hashtags", "mentions"):
        df = expand_list_column(df, list_column)

    for column in INTERNAL_COLUMNS + MIN_OUTPUT_COLUMNS:
        if column not in df.columns:
            df[column] = pd.NA

    hashtag_columns = sort_indexed_columns(column for column in df.columns if column.startswith("hashtags/"))
    mention_columns = sort_indexed_columns(column for column in df.columns if column.startswith("mentions/"))
    ordered_columns = (
        OUTPUT_PREFIX_COLUMNS
        + hashtag_columns
        + OUTPUT_MIDDLE_COLUMNS
        + mention_columns
        + OUTPUT_SUFFIX_COLUMNS
    )
    return df[ordered_columns]


def expand_list_column(df: pd.DataFrame, column: str) -> pd.DataFrame:
    if column not in df.columns:
        return df

    values = df[column].apply(lambda value: value if isinstance(value, list) else [])
    max_len = int(values.map(len).max()) if not values.empty else 0
    expanded = pd.DataFrame(index=df.index)

    for index in range(max_len):
        expanded[f"{column}/{index}"] = values.apply(
            lambda items, i=index: items[i] if i < len(items) else pd.NA
        )

    return pd.concat([df.drop(columns=[column]), expanded], axis=1)
