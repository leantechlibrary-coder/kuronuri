"""kuronuri を起動する。"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    from .core import offline

    offline.enforce()  # 外への接続を止める（PCの中だけで動く）
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":  # ビルドの確かめ（画面は出さない）
        from . import selftest

        return selftest.main(sys.argv[2:])
    from PyQt6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    _enlarge_font(app)
    _install_excepthook()
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        win.load(Path(sys.argv[1]))
    return app.exec()


BASE_FONT_PT = 12  # 老眼でも読みやすいよう、Windows の既定（9pt）より大きくする


def _enlarge_font(app) -> None:
    font = app.font()
    if font.pointSizeF() < BASE_FONT_PT:
        font.setPointSizeF(BASE_FONT_PT)
        app.setFont(font)


def _install_excepthook() -> None:
    """思わぬエラーでアプリが黙って落ちないようにする（PyQt6 は既定で落ちる）。"""
    import traceback

    from PyQt6.QtWidgets import QMessageBox

    def hook(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb)
        QMessageBox.critical(None, "kuronuri", f"思わぬ問題が起きました（{exc_type.__name__}）。\n"
                             "書き出す前なら、もう一度開き直してください。")

    sys.excepthook = hook


if __name__ == "__main__":
    sys.exit(main())
