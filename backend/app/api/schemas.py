"""Request/response models for the HTTP API."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ── Replayed-history limits ─────────────────────────────────────────────────────────
# The working memory limits how much of a chat the agents read (graph/nodes/memory.py), but the newest
# turns are always shown in full, and nothing bounded how BIG one is: `user`/`assistant` were plain `str` and the transcript arrives from the client. One
# oversized turn reaches several agent prompts (planner, sql_author, analysis, verifier,
# synthesize), so the caller - not this server - decided how much work a request cost.
#
# These TRUNCATE rather than reject. A 422 here would kill the conversation the first time a
# legitimately long answer was replayed, and the client is replaying text THIS SERVER wrote. They
# sit well above any real turn (a MAX_ROWS=20 answer with its markdown table runs ~7 KB), so normal
# traffic is untouched and no behaviour changes; they exist only to bound the worst case.
#
# NOT a substitute for a request body limit - that belongs at the proxy/ASGI layer, since the body
# is already in memory by the time a validator runs.
MAX_TURN_USER_CHARS = 4_000
MAX_TURN_ASSISTANT_CHARS = 20_000
# The same for the memory a client sends back. All of them are above what the memory node produces.
MAX_MEMORY_SUMMARY_CHARS = 4_000
MAX_MEMORY_LINES = 20
MAX_MEMORY_LINE_CHARS = 400


def _bound(text: str, limit: int) -> str:
    """Cut over-long replayed text, preferring a line boundary so a table row is not halved."""
    if len(text) <= limit:
        return text
    cut = text.rfind("\n", 0, limit)
    return text[: cut if cut > limit // 2 else limit].rstrip() + "\n… (truncated)"


class Turn(BaseModel):
    """One previous exchange, supplied by the client for multi-turn context."""

    user: str
    assistant: str

    @field_validator("user")
    @classmethod
    def _bound_user(cls, value: str) -> str:
        return _bound(value, MAX_TURN_USER_CHARS)

    @field_validator("assistant")
    @classmethod
    def _bound_assistant(cls, value: str) -> str:
        return _bound(value, MAX_TURN_ASSISTANT_CHARS)


class ChatMemory(BaseModel):
    """What is known of a chat's older turns. Opaque to the client: store it, send it back unchanged."""

    summary: str = ""
    index: list[str] = []
    turns: int = Field(
        0,
        ge=0,
        description="How many of the chat's oldest turns are in here. Leave those out of `history`.",
    )

    @field_validator("summary")
    @classmethod
    def _bound_summary(cls, value: str) -> str:
        return _bound(value, MAX_MEMORY_SUMMARY_CHARS)

    @field_validator("index")
    @classmethod
    def _bound_index(cls, value: list[str]) -> list[str]:
        return [_bound(line, MAX_MEMORY_LINE_CHARS) for line in value[-MAX_MEMORY_LINES:]]


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="The user's question.")
    history: list[Turn] = Field(
        default_factory=list,
        description=(
            "Previous turns, oldest first. The API is stateless - the client owns the "
            "conversation and replays it here for follow-up questions: every turn that is not "
            "in `memory` yet. Oversized turns are trimmed, not rejected."
        ),
    )
    memory: Optional[ChatMemory] = Field(
        None,
        description=(
            "The `memory` of the previous response in this chat, unchanged. Null on the first "
            "question. Without it, a long chat is summarised again on every question."
        ),
    )
    include_sql: bool = Field(
        False,
        description=(
            "Include the generated SQL and raw rows in the response. Off by default so end "
            "users never see internals."
        ),
    )
    mode: Literal["normal", "deep"] = Field(
        "deep",
        description=(
            "Deprecated and ignored: every question runs the full, verified pipeline. Still "
            "accepted so that older clients keep working."
        ),
    )


class DataPayload(BaseModel):
    columns: list[str] = []
    rows: list[list[Any]] = []
    truncated: bool = False


class QueryStep(BaseModel):
    sub_question: str = ""
    sql: str = ""
    row_count: int = 0
    truncated: bool = False


