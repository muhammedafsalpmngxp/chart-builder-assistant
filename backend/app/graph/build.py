"""Assemble the LangGraph state machine that turns a request into a validated T-SQL script.

Every turn starts at `prepare` (deterministic, no LLM). `memory` then keeps the chat within its budget
(an LLM call only when a long chat outgrows it). The Clarifier ends the turn with a
question when the request could mean more than one thing; otherwise it goes on to the SQL Author. The
deliverable is always a SQL script, so there is no routing agent, no small-talk agent and no chart
step. There is ONE pipeline, used for every question, and it always includes the Verifier:
    prepare -> memory -> clarifier -> sql_author -> validator -> executor -> verifier -> synthesize
CLARIFIER_AGENT=0 in .env leaves the Clarifier out: memory then goes straight to the SQL Author.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.graph.nodes.analysis import analysis_node
from app.graph.nodes.clarifier import clarifier_node
from app.graph.nodes.executor import executor_node
from app.graph.nodes.memory import memory_node
from app.graph.nodes.planner import planner_node
from app.graph.nodes.sql_author import sql_author_node
from app.graph.nodes.synthesize import synthesize_node
from app.graph.nodes.validator import validator_node
from app.graph.nodes.verifier import verifier_node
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
      * route = "sql" — the Clarifier changes it to "clarify" when it asks the user something.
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
        "clarify_options": [],
        "is_followup": bool(state.get("history") or state.get("memory")),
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


def _route_after_clarifier(state: AgentState) -> str:
    # A question for the user IS the answer to this turn, so nothing else runs.
    return END if state.get("clarify_question") else "sql_author"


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
    g.add_node("memory", memory_node)
    g.add_node("clarifier", clarifier_node)
    g.add_node("planner", planner_node)
    g.add_node("sql_author", sql_author_node)
    g.add_node("validator", validator_node)
    g.add_node("executor", executor_node)
    g.add_node("analysis", analysis_node)
    g.add_node("synthesize", synthesize_node)
    g.add_node("verifier", verifier_node)

    g.add_edge(START, "prepare")
    g.add_edge("prepare", "memory")
    g.add_edge("memory", "clarifier" if settings.clarifier_agent else "sql_author")
    g.add_conditional_edges(
        "clarifier", _route_after_clarifier, {"sql_author": "sql_author", END: END}
    )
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
