from pathlib import Path

from lazyquiz.history import HistoryStore
from lazyquiz.study import grade_items


def make_question(no: int, answer: str = "A") -> dict:
    return {
        "no": no,
        "type": "single",
        "stem": f"题目 {no}",
        "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
        "answer": [answer],
        "analysis": "",
        "chapter": "第一章",
        "bank_name": "测试题库",
        "qkey": f"key-{no}",
    }


def attempt(store: HistoryStore, answers: dict[str, str], *, mode: str = "quick") -> int:
    """answers: qkey -> user answer letter."""

    questions = []
    user_answers = {}
    for index, (qkey, letter) in enumerate(answers.items()):
        number = int(qkey.split("-")[1])
        question = dict(make_question(number, "A"), qkey=qkey)
        questions.append(question)
        user_answers[index] = [letter]
    items = grade_items(questions, user_answers)
    return store.record_attempt(
        mode, ["测试题库"], items, "2026-01-01T10:00:00", "2026-01-01T10:01:00", 60
    )


def test_record_list_and_get_items(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    try:
        first = attempt(store, {"key-1": "B", "key-2": "A"})  # wrong, correct
        second = attempt(store, {"key-1": "A"}, mode="exam")
        assert second > first
        attempts = store.list_attempts()
        assert [a["id"] for a in attempts] == [second, first]
        assert attempts[0]["mode"] == "exam"
        assert attempts[0]["total"] == 1
        assert attempts[0]["correct"] == 1
        assert attempts[1]["total"] == 2
        assert attempts[1]["correct"] == 1

        items = store.get_items(first)
        assert [(i["qkey"], i["is_correct"], i["user_answer"]) for i in items] == [
            ("key-1", False, ["B"]),
            ("key-2", True, ["A"]),
        ]
        assert items[0]["options"][0] == {"key": "A", "text": "甲"}
        assert items[0]["bank_name"] == "测试题库"
        assert items[0]["chapter"] == "第一章"
        assert store.attempt_count() == 2
    finally:
        store.close()


def test_wrong_book_keeps_latest_wrong_and_drops_corrected(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    try:
        attempt(store, {"key-1": "B"})  # wrong
        attempt(store, {"key-2": "B"})  # wrong
        wrong = {item["qkey"]: item for item in store.wrong_questions()}
        assert set(wrong) == {"key-1", "key-2"}
        assert wrong["key-1"]["wrong_count"] == 1
        assert wrong["key-1"]["user_answer"] == ["B"]

        attempt(store, {"key-1": "A"})  # corrected -> leaves wrong book
        wrong = {item["qkey"]: item for item in store.wrong_questions()}
        assert set(wrong) == {"key-2"}

        attempt(store, {"key-2": "B"})  # wrong again -> counted
        wrong = {item["qkey"]: item for item in store.wrong_questions()}
        assert wrong["key-2"]["wrong_count"] == 2
    finally:
        store.close()


def test_wrong_book_empty_for_fresh_store_and_limit(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    try:
        assert store.wrong_questions() == []
        for number in range(1, 6):
            attempt(store, {f"key-{number}": "B"})
        assert len(store.wrong_questions(limit=2)) == 2
        assert len(store.wrong_questions()) == 5
    finally:
        store.close()


def test_history_persists_across_reopen(tmp_path: Path):
    path = tmp_path / "history.db"
    store = HistoryStore(path)
    attempt_id = attempt(store, {"key-1": "B"})
    store.close()

    again = HistoryStore(path)
    try:
        assert again.attempt_count() == 1
        assert again.get_items(attempt_id)[0]["is_correct"] is False
        assert len(again.wrong_questions()) == 1
    finally:
        again.close()


def test_clear_removes_all_attempts_and_wrong_entries(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    try:
        attempt(store, {"key-1": "B"})
        attempt(store, {"key-2": "B"}, mode="exam")
        assert store.attempt_count() == 2
        store.clear()
        assert store.attempt_count() == 0
        assert store.list_attempts() == []
        assert store.wrong_questions() == []
        overview = store.overview()
        assert (overview["attempts"], overview["answered"], overview["wrong"]) == (0, 0, 0)
        # Recording still works after clearing (autoincrement ids continue).
        attempt(store, {"key-1": "A"})
        assert store.attempt_count() == 1
    finally:
        store.close()


def test_record_attempt_is_atomic(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db")
    try:
        bad_items = [
            {
                "qkey": "k",
                "type": "single",
                "stem": "题干",
                # non-serializable value makes row building fail after the parent insert
                "options": [object()],
                "answer": ["A"],
                "user_answer": ["A"],
                "is_correct": True,
                "analysis": "",
            }
        ]
        try:
            store.record_attempt("exam", [], bad_items, "a", "b", 1)
        except Exception:
            pass
        assert store.list_attempts() == []
    finally:
        store.close()
