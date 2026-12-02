# 動画AIレビューのアップロード耐性設計（2026-11-28）

## 背景

`ytkit.review video` は `set_input_files` の後に固定10秒待ち、送信ボタン待ち240秒、回答待ち300秒だった。動画のアップロードはこれより長くかかる可能性があり、固定時間では添付が終わる前に送信される。アップロード待ちに短い上限を設けて `TimeoutError` にする案も、長いアップロードを切ってしまうため採用しない。

## 決定

### 1. 台本レビューとブラウザを分離する

動画レビューは専用の Chrome プロファイルと CDP ポートを使う。`ytkit.cdp_lock.profile_lock()` のキーも別になるため、長いアップロード中に `run` / `custom` の台本レビューがブロックされない。

| 環境変数 | 既定値 | 用途 |
|---|---|---|
| `REVIEW_VIDEO_PROFILE` | `C:\Users\neoen\.chrome-automation-video` | 動画レビュー用 `--user-data-dir` |
| `REVIEW_VIDEO_PROFILE_DIR` | 空 | 指定時だけ `--profile-directory` を付ける |
| `REVIEW_VIDEO_CDP_PORT` | なし | 未指定なら OS が空きポートを割り当て、実行中は固定する |

台本レビュー側の `REVIEW_*` は変更しない。動画用プロファイルは初回に Google ログインが必要。`REVIEW_CLOSE_TABS=1` のときだけ、動画プロファイルのレビュータブも閉じる。

### 2. アップロード待ちは状態で待ち、上限を超えても送信する

`_attach_video()` の固定10秒待ちを廃止し、添付 → 依頼文の入力 → アップロード完了待ち → 送信の順に進める。空の composer では送信ボタンが有効にならないため、送信ボタンの確認は入力後に行う。`_wait_upload_ready()` が2秒間隔で次を確認する。

- ページに「アップロード中」系の表示が無いこと
- Google AI の送信ボタンが有効なこと（添付ファイルの処理が終わった合図）

`--upload-timeout`（既定 3600 秒）を超えたら例外にせず、`[video-review] アップロード完了を確認できませんでした ... 動画なしで送信を続けます` と警告して依頼文を送信する。動画が添付されていなければ AI が「動画が無い」と返答するので、その返答が `review_google_video_<slug>.md` に保存され、利用者が失敗を確認できる。返答文言を検索して自動判定する処理は入れない（文言が変わりやすいため）。

実ブラウザ確認（2026-11-28、ログイン済み `.chrome-automation` プロファイル、`out/test_pack/video.mp4`）: プロンプト入力後・添付なしでは `button[aria-label="送信"]` は有効（disabled 属性なし）だったが、動画を添付すると60秒以上 disabled のままだった。添付チップは即座に現れるため、チップの有無ではなく送信ボタンの有効化を完了判定に使う。

### 3. 回答待ちを独立させる

`--timeout`（既定 600 秒）は送信クリック時から計測する。アップロード待ちの時間に引きずられない。回答が空のまま時間切れの場合は警告を出し、部分返答は従来どおり保存する。

### 4. 進捗と API

`[video-review]` の進捗ログを、開始・アップロード待ち・アップロード状態変化・送信・回答待ち・完了（または回答なし）で stdout に出す。

```python
submit_video(video, prompt, dry_run=False, upload_timeout=3600, timeout=600)
submit(script, target, prompt, dry_run=False, timeout=180, video=None, upload_timeout=3600)
run_one(script, target, prompt, out_dir, slug, video=None, upload_timeout=3600, timeout=600)
finish(video=False)
```

引数なしの既存呼び出しは従来どおり動く。`video` サブコマンドに `--upload-timeout` / `--timeout` を追加する。

## 却下した案

- **900 秒で `TimeoutError`**: それ以上かかるアップロードを切ってしまい、AI の返答も得られない。
- **固定待ちを延長するだけ**: 短い動画で無駄に待ち、長い動画で取りこぼす。

## 検証

`tests/test_review.py` にブラウザ非接触の回帰テストを追加する。

- 動画用プロファイルとポートが台本用と別で、それぞれ固定されること
- CLI の `--upload-timeout` / `--timeout` が `run_one` へ渡ること
- 送信ボタンが有効になるまで待ち、進捗ログが出ること
- 上限超過時に例外を出さず警告して送信を続けること
- `REVIEW_CLOSE_TABS=1` のとき動画用プロファイルが選ばれること

実行コマンド:

```powershell
& 'C:\Users\neoen\AppData\Local\Programs\Python\Python312\python.exe' -m pytest tests/test_review.py tests/test_cdp_lock.py
```
