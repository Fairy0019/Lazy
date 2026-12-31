"""Save workflow mixin for the review workbench.

Keeps the multi-step "validate -> confirm draft -> choose target -> write ->
register in library" flow out of ``review_page.py`` so the page module stays
focused on loading, list rendering and editing.
"""

from __future__ import annotations

from pathlib import Path

from ..i18n import tr
from ..logging_setup import get_logger
from ..review import ReviewSession, SaveValidationError
from ..schema import OBJECTIVE_TYPES
from ..storage import safe_filename
from . import dialogs

logger = get_logger(__name__)


class ReviewSaveMixin:
    """Save / validate flow for the embedded review workbench."""

    def _refresh_before_save(self) -> None:
        self._cancel_refresh_job()
        try:
            self._refresh_after_edit()
        except Exception as exc:
            logger.debug("保存前刷新审校界面失败：%s", exc)

    def _check_save_blockers(self) -> bool:
        session = self.session
        if session is None:
            return False
        errors = session.blocking_errors()
        if not errors:
            return True
        lines = [f"· {issue.message}" for issue in errors[:8]]
        if len(errors) > 8:
            lines.append(tr('…… 另有 {0} 条', len(errors) - 8))
        dialogs.show_error(
            tr('还不能保存'),
            tr('下面这些结构问题需要先修正：\n\n') + "\n".join(lines),
            parent=self,
        )
        first_no = next((issue.question_no for issue in errors if issue.question_no), None)
        if first_no:
            self._select_question(first_no - 1, reset_filters=True)
        return False

    def _confirm_incomplete_save(self, session: ReviewSession) -> bool:
        issues = session.issues()
        if not issues:
            return True
        missing = sum(
            1
            for question in session.questions
            if question.type in OBJECTIVE_TYPES and not question.answer
        )
        detail = tr('还有 {0} 条待处理提示', len(issues))
        if missing:
            detail += tr('，其中 {0} 道客观题还没有答案', missing)
        return bool(
            dialogs.ask_yes_no(
                tr('保存为草稿？'),
                tr('{0}。\n\n现在保存的是草稿（不会加入题库列表），之后还可以继续修改；也可以先返回把提示处理完。\n\n仍要保存吗？', detail),
                parent=self,
            )
        )

    def _choose_save_target(self, session: ReviewSession, complete: bool) -> Path | None:
        if complete:
            stem = safe_filename(session.name or Path(session.source_name).stem or tr("未命名题库"))
            default_path = self.library.banks_dir / f"{stem}.json"
        else:
            default_path = session.default_output_path()
        target = dialogs.ask_save_file(
            self,
            tr("保存题库 JSON"),
            initialdir=str(default_path.parent),
            initialfile=default_path.name,
            defaultextension=".json",
            filetypes=[(tr("JSON 文件"), "*.json"), (tr("所有文件"), "*.*")],
        )
        if not target:
            return None
        target_path = Path(target)
        banks_dir = self.library.banks_dir.resolve()
        try:
            parent_is_banks = target_path.resolve().parent == banks_dir
        except OSError:
            parent_is_banks = target_path.parent == self.library.banks_dir
        if parent_is_banks and not complete:
            dialogs.show_error(
                tr('还不能加入题库'),
                tr('当前还有待处理提示，不能直接保存到题库文件夹。\n请先处理完全部提示，或选择其他位置保存为草稿。'),
                parent=self,
            )
            return None
        return target_path

    def _save_session_to(self, session: ReviewSession, target_path: Path) -> Path | None:
        try:
            return session.save(target_path)
        except SaveValidationError as exc:
            logger.warning("保存题库校验失败：%s", exc)
            dialogs.show_error(tr('保存失败'), str(exc), parent=self)
            return None
        except OSError as exc:
            logger.warning("保存题库文件失败：%s", exc)
            dialogs.show_error(tr('保存失败'), tr('无法写入文件：\n{0}', exc), parent=self)
            return None

    def _add_saved_bank_note(self, saved: Path, complete: bool) -> str:
        if not complete:
            return tr('\n\n当前仍是草稿，尚未加入题库；处理完全部提示并再次保存后即可加入。')
        banks_dir = self.library.banks_dir.resolve()
        note = ""
        try:
            if saved.resolve().parent == banks_dir:
                note = tr('\n\n已加入本地题库列表，可以直接开始练习。')
                self.home_selected_bank_file = saved.resolve().name
            else:
                imported = self.library.import_json(saved)
                note = tr('\n\n已复制到本地题库列表：{0}', imported.name)
                self.home_selected_bank_file = imported.name
        except Exception as exc:
            logger.warning("保存后加入本地题库列表失败：%s", exc)
            note = tr('\n\n（未能加入题库列表：{0}）', exc)
        self._reload_library()
        return note

    def _save_breakdown(self, session: ReviewSession) -> str:
        counts = session.stats()
        breakdown = tr('共 {0} 题', counts['total'])
        if counts.get("reference_total"):
            breakdown += (
                tr('（客观题 {0} 道 / 对照卡片 {1} 张', counts['objective_total'], counts['reference_total'])
                + (tr('，其中无答案卡片 {0} 张', counts['no_answer_cards']) if counts.get("no_answer_cards") else "")
                + tr("）")
            )
        return breakdown

    def _on_save(self) -> None:
        if self.session is None or self._scanning:
            return
        if getattr(self, "current_page", "review") != "review":
            return
        self._refresh_before_save()
        if not self._check_save_blockers():
            return
        session = self.session
        complete = not session.issues()
        if not self._confirm_incomplete_save(session):
            return
        target_path = self._choose_save_target(session, complete)
        if target_path is None:
            return
        saved = self._save_session_to(session, target_path)
        if saved is None:
            return
        self._refresh_all()
        note = self._add_saved_bank_note(saved, complete)
        self._set_status(tr('已保存：{0}', saved))
        breakdown = self._save_breakdown(session)
        dialogs.show_info(
            tr('保存成功'),
            tr('已保存到：\n{0}\n\n{1}。{2}', saved, breakdown, note),
            parent=self,
        )
        # After saving, close the loaded document and go back to the import
        # selection screen (the user explicitly asked not to stay stuck in the
        # loaded review view after saving).
        if self.session is session:
            self._close_review_session()
            self._set_status(tr("已保存并返回选择界面：{path}", path=str(saved)))
