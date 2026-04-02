from __future__ import annotations

import os
from pathlib import Path


WORKFLOW_ROOT = Path(__file__).resolve().parents[1]


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def load_local_env(*, override: bool = False) -> list[Path]:
    loaded_paths: list[Path] = []
    candidate_paths = [
        Path.cwd() / ".env",
        WORKFLOW_ROOT / ".env",
        Path(__file__).resolve().parent / ".env",
    ]

    seen: set[Path] = set()
    for env_path in candidate_paths:
        resolved_path = env_path.resolve()
        if resolved_path in seen or not resolved_path.exists():
            continue
        seen.add(resolved_path)

        for raw_line in resolved_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = _strip_quotes(value.strip())
            if not key:
                continue
            if override or key not in os.environ:
                os.environ[key] = value

        loaded_paths.append(resolved_path)

    return loaded_paths


def env_str(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip()
    if not normalized:
        return default
    return normalized


def env_int(name: str, default: int) -> int:
    raw_value = env_str(name)
    if raw_value is None:
        return default

    try:
        return int(raw_value)
    except ValueError:
        return default
