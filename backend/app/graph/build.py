"""Assemble the LangGraph state machines that turn a request into a validated T-SQL script.

Every turn starts at `prepare` (deterministic, no LLM) and goes straight to the SQL Author: the
deliverable is always a SQL script, so there is no routing agent, no small-talk agent and no chart
step. Deep graph:   prepare -> sql_author -> validator -> executor -> verifier -> synthesize
Normal graph:       prepare -> sql_author -> validator -> sqlcheck -> executor -> synthesize
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.graph.nodes.analysis import analysis_node
from app.graph.nodes.executor import executor_node
from app.graph.nodes.planner import planner_node
from app.graph.nodes.sql_author import sql_author_node
from app.graph.nodes.synthesize import synthesize_node
from app.graph.nodes.validator import validator_node
from app.graph.nodes.verifier import verifier_node
from app.graph.sqlcheck import log_check
from app.graph.state import AgentState
from app.observability import get_logger

log = get_logger()


def _has_rows(state: AgentState) -> bool:
    return any(s.get("rows") for s in (state.get("steps") or []))


def _answer_target(state: AgentState) -> str:
    # The Verifier now checks the data/analysis before any answer is written (see verifier.py),
    # so both paths lead to it, never straight to "synthesize".
    #
    # Analysis is skipped when no rows came back: it reasons OVER retrieved rows, so with none
    # there is nothing to reason about. Measured on a real question that returned zero rows, it
    # still spent 146s producing prose about an empty result. Skipping cannot cost accuracy —
    # analysis of no data has no findings to lose.
    if state.get("needs_analysis") and _has_rows(state):
        return "analysis"
    return "verifier"


def prepare_node(state: AgentState) -> dict:
    """First step of every turn — deterministic, no LLM call.

    Replaces the old Orchestrator agent. Every message is a request for a SQL script, so there is
    nothing to route: this only (1) resets the per-turn working state, so nothing leaks from a
    previous turn, and (2) sets the flags the downstream nodes read to fixed values:
      * is_followup = there IS earlier conversation. Fails open on purpose: the SQL Author and
        Verifier then always see the previous turns, so "change the default to monthly" can edit
        the script given before. (Wrongly hiding history is the costly error; showing it is cheap.)
      * needs_analysis / multi_step / wants_chart = False — one script carries all the logic, and
        the script itself is the deliverable (no separate analysis, multi-query or chart step).
      * route = "sql" — kept because the API reports it.
    """
    log.info("Q: %s", state.get("question", ""))
    return {
        "route": "sql",
        "needs_analysis": False,
        "multi_step": False,
        "wants_chart": False,
        "chart_type": "auto",
        "plan": "",
        "clarify_question": "",
        "is_followup": bool(state.get("history")),
        # reset per-turn working state
        "chart": {},
        "steps": [],
        "rejected_steps": [],
        "tried_sql": [],
        "query_count": 0,
        "retry_count": 0,
        "verify_retry_count": 0,
        "validation_error": "",
        "exec_error": "",
        "verify_feedback": "",
    }


def _route_after_planner(state: AgentState) -> str:
    if state.get("next_action") == "query" and state.get("query_count", 0) < settings.max_queries:
        return "sql_author"
    return _answer_target(state)


def _repeated_sql(state: AgentState) -> bool:
    """True when the SQL Author re-emitted a query already tried, AFTER a Verifier rejection.

    Identical SQL returns identical data, so re-verifying it cannot produce a different verdict —
    it only burns time (72s across three laps, observed).

    Gated on verify_retry_count deliberately: a repeat following a *transient* DB error (deadlock,
    dropped connection) is a legitimate retry that may well succeed the second time, and must not
    be short-circuited.
    """
    if state.get("verify_retry_count", 0) < 1:
        return False
    tried = state.get("tried_sql") or []
    return len(tried) > 1 and tried[-1] in tried[:-1]


def _route_after_validator(state: AgentState) -> str:
    if state.get("validation_error"):
        if state.get("retry_count", 0) <= settings.max_sql_retries:
            return "sql_author"
        return _answer_target(state) if state.get("steps") else "synthesize"
    # Cheapest possible exit from a loop that cannot converge — no LLM call, no DB round trip.
    if _repeated_sql(state):
        return "synthesize"
    return "executor"


def _route_after_executor(state: AgentState) -> str:
    if state.get("exec_error"):
        if state.get("retry_count", 0) <= settings.max_sql_retries:
            return "sql_author"
        return _answer_target(state) if state.get("steps") else "synthesize"
    # Multi-step questions loop back through the Planner; single-query questions go straight to
    # analysis/synthesis.
    return "planner" if state.get("multi_step") else _answer_target(state)


def _route_after_verifier(state: AgentState) -> str:
    # Rejected data goes back to the SQL Author for a real fix (new SQL, new data).
    #
    # This uses its OWN budget (VERIFY_RETRIES), not the Validator/Executor's MAX_SQL_RETRIES.
    # Sharing one counter meant a couple of unrelated syntax errors earlier in the turn could
    # leave the Verifier with zero rewrites — it would reject, and be overruled immediately.
    if not state.get("verify_ok") and state.get("verify_retry_count", 0) <= settings.verify_retries:
        return "sql_author"
    return "synthesize"


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("prepare", prepare_node)
    g.add_node("planner", planner_node)
    g.add_node("sql_author", sql_author_node)
    g.add_node("validator", validator_node)
    g.add_node("executor", executor_node)
    g.add_node("analysis", analysis_node)
    g.add_node("synthesize", synthesize_node)
    g.add_node("verifier", verifier_node)

    g.add_edge(START, "prepare")
    g.add_edge("prepare", "sql_author")
    g.add_conditional_edges(
        "planner",
        _route_after_planner,
        {"sql_author": "sql_author", "analysis": "analysis", "verifier": "verifier"},
    )
    g.add_edge("sql_author", "validator")
    g.add_conditional_edges(
        "validator",
        _route_after_validator,
        {
            "sql_author": "sql_author",
            "executor": "executor",
            "analysis": "analysis",
            "verifier": "verifier",
            "synthesize": "synthesize",
        },
    )
    g.add_conditional_edges(
        "executor",
        _route_after_executor,
        {
            "sql_author": "sql_author",
            "planner": "planner",
            "analysis": "analysis",
            "verifier": "verifier",
            "synthesize": "synthesize",
        },
    )
    g.add_edge("analysis", "verifier")
    g.add_conditional_edges(
        "verifier", _route_after_verifier, {"sql_author": "sql_author", "synthesize": "synthesize"}
    )
    g.add_edge("synthesize", END)
    return g.compile()


# ── Fast graph (Normal mode) ────────────────────────────────────────────────────
# A SEPARATE graph, deliberately. Adding `if mode == ...` branches inside build_graph() above
# would put mode logic in every routing function, where a mistake would change the thorough
# path's behaviour. Keeping them apart means build_graph() is provably untouched: `git diff` on
# it must show nothing, and the two graphs can be tested independently.
#
# It reuses the SAME node functions — no duplicated prompt building, so the two paths cannot
# drift apart. The nodes read state["mode"] to pick the cheap model tier.


def sqlcheck_node(state: AgentState) -> dict:
    """Normal mode's only review step: the deterministic schema-derived check.

    This runs ONLY in the fast graph, which has no Verifier. Its concerns used to be logged and
    then discarded (`return {}`), which meant the one mode that computed a risk signal was also
    the one mode that ignored it — and because a MISSING `verify_ok` is read as verified by both
    synthesize_node and the API, every Normal-mode answer was presented as verified when nothing
    had verified it.

    So the verdict is now reported. `verify_ok` is set EXPLICITLY either way, not just on failure:
    a retry that produces clean SQL has to be able to clear a flag an earlier attempt raised.
    A concern adds synthesize_node's "treat as indicative" caveat — it never blocks the answer,
    and the concern text itself is never shown to the user.
    """
    concerns = log_check(state.get("sql", ""), state.get("schema", ""), state.get("question", ""))
    return {"verify_ok": not concerns}


def _fast_route_after_validator(state: AgentState) -> str:
    # Unsafe or unparseable SQL is still retried — that guard is not a speed/accuracy trade, it
    # is what keeps the query read-only.
    if state.get("validation_error"):
        if state.get("retry_count", 0) <= settings.max_sql_retries:
            return "sql_author"
        return "synthesize"
    return "executor"


def _fast_route_after_executor(state: AgentState) -> str:
    # A database error is a real failure worth one more attempt; everything else goes straight to
    # the answer. No Planner, no Analysis, no Verifier on this path.
    if state.get("exec_error") and state.get("retry_count", 0) <= settings.max_sql_retries:
        return "sql_author"
    return "synthesize"


def build_fast_graph():
    """Normal mode: prepare -> sql_author -> validator -> sqlcheck -> executor -> synthesize.

    Measured ~2-3s versus ~52s for the full graph. Correct on simple questions (8/8 in testing);
    weaker on complex ones, which is why the two modes are offered separately.
    """
    g = StateGraph(AgentState)
    g.add_node("prepare", prepare_node)
    g.add_node("sql_author", sql_author_node)
    g.add_node("validator", validator_node)
    g.add_node("sqlcheck", sqlcheck_node)
    g.add_node("executor", executor_node)
    g.add_node("synthesize", synthesize_node)

    g.add_edge(START, "prepare")
    g.add_edge("prepare", "sql_author")
    g.add_edge("sql_author", "validator")
    g.add_conditional_edges(
        "validator",
        _fast_route_after_validator,
        {"sql_author": "sql_author", "executor": "sqlcheck", "synthesize": "synthesize"},
    )
    g.add_edge("sqlcheck", "executor")
    g.add_conditional_edges(
        "executor",
        _fast_route_after_executor,
        {"sql_author": "sql_author", "synthesize": "synthesize"},
    )
    g.add_edge("synthesize", END)
    return g.compile()
