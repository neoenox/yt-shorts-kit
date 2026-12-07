# Ask Studio アカウント切り替え・手動フォールバック 実装計画

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** `ytkit.review studio` が質問前に必ず対象チャンネルへ切り替え、送信が難しい場合はプロンプト全文をユーザーに渡して手動送信を依頼する。

**Architecture:** `ytkit/review/studio.py` にチャンネル ID 必須化・URL 切り替え・`ManualSubmissionRequired` を追加し、`ask` がそれを捕捉して stdout にプロンプトを表示する。CLI は空返答時にファイルを書かず終了コード 1 を返す。Chrome/CDP の技術エラーは従来どおり例外。

**Tech Stack:** Python 3.12, pytest, Playwright sync API（CDP 接続）, Windows PowerShell

---

### Task 1: チャンネル ID 必須化と URL 生成の失敗テスト

**Files:**
- Modify: `E:\yt-shorts-kit\tests\test_review.py`（Ask Studio セクション）

**Step 1: Write the failing test**

既存の `test_studio_dry_run` の直後に次を追加する。

```python
def test_studio_requires_channel_id(monkeypatch):
    from ytkit.review import studio
    monkeypatch.delenv('STUDIO_CHANNEL_ID', raising=False)
    try:
        studio.ask('テスト質問')
    except ValueError as e:
        assert 'チャンネルID' in str(e)
    else:
        raise AssertionError('ValueError が出ない')


def test_studio_channel_url():
    from ytkit.review import studio
    assert studio._channel_url('UC123') == (
        'https://studio.youtube.com/channel/UC123/analytics/hub_overview')
```

**Step 2: Run test to verify it fails**

Run: `& 'C:\Users\neoen\AppData\Local\Programs\Python\Python312\python.exe' -m pytest -q tests/test_review.py -k "studio_requires_channel_id or studio_channel_url"`
Expected: FAIL（`ValueError が出ない` / `_channel_url` が無い）

**Step 3: Write minimal implementation**

`E:\yt-shorts-kit\ytkit\review\studio.py` に次を追加・変更する。

```python
STUDIO_URL = 'https://studio.youtube.com/'

def _channel_url(channel_id):
    return f'{STUDIO_URL}channel/{channel_id}/analytics/hub_overview'

def ask(question, channel_id=None, timeout=180, dry_run=False):
    """Ask Studio に質問して返答本文を返す。"""
    if not question or not question.strip():
        raise ValueError('質問が空です')
    if dry_run:
        return question
    cid = channel_id or os.environ.get('STUDIO_CHANNEL_ID')
    if not cid:
        raise ValueError('--channel-id または STUDIO_CHANNEL_ID でチャンネルIDを指定してください')
    with cdp_lock.profile_lock(_profile_key()):
        return _ask_locked(question, cid, timeout)
```

`_ask_locked` のシグネチャを `def _ask_locked(question, channel_id, timeout):` に変える（中身は次のタスクで更新）。

**Step 4: Run test to verify it passes**

Run: 同じ pytest コマンド
Expected: 2 passed

**Step 5: Commit**

```powershell
git add tests/test_review.py ytkit/review/studio.py
git commit -m "feat(review): Ask Studio に対象チャンネルIDを必須化"
```

---

### Task 2: アカウント切り替えと不一致検知

**Files:**
- Modify: `E:\yt-shorts-kit\ytkit\review\studio.py`
- Test: `E:\yt-shorts-kit\tests\test_review.py`

**Step 1: Write the failing test**

```python
def test_studio_switches_channel(monkeypatch):
    from ytkit.review import studio

    class Page:
        def __init__(self, url_after):
            self.url = 'https://studio.youtube.com/'
            self.url_after = url_after
            self.visited = []

        def goto(self, url, wait_until=None):
            self.visited.append((url, wait_until))
            self.url = self.url_after

        def wait_for_timeout(self, ms):
            pass

    pg = Page('https://studio.youtube.com/channel/UC123/analytics/hub_overview')
    studio._switch_account(pg, 'UC123')
    assert pg.visited[0][0] == studio._channel_url('UC123')

    wrong = Page('https://studio.youtube.com/channel/UC999/analytics/hub_overview')
    try:
        studio._switch_account(wrong, 'UC123')
    except studio.ManualSubmissionRequired as e:
        assert 'チャンネル' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
```

