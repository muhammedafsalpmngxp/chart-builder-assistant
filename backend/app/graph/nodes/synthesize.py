"""Synthesizer — returns the final answer: the executed, validated SQL script itself.

The deliverable of a data turn is the T-SQL script, not a worded summary of its rows. So when a
script ran, the answer is that exact script, returned verbatim (no LLM call): it is the text the
Validator approved and the database actually executed, so what the user copies is guaranteed to
be what was checked. A model re-typing it could silently change a character.
"""
from __future__ import annotations

from app.graph.nodes._common import final_step
from app.graph.prompts import SYNTHESIZE_SYSTEM
from app.graph.state import AgentState
from app.llm import chat
from app.observability import get_logger
from app.utils import strip_think

log = get_logger()

UNVERIFIED_NOTE = (
    "-- ⚠ NOT FULLY VERIFIED: this script runs, but the automatic review could not confirm it\n"
    "--   implements every rule of the request. Review it before use.\n"
)


def synthesize_node(state: AgentState) -> dict:
    """Write the final answer. Two situations, two honest treatments.

    The key rule: an answer must never *sound* more certain than the pipeline actually is.
    """
    # Read the Verifier's ACTUAL verdict. `verify_ok` is unset only on routes that never reach the
    # Verifier at all (no data path).
    unverified = not state.get("verify_ok", True)
    step = final_step(state)

    # 1. No script ran successfully → say so plainly, never fabricate a script.
    if not step or not step.get("sql"):
        err = state.get("exec_error") or state.get("validation_error") or "no script ran"
        user = (
            f"USER REQUEST: {state['question']}\n\n"
            f"A working SQL script could not be produced after retries. Technical detail: {err}\n\n"
            "Tell the user honestly (1-2 sentences) that you couldn't produce a working SQL script "
            "for this and suggest rephrasing or adding detail. Do NOT fabricate a script."
        )
        answer = strip_think(
            chat(SYNTHESIZE_SYSTEM, user, temperature=0.2, fast=state.get("mode") == "normal")
        )
        log.info("synthesize: no script ran - writing an honest failure answer")
        # Explicit: the API treats a MISSING verify_ok as verified, so an empty-handed turn must
        # say so rather than rely on a default.
        return {"answer": answer, "verify_ok": False}

    # 2. Return the executed script verbatim. extract_sql() stripped the final ';' — put it back
    #    so the script the user copies is complete.
    script = step["sql"].strip()
    lines = script.split("\n")
    # Last line that is code, not a trailing "-- comment" (a ';' appended there would be inside it).
    last = max((i for i, ln in enumerate(lines) if ln.strip() and not ln.strip().startswith("--")),
               default=None)
    if last is not None and not lines[last].rstrip().endswith(";"):
        lines[last] = lines[last].rstrip() + ";"
    script = "\n".join(lines)
    if unverified:
        script = UNVERIFIED_NOTE + script
    answer = f"```sql\n{script}\n```"
    log.info(
        "synthesize: returned the %s script (%d chars)",
        "UNVERIFIED" if unverified else "verified",
        len(script),
    )
    # Do NOT return verify_ok — that would overwrite the Verifier's verdict with our own guess.
    return {"answer": answer}
