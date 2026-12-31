"""Command line interface: ``lazyquiz scan`` and ``lazyquiz validate``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .diagnostics import Issue
from .documents import SUPPORTED_EXTENSIONS, UnsupportedFormatError
from .documents.doc_convert import DocConversionError
from .logging_setup import get_logger, setup_logging
from .pipeline import ExtractionResult, extract_file
from .schema import validate_bank

logger = get_logger(__name__)

_EXIT_OK = 0
_EXIT_FATAL = 1
_EXIT_DRAFT = 2


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception as exc:
                logger.debug("重新配置标准输出编码失败：%s", exc)


def _default_output_path(input_path: Path) -> Path:
    return input_path.with_name(f"{input_path.stem}.lazy.json")


def _print_issues(issues: list[Issue], *, stream=None) -> None:
    stream = stream or sys.stderr
    if not issues:
        return
    for issue in issues:
        location = ""
        if issue.question_no is not None:
            location = f"第 {issue.question_no} 题："
        elif issue.page is not None:
            location = f"第 {issue.page} 页："
        print(f"  [{issue.severity}] {location}{issue.message}", file=stream)
    if len(issues) > 40:
        print(f"  …… 另有 {len(issues) - 40} 条未显示", file=stream)


def _format_summary(result: ExtractionResult) -> str:
    stats = result.stats
    if stats.get("reference_total"):
        reference = (
            f"；对照卡片 {stats.get('reference_total', 0)} 张："
            f"主观题 {stats.get('subjective', 0)} / 翻译 {stats.get('translation', 0)}"
            f" / 填空 {stats.get('cloze', 0)} / 数值 {stats.get('numeric', 0)}"
            f" / 其他对照 {stats.get('reference', 0)}"
            f"，其中无答案卡片 {stats.get('no_answer_cards', 0)} 张"
        )
    else:
        reference = ""
    return (
        f"共 {stats.get('total', 0)} 题"
        f"（单选 {stats.get('single', 0)} / 多选 {stats.get('multiple', 0)}"
        f" / 判断 {stats.get('judge', 0)}{reference}），"
        f"客观题已填答案 {stats.get('answered', 0)}，缺答案 {stats.get('missing_answers', 0)}"
        f"，提示 {len(result.issues)} 条。"
    )


def _cmd_scan(args: argparse.Namespace) -> int:
    input_path: Path = args.input
    try:
        result = extract_file(
            input_path, bank_name=args.name, ocr=False if getattr(args, "no_ocr", False) else "auto"
        )
    except (FileNotFoundError, UnsupportedFormatError, DocConversionError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return _EXIT_FATAL
    except Exception as exc:  # unexpected failure: still give a readable message
        logger.exception("CLI 扫描 %s 时发生未预期错误", input_path)
        print(f"错误：处理 {input_path} 时出现意外问题：{exc}", file=sys.stderr)
        return _EXIT_FATAL

    if not result.questions:
        print("错误：没有从文档中识别到任何题目。", file=sys.stderr)
        if result.issues:
            _print_issues(result.issues)
        return _EXIT_FATAL

    to_stdout = args.output is not None and str(args.output) == "-"
    payload = result.to_json() + "\n"

    # When the JSON goes to stdout, all human-readable output must go to
    # stderr so that ``lazyquiz scan x.docx -o - | jq`` keeps working.
    info_stream = sys.stderr if to_stdout else sys.stdout

    if to_stdout:
        sys.stdout.write(payload)
        sys.stdout.flush()
    else:
        output_path: Path = args.output or _default_output_path(input_path)
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(payload, encoding="utf-8")
        except OSError as exc:
            print(f"错误：无法写入 {output_path}：{exc}", file=sys.stderr)
            return _EXIT_FATAL
        if not args.quiet:
            print(f"已生成草稿：{output_path}")

    if not args.quiet:
        print(_format_summary(result), file=info_stream)
        if result.issues:
            print("需要人工检查：", file=info_stream)
            _print_issues(result.issues[:40], stream=info_stream)
            if len(result.issues) > 40:
                print(f"  …… 另有 {len(result.issues) - 40} 条未显示", file=info_stream)
        elif result.stats.get("no_answer_cards"):
            print(
                "客观题已全部识别到答案；对照卡片中有 "
                f"{result.stats.get('no_answer_cards', 0)} 张无答案卡片（可保留，稍后在审校补充）。",
                file=info_stream,
            )
        else:
            print("全部题目已识别到答案，可以直接使用。", file=info_stream)

    return _EXIT_DRAFT if result.has_problems() else _EXIT_OK


def _cmd_validate(args: argparse.Namespace) -> int:
    path: Path = args.input
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        print(f"错误：无法读取 {path}：{exc}", file=sys.stderr)
        return _EXIT_FATAL
    except json.JSONDecodeError as exc:
        print(f"错误：JSON 语法错误（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}", file=sys.stderr)
        return _EXIT_FATAL

    issues = validate_bank(data, allow_missing_answers=args.allow_missing_answers)
    if issues:
        print(f"校验未通过：共 {len(issues)} 个问题", file=sys.stderr)
        _print_issues(issues)
        return _EXIT_FATAL

    questions = data.get("questions", [])
    meta = data.get("bank", {}) if isinstance(data.get("bank"), dict) else {}
    name = meta.get("name") or "未命名题库"
    print(f"校验通过：{name}，共 {len(questions)} 题。")
    return _EXIT_OK


def _cmd_gui(args: argparse.Namespace) -> int:
    try:
        from .gui.app import main as gui_main
    except Exception as exc:  # tkinter missing or headless environment
        print(f"错误：无法启动图形界面：{exc}", file=sys.stderr)
        return _EXIT_FATAL
    gui_args: list[str] = []
    if args.input:
        gui_args.append(str(args.input))
    if args.smoke_test:
        gui_args.append("--smoke-test")
    return gui_main(gui_args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lazyquiz",
        description="把 Word / PDF 题库离线转换成可练习的 JSON（规则驱动，可选本地 AI 兜底）。",
    )
    parser.add_argument("--version", action="version", version=f"lazyquiz {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="扫描一份题库文档并输出 JSON")
    scan.add_argument("input", type=Path, help=f"输入文件（{' / '.join(SUPPORTED_EXTENSIONS)}）")
    scan.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="输出路径（默认：<输入文件名>.lazy.json；传 - 输出到标准输出）",
    )
    scan.add_argument("--name", default=None, help="覆盖题库名称（默认使用文件名）")
    scan.add_argument("--quiet", action="store_true", help="不打印摘要与提示")
    scan.add_argument(
        "--no-ocr",
        action="store_true",
        help="不对没有文字层的 PDF 页面调用 OCR（默认在安装 OCR 组件时自动识别）",
    )
    scan.set_defaults(func=_cmd_scan)

    validate = subparsers.add_parser("validate", help="校验一个题库 JSON 是否符合 schema 1.0")
    validate.add_argument("input", type=Path, help="题库 JSON 文件")
    validate.add_argument(
        "--allow-missing-answers",
        action="store_true",
        help="允许空的 answer（用于检查提取草稿）",
    )
    validate.set_defaults(func=_cmd_validate)

    gui = subparsers.add_parser("gui", help="打开题库审校桌面界面（tkinter）")
    gui.add_argument("input", nargs="?", type=Path, default=None, help="启动时自动打开的文档（可选）")
    gui.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    gui.set_defaults(func=_cmd_gui)
    return parser


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
