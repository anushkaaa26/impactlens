"""FastAPI control-plane server exposing ImpactLens graph, selection, and benchmark endpoints."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from impactlens import __version__
from impactlens.db import GraphDB
from impactlens.generator import find_uncovered_changed_functions
from impactlens.selector import select_tests

app = FastAPI(
    title="ImpactLens Control Plane API",
    version=__version__,
    description="Deterministic change-impact test selection and verification API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _default_repo_root() -> Path:
    env_repo = os.environ.get("IMPACTLENS_REPO", ".")
    return Path(env_repo).resolve()


def _load_benchmark_payload(repo_name: str | None = None) -> dict[str, Any]:
    root = _default_repo_root()
    results_dir = root / "benchmark" / "results"
    sample_file = root / "web" / "public" / "data" / "sample_benchmark.json"

    real_tearsheets: list[dict[str, Any]] = []
    if results_dir.is_dir():
        for jf in sorted(results_dir.glob("*.json")):
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
                data.setdefault("filename", jf.name)
                real_tearsheets.append(data)
            except Exception:
                continue

    sample_data: dict[str, Any] = {}
    if sample_file.is_file():
        try:
            sample_data = json.loads(sample_file.read_text(encoding="utf-8"))
        except Exception:
            sample_data = {}

    if real_tearsheets:
        for item in real_tearsheets:
            if repo_name is None or item.get("repo_name") == repo_name:
                return {
                    "source": "live_benchmark",
                    "is_sample": bool(item.get("is_sample", False)),
                    "active_repo": item.get("repo_name", "impactlens"),
                    "tearsheet": item,
                    "available_real_runs": real_tearsheets,
                    "sample_repos": list((sample_data.get("repos") or {}).keys()),
                }

    if repo_name and sample_data.get("repos") and repo_name in sample_data["repos"]:
        return {
            "source": "sample_tearsheet",
            "is_sample": True,
            "active_repo": repo_name,
            "repo_data": sample_data["repos"][repo_name],
            "available_real_runs": real_tearsheets,
        }

    if sample_data:
        return {
            "source": "sample_tearsheet",
            "is_sample": True,
            "sample": sample_data,
        }

    return {
        "source": "empty",
        "is_sample": True,
        "message": "No benchmark tearsheets generated yet.",
    }


@app.get("/health")
def health(repo: str | None = Query(default=None)) -> dict[str, Any]:
    root = Path(repo).resolve() if repo else _default_repo_root()
    db_file = root / ".impactlens" / "graph.duckdb"
    stats: dict[str, Any] = {}
    if db_file.is_file():
        with GraphDB(root, db_file) as db:
            stats = db.get_summary_stats()
    return {
        "status": "ok",
        "service": "impactlens",
        "version": __version__,
        "repo_root": str(root),
        "indexed": db_file.is_file(),
        "stats": stats,
    }


@app.get("/graph")
def get_graph(
    repo: str | None = Query(default=None),
    limit_edges: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    root = Path(repo).resolve() if repo else _default_repo_root()
    db_file = root / ".impactlens" / "graph.duckdb"
    if not db_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"DuckDB graph not found at {db_file}. Run `impactlens index` first.",
        )

    with GraphDB(root, db_file) as db:
        symbols = db.get_symbols()
        edges = db.get_all_edges()[:limit_edges]
        stats = db.get_summary_stats()
        history = db.get_test_history()

    nodes = []
    for s in symbols:
        h = history.get(s.id)
        nodes.append(
            {
                "id": s.id,
                "label": f"{s.name}()" if s.kind == "function" else s.name,
                "file": s.file,
                "kind": s.kind,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "fail_count": h.fail_count if h else 0,
                "avg_duration_ms": h.avg_duration_ms if h else 0.0,
            }
        )

    return {
        "repo_root": str(root),
        "stats": stats,
        "nodes": nodes,
        "edges": [e.to_dict() for e in edges],
    }


@app.get("/benchmark")
def get_benchmark(repo: str | None = Query(default=None)) -> dict[str, Any]:
    return _load_benchmark_payload(repo_name=repo)


@app.get("/select")
def get_select(
    base: str = Query(default="HEAD~1"),
    head: str = Query(default="HEAD"),
    repo: str | None = Query(default=None),
    static_only: bool = Query(default=False),
    include_risk_sample: bool = Query(default=True),
) -> dict[str, Any]:
    root = Path(repo).resolve() if repo else _default_repo_root()
    db_file = root / ".impactlens" / "graph.duckdb"
    if not db_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"DuckDB graph not found at {db_file}. Run `impactlens index` first.",
        )
    try:
        with GraphDB(root, db_file) as db:
            report = select_tests(
                repo_root=root,
                base=base,
                head=head,
                db=db,
                use_dynamic=not static_only,
                include_risk_sample=include_risk_sample,
            )
            uncovered = find_uncovered_changed_functions(
                repo_root=root,
                base=base,
                head=head,
                db=db,
            )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    payload = report.to_dict()
    payload["uncovered_functions"] = [u.to_dict() for u in uncovered]
    payload["is_sample"] = False
    return payload