class ChartSeries(BaseModel):
    name: str
    data: list[float] = []


class ChartSpec(BaseModel):
    """Render-ready chart. Values come straight from the executed query, never from an LLM.

    The client only maps this onto its chart library - every decision (type, ordering, capping)
    was already made server-side.
    """

    type: Literal["bar", "line", "donut", "kpi"]
    title: str = ""
    labels: list[str] = []
    series: list[ChartSeries] = []
    x_axis: str = ""
    y_axis: str = ""
    # Caveats the user must see, e.g. "top 8 of 34 shown", "3 non-numeric value(s) plotted as 0".
    note: str = ""


class ClarifyOption(BaseModel):
    """One choice offered when a request has more than one meaning."""

    label: str
    # A complete question. Send it as the next `question` when the user picks this option.
    request: str


class Clarify(BaseModel):
    """What the assistant needs to know before it can write the script."""

    question: str
    options: list[ClarifyOption] = []


class ChatResponse(BaseModel):
    answer: str
    # "clarify" = the request had more than one meaning, so no script was written: see `clarify`.
    route: Literal["sql", "clarify", "chitchat"] = "sql"
    # Present only when route is "clarify". `answer` holds the same question and choices as text, for
    # clients that have no buttons.
    clarify: Optional[Clarify] = None
    # The chat's working memory. Send it back with the next question. Null while the chat is short.
    memory: Optional[ChatMemory] = None
    needs_analysis: bool = False
    # False when the data behind this answer did not pass independent verification. The answer
    # text also says so, but this flag lets a client flag it visually without parsing prose.
    verified: bool = True
    # Always "deep" (there is one pipeline). Kept so the response shape does not change.
    mode: Literal["deep"] = "deep"
    latency_seconds: float = 0.0
    # Present only when the user asked for a chart AND the result could honestly be plotted.
    # Independent of include_sql: chart data is business data, not internals.
    chart: Optional[ChartSpec] = None
    # Only populated when include_sql=true.
    steps: Optional[list[QueryStep]] = None
    data: Optional[DataPayload] = None
    # Opaque, signed handle for POST /api/export — present only when this turn actually retrieved
    # data, so a turn that ran no script naturally has nothing to export.
    #
    # Deliberately INDEPENDENT of include_sql: the SQL drawer is off by default, but a user should
    # still be able to download their data. The token reveals no internals (it is opaque and
    # signed), so sending it always is safe where sending raw SQL would not be.
    export_token: Optional[str] = None


class ExportRequest(BaseModel):
    """Download the data behind an answer. `token` comes from that answer's ChatResponse."""

    token: str = Field(..., min_length=1, description="The export_token from the chat response.")
    format: Literal["xlsx", "docx"] = Field(
        "xlsx", description="xlsx carries every row; docx adds the answer but caps the table."
    )
    # Word embeds the answer so the document explains itself. This is the Synthesizer's
    # ALREADY-GENERATED text handed back by the client — no model is called to produce it, and
    # xlsx ignores it entirely.
    answer: str = Field("", description="Answer text to include as a preamble (docx only).")
    question: str = Field("", description="Used for the file name and document title.")
    # Carries the chat response's `verified` flag through, so an unverified export is stamped as
    # indicative in the file rather than looking authoritative once detached from the chat.
    verified: bool = Field(True, description="False stamps an 'unverified' note in the file.")


class HealthResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    database: str
    llm: str
    schema_loaded: bool
    schema_chars: int = 0


class InfoResponse(BaseModel):
    provider: str
    model: str
    # Model used by fast-tier calls (only the Planner).
    # Equal to `model` when no fast model is configured.
    fast_model: str = ""
    fast_model_enabled: bool = False
    database: str
    allowed_schemas: list[str]
    # Main entity names in the connected database, biggest tables first. Read from the live
    # schema so a client can build starter prompts without knowing anything about this domain.
    entities: list[str] = []
    max_rows: int
    max_queries: int
