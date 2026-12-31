"""Subjective / reference-card deck: spaced review scheduling + SQLite store.

Cards are identified by :func:`lazyquiz.schema.question_key` (normalized
chapter + stem), so editing a reference answer or its points never resets the
learner's progress.  Ratings follow the product decisions:

* ``unknown`` (不会) and ``fuzzy`` (模糊) put the card in the separate
  "待巩固" deck and clear its scheduled due date;
* ``mastered`` (掌握) removes it from "待巩固" and schedules the next revisit
  using configurable day intervals (default 1 → 3 → 7 → 15 → 30 days).
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
import re
import sqlite3
from pathlib import Path

from .i18n import tr
from .logging_setup import get_logger
from .schema import REFERENCE_TYPES, TYPE_LABELS, question_key
from .storage import resolve_data_dir

logger = get_logger(__name__)

DEFAULT_INTERVALS: tuple[int, ...] = (1, 3, 7, 15, 30)
RATING_LABELS: dict[str, str] = {
    "unknown": "不会",
    "fuzzy": "模糊",
    "mastered": "掌握",
}
RATING_ORDER: tuple[str, ...] = ("unknown", "fuzzy", "mastered")

# Deck scopes used by the subjective page.
SCOPE_ALL = "all"
SCOPE_NEEDS_WORK = "needs_work"
SCOPE_DUE = "due"
SCOPE_SCHEDULED = "scheduled"
SCOPE_NEW = "new"

# Per-card status keys.
STATUS_NEW = "new"
STATUS_NEEDS_WORK = "needs_work"
STATUS_DUE = "due"
STATUS_SCHEDULED = "scheduled"
STATUS_LABELS = {
    STATUS_NEW: "新卡",
    STATUS_NEEDS_WORK: "待巩固",
    STATUS_DUE: "待复习",
    STATUS_SCHEDULED: "已掌握",
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reference_cards (
    qkey TEXT PRIMARY KEY,
    needs_work INTEGER NOT NULL DEFAULT 0,
    stage INTEGER NOT NULL DEFAULT 0,
    due_at TEXT,
    last_rating TEXT NOT NULL DEFAULT '',
    last_reviewed_at TEXT,
    review_count INTEGER NOT NULL DEFAULT 0,
    qtype TEXT NOT NULL DEFAULT 'subjective',
    category TEXT NOT NULL DEFAULT '',
    stem TEXT NOT NULL DEFAULT '',
    chapter TEXT NOT NULL DEFAULT '',
    bank_name TEXT NOT NULL DEFAULT '',
    reference_answer TEXT NOT NULL DEFAULT '',
    answer_points_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS reference_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    qkey TEXT NOT NULL,
    rating TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT NOT NULL,
    stage_after INTEGER NOT NULL DEFAULT 0,
    due_after TEXT
);
CREATE INDEX IF NOT EXISTS idx_reference_reviews_qkey
    ON reference_reviews(qkey);
"""


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def normalize_intervals(value: object) -> list[int]:
    """Parse ``"1,3,7,15,30"`` (or a list) into positive day intervals.

    Invalid or empty input falls back to :data:`DEFAULT_INTERVALS`; values are
    capped at 365 days and at most 10 intervals.
    """

    pieces: list[str] = []
    if isinstance(value, str):
        pieces = re.split(r"[,，;；\s]+", value.strip())
    elif isinstance(value, (list, tuple)):
        pieces = [str(item).strip() for item in value]
    result: list[int] = []
    for piece in pieces:
        if not piece:
            continue
        try:
            days = int(piece)
        except (TypeError, ValueError):
            continue
        if 1 <= days <= 365 and days not in result:
            result.append(days)
        if len(result) >= 10:
            break
    return result or list(DEFAULT_INTERVALS)


def format_intervals(intervals: object) -> str:
    return ", ".join(str(day) for day in normalize_intervals(intervals))


def default_progress(qkey: str = "") -> dict:
    return {
        "qkey": qkey,
        "needs_work": False,
        "stage": 0,
        "due_at": None,
        "last_rating": "",
        "last_reviewed_at": None,
        "review_count": 0,
    }


def _iso(moment: _dt.datetime) -> str:
    return moment.isoformat(timespec="seconds")


