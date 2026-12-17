"""DuckDB storage layer for ImpactLens symbol dependency graph and test history."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Optional
import duckdb

VALID_SYMBOL_KINDS = ("module", "class", "function", "test")
VALID_EDGE_TYPES = ("import", "call", "inherit", "fixture", "dynamic_cov")
VALID_EDGE_SOURCES = ("static", "dynamic")


@dataclass(frozen=True)
class SymbolRecord:
    """Represents a code or test symbol in the dependency graph."""

    id: str
    file: str
    name: str
    kind: str
    start_line: int
    end_line: int
    body_hash: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class EdgeRecord:
    """Directed dependency edge (src_id depends on / covers dst_id)."""

    src_id: str
    dst_id: str
    edge_type: str
    source: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TestHistoryRecord:
    """Historical execution statistics for a test symbol."""

    test_id: str
    last_status: str
    fail_count: int
    avg_duration_ms: float
    last_run_sha: str

    def to_dict(self) -> dict:
        return asdict(self)


class GraphDB:
    """Manages DuckDB persistence for ImpactLens symbols, edges, and test history.

    All graph edges follow the uniform direction ``src_id -> dst_id`` meaning
    ``src_id`` depends on / imports / calls / inherits / uses fixture / dynamically
    executes ``dst_id``. Reverse-BFS walks incoming edges ``dst_id <- src_id``.
    """

    def __init__(self, repo_root: Path | str = ".", db_path: Path | str | None = None) -> None:
        self.repo_root = Path(repo_root).resolve()
        if db_path is None:
            self.db_path = self.repo_root / ".impactlens" / "graph.duckdb"
        else:
            self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        self._ensure_schema()

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = duckdb.connect(str(self.db_path))
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "GraphDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _ensure_schema(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS symbols (
                id TEXT PRIMARY KEY,
                file TEXT,
                name TEXT,
                kind TEXT,
                start_line INT,
                end_line INT,
                body_hash TEXT
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS edges (
                src_id TEXT,
                dst_id TEXT,
                edge_type TEXT,
                source TEXT,
                PRIMARY KEY (src_id, dst_id, edge_type)
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS test_history (
                test_id TEXT PRIMARY KEY,
                last_status TEXT,
                fail_count INT,
                avg_duration_ms DOUBLE,
                last_run_sha TEXT
            )
            """
        )

    def get_file_hashes(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT path, sha256 FROM files").fetchall()
        return {r[0]: r[1] for r in rows}

    def upsert_file(self, path: str, sha256: str) -> None:
        self.conn.execute(
            """
            INSERT INTO files (path, sha256) VALUES (?, ?)
            ON CONFLICT (path) DO UPDATE SET sha256 = EXCLUDED.sha256
            """,
            [path, sha256],
        )

    def delete_file_data(self, path: str) -> None:
        """Remove a deleted file and all symbols/edges tied exclusively to it."""
        sym_rows = self.conn.execute(
            "SELECT id FROM symbols WHERE file = ?", [path]
        ).fetchall()
        sym_ids = [r[0] for r in sym_rows]
        if sym_ids:
            placeholders = ",".join("?" for _ in sym_ids)
            self.conn.execute(
                f"DELETE FROM edges WHERE src_id IN ({placeholders}) OR dst_id IN ({placeholders})",
                sym_ids + sym_ids,
            )
            self.conn.execute(
                f"DELETE FROM test_history WHERE test_id IN ({placeholders})",
                sym_ids,
            )
        self.conn.execute("DELETE FROM symbols WHERE file = ?", [path])
        self.conn.execute("DELETE FROM files WHERE path = ?", [path])

    def replace_file_static_data(
        self,
        file_path: str,
        sha256: str,
        symbols: Iterable[SymbolRecord],
        static_edges: Iterable[EdgeRecord],
    ) -> None:
        """Atomically replace symbols and outgoing static edges for one file."""
        sym_list = list(symbols)
        edge_list = list(static_edges)

        existing_rows = self.conn.execute(
            "SELECT id FROM symbols WHERE file = ?", [file_path]
        ).fetchall()
        old_ids = [r[0] for r in existing_rows]
        new_ids = {s.id for s in sym_list}
        removed_ids = [sid for sid in old_ids if sid not in new_ids]

        self.conn.execute("BEGIN TRANSACTION")
        try:
            if old_ids:
                placeholders = ",".join("?" for _ in old_ids)
                self.conn.execute(
                    f"DELETE FROM edges WHERE source = 'static' AND src_id IN ({placeholders})",
                    old_ids,
                )
            if removed_ids:
                placeholders = ",".join("?" for _ in removed_ids)
                self.conn.execute(
                    f"DELETE FROM edges WHERE dst_id IN ({placeholders}) OR src_id IN ({placeholders})",
                    removed_ids + removed_ids,
                )
            self.conn.execute("DELETE FROM symbols WHERE file = ?", [file_path])

            if sym_list:
                self.conn.executemany(
                    """
                    INSERT INTO symbols (id, file, name, kind, start_line, end_line, body_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            s.id,
                            s.file,
                            s.name,
                            s.kind,
                            s.start_line,
                            s.end_line,
                            s.body_hash,
                        )
                        for s in sym_list
                    ],
                )

            if edge_list:
                deduped = {(e.src_id, e.dst_id, e.edge_type): e for e in edge_list}
                self.conn.executemany(
                    """
                    INSERT INTO edges (src_id, dst_id, edge_type, source)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (src_id, dst_id, edge_type) DO UPDATE SET source = EXCLUDED.source
                    """,
                    [(e.src_id, e.dst_id, e.edge_type, e.source) for e in deduped.values()],
                )

            self.conn.execute(
                """
                INSERT INTO files (path, sha256) VALUES (?, ?)
                ON CONFLICT (path) DO UPDATE SET sha256 = EXCLUDED.sha256
                """,
                [file_path, sha256],
            )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def upsert_edges(self, edges: Iterable[EdgeRecord]) -> int:
        edge_list = list({(e.src_id, e.dst_id, e.edge_type): e for e in edges}.values())
        if not edge_list:
            return 0
        self.conn.executemany(
            """
            INSERT INTO edges (src_id, dst_id, edge_type, source)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (src_id, dst_id, edge_type) DO UPDATE SET source = EXCLUDED.source
            """,
            [(e.src_id, e.dst_id, e.edge_type, e.source) for e in edge_list],
        )
        return len(edge_list)

    def replace_dynamic_cov_edges(self, edges: Iterable[EdgeRecord]) -> int:
        edge_list = list(
            {
                (e.src_id, e.dst_id, e.edge_type): e
                for e in edges
                if e.edge_type == "dynamic_cov"
            }.values()
        )
        self.conn.execute("BEGIN TRANSACTION")
        try:
            self.conn.execute(
                "DELETE FROM edges WHERE edge_type = 'dynamic_cov' AND source = 'dynamic'"
            )
            if edge_list:
                self.conn.executemany(
                    """
                    INSERT INTO edges (src_id, dst_id, edge_type, source)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (src_id, dst_id, edge_type) DO UPDATE SET source = EXCLUDED.source
                    """,
                    [(e.src_id, e.dst_id, e.edge_type, e.source) for e in edge_list],
                )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        return len(edge_list)

    def get_symbols(
        self, file: str | None = None, kind: str | None = None
    ) -> list[SymbolRecord]:
        clauses: list[str] = []
        params: list[str] = []
        if file is not None:
            clauses.append("file = ?")
            params.append(file)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT id, file, name, kind, start_line, end_line, body_hash FROM symbols {where} ORDER BY file, start_line",
            params,
        ).fetchall()
        return [SymbolRecord(*r) for r in rows]

    def get_symbol(self, symbol_id: str) -> SymbolRecord | None:
        row = self.conn.execute(
            "SELECT id, file, name, kind, start_line, end_line, body_hash FROM symbols WHERE id = ?",
            [symbol_id],
        ).fetchone()
        return SymbolRecord(*row) if row else None

    def get_symbols_by_ids(self, symbol_ids: Iterable[str]) -> dict[str, SymbolRecord]:
        ids = list(dict.fromkeys(symbol_ids))
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = self.conn.execute(
            f"SELECT id, file, name, kind, start_line, end_line, body_hash FROM symbols WHERE id IN ({placeholders})",
            ids,
        ).fetchall()
        return {r[0]: SymbolRecord(*r) for r in rows}

    def get_symbols_by_name(self, name: str) -> list[SymbolRecord]:
        rows = self.conn.execute(
            "SELECT id, file, name, kind, start_line, end_line, body_hash FROM symbols WHERE name = ?",
            [name],
        ).fetchall()
        return [SymbolRecord(*r) for r in rows]

    def get_all_tests(self) -> list[SymbolRecord]:
        return self.get_symbols(kind="test")

    def get_all_edges(self) -> list[EdgeRecord]:
        rows = self.conn.execute(
            "SELECT src_id, dst_id, edge_type, source FROM edges ORDER BY src_id, dst_id, edge_type"
        ).fetchall()
        return [EdgeRecord(*r) for r in rows]

    def get_incoming_edges(
        self, dst_ids: Iterable[str], edge_types: Iterable[str] | None = None
    ) -> list[EdgeRecord]:
        ids = list(dict.fromkeys(dst_ids))
        if not ids:
            return []
        dst_placeholders = ",".join("?" for _ in ids)
        params: list[str] = list(ids)
        type_clause = ""
        if edge_types is not None:
            tlist = list(edge_types)
            if not tlist:
                return []
            type_placeholders = ",".join("?" for _ in tlist)
            type_clause = f" AND edge_type IN ({type_placeholders})"
            params.extend(tlist)
        rows = self.conn.execute(
            f"""
            SELECT src_id, dst_id, edge_type, source
            FROM edges
            WHERE dst_id IN ({dst_placeholders}){type_clause}
            ORDER BY src_id, dst_id, edge_type
            """,
            params,
        ).fetchall()
        return [EdgeRecord(*r) for r in rows]

    def get_outgoing_edges(
        self, src_ids: Iterable[str], edge_types: Iterable[str] | None = None
    ) -> list[EdgeRecord]:
        ids = list(dict.fromkeys(src_ids))
        if not ids:
            return []
        src_placeholders = ",".join("?" for _ in ids)
        params: list[str] = list(ids)
        type_clause = ""
        if edge_types is not None:
            tlist = list(edge_types)
            if not tlist:
                return []
            type_placeholders = ",".join("?" for _ in tlist)
            type_clause = f" AND edge_type IN ({type_placeholders})"
            params.extend(tlist)
        rows = self.conn.execute(
            f"""
            SELECT src_id, dst_id, edge_type, source
            FROM edges
            WHERE src_id IN ({src_placeholders}){type_clause}
            ORDER BY src_id, dst_id, edge_type
            """,
            params,
        ).fetchall()
        return [EdgeRecord(*r) for r in rows]

    def get_fixture_sharing_counts(self) -> dict[str, int]:
        """Return for each test_id the total sharing degree of fixtures it depends on."""
        rows = self.conn.execute(
            """
            WITH fixture_users AS (
                SELECT dst_id AS fixture_id, COUNT(DISTINCT src_id) AS user_count
                FROM edges
                WHERE edge_type = 'fixture'
                GROUP BY dst_id
            )
            SELECT e.src_id AS test_id, COALESCE(SUM(fu.user_count), 0) AS shared_score
            FROM edges e
            JOIN fixture_users fu ON e.dst_id = fu.fixture_id
            WHERE e.edge_type = 'fixture'
            GROUP BY e.src_id
            """
        ).fetchall()
        return {r[0]: int(r[1]) for r in rows}

    def get_test_history(self) -> dict[str, TestHistoryRecord]:
        rows = self.conn.execute(
            "SELECT test_id, last_status, fail_count, avg_duration_ms, last_run_sha FROM test_history"
        ).fetchall()
        return {r[0]: TestHistoryRecord(*r) for r in rows}

    def record_test_result(
        self,
        test_id: str,
        status: str,
        duration_ms: float,
        run_sha: str,
    ) -> None:
        existing = self.conn.execute(
            "SELECT fail_count, avg_duration_ms FROM test_history WHERE test_id = ?",
            [test_id],
        ).fetchone()
        if existing:
            prev_fails, prev_avg = existing
            new_fails = int(prev_fails or 0) + (1 if status == "failed" else 0)
            if prev_avg and prev_avg > 0:
                new_avg = round(0.7 * float(prev_avg) + 0.3 * float(duration_ms), 3)
            else:
                new_avg = round(float(duration_ms), 3)
        else:
            new_fails = 1 if status == "failed" else 0
            new_avg = round(float(duration_ms), 3)

        self.conn.execute(
            """
            INSERT INTO test_history (test_id, last_status, fail_count, avg_duration_ms, last_run_sha)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (test_id) DO UPDATE SET
                last_status = EXCLUDED.last_status,
                fail_count = EXCLUDED.fail_count,
                avg_duration_ms = EXCLUDED.avg_duration_ms,
                last_run_sha = EXCLUDED.last_run_sha
            """,
            [test_id, status, new_fails, new_avg, run_sha],
        )

    def get_summary_stats(self) -> dict[str, int]:
        files_count = self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        symbols_by_kind = self.conn.execute(
            "SELECT kind, COUNT(*) FROM symbols GROUP BY kind"
        ).fetchall()
        edges_by_type = self.conn.execute(
            "SELECT edge_type, COUNT(*) FROM edges GROUP BY edge_type"
        ).fetchall()
        history_count = self.conn.execute("SELECT COUNT(*) FROM test_history").fetchone()[0]
        return {
            "files": int(files_count),
            "symbols_total": sum(int(c) for _, c in symbols_by_kind),
            "symbols_by_kind": {k: int(c) for k, c in symbols_by_kind},
            "edges_total": sum(int(c) for _, c in edges_by_type),
            "edges_by_type": {t: int(c) for t, c in edges_by_type},
            "test_history": int(history_count),
        }
