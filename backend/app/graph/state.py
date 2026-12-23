"""Shared state passed between LangGraph nodes."""
from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # Input
    question: str                 # current user question
    # Working memory of the chat (see nodes/memory.py). The memory node trims both to the budget, so
    # after it `history` holds only the turns still shown, and `memory` what is known of the others.
    history: list[dict[str, str]] # prior turns: [{"user":..., "assistant":...}, ...]
    memory: dict[str, Any]        # {summary, index, turns}, or {} while every turn is still shown
    schema: str                   # schema block + value hints (injected once per run)

    # Set by prepare_node (deterministic) at the start of every turn. Most are now FIXED values,
    # kept because the API response and the shared routing code still read them.
    route: str                    # "sql", or "clarify" when the turn ended with a question
    needs_analysis: bool          # always False (no separate Analysis step)
    multi_step: bool              # always False (no Planner loop; one script holds all steps)
    wants_chart: bool             # always False (the SQL script is the deliverable)
    # Does answering need the earlier turns? True whenever there IS history, so the downstream
    # agents see the transcript (see history_for in nodes/memory.py).
    is_followup: bool
    chart_type: str               # always "auto" (unused)
    plan: str                     # always "" (unused)
    # Set by the Clarifier when the request has more than one meaning; "" / [] otherwise.
    clarify_question: str
    clarify_options: list[dict[str, str]]  # [{label, request}] - request is a complete question

    # Planner / multi-query ReAct loop
    next_action: str              # "query" | "answer"
    sub_question: str             # current sub-question for the SQL Author
    query_count: int              # number of successful queries run this turn
    steps: list[dict[str, Any]]   # [{sub_question, sql, columns, rows, truncated}]
    # Steps the Verifier rejected. Kept rather than deleted: the data really was retrieved, and
    # an answer hedged with "this could not be verified" beats silently answering from nothing.
    rejected_steps: list[dict[str, Any]]
    # Normalized SQL already attempted this turn. Re-emitting one is pointless (identical SQL
    # returns identical data), so it short-circuits instead of burning another verify cycle.
    tried_sql: list[str]

    # Current query working fields. Note the result set itself is NOT held here — it lives only
    # inside `steps`, so it is stored once per query rather than duplicated per turn.
    sql: str
    validation_error: str
    exec_error: str
    # SQL regenerations for the current sub-question. Shared budget (MAX_SQL_RETRIES) for ALL
    # reasons a query gets rewritten: an unsafe query, a DB execution error, or the Verifier
    # deciding the data doesn't support answering the question — one counter, one concept.
    retry_count: int

    # Finalize. The Verifier now runs BEFORE the Synthesizer (see build.py): it checks the
    # retrieved data + analysis against the question, not a written answer, so it can send a
    # real fix back to SQL Author instead of asking the Synthesizer to reword unfixable data.
    analysis: str                 # LLM analysis of the retrieved data
    verify_ok: bool               # does the retrieved data (+ analysis) support answering the question?
    verify_feedback: str          # if not: fed back to the SQL Author, not the Synthesizer
    # Verifier-triggered SQL rewrites used. Deliberately SEPARATE from retry_count: sharing one
    # budget let unrelated earlier syntax errors leave the Verifier with zero rewrites available.
    verify_retry_count: int
    answer: str                   # final answer to the user — written once, after verification passes

    # Chart (built deterministically from `steps` — never from LLM-written numbers)
    chart: dict[str, Any]         # ChartSpec-shaped dict, or {} when nothing is chartable
