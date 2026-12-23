"""Validator (deterministic) — the hard read-only safety gate.

This is the safety boundary that guarantees the chatbot can never modify the database,
regardless of the login's privileges.

It accepts a single SELECT, or a read-only T-SQL SCRIPT made only of these statement kinds:
DECLARE @var, SET @var / SET NOCOUNT (and a few session options), SELECT ... INTO #local_temp,
CREATE INDEX ... ON #local_temp, DROP TABLE IF EXISTS #local_temp, and exactly ONE final SELECT
that returns rows. Local temp tables live only for the connection, which the executor opens per
query and closes afterwards, so nothing a script creates outlives it.
"""
from __future__ import annotations

import re

from app.config import settings
from app.graph.state import AgentState
from app.observability import get_logger

log = get_logger()

# Whole-word keywords that must never appear in a query we run.
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|"
    r"GRANT|REVOKE|BACKUP|RESTORE|SHUTDOWN|RECONFIGURE|INTO)\b",
    re.IGNORECASE,
)
_PROC = re.compile(r"\b(sp_|xp_)\w+", re.IGNORECASE)

# "TABLE schema.table" lines in the rendered schema block (see app/db/introspect.py's _render()).
_TABLE_DECL = re.compile(r"^TABLE (\S+)", re.MULTILINE)

# Read-side dangers. These are legal inside a SELECT — so the rules above let them through — but
# they reach OUTSIDE the approved schemas: the server's filesystem, a linked server, or the login
# catalogue (sys.sql_logins exposes password hashes). They cannot modify data; they leak it.
# Verified against this database: none of these words occurs in any table or column name, so
# blocking them cannot reject a legitimate query.
_UNSAFE = re.compile(
    r"\b(OPENROWSET|OPENQUERY|OPENDATASOURCE|OPENXML|BULK|WAITFOR)\b"
    r"|\bfn_(get_audit_file|trace_gettable)\b"
    r"|\bsys\.(sql_logins|server_principals|credentials|master_key_passwords)\b",
    re.IGNORECASE,
)


def _scrub(sql: str, keep_brackets: bool = False) -> str:
    """Blank out string literals, bracketed identifiers and comments in ONE pass.

    Only this inspection copy is scrubbed — the SQL that runs is always the original.

    Two reasons this is a single character scan rather than two regex passes:

    * a keyword inside DATA is not a command. `WHERE remarks LIKE '%update required%'` was being
      rejected as an UPDATE, so a legitimate question failed and burned both retries;
    * doing strings and comments separately is exploitable. Strip comments first and a `--`
      inside a string breaks the literal; blank strings first and a lone quote inside a comment
      can swallow a real statement, e.g.

          SELECT a -- '
          DROP TABLE t -- '

      would mask the DROP while SQL Server still executes it as a second statement.
    """
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]

        if sql.startswith("--", i):
            nl = sql.find("\n", i)
            i = n if nl == -1 else nl
            out.append(" ")
            continue

        if sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            i = n if end == -1 else end + 2
            out.append(" ")
            continue

        if ch == "'":  # string literal; '' escapes a quote inside it
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append("''")
            continue

        # Bracketed identifier, e.g. [Delete Count]. Only when properly closed, so an unmatched
        # '[' can never swallow the rest of the statement.
        if ch == "[":
            end = sql.find("]", i + 1)
            if end != -1:
                # keep_brackets: emit the name itself (non-word chars -> "_") so the table
                # check can see [schema].[table]; otherwise blank it like a literal.
                inner = re.sub(r"\W", "_", sql[i + 1 : end]) or "_"
                out.append(inner if keep_brackets else "[x]")
                i = end + 1
                continue

        out.append(ch)
        i += 1
    return "".join(out)


