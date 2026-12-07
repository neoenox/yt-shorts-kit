# Ask Studio のアカウント切り替えと手動フォールバック（2026-12-07）

## 目的

`ytkit.review studio` が誤アカウントのまま質問を投げたり、UI 障害時に空の返答ファイルを保存したりしないようにする。質問の前に必ず対象チャンネルへ切り替え、送信が難しい場合はプロンプト全文をユーザーに渡して手動送信を依頼する。

## 対象外

- CDP 接続失敗・Chrome 起動失敗などの技術エラー（従来どおり例外）
- チャンネル ID の自動推測・設定ファイルからの読み取り
- 手動送信後の返答を自動で回収するポーリング

## インターフェース

- `ask(question, channel_id=None, timeout=180, dry_run=False)`
- CLI: `python -m ytkit.review studio <質問> --channel-id UC... [--slug ...] [--out-dir ...]`
- 環境変数 `STUDIO_CHANNEL_ID` を `--channel-id` の代わりに使える。実実行で両方が無い場合は `ValueError` で停止する。`--dry-run` はブラウザに触れないため ID を要求しない。

## フロー

1. プロファイルロックを取得し、Chrome に接続する。
2. 対象 ID を含む Studio タブを優先し、無ければ新規タブを作る。
3. `https://studio.youtube.com/channel/<id>/analytics/hub_overview` へ移動する。URL に対象 ID が無ければ切り替え失敗とみなす。
4. Ask Studio パネルを開き、入力欄に質問を入れる。
5. 送信ボタンが有効になるまで待ち、送信する。
6. 返答本文を取り出して返す。

## 手動フォールバック

次の状態を検知したら内部で `ManualSubmissionRequired` を投げる。

- アカウント切り替え後も URL に対象 ID が無い
- Ask Studio の入力欄が出ない（未ログイン・CAPTCHA・UI 変更など手操作が必要な場合を含む）
- 送信ボタンが待機時間内に有効にならない
- 送信後に返答本文を取得できない

`ask` はこれを受けて stdout に次を表示し、空文字を返す。

```
Ask Studio にプロンプトを送信できませんでした（<理由>）。
次のプロンプトを <チャンネルID> の Ask Studio に貼り付けて送信してください。
--- プロンプトここから ---
<プロンプト全文>
--- プロンプトここまで ---
```

CLI は空文字のときに返答ファイルを書かず、終了コード 1 で終わる。返答がある場合の保存先・ファイル名は従来どおり `ask_studio_<slug>.md`。

## テスト

ブラウザを触らないフェイクで次を検査する。

- チャンネル ID 未指定時に `ValueError`
- 対象チャンネル URL の生成と、URL 不一致時のフォールバック
- 入力欄不出・送信不可・返答タイムアウトの各フォールバック
- フォールバック時にプロンプト全文が stdout に出ること
- CLI の `--channel-id` が `ask` へ渡ること
- 空返答時にファイルを書かず終了コード 1 になること

## 影響範囲

- `ytkit/review/studio.py`, `ytkit/review/__main__.py`, `tests/test_review.py`, `README.md`
- 呼び出し側の各プロジェクトの shim は変更しない（位置引数の質問文は従来どおり動く）
