"""WordのファイルをPDFにする（PCの中だけ）。元のファイルは読むだけ。

使う順番
1. LibreOffice（soffice）があればそれで変換する
2. Windowsで Word が入っていれば、Word に変換させる（同じフォルダの word_to_pdf.ps1）
どちらもなければ、分かる文で止める。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORD_SUFFIXES = (".docx", ".doc", ".rtf", ".odt")
TIMEOUT = 180


class WordError(Exception):
    pass


def is_word(path: Path) -> bool:
    return Path(path).suffix.lower() in WORD_SUFFIXES


def _soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base:
                p = Path(base) / "LibreOffice" / "program" / "soffice.exe"
                if p.exists():
                    return str(p)
    return None


def _run(args: list[str]) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(args, capture_output=True, timeout=TIMEOUT, creationflags=flags)
    except subprocess.TimeoutExpired as e:
        raise WordError("PDFへの変換に時間がかかりすぎたので止めました。") from e
    except OSError as e:
        raise WordError("PDFに変換するアプリを動かせませんでした。") from e
    if r.returncode != 0:
        raise WordError("PDFへの変換がうまくいきませんでした。")


def to_pdf(src: Path, out_dir: Path | None = None) -> Path:
    """変換したPDFのパスを返す（out_dir を省くと一時フォルダ）。"""
    src = Path(src).resolve()
    if not src.exists():
        raise WordError("ファイルが見つかりません。")
    # 変換したPDFは黒塗りする前の中身なので、呼んだ側が out_dir ごと消す
    out_dir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="kuronuri-word-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / (src.stem + ".pdf")
    office = _soffice()
    if office:
        # 利用者の設定と混ざらないよう、使い捨ての設定フォルダで動かす
        profile = Path(tempfile.mkdtemp(prefix="kuronuri-lo-"))
        try:
            _run([office, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
                  "--convert-to", "pdf", "--outdir", str(out_dir), str(src)])
        finally:
            shutil.rmtree(profile, ignore_errors=True)
    elif sys.platform == "win32":
        script = Path(__file__).with_name("word_to_pdf.ps1")
        _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
              "-File", str(script), "-InputPath", str(src), "-OutputPath", str(dest)])
    else:
        raise WordError("WordをPDFにするには、LibreOffice か Microsoft Word が要ります。")
    if not dest.exists() or dest.stat().st_size == 0:
        raise WordError("PDFへの変換がうまくいきませんでした。")
    return dest
