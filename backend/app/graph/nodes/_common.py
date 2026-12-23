"""Small formatting helpers shared by nodes."""
from __future__ import annotations

from typing import Any

# Heads a script the Verifier did not approve. Shared: the Synthesizer adds it, the memory skips it.
UNVERIFIED_NOTE = (
    "-- ⚠ NOT FULLY VERIFIED: this script runs, but the automatic review could not confirm it\n"
    "--   implements every rule of the request. Review it before use.\n"
)


def rows_to_markdown(columns: list[str], rows: list[list[Any]], max_rows: int = 100) -> str:
    """Render a result set as a compact markdown table (truncated for display)."""
    if not columns:
        return "(no columns)"
    if not rows:
        return "(no rows returned)"
    shown = rows[:max_rows]
    header = "| " + " | ".join(str(c) for c in columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join("" if v is None else str(v) for v in row) + " |"
        for row in shown
    ]
    table = "\n".join([header, sep, *body])
    if len(rows) > max_rows:
        table += f"\n\n(showing first {max_rows} of {len(rows)} rows)"
    return table


def render_steps(steps: list[dict[str, Any]] | None, max_rows: int = 200) -> str:
    """Render every gathered query step (SQL + its data) for the analyst/synthesizer.

    Includes an explicit truncation warning so the LLM never treats a capped sample as the
    whole picture.
    """
    if not steps:
        return "(no data retrieved)"
    blocks: list[str] = []
    for i, step in enumerate(steps, 1):
        header = f"### Query {i}: {step.get('sub_question', '')}".rstrip()
        sql = step.get("sql", "")
        table = rows_to_markdown(step.get("columns", []), step.get("rows", []), max_rows=max_rows)
        warn = ""
        if step.get("truncated"):
            warn = (
                "\n\n⚠ NOTE: this result was capped — you are seeing only a sample of the rows. "
                "Do NOT compute totals/averages/counts by reading these rows; rely on SQL "
                "aggregates instead, or state that the figure is based on a partial sample."
            )
        blocks.append(f"{header}\nSQL:\n{sql}\n\nRESULT:\n{table}{warn}")
    return "\n\n".join(blocks)


def final_step(result: dict[str, Any]) -> dict[str, Any] | None:
    """The executed step whose SQL is the turn's deliverable, or None when nothing ran.

    Verified turn: the last step in `steps` (any `rejected_steps` were superseded by the rewrite
    that passed, so they must never be shown or exported). Unverified turn: the most recent attempt,
    which the Verifier moved to the end of `rejected_steps`. Used by both the Synthesizer (the
    script shown to the user) and the export token, so the file always matches what was shown.
    """
    steps = result.get("steps") or []
    rejected = result.get("rejected_steps") or []
    if result.get("verify_ok", True) and steps:
        return steps[-1]
    usable = steps + rejected
    return usable[-1] if usable else None
