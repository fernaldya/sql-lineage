"""Flask app serving the SQL lineage explorer."""
from __future__ import annotations

import json
from pathlib import Path

from flask import Flask, jsonify, render_template

from parser import ProcedureDef, DMLStatement, scan_directory

BASE_DIR = Path(__file__).parent
SQL_DIR = BASE_DIR  # the 4 database folders live alongside this file

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

# Node colours
_COLOURS = {
    "db_dsb": "#4A90E2",
    "db_dwh": "#7B68EE",
    "db_ops": "#E8903A",
    "db_rpt": "#50C878",
    "db_other": "#9B9B9B",
    "proc": None,      # resolved per-node
    "table_read": "#27AE60",
    "table_written": "#E74C3C",
    "table_both": "#F39C12",
    "table_external": "#95A5A6",
}

_DB_COLOURS = {
    "dsb": "#4A90E2",
    "dwh": "#7B68EE",
    "ops": "#E8903A",
    "rpt": "#50C878",
}


def _table_node_id(schema: str | None, table: str, database: str | None = None) -> str:
    parts = []
    if database:
        parts.append(database)
    if schema:
        parts.append(schema)
    parts.append(table)
    return "::".join(parts)


def _proc_node_id(proc: ProcedureDef) -> str:
    return proc.full_name


