"""
Oracle stored procedure SQL parser.
Extracts: procedure/function definitions, source tables + columns read,
target tables + columns written, filter conditions, JOIN conditions,
and inter-procedure calls.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import sqlparse

# ---------------------------------------------------------------------------
# Table name cleansing
# ---------------------------------------------------------------------------
# Suffixes stripped from table names before display and graph building.
# Add or remove entries to match your naming conventions.
TABLE_SUFFIX_STRIP = [
    "_MST",
    "_TBL",
    "_STG",
    "_TMP",
    "_TEMP",
    "_HIST",
    "_ARC",
    "_ARCH",
    "_LKP",
    "_LK",
    "_REF",
    "_MAP",
    "_XREF",
    "_HDR",
    "_DTL",
    "_CFG",
    "_CONFIG",
]

def _cleanse_table_name(name: str) -> str:
    upper = name.upper()
    for suffix in TABLE_SUFFIX_STRIP:
        if upper.endswith(suffix):
            return name[: len(name) - len(suffix)]
    return name


# ---------------------------------------------------------------------------
# Oracle keywords / built-ins that must not be treated as table names
# ---------------------------------------------------------------------------
_SKIP = {
    "DUAL", "ROWNUM", "ROWID", "SYSDATE", "SYSTIMESTAMP", "NULL",
    "SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "DROP",
    "ALTER", "TRUNCATE", "COMMIT", "ROLLBACK", "BEGIN", "END",
    "IF", "THEN", "ELSE", "ELSIF", "LOOP", "WHILE", "FOR", "RETURN",
    "EXCEPTION", "WHEN", "OTHERS", "RAISE", "BULK", "COLLECT",
    "FORALL", "INTO", "VALUES", "SET", "FROM", "WHERE", "AND", "OR",
    "NOT", "IN", "EXISTS", "BETWEEN", "LIKE", "IS", "BY", "ON",
    "ORDER", "GROUP", "HAVING", "UNION", "INTERSECT", "MINUS", "ALL",
    "DISTINCT", "CASE", "OVER", "PARTITION", "USING", "MATCHED",
    "TABLE", "RECORD", "TYPE", "SUBTYPE", "CURSOR", "OPEN", "FETCH",
    "CLOSE", "OUT", "NOCOPY", "DEFAULT", "CONSTANT", "PRAGMA",
    "NUMBER", "VARCHAR", "VARCHAR2", "DATE", "TIMESTAMP", "CLOB", "BLOB",
    "INTEGER", "BOOLEAN", "CHAR", "FLOAT", "RAW", "LONG", "INTERVAL",
    "SYS_REFCURSOR", "REFCURSOR", "XMLTYPE", "PLS_INTEGER",
    "BINARY_INTEGER", "BINARY_FLOAT", "BINARY_DOUBLE", "NVARCHAR2",
    "DBMS_OUTPUT", "DBMS_STATS", "DBMS_UTILITY", "UTL_FILE",
    "DBMS_SCHEDULER", "DBMS_MVIEW", "SYS", "SYSTEM", "PUBLIC",
    "NVL", "NVL2", "DECODE", "COALESCE", "NULLIF", "GREATEST", "LEAST",
    "TRUNC", "ROUND", "MOD", "ABS", "SIGN", "POWER", "SQRT",
    "TO_DATE", "TO_CHAR", "TO_NUMBER", "TO_TIMESTAMP", "ADD_MONTHS",
    "MONTHS_BETWEEN", "TRIM", "LTRIM", "RTRIM", "SUBSTR", "INSTR",
    "LENGTH", "UPPER", "LOWER", "REPLACE", "TRANSLATE", "REGEXP_REPLACE",
    "SUM", "COUNT", "AVG", "MAX", "MIN", "STDDEV", "VARIANCE",
    "FIRST_VALUE", "LAST_VALUE", "LAG", "LEAD", "RANK", "DENSE_RANK",
    "ROW_NUMBER", "NTILE", "PERCENT_RANK", "CUME_DIST", "LISTAGG",
    "STATS_MODE", "RATIO_TO_REPORT", "WITHIN", "ROWS", "RANGE",
    "UNBOUNDED", "PRECEDING", "FOLLOWING", "CURRENT", "ROW",
    "CONNECT", "PRIOR", "LEVEL", "START", "NOCYCLE", "SIBLINGS",
    "NULLS", "FIRST", "LAST", "PIVOT", "UNPIVOT",
    "CAST", "CONVERT", "EXTRACT", "INTERVAL",
    "EXECUTE", "IMMEDIATE", "BULK", "PIPELINE", "PIPELINED",
}


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class TableRef:
    schema: Optional[str]
    table: str
    alias: Optional[str] = None

    @property
    def qualified(self) -> str:
        return f"{self.schema}.{self.table}" if self.schema else self.table


@dataclass
class DMLStatement:
    kind: str                           # INSERT | MERGE | UPDATE | CTAS | DELETE
    target: TableRef
    sources: list[TableRef] = field(default_factory=list)
    target_columns: list[str] = field(default_factory=list)
    source_expressions: list[str] = field(default_factory=list)
    # position-aligned column mappings [(target_col, source_expr), ...]
    column_mappings: list[tuple[str, str]] = field(default_factory=list)
    where_clauses: list[str] = field(default_factory=list)
    join_conditions: list[str] = field(default_factory=list)
    # columns referenced anywhere in the statement per source table alias
    cols_read: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class ProcedureDef:
    name: str
    schema: Optional[str]
    database: str
    file_path: str
    kind: str                           # PROCEDURE | FUNCTION
    statements: list[DMLStatement] = field(default_factory=list)
    proc_calls: list[str] = field(default_factory=list)  # fully-qualified names

    @property
    def full_name(self) -> str:
        parts = [self.database]
        if self.schema:
            parts.append(self.schema)
        parts.append(self.name)
        return ".".join(parts)


# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

_RE_PROC = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?(?P<kind>PROCEDURE|FUNCTION)\s+"
    r"(?:(?P<schema>\w+)\.)?(?P<name>\w+)\s*",
    re.IGNORECASE,
)

_RE_INSERT = re.compile(
    r"INSERT\s+(?:ALL\s+)?INTO\s+(?:(?P<schema>\w+)\.)?(?P<table>\w+)\s*"
    r"(?:\((?P<cols>[^)]+)\))?",
    re.IGNORECASE,
)

_RE_MERGE = re.compile(
    r"MERGE\s+INTO\s+(?:(?P<schema>\w+)\.)?(?P<table>\w+)\s+(?P<alias>\w+)?",
    re.IGNORECASE,
)

_RE_UPDATE = re.compile(
    r"\bUPDATE\s+(?:(?P<schema>\w+)\.)?(?P<table>\w+)\s+(?:(?P<alias>\w+)\s+)?SET\b",
    re.IGNORECASE,
)

_RE_DELETE = re.compile(
    r"\bDELETE\s+FROM\s+(?:(?P<db>\w+)\.)?(?:(?P<schema>\w+)\.)?(?P<table>\w+)",
    re.IGNORECASE,
)

_RE_FROM = re.compile(
    r"\bFROM\s+(?:(?P<db>\w+)\.)?(?:(?P<schema>\w+)\.)?(?P<table>\w+)(?:\s+(?P<alias>\w+))?",
    re.IGNORECASE,
)

_RE_JOIN = re.compile(
    r"\b(?:(?:INNER|LEFT|RIGHT|FULL|CROSS)(?:\s+OUTER)?\s+)?JOIN\s+"
    r"(?:\(.*?\)|(?:(?P<db>\w+)\.)?(?:(?P<schema>\w+)\.)?(?P<table>\w+))(?:\s+(?P<alias>\w+))?",
    re.IGNORECASE,
)

_RE_JOIN_ON = re.compile(
    r"\bJOIN\s+(?:\(.*?\)|(?:\w+\.)?(\w+))(?:\s+\w+)?\s+ON\s+(.+?)(?=\bJOIN\b|\bWHERE\b|\bGROUP\b|\bHAVING\b|\bORDER\b|\bWHEN\b|$)",
    re.IGNORECASE | re.DOTALL,
)

_RE_WHERE = re.compile(
    r"\bWHERE\b(.+?)(?=\bGROUP\b|\bHAVING\b|\bORDER\b|\bWHEN\b|\bJOIN\b|$)",
    re.IGNORECASE | re.DOTALL,
)

_RE_COL_REF = re.compile(r"\b(\w+)\.(\w+)\b")   # alias.column

_RE_PROC_CALL = re.compile(
    r"(?:^|\s)(?:(?P<db>\w+)\.)?(?:(?P<schema>\w+)\.)?(?P<name>\w+)\s*(?:;|\()",
    re.MULTILINE,
)

# SELECT list between SELECT ... FROM (simplified, single-level)
_RE_SELECT_LIST = re.compile(
    r"\bSELECT\b\s+(.*?)\s+\bFROM\b",
    re.IGNORECASE | re.DOTALL,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean(sql: str) -> str:
    """Strip comments and normalise whitespace."""
    cleaned = sqlparse.format(sql, strip_comments=True, strip_whitespace=True)
    # collapse runs of whitespace to single space (keep newlines for WHERE/JOIN detection)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    return cleaned


def _is_skippable(name: str) -> bool:
    return name.upper() in _SKIP or len(name) <= 1 or name.isdigit()


def _parse_table_ref(schema_group, table_group, alias_group=None, db_group=None) -> Optional[TableRef]:
    if not table_group:
        return None
    table = _cleanse_table_name(table_group.strip())
    if _is_skippable(table):
        return None
    schema = schema_group.strip() if schema_group else None
    if schema and _is_skippable(schema):
        schema = None
    db = db_group.strip() if db_group else None
    if db and _is_skippable(db):
        db = None
    # For 3-part names (db.schema.table), prefix the schema with db
    if db and schema:
        schema = f"{db}.{schema}"
    elif db and not schema:
        schema = db
    alias = alias_group.strip() if alias_group else None
    if alias and _is_skippable(alias):
        alias = None
    return TableRef(schema=schema, table=table, alias=alias)


def _extract_col_refs(text: str, alias: str) -> list[str]:
    """Return column names referenced as alias.column in text."""
    cols = []
    for m in _RE_COL_REF.finditer(text):
        if m.group(1).upper() == alias.upper() and not _is_skippable(m.group(2)):
            cols.append(m.group(2))
    return list(dict.fromkeys(cols))  # dedup, preserve order


def _split_select_exprs(select_text: str) -> list[str]:
    """Split a SELECT list by top-level commas (respecting parentheses)."""
    parts, depth, current = [], 0, []
    for ch in select_text:
        if ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return [p for p in parts if p]


def _clean_expr(expr: str) -> str:
    """Return a short, readable version of a SELECT expression."""
    # strip alias  (expr AS name  or  expr  name)
    expr = re.sub(r"\s+AS\s+\w+\s*$", "", expr, flags=re.IGNORECASE).strip()
    return expr


def _extract_where(sql: str) -> list[str]:
    clauses = []
    for m in _RE_WHERE.finditer(sql):
        text = m.group(1).strip()
        # split on AND / OR at the top level (rough)
        for part in re.split(r"\bAND\b|\bOR\b", text, flags=re.IGNORECASE):
            part = part.strip()
            if part:
                clauses.append(part)
    return clauses


def _extract_join_conditions(sql: str) -> list[str]:
    conditions = []
    for m in _RE_JOIN_ON.finditer(sql):
        cond = m.group(2).strip() if m.group(2) else ""
        if cond:
            conditions.append(cond)
    return conditions


def _resolve_alias(alias: str, sources: list[TableRef]) -> Optional[str]:
    """Map a table alias back to its qualified name."""
    for s in sources:
        if s.alias and s.alias.upper() == alias.upper():
            return s.qualified
        if s.table.upper() == alias.upper():
            return s.qualified
    return alias  # fall back to alias itself


# ---------------------------------------------------------------------------
# DML extractors
# ---------------------------------------------------------------------------

def _parse_insert(block: str) -> Optional[DMLStatement]:
    m = _RE_INSERT.search(block)
    if not m:
        return None
    target = _parse_table_ref(m.group("schema"), m.group("table"))
    if target is None:
        return None

    stmt = DMLStatement(kind="INSERT", target=target)

    # target columns
    cols_raw = m.group("cols")
    if cols_raw:
        stmt.target_columns = [c.strip() for c in cols_raw.split(",") if c.strip()]

    # source tables (FROM + JOINs)
    for fm in _RE_FROM.finditer(block):
        ref = _parse_table_ref(fm.group("schema"), fm.group("table"), fm.group("alias"), fm.group("db"))
        if ref:
            stmt.sources.append(ref)
    for jm in _RE_JOIN.finditer(block):
        ref = _parse_table_ref(jm.group("schema"), jm.group("table"), jm.group("alias"), jm.group("db"))
        if ref:
            stmt.sources.append(ref)

    # SELECT expressions
    sm = _RE_SELECT_LIST.search(block)
    if sm:
        stmt.source_expressions = _split_select_exprs(sm.group(1))
        if stmt.target_columns:
            stmt.column_mappings = list(zip(
                stmt.target_columns,
                [_clean_expr(e) for e in stmt.source_expressions],
            ))

    # columns read per source
    for src in stmt.sources:
        key = src.alias or src.table
        cols = _extract_col_refs(block, key)
        if cols:
            stmt.cols_read[src.qualified] = cols

    stmt.where_clauses = _extract_where(block)
    stmt.join_conditions = _extract_join_conditions(block)
    return stmt


def _parse_merge(block: str) -> Optional[DMLStatement]:
    m = _RE_MERGE.search(block)
    if not m:
        return None
    target = _parse_table_ref(m.group("schema"), m.group("table"))
    if target is None:
        return None

    stmt = DMLStatement(kind="MERGE", target=target)

    # USING subquery or table
    using_m = re.search(r"\bUSING\s+\((.+?)\)\s+\w+\s+ON\b", block, re.IGNORECASE | re.DOTALL)
    if using_m:
        subq = using_m.group(1)
        for fm in _RE_FROM.finditer(subq):
            ref = _parse_table_ref(fm.group("schema"), fm.group("table"), fm.group("alias"), fm.group("db"))
            if ref:
                stmt.sources.append(ref)
        for jm in _RE_JOIN.finditer(subq):
            ref = _parse_table_ref(jm.group("schema"), jm.group("table"), jm.group("alias"), jm.group("db"))
            if ref:
                stmt.sources.append(ref)
        # SELECT expressions inside subquery
        sm = _RE_SELECT_LIST.search(subq)
        if sm:
            stmt.source_expressions = _split_select_exprs(sm.group(1))

    # UPDATE SET columns
    update_m = re.search(
        r"WHEN\s+MATCHED\s+THEN\s+UPDATE\s+SET\s+(.+?)(?=WHEN|$)",
        block, re.IGNORECASE | re.DOTALL,
    )
    if update_m:
        for assign in update_m.group(1).split(","):
            parts = assign.split("=", 1)
            if len(parts) == 2:
                tgt_col = parts[0].strip().split(".")[-1]
                src_expr = _clean_expr(parts[1].strip())
                stmt.target_columns.append(tgt_col)
                stmt.column_mappings.append((tgt_col, src_expr))

    # INSERT columns
    ins_m = re.search(
        r"WHEN\s+NOT\s+MATCHED\s+THEN\s+INSERT\s*\(([^)]+)\)",
        block, re.IGNORECASE,
    )
    if ins_m:
        for col in ins_m.group(1).split(","):
            col = col.strip()
            if col and col not in stmt.target_columns:
                stmt.target_columns.append(col)

    for src in stmt.sources:
        key = src.alias or src.table
        cols = _extract_col_refs(block, key)
        if cols:
            stmt.cols_read[src.qualified] = cols

    # Only extract WHERE from inside the USING subquery, not the outer MERGE block
    if using_m:
        stmt.where_clauses = _extract_where(using_m.group(1))
        stmt.join_conditions = _extract_join_conditions(using_m.group(1))

    return stmt


def _parse_update(block: str) -> Optional[DMLStatement]:
    m = _RE_UPDATE.search(block)
    if not m:
        return None
    target = _parse_table_ref(m.group("schema"), m.group("table"))
    if target is None:
        return None

    stmt = DMLStatement(kind="UPDATE", target=target)

    set_m = re.search(r"\bSET\b(.+?)(?=\bWHERE\b|$)", block, re.IGNORECASE | re.DOTALL)
    if set_m:
        for assign in set_m.group(1).split(","):
            parts = assign.split("=", 1)
            if len(parts) == 2:
                tgt_col = parts[0].strip().split(".")[-1]
                src_expr = _clean_expr(parts[1].strip())
                stmt.target_columns.append(tgt_col)
                stmt.column_mappings.append((tgt_col, src_expr))

    stmt.where_clauses = _extract_where(block)
    return stmt


def _parse_delete(block: str) -> Optional[DMLStatement]:
    m = _RE_DELETE.search(block)
    if not m:
        return None
    target = _parse_table_ref(m.group("schema"), m.group("table"))
    if target is None:
        return None
    stmt = DMLStatement(kind="DELETE", target=target)
    stmt.where_clauses = _extract_where(block)
    return stmt


# ---------------------------------------------------------------------------
# Procedure-call extraction
# ---------------------------------------------------------------------------

def _extract_proc_calls(sql: str, known_objects: set[str]) -> list[str]:
    """
    Find bare procedure calls: schema.proc; or db.schema.proc; or proc(...);
    We only return names that look like identifiers (not SQL keywords / functions).
    """
    calls = []
    # Match word.word; or word.word.word; or word(  at line start
    pattern = re.compile(
        r"^\s*(?:(?P<a>\w+)\.)?(?:(?P<b>\w+)\.)?(?P<c>\w+)\s*(?:;|\()",
        re.MULTILINE,
    )
    for m in pattern.finditer(sql):
        c = m.group("c")
        b = m.group("b")
        a = m.group("a")
        if _is_skippable(c):
            continue
        parts = [p for p in [a, b, c] if p]
        full = ".".join(parts)
        if full not in calls:
            calls.append(full)
    return calls


# ---------------------------------------------------------------------------
# Top-level file parser
# ---------------------------------------------------------------------------

def parse_file(path: Path, database: str) -> Optional[ProcedureDef]:
    """Parse a single .sql file and return a ProcedureDef, or None on failure."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    sql = _clean(raw)

    # Determine the procedure/function definition
    pm = _RE_PROC.search(sql)
    if not pm:
        return None

    # Schema: either explicit in the CREATE statement or from the parent directory
    schema_from_sql = pm.group("schema")
    schema_from_dir = path.parent.name if path.parent.name != database else None
    schema = schema_from_sql or schema_from_dir

    proc = ProcedureDef(
        name=pm.group("name"),
        schema=schema,
        database=database,
        file_path=str(path),
        kind=pm.group("kind").upper(),
    )

    # Work on the body after the CREATE line
    body_start = pm.end()
    body = sql[body_start:]

    # Split into rough DML blocks by statement-ending semicolons
    # We look for INSERT / MERGE / UPDATE / DELETE keywords
    for block_m in re.finditer(
        r"(INSERT\b.+?|MERGE\b.+?|UPDATE\b.+?|DELETE\s+FROM\b.+?)(?=;|$)",
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        block = block_m.group(0).strip()
        stmt: Optional[DMLStatement] = None
        upper = block.upper().lstrip()
        if upper.startswith("INSERT"):
            stmt = _parse_insert(block)
        elif upper.startswith("MERGE"):
            stmt = _parse_merge(block)
        elif upper.startswith("UPDATE"):
            stmt = _parse_update(block)
        elif upper.startswith("DELETE"):
            stmt = _parse_delete(block)
        if stmt:
            proc.statements.append(stmt)

    # Detect inter-procedure calls: each semicolon-delimited statement that,
    # after stripping leading flow-control keywords, is exactly a qualified
    # identifier (optionally followed by parenthesised args).
    _PREAMBLE = re.compile(
        r"^(?:\s*\b(?:AS|IS|BEGIN|THEN|ELSE|ELSIF|LOOP|DO)\b\s*)*",
        re.IGNORECASE,
    )
    _CALL_STMT = re.compile(
        r"^(\w+(?:\.\w+){1,2})\s*(?:\([^)]*\))?\s*$",
    )
    _STMT_KW = re.compile(
        r"\b(?:INSERT|MERGE|UPDATE|DELETE|SELECT|EXECUTE|IF|FOR|WHILE|"
        r"RETURN|RAISE|COMMIT|ROLLBACK|OPEN|FETCH|CLOSE|DECLARE|"
        r"EXCEPTION|WHEN|DBMS_|UTL_|NULL|END)\b",
        re.IGNORECASE,
    )
    for segment in re.split(r";", body):
        segment = _PREAMBLE.sub("", segment).strip()
        if not segment:
            continue
        if _STMT_KW.search(segment):
            continue
        cm = _CALL_STMT.match(segment)
        if not cm:
            continue
        call_name = cm.group(1)
        parts = call_name.split(".")
        if any(_is_skippable(p) for p in parts):
            continue
        if call_name not in proc.proc_calls:
            proc.proc_calls.append(call_name)

    return proc


# ---------------------------------------------------------------------------
# Directory scanner
# ---------------------------------------------------------------------------

def scan_directory(base: Path) -> list[ProcedureDef]:
    """
    Walk base directory.  Each immediate subdirectory is a database.
    Within a database directory, further subdirectories are schemas.
    """
    results: list[ProcedureDef] = []
    for db_dir in sorted(base.iterdir()):
        if not db_dir.is_dir() or db_dir.name.startswith("."):
            continue
        database = db_dir.name
        for sql_file in sorted(db_dir.rglob("*.sql")):
            proc = parse_file(sql_file, database)
            if proc:
                results.append(proc)
    return results
