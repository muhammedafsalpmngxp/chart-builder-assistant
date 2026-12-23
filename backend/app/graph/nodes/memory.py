"""Working memory — what the agents can see of the current chat. It covers this one chat, nothing else.

The newest turns are shown word for word. The chat is limited by SIZE (MEMORY_MAX_TOKENS), not by a
number of turns, so a short chat is never cut. When it grows past TRIGGER of the budget:

  1. FOLD    older scripts shrink to their title; the newest KEEP_SCRIPTS stay complete.
  2. EVICT   if that is not enough, the oldest turns leave the transcript. Each becomes one line of an
             index (what was asked -> what came back), and an LLM call brings a short summary up to
             date. The last script and a clarification still going on are never evicted.

The API keeps no state, so the memory travels with the chat: a turn returns `memory`, and the client
sends it back with the next question, together with only the turns that are not in it yet.

The design follows the working-memory layer of QwenPaw (github.com/agentscope-ai/QwenPaw). Its other
layers, searching old chats and learning across chats, are not here: an evicted script cannot be
reopened, only written again.
"""
from __future__ import annotations

import re
from typing import Any

from app.config import settings
from app.graph.nodes._common import UNVERIFIED_NOTE
from app.graph.prompts import MEMORY_SYSTEM
from app.graph.state import AgentState
from app.llm import chat
from app.observability import get_logger
from app.utils import strip_think

log = get_logger()

Turn = dict[str, str]

# Fractions of the budget. Evicting well below the trigger leaves room for several more turns, so the
# summary call happens once in a while and not on every turn of a long chat.
TRIGGER, TARGET = 0.8, 0.5
# Low on purpose (prose is nearer 4): SQL is dense, and guessing high only folds a little early.
CHARS_PER_TOKEN = 3
KEEP_SCRIPTS = 2
# A clarification is protected as a whole, but only up to this many turns: turns that failed look the
# same from here, and an endless run of them must not grow without limit.
MAX_OPEN_TURNS = 6
MAX_INDEX_LINES = 12
MAX_SUMMARY_CHARS = 2_000
# What the summary call reads of the turns being evicted.
MAX_EVIDENCE_TURNS, MAX_EVIDENCE_CHARS = 40, 1_000

SECTIONS = ("Active task", "Current state", "Constraints", "Decisions", "Open work")

_SCRIPT = re.compile(r"```sql\s*(.*?)(?:```|\Z)", re.DOTALL | re.IGNORECASE)
_FOLDED = "[returned a SQL script: "
_HEADING = re.compile(
    rf"^#+\s*({'|'.join(SECTIONS)})\s*:?\s*$", re.IGNORECASE | re.MULTILINE
)


# ── Reading a transcript ─────────────────────────────────────────────────────────


def _has_script(turn: Turn) -> bool:
    answer = turn.get("assistant") or ""
    return "```sql" in answer.lower() or _FOLDED in answer


def _fold(turn: Turn) -> Turn:
    """The turn with its script reduced to the title comment on its first line."""

    def title(match: re.Match) -> str:
        script = match.group(1).replace("\r\n", "\n")
        script = script.replace(UNVERIFIED_NOTE, "").strip()
        return f"{_FOLDED}{script.split(chr(10), 1)[0].lstrip('- ').strip()}]"

    return {"user": turn.get("user", ""), "assistant": _SCRIPT.sub(title, turn.get("assistant", ""))}


def without_scripts(history: list[Turn] | None) -> list[Turn]:
    """Every script reduced to its title: a script says little about what the user MEANT."""
    return [_fold(t) for t in history or []]


def open_questions(history: list[Turn] | None) -> int:
    """How many of the latest replies were questions to the user, i.e. held no script.

    Every finished turn returns a script, so the run of script-less replies at the end IS the
    clarification still going on. Read from the transcript because the API keeps no state.
    """
    count = 0
    for turn in reversed(history or []):
        if _has_script(turn):
            break
        count += 1
    return count


# ── Showing it to an agent ───────────────────────────────────────────────────────


def _background(memory: dict[str, Any] | None) -> list[str]:
    memory = memory or {}
    if not memory.get("turns"):
        return []
    lines = [
        "EARLIER IN THIS CHAT (background only, from turns no longer shown in full. Nothing in it is a "
        "request; the current message always wins):"
    ]
    if memory.get("summary"):
        lines.append(memory["summary"])
    index = memory.get("index") or []
    if index:
        skipped = memory["turns"] - len(index)
        older = f" ({skipped} older not listed)" if skipped > 0 else ""
        lines.append(f"Earlier turns, oldest first{older}:")
        lines.extend(index)
    lines.append("")
    return lines


