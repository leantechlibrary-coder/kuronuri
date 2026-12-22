"""起動したらすぐ、OCRのモデルと辞書を裏で読んでおく（最初のファイルの待ちを減らす）。

読むのはPCの中のファイルだけで、どこにもつながない。失敗しても止めない：ファイルを読み込むときに
もう一度読み、そこで分かりやすく知らせる（モデルが壊れている、辞書がない、など）。
"""

from __future__ import annotations

import threading


def warm_up(ocr_engine=None) -> threading.Thread:
    """辞書と、OCRがあればOCRのモデルを、裏のスレッドで読む。始めたスレッドを返す（待たなくてよい）。"""

    def run():
        from . import namesplit

        try:
            namesplit._tokenizer()
        except Exception:
            pass  # 読み込みのときにもう一度読み、DictionaryError で知らせる
        if ocr_engine is not None:
            try:
                ocr_engine.load()
            except Exception:
                pass  # 読み込みのときにもう一度読み、ModelsNotReady などで知らせる

    t = threading.Thread(target=run, name="kuronuri-warmup", daemon=True)
    t.start()
    return t
