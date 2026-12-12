"""SQL safety guard shared by the agent and the PostgreSQL sandbox.

Two checks:

- ``find_destructive(sql)`` looks at the SQL tokens (comments and string literals are
  ignored) and reports any write, DDL, privilege, transaction-control or session
  command anywhere in the text, plus more than one statement. It works on SQL that
  does not parse, so broken queries can still be run to capture the real database
  error.
- ``check_select_only(sql)`` is the strict check used before the agent executes a
  query: the SQL must parse into exactly one SELECT (or UNION/INTERSECT/EXCEPT),
  must not contain write nodes anywhere (for example ``WITH x AS (DELETE ...)``),
  and must not call functions that read files, sleep or change server settings.

The database is the last line of defence, not this module: the sandbox also uses a
read-only role, a READ ONLY transaction, a statement timeout and a rollback.
"""
from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.tokens import Tokenizer, TokenType

# Statement keywords that must never reach the database.
BLOCKED_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT", "REPLACE",
    "DROP", "CREATE", "ALTER", "TRUNCATE", "RENAME", "COMMENT",
    "GRANT", "REVOKE", "OWNER",
    "COPY", "VACUUM", "ANALYZE", "CLUSTER", "REINDEX", "REFRESH",
    "CALL", "DO", "EXECUTE", "PREPARE", "DEALLOCATE",
    "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "START", "END", "ABORT",
    "SET", "RESET", "LOCK", "LISTEN", "NOTIFY", "UNLISTEN", "DISCARD",
    "LOAD", "IMPORT", "ATTACH", "DETACH", "PRAGMA", "SECURITY", "CHECKPOINT",
}

# Functions with side effects or access outside the query's tables.
BLOCKED_FUNCTIONS = {
    "pg_sleep", "pg_sleep_for", "pg_sleep_until",
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
    "pg_ls_logdir", "pg_ls_waldir", "pg_ls_tmpdir",
    "lo_import", "lo_export", "lo_unlink", "lo_put", "lo_from_bytea",
    "set_config", "pg_reload_conf", "pg_rotate_logfile",
    "pg_terminate_backend", "pg_cancel_backend",
    "pg_advisory_lock", "pg_advisory_xact_lock",
    "dblink", "dblink_exec", "dblink_connect",
    "nextval", "setval", "txid_current",
    "load_extension", "readfile", "writefile",
}

WRITE_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Merge", "Drop", "Create", "Alter", "AlterTable",
        "TruncateTable", "Command", "Transaction", "Commit", "Rollback", "Set", "Copy",
        "Grant", "Revoke", "Pragma", "Use", "LoadData", "Into",
    )
    if hasattr(exp, name)
)

SELECT_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)

_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_STRINGS = re.compile(r"'(?:[^']|'')*'|\$\$.*?\$\$", re.DOTALL)
_WORDS = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


# Keyword token types that mean "this statement writes or changes the session",
# wherever they appear (also inside a WITH clause). Column names never get these types.
_BLOCKED_TOKEN_TYPES = {
    getattr(TokenType, name)
    for name in (
        "INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "CREATE", "ALTER", "TRUNCATE",
        "COMMAND", "GRANT", "REVOKE", "COPY", "BEGIN", "COMMIT", "ROLLBACK", "SET",
        "PRAGMA", "USE", "LOAD", "EXECUTE", "INTO",
    )
    if hasattr(TokenType, name)
}
_STRING_TYPES = {
    getattr(TokenType, n)
    for n in ("STRING", "NATIONAL_STRING", "RAW_STRING", "HEREDOC_STRING", "BYTE_STRING")
    if hasattr(TokenType, n)
}


def _strip_for_fallback(sql: str) -> str:
    """Remove comments and string literals with regexes (used when tokenizing fails)."""
    return _STRINGS.sub("''", _COMMENTS.sub(" ", sql))


def _tokens(sql: str):
    """Return ([(token_type or None, UPPER text)], separators) with strings, comments
    and trailing semicolons removed. token_type is None when the tokenizer failed."""
    try:
        toks = Tokenizer().tokenize(sql)
    except Exception:
        clean = _strip_for_fallback(sql)
        body = clean.strip().rstrip("; \n\t")
        words = [(None, w.upper()) for w in re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\(", body)]
        return words, body.count(";")
    while toks and toks[-1].token_type == TokenType.SEMICOLON:
        toks.pop()  # trailing ';' is harmless
    out, semicolons = [], 0
    for t in toks:
        if t.token_type == TokenType.SEMICOLON:
            semicolons += 1
        elif t.token_type not in _STRING_TYPES:
            out.append((t.token_type, t.text.upper()))
    return out, semicolons


def find_destructive(sql: str) -> str | None:
    """Return a reason when the SQL could change data or the session, else None.

    Works on SQL that does not parse, so a misspelled SELECT still reaches the
    database and returns its real error, while anything that writes is refused.
    """
    if not sql or not sql.strip():
        return "The query is empty."
    toks, semicolons = _tokens(sql)
    if semicolons:
        return "Only one statement can be run at a time."
    if not toks:
        return "The query is empty."
    first = next((text for _, text in toks if text != "("), "")
    if first in BLOCKED_KEYWORDS:
        return f"{first} statements are not allowed: the sandbox is read-only."
    for i, (ttype, text) in enumerate(toks):
        if ttype in _BLOCKED_TOKEN_TYPES or (ttype is None and text in BLOCKED_KEYWORDS
                                             and text not in {"END", "REPLACE", "START", "COMMENT",
                                                              "OWNER", "RELEASE", "LOAD", "SET"}):
            return f"'{text}' is not allowed: the sandbox is read-only."
        nxt = toks[i + 1][1] if i + 1 < len(toks) else ""
        if nxt == "(" and text.lower() in BLOCKED_FUNCTIONS:
            return f"The function {text.lower()}() is not allowed in the sandbox."
    return None


def check_select_only(sql: str, dialect: str = "postgres") -> str | None:
    """Strict check before execution. Return a reason to refuse, or None when safe."""
    reason = find_destructive(sql)
    if reason:
        return reason
    try:
        trees = [t for t in sqlglot.parse(sql, read=dialect) if t is not None]
    except Exception as e:  # unparseable SQL is never executed by the agent
        return f"The query could not be parsed: {str(e).splitlines()[0]}"
    if len(trees) != 1:
        return "Only one statement can be run at a time."
    tree = trees[0]
    if not isinstance(tree, SELECT_ROOTS):
        return "Only SELECT queries can be executed."
    for node in tree.walk():
        node = node[0] if isinstance(node, tuple) else node
        if WRITE_NODES and isinstance(node, WRITE_NODES):
            return "The query contains a statement that changes data."
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()) or ""
            if name.lower() in BLOCKED_FUNCTIONS:
                return f"The function {name.lower()}() is not allowed in the sandbox."
    return None