# Script-level blocks: control flow, transactions, session switching and server commands. None of
# these is needed for a read-only report script, and several could loop, hold locks or change
# context. All are T-SQL reserved words, so a COLUMN with one of these names is always [bracketed]
# and blanked by _scrub() first — these patterns can only ever match real keywords. IF is allowed
# only inside DROP TABLE IF EXISTS #temp (no control-flow IF).
_SCRIPT_BLOCKED = re.compile(
    r"\b(WHILE|GOTO|IF(?!\s+EXISTS\s+#)|BEGIN|COMMIT|ROLLBACK|SAVE|USE|DBCC|KILL|DENY|SETUSER|REVERT|PRINT|"
    r"RAISERROR|THROW|CHECKPOINT|DISK|BULK|OPENDATASOURCE)\b",
    re.IGNORECASE,
)
_GO_LINE = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)
# SELECT ... INTO is allowed only into a LOCAL temp table (#name). `##name` is global and shared
# across sessions, and anything else is a real table.
_INTO_LOCAL_TEMP = re.compile(r"\bINTO\s+#(?!#)\w+", re.IGNORECASE)
# Full-statement shapes for the two DDL forms a script may use — matched against the WHOLE
# statement, so nothing else can ride along inside it.
_COL = r"(?:\w+|\[x\])(?:\s+(?:ASC|DESC))?"
_CREATE_TEMP_INDEX = re.compile(
    rf"CREATE\s+(?:UNIQUE\s+)?(?:(?:NON)?CLUSTERED\s+)?INDEX\s+\w+\s+ON\s+#(?!#)\w+\s*"
    rf"\(\s*{_COL}(?:\s*,\s*{_COL})*\s*\)",
    re.IGNORECASE,
)
_DROP_TEMP = re.compile(
    r"DROP\s+TABLE\s+IF\s+EXISTS\s+#(?!#)\w+(?:\s*,\s*#(?!#)\w+)*", re.IGNORECASE
)
_SET_ALLOWED = re.compile(
    r"SET\s+(?:@\w+\s*=|NOCOUNT\s+(?:ON|OFF)\s*$|DATEFIRST\s+\d+\s*$|DATEFORMAT\s+\w+\s*$"
    r"|ANSI_WARNINGS\s+(?:ON|OFF)\s*$|ARITHABORT\s+(?:ON|OFF)\s*$)",
    re.IGNORECASE,
)
MAX_STATEMENTS = 60


def is_select_only(sql: str) -> tuple[bool, str]:
    """True when `sql` is a single SELECT or a read-only script (see the module docstring).

    Name kept for its callers (validator_node and export.fetch_all). Every statement is checked
    against an allow-list; the global keyword blocks below apply to the whole text as well.
    """
    if not sql or not sql.strip():
        return False, "Empty query."
    clean = _scrub(sql)

    if _PROC.search(clean):
        return False, "Stored-procedure calls (sp_/xp_) are not allowed."
    if _UNSAFE.search(clean):
        bad = _UNSAFE.search(clean).group(0)
        return False, (
            f"'{bad}' is not allowed — a query may only read the approved schemas, never remote "
            "servers, files on disk, or login/credential data."
        )
    if "##" in clean:
        return False, "Global temp tables (##name) are not allowed — use a local #temp table."
    if _GO_LINE.search(clean):
        return False, "'GO' batch separators are not allowed — end each statement with ';' instead."
    blocked = _SCRIPT_BLOCKED.search(clean)
    if blocked:
        return False, (
            f"'{blocked.group(0)}' is not allowed — no control flow, transactions or server "
            "commands; write plain statements ending with ';'."
        )

    statements = [st.strip() for st in clean.split(";") if st.strip()]
    if not statements:
        return False, "Empty query."
    if len(statements) > MAX_STATEMENTS:
        return False, f"Too many statements ({len(statements)}); the limit is {MAX_STATEMENTS}."

    row_returning: list[int] = []
    for i, st in enumerate(statements):
        low = st.lower()
        if low.startswith(("select", "with")):
            body = _INTO_LOCAL_TEMP.sub(" ", st)
            if body != st:
                pass  # SELECT ... INTO #temp: a working step, returns no rows
            else:
                row_returning.append(i)
            bad = _FORBIDDEN.search(body)
            if bad:
                return False, (
                    f"Forbidden keyword '{bad.group(0)}' — only read-only statements are permitted "
                    "(SELECT ... INTO is allowed only into a local #temp table). End every "
                    "statement with ';'."
                )
        elif low.startswith("declare"):
            if not re.match(r"DECLARE\s+@\w+", st, re.IGNORECASE):
                return False, "DECLARE may only declare @variables."
            bad = _FORBIDDEN.search(st)
            if bad:
                return False, (
                    f"Forbidden keyword '{bad.group(0)}' in a DECLARE — end every statement with ';'."
                )
        elif low.startswith("set"):
            if not _SET_ALLOWED.match(st):
                return False, (
                    "Only SET @variable = ..., SET NOCOUNT ON/OFF and SET DATEFIRST/DATEFORMAT/"
                    "ANSI_WARNINGS/ARITHABORT are allowed. End every statement with ';'."
                )
            bad = _FORBIDDEN.search(st)
            if bad:
                return False, (
                    f"Forbidden keyword '{bad.group(0)}' in a SET — end every statement with ';'."
                )
        elif low.startswith("create"):
            if not _CREATE_TEMP_INDEX.fullmatch(st):
                return False, (
                    "CREATE is allowed only as CREATE [CLUSTERED|NONCLUSTERED] INDEX name ON "
                    "#local_temp(col, ...)."
                )
        elif low.startswith("drop"):
            if not _DROP_TEMP.fullmatch(st):
                return False, "DROP is allowed only as DROP TABLE IF EXISTS #local_temp[, #other]."
        else:
            first = st.split(None, 1)[0]
            return False, (
                f"Statement starting with '{first}' is not allowed. A query must be a SELECT, or a "
                "script of DECLARE / SET / SELECT ... INTO #temp / CREATE INDEX ON #temp / "
                "DROP TABLE IF EXISTS #temp statements ending in one final SELECT."
            )

    if len(row_returning) != 1 or row_returning[0] != len(statements) - 1:
        return False, (
            "Exactly ONE statement may return rows, and it must be the LAST one: every earlier "
            "SELECT must write INTO a #temp table. To fill a variable, write SET @variable = "
            "(SELECT ...), not SELECT @variable = ..."
        )
    return True, ""