**Step 2: Run test to verify it fails**

Run: `pytest ... -k studio_switches_channel`
Expected: FAIL（`_switch_account` / `ManualSubmissionRequired` が無い）

**Step 3: Write minimal implementation**

```python
class ManualSubmissionRequired(RuntimeError):
    """Ask Studio への送信をユーザーに委譲する合図。"""


def _switch_account(pg, channel_id):
    """対象チャンネルの Studio 画面へ移動し、URL で切り替えを確認する。"""
    pg.goto(_channel_url(channel_id), wait_until='domcontentloaded')
    pg.wait_for_timeout(12000)
    if channel_id not in pg.url:
        raise ManualSubmissionRequired(
            f'対象チャンネル（{channel_id}）に切り替わりませんでした')
```

`_ask_locked` のページ選択を「対象 ID を含むタブを優先」にし、`_switch_account(pg, channel_id)` をパネルを開く前に呼ぶ。新規ページ作成時だけの 12 秒待ちは `_switch_account` に移すため削除する。

**Step 4: Run test to verify it passes**

Expected: 1 passed

**Step 5: Commit**

```powershell
git add ytkit/review/studio.py tests/test_review.py
git commit -m "feat(review): Ask Studio の対象チャンネルへ開き直してから質問する"
```

---

### Task 3: 送信障害時のプロンプト表示

**Files:**
- Modify: `E:\yt-shorts-kit\ytkit\review\studio.py`
- Test: `E:\yt-shorts-kit\tests\test_review.py`

**Step 1: Write the failing tests**

```python
def test_studio_open_panel_timeout_asks_manual(monkeypatch):
    from ytkit.review import studio

    class Locator:
        def count(self):
            return 0

        def first(self):
            return self

    class Page:
        def __init__(self):
            self.ticks = 0

        def locator(self, selector):
            return Locator()

        def get_by_text(self, text, exact=False):
            return Locator()

        def wait_for_timeout(self, ms):
            self.ticks += 1

    clock = iter([0, 0, 61])
    monkeypatch.setattr(studio, 'time', type('T', (), {'time': lambda: next(clock)})())
    try:
        studio._open_panel(Page())
    except studio.ManualSubmissionRequired as e:
        assert '入力欄' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')


def test_ask_prints_prompt_on_manual_required(monkeypatch, capsys):
    from ytkit.review import studio
    monkeypatch.setenv('STUDIO_CHANNEL_ID', 'UC123')
    monkeypatch.setattr(studio, '_ask_locked',
                        lambda q, cid, t: (_ for _ in ()).throw(
                            studio.ManualSubmissionRequired('入力欄が出ない')))
    assert studio.ask('手動用プロンプト') == ''
    out = capsys.readouterr().out
    assert '手動用プロンプト' in out
    assert '貼り付けて送信してください' in out
    assert 'UC123' in out
```

**Step 2: Run test to verify it fails**

Expected: FAIL（`_open_panel` が `TimeoutError` を投げる／`ask` が例外を捕捉しない）

**Step 3: Write minimal implementation**

- `_open_panel` の待ちループの末尾を `raise ManualSubmissionRequired('Ask Studio の入力欄が出ませんでした')` に変更する。
- 送信ボタン待ちループの後に次を追加する。

```python
if send.get_attribute('disabled') is not None:
    raise ManualSubmissionRequired('送信ボタンが有効になりませんでした')
```

- `_wait_answer` の戻り値を確認し、空なら `raise ManualSubmissionRequired('返答を取得できませんでした')` する。
- `ask` を次ように変更する。

```python
def ask(question, channel_id=None, timeout=180, dry_run=False):
    if not question or not question.strip():
        raise ValueError('質問が空です')
    if dry_run:
        return question
    cid = channel_id or os.environ.get('STUDIO_CHANNEL_ID')
    if not cid:
        raise ValueError('--channel-id または STUDIO_CHANNEL_ID でチャンネルIDを指定してください')
    with cdp_lock.profile_lock(_profile_key()):
        try:
            return _ask_locked(question, cid, timeout)
        except ManualSubmissionRequired as e:
            print(_manual_message(question, str(e), cid))
            return ''


def _manual_message(question, reason, channel_id):
    return '\n'.join([
        f'Ask Studio にプロンプトを送信できませんでした（{reason}）。',
        f'次のプロンプトを {channel_id} の Ask Studio に貼り付けて送信してください。',
        '--- プロンプトここから ---',
        question,
        '--- プロンプトここまで ---',
    ])
```

