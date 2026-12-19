"""Parsing helpers — tolerant extraction from local-LLM output."""
from __future__ import annotations

import json
import re
from typing import Any

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_SQL_FENCE_RE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def strip_think(text: str) -> str:
    """Remove Qwen3 <think>...</think> reasoning blocks before parsing."""
    return _THINK_RE.sub("", text or "").strip()


def extract_sql(text: str) -> str:
    """Pull the SQL out of an LLM reply (fenced block preferred).

    A fenced ```sql block is taken WHOLE: it may be a multi-statement script whose header comment
    and DECLAREs come before the first SELECT, and cutting there would break it. Only when there
    is no fence (raw prose + SQL) is the text cut to the first SELECT/WITH to drop the prose.
    """
    text = strip_think(text)
    m = _SQL_FENCE_RE.search(text)
    if m:
        candidate = m.group(1).replace("```", "").strip()
    else:
        candidate = text.replace("```", "").strip()
        kw = re.search(r"\b(WITH|SELECT)\b", candidate, re.IGNORECASE)
        if kw:
            candidate = candidate[kw.start():]
    return candidate.strip().rstrip(";").strip()


def extract_json(text: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Pull a JSON object out of an LLM reply, tolerating fences/prose."""
    text = strip_think(text)
    m = _JSON_FENCE_RE.search(text)
    blob = m.group(1) if m else None
    if blob is None:
        # Fall back to the first {...} span.
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            blob = text[start : end + 1]
    if blob:
        try:
            return json.loads(blob)
        except json.JSONDecodeError:
            pass
    return default if default is not None else {}