def build_graph(procs: list[ProcedureDef], filter_db: str | None = None) -> dict:
    """
    Build a vis.js-compatible nodes/edges dict.
    If filter_db is given, show only that database's procedures but still
    include referenced tables from other databases.
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = {}
    edge_set: set[tuple] = set()
    edges_list: list[dict] = []

    # Track which tables are read vs. written to colour them
    table_reads: set[str] = set()
    table_writes: set[str] = set()

    def add_edge(frm: str, to: str, label: str, extra: dict | None = None):
        key = (frm, to, label)
        if key in edge_set:
            return
        edge_set.add(key)
        e = {"from": frm, "to": to, "label": label, **(extra or {})}
        edges_list.append(e)

    def ensure_proc_node(proc: ProcedureDef):
        nid = _proc_node_id(proc)
        if nid not in nodes:
            db_colour = _DB_COLOURS.get(proc.database, "#9B9B9B")
            label = f"{proc.schema + '.' if proc.schema else ''}{proc.name}"
            nodes[nid] = {
                "id": nid,
                "label": label,
                "title": f"<b>{nid}</b><br>{proc.kind}<br>{proc.file_path}",
                "group": f"proc_{proc.database}",
                "shape": "box",
                "color": {"background": db_colour, "border": db_colour},
                "font": {"color": "#ffffff"},
                "database": proc.database,
                "schema": proc.schema,
                "kind": proc.kind,
                "file": proc.file_path,
            }
        return nid

    def ensure_table_node(ref_schema: str | None, ref_table: str,
                          owning_db: str | None = None) -> str:
        nid = _table_node_id(ref_schema, ref_table, owning_db)
        if nid not in nodes:
            label = f"{ref_schema + '.' if ref_schema else ''}{ref_table}"
            if owning_db:
                label = f"[{owning_db}]\n{label}"
            nodes[nid] = {
                "id": nid,
                "label": label,
                "title": nid,
                "shape": "cylinder",
                "group": "table",
                "color": {"background": "#95A5A6", "border": "#7F8C8D"},
                "database": owning_db,
                "schema": ref_schema,
                "table": ref_table,
            }
        return nid

    # Pass 1: collect all procedure nodes and table relationships
    for proc in procs:
        if filter_db and proc.database != filter_db:
            continue
        proc_nid = ensure_proc_node(proc)

        for stmt in proc.statements:
            tgt = stmt.target
            tgt_nid = ensure_table_node(tgt.schema, tgt.table)
            table_writes.add(tgt_nid)

            # Build tooltip for the write edge
            col_info = ""
            if stmt.column_mappings:
                rows = "".join(
                    f"<tr><td><b>{tc}</b></td><td>←</td><td>{se}</td></tr>"
                    for tc, se in stmt.column_mappings
                )
                col_info = f"<table>{rows}</table>"
            elif stmt.target_columns:
                col_info = ", ".join(stmt.target_columns)

            filter_info = ""
            if stmt.where_clauses:
                filter_info = "<br><b>Filters:</b><br>" + "<br>".join(stmt.where_clauses)

            edge_title = (
                f"<b>{stmt.kind}</b><br>{col_info}{filter_info}"
                if (col_info or filter_info)
                else stmt.kind
            )

            add_edge(proc_nid, tgt_nid, stmt.kind, {
                "arrows": "to",
                "dashes": False,
                "title": edge_title,
                "columns": stmt.column_mappings,
                "filters": stmt.where_clauses,
            })

            for src in stmt.sources:
                # Try to resolve the owning database: if schema matches a known DB, use it
                # Otherwise keep None (external)
                src_nid = ensure_table_node(src.schema, src.table)
                table_reads.add(src_nid)

                # Per-source column info
                src_cols = stmt.cols_read.get(src.qualified, [])
                join_conds = stmt.join_conditions

                src_title = f"<b>reads from {src.qualified}</b>"
                if src_cols:
                    src_title += "<br>Columns: " + ", ".join(src_cols)
                if join_conds:
                    src_title += "<br>JOINs: " + " | ".join(join_conds)

                add_edge(src_nid, proc_nid, "reads", {
                    "arrows": "to",
                    "dashes": True,
                    "title": src_title,
                    "columns": src_cols,
                })

        # Inter-procedure calls
        for call in proc.proc_calls:
            # Try to find the called proc in our list
            called = next(
                (p for p in procs if
                 p.full_name == call or p.name == call.split(".")[-1]),
                None,
            )
            if called:
                called_nid = ensure_proc_node(called)
                add_edge(proc_nid, called_nid, "calls", {
                    "arrows": "to",
                    "dashes": False,
                    "color": {"color": "#8E44AD"},
                    "title": f"calls {called_nid}",
                })

    # Pass 2: colour table nodes by read/write status
    for nid, node in nodes.items():
        if node.get("group") != "table":
            continue
        is_read = nid in table_reads
        is_written = nid in table_writes
        if is_read and is_written:
            colour = "#F39C12"   # both
        elif is_written:
            colour = "#E74C3C"   # target only
        elif is_read:
            colour = "#27AE60"   # source only
        else:
            colour = "#95A5A6"   # unknown
        node["color"] = {"background": colour, "border": colour}
        node["font"] = {"color": "#ffffff"}

    return {"nodes": list(nodes.values()), "edges": edges_list}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

_procs: list[ProcedureDef] = []
_databases: list[str] = []


def _load():
    global _procs, _databases
    _procs = scan_directory(SQL_DIR)
    _databases = sorted({p.database for p in _procs})


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/databases")
def api_databases():
    return jsonify(_databases)


@app.route("/api/graph")
def api_graph_all():
    return jsonify(build_graph(_procs))


@app.route("/api/graph/<database>")
def api_graph_db(database: str):
    return jsonify(build_graph(_procs, filter_db=database))


@app.route("/api/procedures")
def api_procedures():
    out = []
    for p in _procs:
        out.append({
            "full_name": p.full_name,
            "name": p.name,
            "schema": p.schema,
            "database": p.database,
            "kind": p.kind,
            "file": p.file_path,
            "statements": [
                {
                    "kind": s.kind,
                    "target": s.target.qualified,
                    "sources": [src.qualified for src in s.sources],
                    "target_columns": s.target_columns,
                    "column_mappings": s.column_mappings,
                    "where_clauses": s.where_clauses,
                    "join_conditions": s.join_conditions,
                    "cols_read": s.cols_read,
                }
                for s in p.statements
            ],
            "proc_calls": p.proc_calls,
        })
    return jsonify(out)


if __name__ == "__main__":
    _load()
    print(f"Loaded {len(_procs)} procedures across databases: {_databases}")
    app.run(debug=True, port=5050)