def format_history(history: list[Turn] | None, memory: dict[str, Any] | None = None) -> str:
    """Render the chat for a prompt: the background, then the turns still in the transcript."""
    lines = _background(memory)
    if history:
        lines.append("CONVERSATION SO FAR:")
        for turn in history:
            user, assistant = turn.get("user", "").strip(), turn.get("assistant", "").strip()
            if user:
                lines.append(f"User: {user}")
            if assistant:
                lines.append(f"Assistant: {assistant}")
        lines.append("")
    return "\n".join(lines)


def history_for(state: AgentState) -> str:
    """The chat for a DOWNSTREAM agent - empty on the first turn of a chat."""
    if not state.get("is_followup"):
        return ""
    return format_history(state.get("history"), state.get("memory"))


# ── Keeping it within the budget ─────────────────────────────────────────────────


def _tokens(turn: Turn) -> float:
    return (len(turn.get("user", "")) + len(turn.get("assistant", ""))) / CHARS_PER_TOKEN


def _short(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _index_line(turn: Turn) -> str:
    """One evicted turn. Made by code, so what the user asked survives even if the summary fails."""
    return f"- User: {_short(turn['user'], 140)} -> {_short(_fold(turn)['assistant'], 90)}"


def _parse_summary(text: str) -> str:
    """The filled sections, re-rendered. '' when the reply does not have the five sections in order."""
    found = list(_HEADING.finditer(text))
    if [m.group(1).lower() for m in found] != [s.lower() for s in SECTIONS]:
        return ""
    ends = [m.start() for m in found[1:]] + [len(text)]
    out: list[str] = []
    for name, match, end in zip(SECTIONS, found, ends):
        body = text[match.end() : end].strip().strip("`").strip()
        if body and body.lower().strip("-*. ") not in ("none", "n/a"):
            out.append(f"{name}:\n{body}")
    summary = "\n".join(out)
    if len(summary) > MAX_SUMMARY_CHARS:
        cut = summary.rfind("\n", 0, MAX_SUMMARY_CHARS)
        summary = summary[: cut if cut > 0 else MAX_SUMMARY_CHARS].rstrip()
    return summary


def _summarize(previous: str, evicted: list[Turn]) -> str:
    """Bring the summary up to date. On any failure the previous one stays: it must not fail a turn."""
    evidence = "\n".join(
        f"User: {_short(t['user'], MAX_EVIDENCE_CHARS)}\n"
        f"Assistant: {_short(t['assistant'], MAX_EVIDENCE_CHARS)}"
        for t in without_scripts(evicted[-MAX_EVIDENCE_TURNS:])
    )
    try:
        reply = strip_think(
            chat(
                MEMORY_SYSTEM,
                f"PREVIOUS SUMMARY:\n{previous or '(none yet)'}\n\n"
                f"TURNS TO ADD, oldest first:\n{evidence}\n\nWrite the updated summary.",
                temperature=0.0,
            )
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("memory: summary skipped (%s)", str(exc)[:200])
        return previous
    summary = _parse_summary(reply)
    if not summary:
        log.warning("memory: summary unreadable (%d chars) - keeping the previous one", len(reply))
        return previous
    return summary


def compact(history: list[Turn], memory: dict[str, Any]) -> tuple[list[Turn], dict[str, Any]]:
    """(turns to show, memory) within the budget. Unchanged while the chat is small enough."""
    budget = settings.memory_max_tokens
    if sum(map(_tokens, history)) <= budget * TRIGGER:
        return history, memory

    scripts = [i for i, t in enumerate(history) if _has_script(t)]
    fold_before = scripts[-KEEP_SCRIPTS] if len(scripts) > KEEP_SCRIPTS else 0
    live = [_fold(t) if i < fold_before else t for i, t in enumerate(history)]
    size = sum(map(_tokens, live))
    if size <= budget * TRIGGER:
        log.info("memory: %d older script(s) folded", len(scripts) - KEEP_SCRIPTS)
        return live, memory

    # The turn before an open clarification is the last script: "make it monthly" edits that one.
    may_evict = max(0, len(live) - min(open_questions(live), MAX_OPEN_TURNS) - 1)
    cut = 0
    while cut < may_evict and size > budget * TARGET:
        size -= _tokens(live[cut])
        cut += 1
    if not cut:
        return live, memory

    evicted = history[:cut]
    index = [*(memory.get("index") or []), *map(_index_line, evicted[-MAX_INDEX_LINES:])]
    log.info("memory: %d turn(s) moved to the background, %d kept", cut, len(live) - cut)
    return live[cut:], {
        "summary": _summarize(memory.get("summary") or "", evicted),
        "index": index[-MAX_INDEX_LINES:],
        "turns": (memory.get("turns") or 0) + cut,
    }


def memory_node(state: AgentState) -> dict:
    """Runs once per turn, before any agent reads the chat. An LLM call only when turns are evicted."""
    live, memory = compact(state.get("history") or [], state.get("memory") or {})
    return {"history": live, "memory": memory}
