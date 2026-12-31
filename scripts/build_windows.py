"""Build the Windows onedir package for LazyQuiz (v0.7).

Usage (from the repository root, inside the venv that has ``.[ocr,build]``)::

    python scripts/build_windows.py            # includes OCR if rapidocr is installed
    python scripts/build_windows.py --no-ocr   # smaller package without OCR
    python scripts/build_windows.py --skip-zip

Output:
    dist/LazyQuiz/LazyQuiz.exe        (windowed app, onedir)
    dist/LazyQuiz-v<version>-windows-x64.zip
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "LazyQuiz"
SRC = ROOT / "src"
DIST = ROOT / "dist"
BUILD = ROOT / "build"


def _version() -> str:
    sys.path.insert(0, str(SRC))
    try:
        import lazyquiz

        return lazyquiz.__version__
    finally:
        sys.path.pop(0)


def _add_data(source: Path, target: str) -> list[str]:
    return ["--add-data", f"{source}{os.pathsep}{target}"]


def build(include_ocr: bool = True) -> Path:
    exe_dir = DIST / APP_NAME
    if exe_dir.exists():
        shutil.rmtree(exe_dir)

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        str(ROOT / "assets" / "app.ico"),
        "--version-file",
        str(ROOT / "packaging" / "version_info.txt"),
        "--paths",
        str(SRC),
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD),
        "--specpath",
        str(BUILD),
    ]
    for source, target in (
        (ROOT / "examples" / "demo_bank.docx", "examples"),
        (ROOT / "examples" / "demo_bank.json", "examples"),
        (ROOT / "assets" / "app.ico", "assets"),
        (ROOT / "assets" / "app.png", "assets"),
        (ROOT / "assets" / "fonts", "assets/fonts"),
        (ROOT / "docs", "docs"),
        (ROOT / "ai-pack" / "README.md", "ai-pack"),
        (ROOT / "LICENSE", "."),
        (ROOT / "README.md", "."),
    ):
        if source.exists():
            cmd.extend(_add_data(source, target))

    # jieba's offline dictionary (dict.txt) is package data used for keyword
    # hints on subjective cards.
    if importlib.util.find_spec("jieba") is not None:
        cmd += ["--collect-data", "jieba"]

    if include_ocr and importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        # RapidOCR ships ONNX models + config.yaml as package data.
        cmd += ["--collect-all", "rapidocr_onnxruntime"]
        cmd += ["--collect-all", "onnxruntime"]
        for module in ("cv2", "pyclipper", "shapely", "yaml", "PIL", "numpy"):
            if importlib.util.find_spec(module) is not None:
                cmd += ["--hidden-import", module]
    else:
        cmd += ["--exclude-module", "rapidocr_onnxruntime", "--exclude-module", "onnxruntime", "--exclude-module", "cv2"]

    cmd.append(str(ROOT / "packaging" / "entry_gui.py"))

    print("Running PyInstaller …")
    subprocess.run(cmd, check=True, cwd=str(ROOT))

    if not (exe_dir / f"{APP_NAME}.exe").exists():
        raise SystemExit("PyInstaller finished without producing the expected exe")

    # Extra files next to the exe (user-visible docs / examples / ai-pack folder).
    shutil.copy2(ROOT / "README.md", exe_dir / "README.md")
    shutil.copy2(ROOT / "LICENSE", exe_dir / "LICENSE")
    for folder in ("examples", "docs"):
        source = ROOT / folder
        if source.exists():
            target = exe_dir / folder
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
    # Only the template README is distributed with the package; local AI
    # runtime / model files (possibly several GB) are never bundled into the zip.
    pack_target = exe_dir / "ai-pack"
    pack_target.mkdir(parents=True, exist_ok=True)
    pack_readme = ROOT / "ai-pack" / "README.md"
    if pack_readme.exists():
        shutil.copy2(pack_readme, pack_target / "README.md")
    return exe_dir


def make_zip(exe_dir: Path) -> Path:
    version = _version()
    zip_path = DIST / f"{APP_NAME}-v{version}-windows-x64.zip"
    if zip_path.exists():
        zip_path.unlink()
    print(f"Zipping {exe_dir.name} -> {zip_path.name} …")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
        for path in sorted(exe_dir.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=str(Path(exe_dir.name) / path.relative_to(exe_dir)))
    return zip_path


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Build the LazyQuiz Windows package.")
    parser.add_argument("--no-ocr", action="store_true", help="build without the optional OCR component")
    parser.add_argument("--skip-zip", action="store_true", help="do not create the zip archive")
    parser.add_argument(
        "--keep-build",
        action="store_true",
        help="keep the intermediate PyInstaller build/ directory (removed by default after success)",
    )
    args = parser.parse_args()
    exe_dir = build(include_ocr=not args.no_ocr)
    size_mb = sum(p.stat().st_size for p in exe_dir.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"Built {exe_dir} ({size_mb:.1f} MB)")
    if not args.skip_zip:
        zip_path = make_zip(exe_dir)
        print(f"Created {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.1f} MB)")

    # The PyInstaller work/build directory contains an intermediate exe stub
    # without its runtime; remove it so nobody mistakes it for the real app.
    if not args.keep_build and BUILD.exists():
        try:
            shutil.rmtree(BUILD)
            print("Removed intermediate build/ directory.")
        except OSError as exc:
            print(f"Warning: could not remove {BUILD}: {exc}")

    print("")
    print("可运行程序（请从这里启动，不要运行 build 目录里的中间文件）：")
    print(f"  {exe_dir / (APP_NAME + '.exe')}")
    if not args.skip_zip:
        print(f"分发给同学的压缩包：{DIST / f'{APP_NAME}-v{_version()}-windows-x64.zip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