def parse_due(value: str | None) -> _dt.datetime | None:
    if not value:
        return None
    try:
        return _dt.datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def rate_progress(
    progress: dict | None,
    rating: str,
    *,
    intervals: object = DEFAULT_INTERVALS,
    now: _dt.datetime | None = None,
) -> dict:
    """Return updated progress fields after one self-rating (pure function)."""

    if rating not in RATING_LABELS:
        raise ValueError(tr('未知自评：{0!r}', rating))
    moment = now or _dt.datetime.now()
    previous = dict(progress or {})
    stage_before = int(previous.get("stage") or 0)
    review_count = int(previous.get("review_count") or 0) + 1
    if rating in ("unknown", "fuzzy"):
        needs_work = True
        stage = 0
        due_at = None
    else:
        days = normalize_intervals(intervals)
        needs_work = False
        stage = min(stage_before + 1, len(days))
        due_at = _iso(moment + _dt.timedelta(days=days[stage - 1]))
    return {
        "needs_work": needs_work,
        "stage": stage,
        "due_at": due_at,
        "last_rating": rating,
        "last_reviewed_at": _iso(moment),
        "review_count": review_count,
    }


def _progress_from_record(record: dict | None) -> dict:
    progress = default_progress(str((record or {}).get("qkey") or ""))
    if record:
        for key in progress:
            if key in record and key != "qkey":
                progress[key] = record[key]
        progress["needs_work"] = bool(record.get("needs_work"))
        progress["review_count"] = int(record.get("review_count") or 0)
        progress["stage"] = int(record.get("stage") or 0)
    return progress


def card_status(
    progress: dict | None,
    *,
    now: _dt.datetime | None = None,
    cram: bool = False,
) -> str:
    """Return ``new`` / ``needs_work`` / ``due`` / ``scheduled``."""

    data = _progress_from_record(progress)
    if data["needs_work"]:
        return STATUS_NEEDS_WORK
    if data["review_count"] <= 0:
        return STATUS_NEW
    due = parse_due(data.get("due_at"))
    if not cram and due is not None and due <= (now or _dt.datetime.now()):
        return STATUS_DUE
    return STATUS_SCHEDULED


def is_due(
    progress: dict | None,
    *,
    now: _dt.datetime | None = None,
    cram: bool = False,
) -> bool:
    """True when the scheduled revisit date is reached (needs-work cards excluded)."""

    if cram:
        return False
    return card_status(progress, now=now, cram=False) == STATUS_DUE


def due_display(progress: dict | None, *, cram: bool = False) -> str:
    """Short human-friendly due text for lists and cards."""

    data = _progress_from_record(progress)
    if data["needs_work"]:
        return tr('待巩固（无固定日期）')
    due = parse_due(data.get("due_at"))
    if due is None:
        return "—"
    text = due.strftime("%Y-%m-%d")
    if cram:
        text += tr('（冲刺忽略）')
    return text


# ---------------------------------------------------------------------------
# SQLite store
# ---------------------------------------------------------------------------


