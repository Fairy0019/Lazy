"""SQLite storage for practice attempts, answers and the wrong-answer book."""

from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from pathlib import Path

from .logging_setup import get_logger
from .storage import resolve_data_dir

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    bank_names TEXT NOT NULL DEFAULT '[]',
    total INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    duration_sec INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attempt_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    qkey TEXT NOT NULL,
    type TEXT NOT NULL,
    stem TEXT NOT NULL,
    options_json TEXT NOT NULL,
    answer_json TEXT NOT NULL,
    analysis TEXT NOT NULL DEFAULT '',
    user_answer_json TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    bank_name TEXT NOT NULL DEFAULT '',
    chapter TEXT NOT NULL DEFAULT '',
    material TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_items_attempt ON attempt_items(attempt_id);
CREATE INDEX IF NOT EXISTS idx_items_qkey ON attempt_items(qkey);
"""


def now_iso() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _decode_item(row: sqlite3.Row) -> dict:
    keys = row.keys()
    item = {
        "qkey": row["qkey"],
        "type": row["type"],
        "stem": row["stem"],
        "options": json.loads(row["options_json"]),
        "answer": json.loads(row["answer_json"]),
        "analysis": row["analysis"],
        "chapter": row["chapter"],
        "material": row["material"] if "material" in keys else "",
        "bank_name": row["bank_name"],
        "user_answer": json.loads(row["user_answer_json"]),
        "is_correct": bool(row["is_correct"]),
    }
    if "wrong_count" in keys:
        item["wrong_count"] = int(row["wrong_count"])
    return item


logger = get_logger(__name__)


class HistoryStore:
    """Local history database; one connection used by the GUI thread."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else resolve_data_dir() / "history.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)
        # Lightweight migration for history.db created before v0.8 (material).
        columns = {
            str(row["name"])
            for row in self.conn.execute("PRAGMA table_info(attempt_items)").fetchall()
        }
        if "material" not in columns:
            self.conn.execute(
                "ALTER TABLE attempt_items ADD COLUMN material TEXT NOT NULL DEFAULT ''"
            )
        self.conn.commit()

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception as exc:
            logger.warning("关闭历史数据库失败：%s", exc)

    def clear(self) -> None:
        """Remove all practice attempts, wrong-answer history and details."""

        with self.conn:
            self.conn.execute("DELETE FROM attempt_items")
            self.conn.execute("DELETE FROM attempts")
        logger.info("已清空客观题刷题历史与错题记录")

    def record_attempt(
        self,
        mode: str,
        bank_names: list[str],
        items: list[dict],
        started_at: str,
        finished_at: str,
        duration_sec: int,
    ) -> int:
        """Store an attempt and its graded items in one transaction."""

        total = len(items)
        correct = sum(1 for item in items if item.get("is_correct"))
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO attempts (started_at, finished_at, mode, bank_names, total, correct, duration_sec)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    started_at,
                    finished_at,
                    mode,
                    json.dumps(bank_names, ensure_ascii=False),
                    total,
                    correct,
                    max(0, int(duration_sec)),
                ),
            )
            attempt_id = int(cursor.lastrowid)
            rows = [
                (
                    attempt_id,
                    str(item.get("qkey") or ""),
                    str(item.get("type") or ""),
                    str(item.get("stem") or ""),
                    json.dumps(item.get("options") or [], ensure_ascii=False),
                    json.dumps(item.get("answer") or [], ensure_ascii=False),
                    str(item.get("analysis") or ""),
                    json.dumps(item.get("user_answer") or [], ensure_ascii=False),
                    1 if item.get("is_correct") else 0,
                    str(item.get("bank_name") or ""),
                    str(item.get("chapter") or ""),
                    str(item.get("material") or ""),
                )
                for item in items
            ]
            self.conn.executemany(
                "INSERT INTO attempt_items (attempt_id, qkey, type, stem, options_json, answer_json,"
                " analysis, user_answer_json, is_correct, bank_name, chapter, material)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return attempt_id

    def list_attempts(self, limit: int = 500) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM attempts ORDER BY id DESC LIMIT ?", (int(limit),)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_items(self, attempt_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM attempt_items WHERE attempt_id = ? ORDER BY id", (int(attempt_id),)
        ).fetchall()
        return [_decode_item(row) for row in rows]

    def wrong_questions(self, limit: int = 500) -> list[dict]:
        """Questions whose most recent answer was wrong (latest attempt wins)."""

        rows = self.conn.execute(
            """
            WITH ranked AS (
                SELECT *,
                       ROW_NUMBER() OVER (PARTITION BY qkey ORDER BY id DESC) AS rn
                FROM attempt_items
            ),
            latest AS (
                SELECT * FROM ranked WHERE rn = 1 AND is_correct = 0
            )
            SELECT l.*,
                   (SELECT COUNT(*) FROM attempt_items i
                    WHERE i.qkey = l.qkey AND i.is_correct = 0) AS wrong_count
            FROM latest l
            ORDER BY l.id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [_decode_item(row) for row in rows]

    def attempt_count(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()
        return int(row["n"]) if row else 0

    def overview(self) -> dict[str, int]:
        """Aggregate learning stats shown on the history page."""

        attempts = self.attempt_count()
        row = self.conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(is_correct), 0) AS correct FROM attempt_items"
        ).fetchone()
        total = int(row["total"]) if row else 0
        correct = int(row["correct"]) if row else 0
        wrong_row = self.conn.execute(
            """
            WITH ranked AS (
                SELECT is_correct, ROW_NUMBER() OVER (PARTITION BY qkey ORDER BY id DESC) AS rn
                FROM attempt_items
            )
            SELECT COUNT(*) AS n FROM ranked WHERE rn = 1 AND is_correct = 0
            """
        ).fetchone()
        wrong = int(wrong_row["n"]) if wrong_row else 0
        accuracy = round(correct / total * 100) if total else 0
        return {
            "attempts": attempts,
            "answered": total,
            "correct": correct,
            "accuracy": accuracy,
            "wrong": wrong,
        }

    def chapter_stats(self) -> list[dict]:
        """Latest-attempt accuracy grouped by bank + chapter (no auto-selection)."""

        rows = self.conn.execute(
            """
            WITH ranked AS (
                SELECT bank_name, chapter, is_correct,
                       ROW_NUMBER() OVER (PARTITION BY qkey ORDER BY id DESC) AS rn
                FROM attempt_items
            )
            SELECT bank_name, chapter,
                   COUNT(*) AS total,
                   COALESCE(SUM(is_correct), 0) AS correct
            FROM ranked
            WHERE rn = 1
            GROUP BY bank_name, chapter
            ORDER BY bank_name, chapter
            """
        ).fetchall()
        result: list[dict] = []
        for row in rows:
            total = int(row["total"] or 0)
            correct = int(row["correct"] or 0)
            result.append(
                {
                    "bank_name": str(row["bank_name"] or "—"),
                    "chapter": str(row["chapter"] or "未分章节"),
                    "total": total,
                    "correct": correct,
                    "accuracy": round(correct / total * 100) if total else 0,
                }
            )
        return result
