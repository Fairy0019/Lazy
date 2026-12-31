"""Full-data backup and restore (banks, history database and settings).

A backup is a single ZIP file containing:

* ``manifest.json`` with format/version metadata and counts;
* ``banks/*.json`` — valid question banks from the local library;
* ``history.db`` — SQLite snapshot of practice history, wrong answers and
  subjective card progress (taken with SQLite's online backup API);
* ``settings.json`` — preferences, with API keys intentionally removed.

Online API keys live in the OS credential store (Windows Credential Manager)
and are **never** included in backups; restoring keeps the current system key
untouched.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .diagnostics import Issue
from .logging_setup import get_logger
from .schema import validate_bank

logger = get_logger(__name__)

BACKUP_FORMAT = "lazyquiz-backup"
BACKUP_VERSION = 1
_MAX_TOTAL_UNCOMPRESSED = 1024 * 1024 * 1024  # 1 GiB safety limit for restore


class BackupError(ValueError):
    """Raised when a backup cannot be created, read or restored."""


@dataclass(slots=True)
class BackupInfo:
    path: Path
    created_at: str
    app_version: str
    banks: int
    has_history: bool
    has_settings: bool


@dataclass(slots=True)
class RestoreResult:
    banks: int
    has_history: bool
    has_settings: bool
    safety_backup: Path | None = None


@dataclass(slots=True)
class _RestorePlan:
    settings: dict | None
    banks: dict[str, bytes]
    history: bytes | None
    manifest: dict


def suggested_backup_name(now: _dt.datetime | None = None) -> str:
    stamp = (now or _dt.datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"lazyquiz-backup-{stamp}.zip"


def _now_iso() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _sanitize_settings_data(data: dict) -> dict:
    cleaned = dict(data)
    for key in ("online_api_key", "local_api_key"):
        if key in cleaned:
            cleaned[key] = ""
    return cleaned


def _load_settings_for_backup(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        logger.warning("备份时跳过无法读取的设置文件 %s：%s", path, exc)
        return None
    if not isinstance(data, dict):
        return None
    return _sanitize_settings_data(data)


def _backup_sqlite(source: Path, destination: Path) -> None:
    src = sqlite3.connect(str(source))
    try:
        dst = sqlite3.connect(str(destination))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _collect_valid_banks(banks_dir: Path) -> list[tuple[str, bytes]]:
    result: list[tuple[str, bytes]] = []
    if not banks_dir.is_dir():
        return result
    for path in sorted(banks_dir.glob("*.json")):
        try:
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8-sig"))
            issues = validate_bank(data)
        except Exception as exc:
            logger.warning("备份时跳过无法解析的题库文件 %s：%s", path.name, exc)
            continue
        if issues:
            logger.warning(
                "备份时跳过未通过校验的题库 %s：%s", path.name, issues[0].message
            )
            continue
        result.append((path.name, raw))
    return result


def export_backup(
    data_dir: str | Path,
    destination: str | Path,
    *,
    app_version: str = "",
) -> BackupInfo:
    """Write a full backup ZIP atomically and return its summary."""

    data = Path(data_dir)
    dest = Path(destination)
    if not data.exists():
        raise BackupError(f"数据目录不存在：{data}")
    dest.parent.mkdir(parents=True, exist_ok=True)

    banks_dir = data / "banks"
    banks = _collect_valid_banks(banks_dir)
    settings = _load_settings_for_backup(data / "settings.json")
    history_path = data / "history.db"
    created_at = _now_iso()

    temp_dir = tempfile.TemporaryDirectory(prefix="lazyquiz-backup-")
    fd, temp_zip_name = tempfile.mkstemp(
        prefix=".lazyquiz-backup-", suffix=".zip", dir=str(dest.parent)
    )
    os.close(fd)
    temp_zip = Path(temp_zip_name)
    try:
        with tempfile.TemporaryDirectory(dir=temp_dir.name) as snapshot_dir:
            snapshot_history = Path(snapshot_dir) / "history.db"
            has_history = False
            if history_path.exists():
                try:
                    _backup_sqlite(history_path, snapshot_history)
                    has_history = snapshot_history.exists() and snapshot_history.stat().st_size > 0
                except Exception as exc:
                    logger.warning("备份时复制历史数据库失败：%s", exc)
                    has_history = False

            manifest = {
                "format": BACKUP_FORMAT,
                "version": BACKUP_VERSION,
                "created_at": created_at,
                "app_version": str(app_version or ""),
                "banks": [name for name, _ in banks],
                "has_history": has_history,
                "has_settings": settings is not None,
            }
            with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(
                    "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                )
                if settings is not None:
                    archive.writestr(
                        "settings.json",
                        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
                    )
                for name, raw in banks:
                    archive.writestr(f"banks/{name}", raw)
                if has_history:
                    archive.write(snapshot_history, "history.db")
        temp_zip.replace(dest)
    except Exception:
        temp_zip.unlink(missing_ok=True)
        raise
    finally:
        temp_dir.cleanup()

    logger.info(
        "已导出备份 %s：题库 %d 个，历史 %s，设置 %s",
        dest.name,
        len(banks),
        "包含" if has_history else "无",
        "包含" if settings is not None else "无",
    )
    return BackupInfo(
        path=dest,
        created_at=created_at,
        app_version=str(app_version or ""),
        banks=len(banks),
        has_history=has_history,
        has_settings=settings is not None,
    )


def _validate_zip_name(name: str) -> None:
    if "\\" in name:
        raise BackupError("备份文件包含非法路径。")
    pure = PurePosixPath(name)
    if pure.is_absolute() or any(part in ("..", "") for part in pure.parts):
        raise BackupError("备份文件包含非法路径。")


def _parse_manifest(raw: bytes) -> dict:
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise BackupError(f"备份清单损坏：{exc}") from exc
    if not isinstance(manifest, dict):
        raise BackupError("备份清单格式不正确。")
    if manifest.get("format") != BACKUP_FORMAT:
        raise BackupError("不是 LazyQuiz 备份文件。")
    try:
        version = int(manifest.get("version") or 0)
    except (TypeError, ValueError):
        version = 0
    if version < 1 or version > BACKUP_VERSION:
        raise BackupError(
            f"备份版本 {manifest.get('version')!r} 不受支持（当前支持版本 {BACKUP_VERSION}）。"
        )
    return manifest


def _validate_history_bytes(raw: bytes) -> None:
    with tempfile.TemporaryDirectory(prefix="lazyquiz-restore-check-") as tmp:
        candidate = Path(tmp) / "history.db"
        candidate.write_bytes(raw)
        try:
            conn = sqlite3.connect(str(candidate))
            try:
                row = conn.execute("PRAGMA integrity_check").fetchone()
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise BackupError(f"备份中的历史数据库损坏：{exc}") from exc
        if not row or str(row[0]).lower() != "ok":
            raise BackupError("备份中的历史数据库未通过完整性检查。")


def _read_restore_plan(backup_path: str | Path) -> _RestorePlan:
    path = Path(backup_path)
    if not path.is_file():
        raise BackupError(f"备份文件不存在：{path}")
    if not zipfile.is_zipfile(path):
        raise BackupError("所选文件不是有效的 ZIP 备份。")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            total_size = sum(max(0, info.file_size) for info in infos)
            if total_size > _MAX_TOTAL_UNCOMPRESSED:
                raise BackupError("备份解压后体积过大，已拒绝导入。")
            names = {info.filename: info for info in infos}
            for name in names:
                _validate_zip_name(name)
            if "manifest.json" not in names:
                raise BackupError("备份中缺少 manifest.json。")
            manifest = _parse_manifest(archive.read("manifest.json"))

            settings: dict | None = None
            if "settings.json" in names:
                try:
                    raw_settings = json.loads(
                        archive.read("settings.json").decode("utf-8-sig")
                    )
                except Exception as exc:
                    raise BackupError(f"备份中的设置文件损坏：{exc}") from exc
                if not isinstance(raw_settings, dict):
                    raise BackupError("备份中的设置文件格式不正确。")
                settings = raw_settings

            banks: dict[str, bytes] = {}
            for name in sorted(names):
                if not name.startswith("banks/"):
                    continue
                filename = name[len("banks/") :]
                if "/" in filename or not filename.lower().endswith(".json"):
                    raise BackupError(f"备份中包含非法题库路径：{name}")
                raw = archive.read(name)
                try:
                    data = json.loads(raw.decode("utf-8-sig"))
                except Exception as exc:
                    raise BackupError(f"备份中的题库 {filename} 无法解析：{exc}") from exc
                issues: list[Issue] = validate_bank(data)
                if issues:
                    raise BackupError(
                        f"备份中的题库 {filename} 未通过校验：{issues[0].message}"
                    )
                banks[filename] = raw

            history: bytes | None = None
            if "history.db" in names:
                history = archive.read("history.db")
                _validate_history_bytes(history)
    except BackupError:
        raise
    except (OSError, zipfile.BadZipFile) as exc:
        raise BackupError(f"无法读取备份文件：{exc}") from exc
    return _RestorePlan(settings=settings, banks=banks, history=history, manifest=manifest)


def inspect_backup(backup_path: str | Path) -> BackupInfo:
    """Validate a backup and return summary information for the UI."""

    plan = _read_restore_plan(backup_path)
    manifest = plan.manifest
    return BackupInfo(
        path=Path(backup_path),
        created_at=str(manifest.get("created_at") or ""),
        app_version=str(manifest.get("app_version") or ""),
        banks=len(plan.banks),
        has_history=plan.history is not None,
        has_settings=plan.settings is not None,
    )


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def create_safety_backup(data: Path, app_version: str = "") -> Path | None:
    has_data = (
        (data / "history.db").exists()
        or (data / "settings.json").exists()
        or any((data / "banks").glob("*.json"))
    )
    if not has_data:
        return None
    backups_dir = data / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    target = backups_dir / suggested_backup_name()
    counter = 2
    while target.exists():
        target = backups_dir / suggested_backup_name().replace(".zip", f"-{counter}.zip")
        counter += 1
    try:
        export_backup(data, target, app_version=app_version)
        return target
    except Exception as exc:
        logger.warning("恢复前自动备份失败，将继续恢复：%s", exc)
        return None


def restore_backup(
    data_dir: str | Path,
    backup_path: str | Path,
    *,
    app_version: str = "",
) -> RestoreResult:
    """Replace local data with the contents of ``backup_path``.

    Callers must close open SQLite connections (HistoryStore / SubjectiveDeck)
    before calling this function.
    """

    plan = _read_restore_plan(backup_path)
    data = Path(data_dir)
    data.mkdir(parents=True, exist_ok=True)
    safety = create_safety_backup(data, app_version)

    # Settings: restore prefs but never copy/overwrite API keys.
    settings_path = data / "settings.json"
    if plan.settings is not None:
        _write_text_atomic(
            settings_path,
            json.dumps(_sanitize_settings_data(plan.settings), ensure_ascii=False, indent=2)
            + "\n",
        )
    else:
        settings_path.unlink(missing_ok=True)

    # Banks: stage into a temp directory then swap, so a failed write does not
    # leave a half-written library.
    banks_dir = data / "banks"
    stage = Path(tempfile.mkdtemp(prefix=".banks-restore-", dir=str(data)))
    try:
        for filename, raw in plan.banks.items():
            safe_name = PurePosixPath(filename).name
            (stage / safe_name).write_bytes(raw)
        old_dir = data / f".banks-old-{os.getpid()}"
        if old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)
        if banks_dir.exists():
            banks_dir.replace(old_dir)
        try:
            stage.replace(banks_dir)
        except Exception:
            if old_dir.exists() and not banks_dir.exists():
                old_dir.replace(banks_dir)
            raise
        shutil.rmtree(old_dir, ignore_errors=True)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

    # History database: replace atomically and remove stale WAL/SHM sidecars.
    db_path = data / "history.db"
    for suffix in ("-wal", "-shm"):
        (data / f"history.db{suffix}").unlink(missing_ok=True)
    if plan.history is not None:
        temp_db = data / f".history-restore-{os.getpid()}.tmp"
        temp_db.write_bytes(plan.history)
        temp_db.replace(db_path)
    else:
        db_path.unlink(missing_ok=True)

    logger.info(
        "已导入备份 %s：题库 %d 个，历史 %s，设置 %s，自动备份 %s",
        Path(backup_path).name,
        len(plan.banks),
        "已恢复" if plan.history is not None else "已清空",
        "已恢复" if plan.settings is not None else "已重置",
        safety.name if safety else "无",
    )
    return RestoreResult(
        banks=len(plan.banks),
        has_history=plan.history is not None,
        has_settings=plan.settings is not None,
        safety_backup=safety,
    )


__all__ = [
    "BACKUP_FORMAT",
    "BACKUP_VERSION",
    "BackupError",
    "BackupInfo",
    "RestoreResult",
    "create_safety_backup",
    "export_backup",
    "inspect_backup",
    "restore_backup",
    "suggested_backup_name",
]