class SubjectiveDeck:
    """Persistent deck progress stored next to the practice history database."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else resolve_data_dir() / "history.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception as exc:
            logger.warning("关闭主观题卡片数据库失败：%s", exc)

    def clear(self) -> None:
        """Remove all reference-card progress snapshots and review history."""

        with self.conn:
            self.conn.execute("DELETE FROM reference_reviews")
            self.conn.execute("DELETE FROM reference_cards")
        logger.info("已清空主观题卡片学习进度")

    def get(self, qkey: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM reference_cards WHERE qkey = ?", (str(qkey),)
        ).fetchone()
        return dict(row) if row else None

    def all_progress(self) -> dict[str, dict]:
        rows = self.conn.execute("SELECT * FROM reference_cards").fetchall()
        result: dict[str, dict] = {}
        for row in rows:
            item = dict(row)
            item["answer_points"] = _decode_points(row["answer_points_json"])
            result[str(row["qkey"])] = item
        return result

    def count_needs_work(self) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM reference_cards WHERE needs_work = 1"
        ).fetchone()
        return int(row["n"]) if row else 0

    def reviews(self, qkey: str | None = None) -> list[dict]:
        if qkey is None:
            rows = self.conn.execute(
                "SELECT * FROM reference_reviews ORDER BY id DESC"
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM reference_reviews WHERE qkey = ? ORDER BY id DESC",
                (str(qkey),),
            ).fetchall()
        return [dict(row) for row in rows]

    def rate(
        self,
        question: dict,
        rating: str,
        *,
        mode: str = "",
        intervals: object = DEFAULT_INTERVALS,
        now: _dt.datetime | None = None,
    ) -> dict:
        """Record a self-rating, update progress + snapshot, return the progress row."""

        qkey = str(question.get("qkey") or question_key(question))
        previous = self.get(qkey)
        updated = rate_progress(previous, rating, intervals=intervals, now=now)
        qtype = str(question.get("type") or "subjective")
        points = []
        for point in question.get("answer_points") or []:
            if isinstance(point, dict):
                points.append(
                    {
                        "text": str(point.get("text", "")),
                        "keywords": [str(k) for k in point.get("keywords", []) if str(k).strip()],
                    }
                )
        snapshot = {
            "qkey": qkey,
            "qtype": qtype,
            "category": str(question.get("category") or ""),
            "stem": str(question.get("stem") or ""),
            "chapter": str(question.get("chapter") or ""),
            "bank_name": str(question.get("bank_name") or ""),
            "reference_answer": str(question.get("reference_answer") or ""),
            "answer_points_json": json.dumps(points, ensure_ascii=False),
        }
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO reference_cards (
                    qkey, needs_work, stage, due_at, last_rating, last_reviewed_at,
                    review_count, qtype, category, stem, chapter, bank_name,
                    reference_answer, answer_points_json
                ) VALUES (
                    :qkey, :needs_work, :stage, :due_at, :last_rating, :last_reviewed_at,
                    :review_count, :qtype, :category, :stem, :chapter, :bank_name,
                    :reference_answer, :answer_points_json
                )
                ON CONFLICT(qkey) DO UPDATE SET
                    needs_work = excluded.needs_work,
                    stage = excluded.stage,
                    due_at = excluded.due_at,
                    last_rating = excluded.last_rating,
                    last_reviewed_at = excluded.last_reviewed_at,
                    review_count = excluded.review_count,
                    qtype = excluded.qtype,
                    category = excluded.category,
                    stem = excluded.stem,
                    chapter = excluded.chapter,
                    bank_name = excluded.bank_name,
                    reference_answer = excluded.reference_answer,
                    answer_points_json = excluded.answer_points_json
                """,
                {
                    **snapshot,
                    "needs_work": 1 if updated["needs_work"] else 0,
                    "stage": updated["stage"],
                    "due_at": updated["due_at"],
                    "last_rating": updated["last_rating"],
                    "last_reviewed_at": updated["last_reviewed_at"],
                    "review_count": updated["review_count"],
                },
            )
            self.conn.execute(
                "INSERT INTO reference_reviews (qkey, rating, mode, reviewed_at, stage_after, due_after)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    qkey,
                    rating,
                    str(mode or ""),
                    str(updated["last_reviewed_at"]),
                    int(updated["stage"]),
                    updated["due_at"],
                ),
            )
        return self.get(qkey) or {}


def _decode_points(raw: str | None) -> list[dict]:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    points: list[dict] = []
    for item in value:
        if isinstance(item, dict):
            points.append(
                {
                    "text": str(item.get("text", "")),
                    "keywords": [
                        str(keyword) for keyword in item.get("keywords", []) if str(keyword).strip()
                    ],
                }
            )
    return points


def question_from_record(record: dict) -> dict:
    """Rebuild a usable card question dict from a stored snapshot row."""

    qtype = str(record.get("qtype") or "subjective")
    return {
        "no": 0,
        "qkey": str(record.get("qkey") or ""),
        "type": qtype,
        "stem": str(record.get("stem") or ""),
        "chapter": str(record.get("chapter") or ""),
        "category": str(record.get("category") or ""),
        "reference_answer": str(record.get("reference_answer") or ""),
        "answer_points": _decode_points(record.get("answer_points_json")),
        "analysis": "",
        "bank_name": str(record.get("bank_name") or ""),
    }


# ---------------------------------------------------------------------------
# Deck building / filtering
# ---------------------------------------------------------------------------


def _attach_progress(question: dict, progress: dict | None, *, now, cram) -> dict:
    item = copy.deepcopy(question)
    item["qkey"] = str(item.get("qkey") or question_key(item))
    state = _progress_from_record(progress)
    state["qkey"] = item["qkey"]
    status_key = card_status(state, now=now, cram=cram)
    item["_progress"] = state
    item["_status"] = status_key
    item["_status_label"] = tr(STATUS_LABELS[status_key])
    return item