# Any dotted name of 2+ parts, tolerating whitespace around the dots and an empty middle part
# (`db..table`). Used on the bracket-unwrapped copy, so `[well].[x]` is seen as `well.x`.
_DOTTED = re.compile(r"\b\w+(?:\s*\.\s*\w*)+")


def _norm(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


# Built-in table-valued functions that read only their own arguments, never a table.
_BUILTIN_ROWSET_FUNCS = {"string_split", "openjson", "generate_series"}
# CTE names: `WITH name AS (` or `, name AS (`, optionally with a column list.
_CTE_NAME = re.compile(r"(?:\bWITH\s+|,\s*)(\w+)\s*(?:\([^()]*\))?\s*AS\s*\(", re.IGNORECASE)
_SOURCE_DOTTED = re.compile(r"\b(?:FROM|JOIN|APPLY)\s+(\w+(?:\s*\.\s*\w*)+)", re.IGNORECASE)
_SOURCE_BARE = re.compile(r"\b(?:FROM|JOIN|APPLY)\s+(\w+)\b(?!\s*\.)(\s*\()?", re.IGNORECASE)
# `FROM a.b x, c.d y` — an old-style comma join. Rejected outright: it is the one way a second
# table can enter a query WITHOUT following FROM/JOIN/APPLY, which every other check relies on.
_COMMA_JOIN = re.compile(
    r"\bFROM\s+#?\w+(?:\s*\.\s*\w+)*(?:\s*\([^()]*\))?(?:\s+(?:AS\s+)?\w+)?\s*,",
    re.IGNORECASE,
)


def _unknown_tables(sql: str, schema_text: str) -> list[str]:
    """Table/function references the SQL makes that are not allowed.

    This is the app-level allow-list: the schema block lists only ALLOWED_SCHEMAS tables that
    survived INCLUDED_TABLES / EXCLUDED_TABLES, and INCLUDED_FUNCTIONS lists the callable
    functions, so anything else is rejected before it reaches the database. Checks, on a copy with
    strings/comments blanked and [brackets] unwrapped:
      1. every dotted name after FROM / JOIN / APPLY must be a listed table or function;
      2. every bare name after FROM / JOIN / APPLY must be a CTE defined in the query or a
         built-in rowset function (STRING_SPLIT, ...) — an unqualified real table would resolve
         to the login's default schema and skip the allow-list;
      3. names may carry THIS database as a prefix ([DB].[schema].[table]); any other three-part
         name, or `db..table`, is rejected - other databases are never in scope;
      4. any `schema.x` anywhere whose schema is listed must be a listed table or function;
      5. comma-separated tables in FROM are rejected (use explicit JOINs).
    #temp tables and @table variables are local and never checked.

    Returns [] when schema_text carries no TABLE lines (not yet introspected) — no schema to
    check against must never cause a false rejection.

    Best-effort text checks, not a SQL parser: the database login's own permissions remain the
    real boundary.
    """
    valid = {m.lower() for m in _TABLE_DECL.findall(schema_text or "")}
    if not valid:
        return []
    allowed = valid | set(settings.included_functions)
    schemas = {v.split(".", 1)[0] for v in allowed}
    db = (settings.db_name or "").lower()

    # Brackets unwrapped in the SAME pass that blanks strings/comments, so `[well].[x]` is seen as
    # `well.x`, and a `--` or `'` inside a bracketed name can never fake a comment or string.
    text = _scrub(sql, keep_brackets=True)
    # FROM inside TRIM('x' FROM col) and `IS [NOT] DISTINCT FROM` is not a table source.
    text = re.sub(r"\bTRIM\s*\(([^()]*?)\bFROM\b", r"TRIM(\1,", text, flags=re.IGNORECASE)
    text = re.sub(r"\bDISTINCT\s+FROM\b", " DISTINCT_CMP ", text, flags=re.IGNORECASE)
    # `alias.*` (all columns) is not an empty name part; `db..table` still is.
    text = re.sub(r"(\w)\s*\.\s*\*", r"\1.all_columns_", text)

    def local(name: str) -> str:
        """Drop a leading THIS-database part: altasnimbi.well.x -> well.x."""
        parts = name.split(".")
        if db and len(parts) == 3 and parts[0] == db and parts[1] and parts[2]:
            return f"{parts[1]}.{parts[2]}"
        return name

    bad: set[str] = set()
    if _COMMA_JOIN.search(text):
        bad.add("(comma-separated tables in FROM — use explicit JOINs)")

    ctes = {m.group(1).lower() for m in _CTE_NAME.finditer(text)}
    for m in _SOURCE_DOTTED.finditer(text):
        name = local(_norm(m.group(1)))
        if name not in allowed:
            bad.add(name)
    for m in _SOURCE_BARE.finditer(text):
        name, is_call = m.group(1).lower(), bool(m.group(2))
        if is_call and name in _BUILTIN_ROWSET_FUNCS:
            continue
        if not is_call and name in ctes:
            continue
        bad.add(f"{name} (not schema-qualified)")
    for m in _DOTTED.finditer(text):
        name = local(_norm(m.group(0)))
        parts = name.split(".")
        if len(parts) >= 3 or "" in parts:
            bad.add(name)
        elif parts[0] in schemas and name not in allowed:
            bad.add(name)
    return sorted(bad)


def validator_node(state: AgentState) -> dict:
    sql = state.get("sql", "")
    ok, reason = is_select_only(sql)
    if not ok:
        log.warning("validation rejected: %s", reason)
        return {"validation_error": reason, "retry_count": state.get("retry_count", 0) + 1}

    unknown = _unknown_tables(sql, state.get("schema", ""))
    if unknown:
        reason = (
            f"Unknown or disallowed table(s): {', '.join(unknown)}. Use only the exact "
            "schema.table names in the SCHEMA block (and the allowed functions), written as "
            "schema.table or [DB].[schema].[table], joined with explicit JOINs."
        )
        log.warning("validation rejected: %s", reason)
        return {"validation_error": reason, "retry_count": state.get("retry_count", 0) + 1}

    log.info("validation ok: read-only query")
    return {"validation_error": ""}
