# 動画制作共通規範 実装計画

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 3 つの YouTube 動画制作プロジェクトで共有する共通規範文書を yt-shorts-kit に置き、README から参照可能にする。

**Architecture:** 正本は `docs/VIDEO_PRODUCTION_STANDARD.md` の 1 ファイル。本文 11 章（共通コア）と付録 A/B/C（差分・マッピング・チェックリスト）で構成する。規約ゲート・承認・公開処理はコードに入れず、各プロジェクトの既存バリデータに任せる。

**Tech Stack:** Markdown のみ。コード・テスト・設定ファイルの変更なし。

---

### Task 1: 本文 0〜3 章を書く

**Files:**
- Create: `docs/VIDEO_PRODUCTION_STANDARD.md`

**Step 1: 文書の見出し・0 章（地位と適用範囲）を書く**

正本のパス、対象 3 リポジトリ、共通コアと各論付録の別、「規約ゲート・承認・公開処理は kit に入れない」境界を明記する。

**Step 2: 1 章（基本原則）を書く**

推測禁止・確認済みの定義・数値/固有名詞/因果の危険・AI 回答の扱い・未確認の保持・生成成功≠投稿可・確認範囲の分離・git 記録・元成果物の保護・公開判断の独自変更禁止を、3 リポジトリの共通項として箇条書きにする。

**Step 3: 2 章（制作フローとゲート）と 3 章（出典・事実）を書く**

フローは企画→既出→出典→台本→レビュー→音声→字幕→描画→QC→人間レビュー→公開→記録。委任先の Self-read を明記。3 章は `primary` / `ai_assistant` の使い分け、原文を開いた URL、組織名明示、自計算の明記、留保、日付、訂正、既出チェックを書く。

**Step 4: 検証**

Run: `Select-String -Path docs/VIDEO_PRODUCTION_STANDARD.md -Pattern '^## ' | Measure-Object`
Expected: 0〜3 章の見出しが存在する。

---

### Task 2: 本文 4〜8 章を書く

**Files:**
- Modify: `docs/VIDEO_PRODUCTION_STANDARD.md`

**Step 1: 4 章（台本・構成）を書く**

9:16・30〜45 秒・5〜7 シーンを既定とし、syowa の 38 秒・無ナレーションは付録 A に委ねる。0–3 秒の言葉での先出し、結論カード禁止、主張最大 3、25–30 秒の転換、末尾定型文禁止、テロップ 2 行、音声・字幕・時刻 1 対 1 を書く。

**Step 2: 5 章（素材・背景・権利）を書く**

背景は動画のみ、静止画は前景フリップのみ、同一背景の使い回し禁止、FreeVideo 1 ジョブずつ、AI 開示、ライセンス URL/クレジット、権利未確認クリップ禁止を書く。

**Step 3: 6 章（音声・字幕・技術 QC）と 7 章（レビューと受け入れ）を書く**

-14 LUFS ±1 / TP≤-1、全編デコード、実聴、SRT 同期、略語展開、スマホ可読性。レビューは AI 指摘の裏取り、1 サイクル 1 リビルド、指摘の分類、別ゲート、不合格時の扱い、例外記録。

**Step 4: 8 章（公開・アップロード）を書く**

既定非公開、channel_id 照合、合成メディア開示、JST 予約と年号確認、同一 slug の `--replace`、ID 台帳、プレースホルダ拒否。

**Step 5: 検証**

Run: `Select-String -Path docs/VIDEO_PRODUCTION_STANDARD.md -Pattern '^## ' | Measure-Object`
Expected: 0〜8 章の見出しが存在する。

---

### Task 3: 本文 9〜11 章と付録を書く

**Files:**
- Modify: `docs/VIDEO_PRODUCTION_STANDARD.md`

**Step 1: 9 章（エージェント運用）・10 章（コード・設定の境界）・11 章（変更手続き）を書く**

役割の起動・二重作業禁止・ファイル受け渡し・Self-read・git 記録。コアは kit のみ・shim は薄く・固有値は channel.toml・環境変数・依存方向・両方 pytest・kit 先 push・Golden 更新・未コミット編集禁止。改訂はオーナー判断・CHANGELOG・祖父扱い・例外記録。

**Step 2: 付録 A（差分マトリクス）を書く**

言語／尺／ナレーション有無／背景生成手段／レビュー先／アップロード手段を 3 列で対比する。syowa は git・コード無し、GUI 生成・手動投稿・10 項目レビューをそのまま記載する。

**Step 3: 付録 B（既存文書マッピング）と付録 C（公開前チェックリスト）を書く**

B は章ごとの根拠ファイルを対応表にする。C は 3 プロジェクト共通の最小チェックリストにし、各プロジェクトの既存チェック表は残す旨を書く。

**Step 4: 検証**

Run: `Select-String -Path docs/VIDEO_PRODUCTION_STANDARD.md -Pattern '^## ' | Measure-Object`
Expected: 11 章と付録 A/B/C の見出しがすべて存在する。

---

### Task 4: README に参照を追加する

**Files:**
- Modify: `README.md`（方針セクションに 1 行）

**Step 1: 共通規範へのリンクを 1 行追加する**

「動画制作の共通規範は `docs/VIDEO_PRODUCTION_STANDARD.md` を正本とする。規約ゲート・承認・公開処理は各プロジェクトに残す。」を追加する。

**Step 2: 検証**

Run: `Select-String -Path README.md -Pattern 'VIDEO_PRODUCTION_STANDARD.md'`
Expected: 1 行ヒットする。

---

### Task 5: 全体検証とコミット

**Files:**
- `docs/VIDEO_PRODUCTION_STANDARD.md`
- `README.md`

**Step 1: 差分範囲を確認する**

Run: `git status --short` および `git diff --stat`
Expected: 新しい規範文書と README の変更のみ。`ytcore/vp_lock.py` と `WATCHDOG.yml` は既存の未コミット変更として残り、ステージされない。

**Step 2: 境界との矛盾を確認する**

Run: `Select-String -Path README.md -Pattern '規約ゲート・承認・公開の処理はここに入れない'`
Expected: 既存記述が残っており、規範文書も同じ立場を書いている。

**Step 3: pytest を回す（コード変更なしのため回帰確認のみ）**

Run: `& 'C:\Users\neoen\AppData\Local\Programs\Python\Python312\python.exe' -m pytest -q`
Expected: 既存の失敗が増えていない。失敗があれば、規範文書では説明せず現状として記録する。

**Step 4: コミットする**

```bash
git add docs/VIDEO_PRODUCTION_STANDARD.md README.md
git diff --cached --stat
git commit -m "docs: 動画制作の共通規範を追加"
```

Expected: 2 ファイルのみのコミット。
