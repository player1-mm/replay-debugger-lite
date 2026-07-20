"""Persistence of captured traces as JSON files."""

from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass
from typing import List, Optional

from .models import TraceRecord

DEFAULT_TRACE_DIR = os.path.join(".rdl", "traces")


def resolve_trace_dir(output_dir: Optional[str] = None) -> str:
    return output_dir or DEFAULT_TRACE_DIR


def save_trace(record: TraceRecord, output_dir: Optional[str] = None) -> str:
    trace_dir = resolve_trace_dir(output_dir)
    os.makedirs(trace_dir, exist_ok=True)
    path = os.path.join(trace_dir, f"{record.id}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record.to_dict(), fh, indent=2)
    return path


@dataclass
class TraceSummary:
    id: str
    created_at: str
    function_name: str
    exception_type: str
    exception_message: str
    path: str


def list_traces(output_dir: Optional[str] = None) -> List[TraceSummary]:
    trace_dir = resolve_trace_dir(output_dir)
    summaries = []
    for path in sorted(glob.glob(os.path.join(trace_dir, "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        summaries.append(TraceSummary(
            id=data.get("id", os.path.splitext(os.path.basename(path))[0]),
            created_at=data.get("created_at", "?"),
            function_name=data.get("function_name", "?"),
            exception_type=data.get("exception_type", "?"),
            exception_message=data.get("exception_message", ""),
            path=path,
        ))
    summaries.sort(key=lambda s: s.created_at)
    return summaries


def _find_trace_path(trace_id: str, output_dir: Optional[str] = None) -> str:
    trace_dir = resolve_trace_dir(output_dir)
    exact = os.path.join(trace_dir, f"{trace_id}.json")
    if os.path.exists(exact):
        return exact

    matches = [
        path for path in glob.glob(os.path.join(trace_dir, "*.json"))
        if os.path.splitext(os.path.basename(path))[0].startswith(trace_id)
    ]
    if not matches:
        raise FileNotFoundError(f"No trace found matching id '{trace_id}' in {trace_dir}")
    if len(matches) > 1:
        ids = ", ".join(os.path.splitext(os.path.basename(m))[0] for m in matches)
        raise ValueError(f"Ambiguous trace id '{trace_id}' matches multiple traces: {ids}")
    return matches[0]


def load_trace(trace_id: str, output_dir: Optional[str] = None) -> TraceRecord:
    path = _find_trace_path(trace_id, output_dir)
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return TraceRecord.from_dict(data)