**Step 4: Run test to verify it passes**

Expected: 2 passed

**Step 5: Commit**

```powershell
git add ytkit/review/studio.py tests/test_review.py
git commit -m "feat(review): Ask Studio 送信困難時にプロンプトを表示して手動依頼"
```

---

### Task 4: CLI の ID 受け渡しと空返答の扱い

**Files:**
- Modify: `E:\yt-shorts-kit\ytkit\review\__main__.py`
- Test: `E:\yt-shorts-kit\tests\test_review.py`

**Step 1: Write the failing tests**

```python
def test_studio_cli_passes_channel_id(tmp_path, monkeypatch):
    from ytkit.review import __main__ as cli
    from ytkit.review import studio
    seen = {}
    monkeypatch.setattr(studio, 'ask',
                        lambda q, **kw: seen.update(kw) or '返答本文')
    rc = cli.main(['studio', '質問文', '--channel-id', 'UC777',
                   '--slug', 'x', '--out-dir', str(tmp_path)])
    assert rc == 0
    assert seen['channel_id'] == 'UC777'
    assert (tmp_path / 'ask_studio_x.md').read_text(encoding='utf8') == '返答本文'


def test_studio_cli_empty_answer_writes_no_file(tmp_path, monkeypatch):
    from ytkit.review import __main__ as cli
    from ytkit.review import studio
    monkeypatch.setattr(studio, 'ask', lambda q, **kw: '')
    rc = cli.main(['studio', '質問文', '--slug', 'x', '--out-dir', str(tmp_path)])
    assert rc == 1
    assert not (tmp_path / 'ask_studio_x.md').exists()
```

**Step 2: Run test to verify it fails**

Expected: FAIL（`--channel-id` が未定義／空返答でもファイルができる）

**Step 3: Write minimal implementation**

`__main__.py` の studio サブパーサーに `st.add_argument('--channel-id', help='対象チャンネルID（既定 STUDIO_CHANNEL_ID）')` を追加。`main` の studio 分岐を次に変更する。

```python
answer = ask_studio(question, channel_id=a.channel_id,
                    timeout=a.timeout, dry_run=a.dry_run)
if a.dry_run:
    print(answer)
    return 0
if not answer:
    return 1  # 手動送信の依頼は ask 側が stdout に出している
```

**Step 4: Run test to verify it passes**

Expected: 2 passed

**Step 5: Commit**

```powershell
git add ytkit/review/__main__.py tests/test_review.py
git commit -m "feat(review): studio CLI に --channel-id を追加し空返答を保存しない"
```

---

### Task 5: ドキュメントと全体検証

**Files:**
- Modify: `E:\yt-shorts-kit\README.md`（「Ask Studio に質問する」節）

**Step 1: Update README**

- 使用例に `--channel-id UC...` を入れる。
- 設定一覧に `STUDIO_CHANNEL_ID` を追加し、実実行では必須であることを明記。
- 手動フォールバック（入力欄不出・送信不可・ログイン/CAPTCHA 等の手操作・返答タイムアウト）でプロンプト全文を表示し、返答ファイルを作らないことを説明。

**Step 2: Run the full suite in this repo**

Run: `& 'C:\Users\neoen\AppData\Local\Programs\Python\Python312\python.exe' -m pytest -q`
Expected: すべて passed（skipped があれば理由を記録）

**Step 3: Check diff scope**

Run: `git diff --stat; git status --short`
Expected: 変更は `ytkit/review/studio.py`, `ytkit/review/__main__.py`, `tests/test_review.py`, `README.md` のみ（`WATCHDOG.yml` は触らない）

**Step 4: Commit**

```powershell
git add README.md
git commit -m "docs: Ask Studio のチャンネル指定と手動フォールバックを記載"
```

---

## 完了条件

- チャンネル ID が無い実実行は停止する
- 対象 channel URL へ移動し、URL 不一致なら手動依頼になる
- 入力欄不出・送信不可・返答タイムアウトでプロンプト全文が stdout に出る
- 空返答時に `ask_studio_<slug>.md` が作られない
- 既存の dry-run と `--question-file` が壊れていない
- このリポジトリの pytest が通る