def _matches_scope(progress: dict, scope: str, *, now, cram) -> bool:
    status = card_status(progress, now=now, cram=cram)
    if scope == SCOPE_ALL:
        return True
    if scope == SCOPE_NEEDS_WORK:
        return status == STATUS_NEEDS_WORK
    if scope == SCOPE_DUE:
        # Cram mode ignores due dates: every card in the filtered pool is
        # available, so "due" behaves like "all".
        return True if cram else status == STATUS_DUE
    if scope == SCOPE_SCHEDULED:
        return status in (STATUS_SCHEDULED, STATUS_DUE)
    if scope == SCOPE_NEW:
        return status == STATUS_NEW
    return True


def _matches_type(question: dict, type_filter: str | None) -> bool:
    if not type_filter:
        return True
    return str(question.get("type") or "") == type_filter


def build_deck(
    questions: list[dict],
    progress_by_key: dict[str, dict] | None,
    *,
    bank_filter: str | None = None,
    type_filter: str | None = None,
    scope: str = SCOPE_ALL,
    now: _dt.datetime | None = None,
    cram: bool = False,
    include_orphans: bool = True,
) -> list[dict]:
    """Merge loaded reference questions with stored progress.

    ``questions`` should contain every reference question across loaded banks
    (with ``qkey`` and ``bank_name``).  Stored "待巩固" / scheduled snapshots
    whose source bank was deleted are still included as orphan cards unless
    ``include_orphans`` is false.
    """

    progress_by_key = progress_by_key or {}
    moment = now or _dt.datetime.now()
    result: list[dict] = []
    loaded_keys: set[str] = set()

    for question in questions:
        qtype = str(question.get("type") or "")
        if qtype not in REFERENCE_TYPES:
            continue
        item = copy.deepcopy(question)
        item["qkey"] = str(item.get("qkey") or question_key(item))
        loaded_keys.add(item["qkey"])
        if bank_filter and str(item.get("bank_name") or "") != bank_filter:
            continue
        if not _matches_type(item, type_filter):
            continue
        merged = _attach_progress(item, progress_by_key.get(item["qkey"]), now=moment, cram=cram)
        if _matches_scope(merged["_progress"], scope, now=moment, cram=cram):
            result.append(merged)

    if include_orphans:
        for qkey, record in progress_by_key.items():
            if qkey in loaded_keys:
                continue
            if bank_filter and str(record.get("bank_name") or "") != bank_filter:
                continue
            question = question_from_record(record)
            if not _matches_type(question, type_filter):
                continue
            merged = _attach_progress(question, record, now=moment, cram=cram)
            if _matches_scope(merged["_progress"], scope, now=moment, cram=cram):
                result.append(merged)

    return result


def filter_deck(
    items: list[dict],
    scope: str,
    *,
    now: _dt.datetime | None = None,
    cram: bool = False,
) -> list[dict]:
    """Filter an already-built deck list by scope (all / needs_work / due / ...)."""

    if scope == SCOPE_ALL:
        return list(items)
    moment = now or _dt.datetime.now()
    return [
        item
        for item in items
        if _matches_scope(_progress_from_record(item.get("_progress")), scope, now=moment, cram=cram)
    ]


def deck_stats(
    items: list[dict],
    *,
    now: _dt.datetime | None = None,
    cram: bool = False,
) -> dict[str, int]:
    """Count card statuses in a deck list."""

    moment = now or _dt.datetime.now()
    counts = {
        "total": len(items),
        "needs_work": 0,
        "due": 0,
        "scheduled": 0,
        "new": 0,
    }
    for item in items:
        status = card_status(item.get("_progress"), now=moment, cram=cram)
        counts[status] += 1
    return counts


def merge_progress_into_item(item: dict, record: dict | None, *, now=None, cram=False) -> dict:
    """Refresh an existing deck item after a rating (used by the card window)."""

    updated = copy.deepcopy(item)
    state = _progress_from_record(record)
    state["qkey"] = str(updated.get("qkey") or state.get("qkey") or "")
    status = card_status(state, now=now, cram=cram)
    updated["_progress"] = state
    updated["_status"] = status
    updated["_status_label"] = tr(STATUS_LABELS[status])
    if record and record.get("reference_answer"):
        updated["reference_answer"] = record.get("reference_answer") or updated.get("reference_answer", "")
        updated["answer_points"] = _decode_points(record.get("answer_points_json"))
    return updated


def type_display_label(question: dict) -> str:
    qtype = str(question.get("type") or "")
    category = str(question.get("category") or "").strip()
    if qtype in REFERENCE_TYPES and category:
        return category
    return tr(TYPE_LABELS.get(qtype, qtype or "对照题"))
