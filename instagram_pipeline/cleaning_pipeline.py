from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable, Sequence

import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.pipeline import Pipeline

try:
    from .export_utils import NO_INFO_PLACEHOLDER, save_dataframe_csv
except ImportError:
    from export_utils import NO_INFO_PLACEHOLDER, save_dataframe_csv

DEFAULT_RESULT_KEYWORDS: tuple[str, ...] = (
    "win",
    "winner",
    "place",
    "\u043c\u0435\u0441\u0442\u043e",
    "\u043f\u043e\u0431\u0435\u0434\u0438\u0442\u0435\u043b\u044c",
    "\u043f\u043e\u0431\u0435\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u0438\u0446\u0430",
    "\u043e\u0431\u043b\u0430\u0434\u0430\u0442\u0435\u043b\u044c",
    "\u043e\u0431\u043b\u0430\u0434\u0430\u0442\u0435\u043b\u044c\u043d\u0438\u0446\u0430",
    "\u0436\u0435\u04a3\u0456\u043c\u043f\u0430\u0437",
    "\u043e\u0440\u044b\u043d",
)


def load_instagram_exports(csv_paths: Sequence[str | Path]) -> pd.DataFrame:
    frames = [pd.read_csv(path) for path in csv_paths]
    if not frames:
        raise ValueError("At least one CSV path is required.")
    return pd.concat(frames, ignore_index=True)


def _column_sort_key(column_name: str) -> tuple[int, str]:
    match = re.search(r"/(\d+)$", column_name)
    if match:
        return (int(match.group(1)), column_name)
    return (10**9, column_name)


def _normalize_scalar(value: object) -> object:
    if isinstance(value, (list, tuple, set, dict)):
        return value
    if value is None or pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value or value.casefold() == NO_INFO_PLACEHOLDER:
            return None
        return value or None
    return value


def _normalize_text_value(value: object) -> object:
    cleaned = _normalize_scalar(value)
    if cleaned is None:
        return None
    if isinstance(cleaned, str):
        return cleaned.casefold()
    return cleaned


def _dedupe_preserving_order(values: Iterable[object]) -> list[object]:
    seen: set[object] = set()
    unique_values: list[object] = []

    for value in values:
        normalized = _normalize_scalar(value)
        if normalized is None or normalized in seen:
            continue
        seen.add(normalized)
        unique_values.append(normalized)

    return unique_values


def _make_hashable(value: object) -> object:
    if isinstance(value, list):
        return tuple(_make_hashable(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((key, _make_hashable(item)) for key, item in value.items()))
    if isinstance(value, set):
        return tuple(sorted(_make_hashable(item) for item in value))
    return value


class RenameColumnTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, rename_map: dict[str, str]):
        self.rename_map = rename_map

    def fit(self, X: pd.DataFrame, y: object = None) -> "RenameColumnTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        available_map = {
            old_name: new_name
            for old_name, new_name in self.rename_map.items()
            if old_name in X.columns
        }
        return X.rename(columns=available_map).copy()


class DropColumnsByPrefixTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, prefixes: Sequence[str]):
        self.prefixes = tuple(prefixes)

    def fit(self, X: pd.DataFrame, y: object = None) -> "DropColumnsByPrefixTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        columns_to_drop = [
            column
            for column in X.columns
            if any(column.startswith(prefix) for prefix in self.prefixes)
        ]
        return X.drop(columns=columns_to_drop, errors="ignore").copy()


class DynamicListColumnAggregator(BaseEstimator, TransformerMixin):
    def __init__(self, column_prefix: str, output_column: str):
        self.column_prefix = column_prefix
        self.output_column = output_column

    def fit(self, X: pd.DataFrame, y: object = None) -> "DynamicListColumnAggregator":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()
        matching_columns = sorted(
            [column for column in df.columns if column.startswith(self.column_prefix)],
            key=_column_sort_key,
        )

        if not matching_columns:
            if self.output_column not in df.columns:
                df[self.output_column] = [[] for _ in range(len(df))]
            return df

        df[self.output_column] = df[matching_columns].apply(
            lambda row: _dedupe_preserving_order(row.tolist()),
            axis=1,
        )
        return df.drop(columns=matching_columns)


class EmptyListPlaceholderTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, empty_values: dict[str, str]):
        self.empty_values = dict(empty_values)

    def fit(self, X: pd.DataFrame, y: object = None) -> "EmptyListPlaceholderTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()
        for column, empty_value in self.empty_values.items():
            if column not in df.columns:
                continue
            df[column] = df[column].apply(
                lambda value: value if isinstance(value, list) and value else empty_value
            )
        return df


class TextNormalizationTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, columns: Sequence[str], output_suffix: str = "_normalized"):
        self.columns = tuple(columns)
        self.output_suffix = output_suffix

    def fit(self, X: pd.DataFrame, y: object = None) -> "TextNormalizationTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()
        for column in self.columns:
            if column not in df.columns:
                continue
            normalized_column = f"{column}{self.output_suffix}"
            df[normalized_column] = df[column].map(_normalize_text_value)
        return df


class DuplicateDropperTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, subset: Sequence[str] | None = None, keep: str = "first"):
        self.subset = None if subset is None else tuple(subset)
        self.keep = keep

    def fit(self, X: pd.DataFrame, y: object = None) -> "DuplicateDropperTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        subset = None
        if self.subset is not None:
            available_columns = [column for column in self.subset if column in X.columns]
            subset = available_columns or None

        dedupe_frame = X.copy()
        target_columns = subset or list(dedupe_frame.columns)
        for column in target_columns:
            dedupe_frame[column] = dedupe_frame[column].map(_make_hashable)

        keep_mask = ~dedupe_frame.duplicated(subset=subset, keep=self.keep)
        return X.loc[keep_mask].reset_index(drop=True)


class KeywordFilterTransformer(BaseEstimator, TransformerMixin):
    def __init__(self, keywords: Sequence[str], text_column: str):
        self.keywords = tuple(keywords)
        self.text_column = text_column

    def fit(self, X: pd.DataFrame, y: object = None) -> "KeywordFilterTransformer":
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()
        if self.text_column not in df.columns:
            raise KeyError(f"Column '{self.text_column}' is missing from the dataframe.")

        pattern = "|".join(re.escape(keyword.casefold()) for keyword in self.keywords)
        mask = df[self.text_column].fillna("").astype(str).str.contains(pattern, regex=True)
        return df.loc[mask].reset_index(drop=True)


def build_structural_cleaning_pipeline(
    dedupe_subset: Sequence[str] | None = ("url",),
) -> Pipeline:
    return Pipeline(
        steps=[
            ("rename_id", RenameColumnTransformer({"id": "post_id"})),
            (
                "drop_legacy_columns",
                DropColumnsByPrefixTransformer(
                    prefixes=(
                        "coauthorProducers",
                        "taggedUsers",
                    )
                ),
            ),
            (
                "aggregate_hashtags",
                DynamicListColumnAggregator(
                    column_prefix="hashtags/",
                    output_column="hashtags_final",
                ),
            ),
            (
                "aggregate_mentions",
                DynamicListColumnAggregator(
                    column_prefix="mentions/",
                    output_column="mentions_all",
                ),
            ),
            (
                "fill_empty_lists",
                EmptyListPlaceholderTransformer(
                    empty_values={
                        "hashtags_final": "No tags",
                        "mentions_all": "No mentions",
                    },
                ),
            ),
            (
                "normalize_text",
                TextNormalizationTransformer(columns=("alt", "caption")),
            ),
            ("drop_duplicates", DuplicateDropperTransformer(subset=dedupe_subset)),
        ]
    )


def build_candidate_filter_pipeline(
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
    dedupe_subset: Sequence[str] | None = ("post_id", "url"),
) -> Pipeline:
    return Pipeline(
        steps=[
            (
                "keyword_filter",
                KeywordFilterTransformer(
                    keywords=keywords,
                    text_column="caption_normalized",
                ),
            ),
            ("drop_duplicates", DuplicateDropperTransformer(subset=dedupe_subset)),
        ]
    )


def run_cleaning_pipeline_on_dataframe(
    raw_df: pd.DataFrame,
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cleaned_df = build_structural_cleaning_pipeline().fit_transform(raw_df)
    candidate_df = build_candidate_filter_pipeline(keywords=keywords).fit_transform(cleaned_df)
    return cleaned_df, candidate_df


def run_cleaning_pipeline(
    csv_paths: Sequence[str | Path],
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    raw_df = load_instagram_exports(csv_paths)
    return run_cleaning_pipeline_on_dataframe(raw_df=raw_df, keywords=keywords)


def save_candidate_posts_from_dataframe(
    raw_df: pd.DataFrame,
    output_path: str | Path,
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
) -> pd.DataFrame:
    _, candidate_df = run_cleaning_pipeline_on_dataframe(raw_df=raw_df, keywords=keywords)
    save_dataframe_csv(candidate_df, output_path)
    return candidate_df


def save_candidate_posts(
    csv_paths: Sequence[str | Path],
    output_path: str | Path,
    keywords: Sequence[str] = DEFAULT_RESULT_KEYWORDS,
) -> pd.DataFrame:
    raw_df = load_instagram_exports(csv_paths)
    return save_candidate_posts_from_dataframe(
        raw_df=raw_df,
        output_path=output_path,
        keywords=keywords,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run structural cleaning and candidate filtering for Instagram export CSV files.",
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="One or more source CSV files.",
    )
    parser.add_argument(
        "--cleaned-output",
        default=None,
        help="Optional debug path for the structurally cleaned CSV. Omit to keep only raw parser data and final candidates.",
    )
    parser.add_argument(
        "--candidates-output",
        default="candidate_posts.csv",
        help="Path for the keyword-filtered candidate CSV.",
    )
    parser.add_argument(
        "--keywords",
        nargs="*",
        default=list(DEFAULT_RESULT_KEYWORDS),
        help="Keywords used to detect posts worth sending to the LLM step.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cleaned_df, candidate_df = run_cleaning_pipeline(
        csv_paths=args.inputs,
        keywords=args.keywords,
    )
    candidates_output = Path(args.candidates_output)
    save_dataframe_csv(candidate_df, candidates_output)

    if args.cleaned_output:
        cleaned_output = Path(args.cleaned_output)
        save_dataframe_csv(cleaned_df, cleaned_output)
        print(f"Saved cleaned posts: {cleaned_output} ({len(cleaned_df)} rows)")

    print(f"Saved candidate posts: {args.candidates_output} ({len(candidate_df)} rows)")


if __name__ == "__main__":
    main()
