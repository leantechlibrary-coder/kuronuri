# AGENTS.md

このリポジトリでAIエージェントが作業するときの指示の大もと。

## 概要
kuronuri は、PDFのうちAIに見せる所だけを白く残し、ほかを全部黒く塗った「画像のPDF」を作るWindows向けデスクトップアプリ（逆マスキング）。使うのはOpuさん（弁護士）で、AIに起案を手伝わせる前に依頼者の資料を絞るために使う。シンtokumei（氏名などを見つけて隠す方式）と比べるための別ツール。配布方法は未確認（Microsoft Store の予定かは未定）。

- 入力: PDF（文字のPDFとスキャンの両方）。Word（.docx .doc .rtf .odt）は先にPDFにする（LibreOffice、なければWord）。
- 白く残す所は、手で囲むのと自動の両方を同時に使える。自動はPCの中だけで動く。
- 自動で残すもの: 表題・日付・金額・本文の段落・書類の種類ごとに必ず書かれる項目（src/kuronuri/data/doc_types.json）。
- 白く残した所の中でも、氏名・住所・電話番号などは黒く塗る（シンtokumeiと同じ見つけ方）。
- 出力: 元の文字の層を消した画像のPDF。

## 構成とコマンド
- 言語・主なライブラリ: Python 3.12以上、PyQt6、PyMuPDF（AGPL）、SudachiPy、onnxruntime（OCR）
- 起動: `python -m kuronuri`（src を PYTHONPATH に入れるか `pip install -e .`）
- チェック: `bash scripts/check.sh`（テストをまとめて回す。CIも同じものを回す）
- テスト: `python -m pytest`（画面のテストは `QT_QPA_PLATFORM=offscreen` で回る）
- 部品の固定: `requirements.txt` と `requirements-dev.txt`（ハッシュ付き）。`.in` を直したら pip-compile で作り直す
- OCRのモデル: `python scripts/fetch_models.py`（models/onnx に入る。なければスキャンのページは手で囲む）
- 見本PDF: `python scripts/make_samples.py`（架空の借用書）
- 書類の項目一覧の読みやすい版: `python scripts/make_doc_types_md.py` で docs/doc_types.md を作り直す
- ビルド: `.github/workflows/build.yml`（Windowsで PyInstaller --onedir、OCRのモデルを横に置き、`kuronuri.exe --selftest` で確かめて、zipを下書きのReleaseに置く）。build/ で始まるブランチを押すか、Actions の画面から手で動かす。設定は packaging/kuronuri.spec、部品は requirements-build.txt（ハッシュ付き）

## テストと品質
- 機能を足す・直すときは、先にテストを書いてから実装する。
- 不具合を直したら、その不具合を再現するテストを足す。
- 「終わった」と言ってよいのは `bash scripts/check.sh` が通ったときだけ。報告にはその結果を書く。
- check.sh が3回続けて失敗したら、そこで止めて、何が失敗しているかを報告する（同じ直し方を繰り返さない）。
- 画面の見た目や Windows の実機での動きは自動では確かめきれない。確かめていないものは報告に「未確認」と書く。

## アプリの決まり
- 外への通信をしない。外のAIにも送らない。起動の最初に core/offline.enforce() を呼ぶ。
- 書き出しは必ず画像のPDFにし、文字・注釈・しおり・メタデータが残っていないことを確かめてから置く（core/export.check_output）。
- 自動では、住所欄・電話欄・署名欄・当事者の名前の行を白く残さない。迷ったら黒のまま（見せすぎより隠しすぎを選ぶ）。
- core の detect.py・table.py・symbols.py・namesplit.py・ocr_engine.py・pdf_text.py・offline.py はシンtokumei（commit fac987c）から写したもの。直したら docs/notes.md に書く。
- doc_types.json の項目には出典のURLをつける。

## セキュリティ
- 認証情報（APIキー、トークン、パスワード）をコードやコミットに入れない。
- 外から来た文字列でSQLやコマンドを組み立てない（Wordの変換はコマンドの引数を配列で渡す）。

## 禁止事項
- 本物の事件データ、実在の人の氏名・住所などを、コード・テスト・サンプル・コミットに入れない。テスト用の名前や住所は架空のものを使う。
- このリポジトリは公開している（誰でも読める）。だから本物の事件データや秘密の値は、テストデータも含めて入れない。PyMuPDF がAGPLなので、kuronuri もAGPL-3.0-or-later。配る場合はソースを出す義務がある。
- ビルドしたEXE・MSIX・zipをリポジトリやActionsの成果物に置かない。
- .env や認証情報のファイルを読まない・書かない。
- Opuさんの了解なしに依存ライブラリを足さない。
- mainに直接pushしない。必ずブランチを切ってPRにする。
- PRをマージしない。マージはOpuさんがする（最後の判断はOpuさんがするため）。

## 作業を止めてOpuさんに聞く条件
- 本物のデータらしきものがリポジトリ内に見つかったとき。
- 依存ライブラリを足す必要が出たとき。
- 仕様が読み取れず、どちらを選んでも挙動が大きく変わるとき。

## PRの開き方と書き方
- check.sh が通ったら、PRは下書き（draft）で開いてよい。下書きは閉じればなかったことにでき、mainは変わらない。
- 何を変えたか、なぜか、テストの結果、残っている課題を日本語で短く書く。
- PRは pr-review-toolkit（/pr-review-toolkit:review-pr）でレビューし、はっきりした問題は直してから、判断が要るものはOpuさんに聞く。
