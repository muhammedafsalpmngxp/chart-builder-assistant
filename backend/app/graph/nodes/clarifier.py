"""Clarifier agent — asks the user when a request could mean more than one thing.

Runs once per turn, before the SQL Author. A request with two readings used to be answered with
whichever one the SQL Author picked, and the user saw a wrong-looking number with no hint that a
choice had been made. Asking costs one click; a silent guess costs a wrong figure in a report.

The turn ENDS here when a question is asked: no script is written, nothing is run. The user's choice
arrives as the next message and is judged the same way, so a very open request ("i need a chart") is
settled over a few short questions. Every option carries the whole request so far, so nothing the user
said gets lost on the way.

The agent reasons about each message itself and writes its own question and options. It judges with the
same knowledge as the SQL Author (business rules and schema), plus domain/clarify.md: notes on what
users here mean. How it should think is in CLARIFIER_SYSTEM.
"""
from __future__ import annotations

import re

from app.graph.nodes._common import format_history, open_questions
from app.graph.prompts import CLARIFIER_SYSTEM
from app.graph.state import AgentState
from app.llm import chat
from app.observability import get_logger
from app.utils import extract_json

log = get_logger()

MIN_OPTIONS, MAX_OPTIONS = 2, 5
# The most questions asked in a row. After that a script is written with whatever is known.
MAX_IN_A_ROW = 4
# A message this long is a full specification: it defines its own terms, so there is nothing to ask.
SPEC_CHARS = 600

_SCRIPT = re.compile(r"```sql\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _brief(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """The turns with each script reduced to its title comment.

    A script runs to thousands of characters and says nothing about what the user MEANT that its
    title does not. Dropping the body keeps this step fast.
    """

    def title(match: re.Match) -> str:
        first = match.group(1).strip().split("\n", 1)[0].lstrip("- ").strip()
        return f"[returned a SQL script: {first}]"

    return [
        {"user": t.get("user", ""), "assistant": _SCRIPT.sub(title, t.get("assistant", ""))}
        for t in history or []
    ]


def _options(raw: object) -> list[dict[str, str]]:
    """The usable options: a label to show and a complete request to send. Anything else is dropped."""
    out: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        label, request = str(item.get("label", "")).strip(), str(item.get("request", "")).strip()
        if label and request and label not in [o["label"] for o in out]:
            out.append({"label": label, "request": request})
    return out[:MAX_OPTIONS]


def clarifier_node(state: AgentState) -> dict:
    """Returns {} to carry on, a rewritten `question`, or a question for the user (ends the turn).

    Fails OPEN everywhere: an error, an unreadable reply or a question without real choices all mean
    "clear". The SQL Author then answers as it always did, so this step can never block a user.
    """
    question = state.get("question", "")
    history = state.get("history")
    if len(question) > SPEC_CHARS:
        log.info("clarify: skipped - a full specification")
        return {}
    asked = open_questions(history)
    last_chance = asked >= MAX_IN_A_ROW

    try:
        raw = chat(
            CLARIFIER_SYSTEM,
            # The schema goes first: it is the same on every call, so the provider can cache it.
            "DATABASE SCHEMA (what can be answered):\n"
            f"{state.get('schema', '')}\n\n"
            f"{format_history(_brief(history), len(history or []))}CURRENT MESSAGE: {question}\n\n"
            + (
                "You have asked enough questions. Do not ask another: join what is known and answer "
                "with clear = true.\n\n"
                if last_chance
                else ""
            )
            + "Reply with the JSON.",
            temperature=0.0,
        )
        data = extract_json(raw, default={})
    except Exception as exc:  # noqa: BLE001 - an optional check must never fail the turn
        log.warning("clarify: skipped (%s)", str(exc)[:200])
        return {}

    log.info("clarify: readings %s", str(data.get("readings", ""))[:600])
    options = _options(data.get("options"))
    ask = str(data.get("question", "")).strip()
    if data.get("clear") is False and ask and len(options) >= MIN_OPTIONS and not last_chance:
        log.info("clarify: asking -> %s | %s", ask, " / ".join(o["label"] for o in options))
        # The options are written out in the answer too: the terminal, voice and any API client
        # without buttons can use them, and the replayed transcript then shows what "2" refers to.
        listed = "\n".join(f"{i}. {o['label']}" for i, o in enumerate(options, 1))
        return {
            "route": "clarify",
            "clarify_question": ask,
            "clarify_options": options,
            "answer": f"{ask}\n\n{listed}\n\nReply with a number, or say it in your own words.",
        }

    # A reply to an earlier question ("2", "not issued") means nothing on its own. The agent joins it
    # with the original request, and everything downstream works on that complete version. Accepted
    # only right after a question: a change to a previous SCRIPT ("only for Nimr") must reach the SQL
    # Author as written, because it edits that script.
    request = str(data.get("request", "")).strip()
    if asked and request and request != question:
        log.info("clarify: clear - read as: %s", request)
        return {"question": request}
    log.info("clarify: clear")
    return {}
