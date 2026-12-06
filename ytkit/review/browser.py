"""Playwright で ChatGPT / Google AI に台本・動画を送り、返答を取る。

Chrome は CDP 経由で接続する。環境変数は次を参照:
    REVIEW_CDP_PORT / REVIEW_PROFILE / REVIEW_PROFILE_DIR / CHROME_PATH  (台本レビュー)
    REVIEW_VIDEO_CDP_PORT / REVIEW_VIDEO_PROFILE / REVIEW_VIDEO_PROFILE_DIR  (動画レビュー)
動画レビューは長いアップロードで台本レビューをブロックしないよう、別プロファイルを使う。
"""
import os
import socket
import subprocess
import time
from pathlib import Path
from ytkit import cdp_lock

TARGETS = {
    'chatgpt': {
        'url': 'https://chatgpt.com/',
        'composer': 'div.ProseMirror[contenteditable="true"], #prompt-textarea',
        'send': 'button[data-testid="send-button"], button[aria-label*="送信"], button[aria-label*="Send"]',
        'reply': 'div[data-message-author-role="assistant"]',
        'busy': 'button[data-testid="stop-button"], button[aria-label*="停止"]',
    },
    'google': {
        'url': 'https://www.google.com/ai/',
        'composer': '[aria-label="質問する"]',
        'send': 'button[aria-label="送信"]',
        'reply': 'body',
        'busy': '',
    },
}

TRAILING_UI = (
    'AI モードが質問について考えています',
    'AI モードが回答を生成しています',
    'AI は不正確な情報を表示することがあるため',
    'パーソナライズなしで試す',
    'All items removed from input context.',
    '前のプロンプトにスキップする',
    'AI モードの回答が作成されました',
)


_port_cache = None
_video_port_cache = None

# 環境変数名: (ポート, プロファイル, プロファイルディレクトリ, 既定プロファイル)
SETTINGS = {
    False: ('REVIEW_CDP_PORT', 'REVIEW_PROFILE', 'REVIEW_PROFILE_DIR',
            r'C:\Users\neoen\.chrome-automation'),
    True: ('REVIEW_VIDEO_CDP_PORT', 'REVIEW_VIDEO_PROFILE', 'REVIEW_VIDEO_PROFILE_DIR',
           r'C:\Users\neoen\.chrome-automation-video'),
}

def _free_port():
    """OS に空きポートを聞く。候補数に上限は無い。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _port(video=False):
    """動画レビューは別のポートを使い、同じ実行内ではそれぞれ固定する。"""
    global _port_cache, _video_port_cache
    if video:
        if _video_port_cache is None:
            explicit = os.environ.get(SETTINGS[True][0])
            _video_port_cache = int(explicit) if explicit else _free_port()
        return _video_port_cache
    if _port_cache is None:
        explicit = os.environ.get(SETTINGS[False][0])
        _port_cache = int(explicit) if explicit else _free_port()
    return _port_cache


def _cdp(video=False):
    return f'http://127.0.0.1:{_port(video)}'


def _profile_key(target=None, video=False):
    _, profile_env, dir_env, default = SETTINGS[video]
    base = (os.environ.get(profile_env, default), os.environ.get(dir_env, ''))
    return base if target is None else base + (target,)


def _ensure_chrome(url, video=False):
    try:
        socket.create_connection(('127.0.0.1', _port(video)), 1).close()
        return
    except OSError:
        pass
    exe = os.environ.get(
        'CHROME_PATH',
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    )
    _, profile_env, dir_env, default = SETTINGS[video]
    profile = os.environ.get(profile_env, default)
    if not Path(exe).exists():
        raise FileNotFoundError(f'Chrome が無い: {exe}')
    directory = os.environ.get(dir_env, '')
    args = [exe, f'--remote-debugging-port={_port(video)}',
            f'--user-data-dir={profile}', '--minimize']
    if directory:
        args.append(f'--profile-directory={directory}')
    args.append(url)
    subprocess.Popen(args)


def _enabled_send(pg, selector):
    locator = pg.locator(selector)
    for i in range(locator.count()):
        btn = locator.nth(i)
        if btn.is_visible() and btn.get_attribute('disabled') is None:
            return btn
    return None


def _wait_enabled_send(pg, selector, limit=240):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        btn = _enabled_send(pg, selector)
        if btn is not None:
            return btn
        pg.wait_for_timeout(2000)
    raise TimeoutError('送信ボタンが有効にならない')


def _body(pg):
    """ページ本体。bsk のオーバーレイ内の body は除く。

    検索の AI モードでは遷移中に main が消えることがあるため、
    見えている main が無ければ body を使う。
    """
    main = pg.locator('main')
    for i in range(main.count()):
        if main.nth(i).is_visible():
            return main.nth(i)
    return pg.locator('body:not(browser-skill-overlay body)').first


def _visible_composer(pg, selector, limit=30):
    """実際に見えている入力欄を返す。

    Google の AI モードは同じ aria-label の要素を隠し要素も含めて複数持つ。
    .first は隠れた複製を指すことがあり、そこへ入力すると本文が空のまま
    送信ボタンが有効にならない。"""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        loc = pg.locator(selector)
        for i in range(loc.count()):
            el = loc.nth(i)
            if not el.is_visible():
                continue
            if (el.bounding_box() or {}).get('height', 0) >= 20:
                return el
        pg.wait_for_timeout(1000)
    raise TimeoutError('入力欄が見つからない')


def _editable(pg, selector):
    """実際に文字を受け取る入力欄を返す（textarea / contenteditable を優先）。"""
    loc = pg.locator(f'textarea, [contenteditable="true"], {selector}')
    for i in range(loc.count()):
        el = loc.nth(i)
        if el.is_visible() and (el.bounding_box() or {}).get('height', 0) >= 20:
            return el
    return None


def _enter_prompt(pg, selector, prompt, send_selector, limit=300):
    """入力欄へ依頼文を入れ、送信ボタンが有効になるまで待つ。

    Google の AI モードは同じ aria-label の要素を隠し要素込みで複数持つ。
    aria-label の要素は入力を受け取らないことがあるため textarea を優先する。
    動画を添付した場合は処理が終わるまで送信ボタンが無効なので、待ち時間を確保する。
    """
    el = _editable(pg, selector)
    if el is None:
        raise TimeoutError('入力欄が見つからない')
    el.click()
    pg.wait_for_timeout(300)
    pg.keyboard.insert_text(prompt)
    pg.wait_for_timeout(800)
    _wait_enabled_send(pg, send_selector, limit=limit)


def _google_answer(pg, timeout):
    """返答本文が3回連続で変わるまで待つ（既定の途中経由を拾わない）。"""
    mark = 'に対する AI モードの回答'
    target = _body(pg)
    end = time.time() + timeout
    last = ''
    while time.time() < end:
        pg.wait_for_timeout(3000)
        body = target.inner_text()
        i = body.rfind(mark)
        answer = body[i + len(mark):].strip() if i >= 0 else ''
        done = 'AI モードの回答が作成されました' in body
        if len(answer) > 20 and done:
            for ui in TRAILING_UI:
                answer = answer.replace(ui, '').strip()
            return answer
        last = answer
    return last


def _chatgpt_answer(pg, before, timeout):
    """送信前の本文との差分から返答を取り出す。

    ChatGPT の DOM は日々変わるので、特定の role 属性に依存しない。
    """
    end = time.time() + timeout
    last = ''
    stable = 0
    main = _body(pg)
    while time.time() < end:
        pg.wait_for_timeout(3000)
        text = main.inner_text()
        answer = text[len(before):].strip() if text.startswith(before) else text.strip()
        i = answer.rfind('あなたの発言:')
        if i >= 0:
            answer = answer[i + len('あなたの発言:'):].strip()
        if answer and answer == last:
            stable += 1
        else:
            stable, last = 0, answer
        if stable >= 2 and len(last) > 80:
            return last
    return last


UPLOADING_MARKERS = ('アップロード中', 'Uploading', 'ファイルを処理中', 'Processing file')


def _norm_text(value):
    """比較用に英数字だけを残す。innerText はファイル名を改行や空白で分割する。"""
    return ''.join(ch for ch in value if ch.isalnum()).lower()


def _video_profile():
    """動画レビュー用の Chrome プロファイルのパス。"""
    _, profile_env, _, default = SETTINGS[True]
    return os.environ.get(profile_env, default)


def _login_state(pg, limit=10):
    """Google にログインしているかを 'in' / 'out' / 'unknown' で返す。

    匿名のままだと動画のアップロードが回数制限に掛かり、添付は成功したように
    見えるのに AI が「動画が添付されていません」と答える（2026-12-04 に4連続）。
    """
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if pg.locator('a[href*="ServiceLogin"]').count():
            return 'out'
        if pg.locator('a[aria-label*="Google アカウント"], '
                      'a[aria-label*="Google Account"]').count():
            return 'in'
        pg.wait_for_timeout(1000)
    return 'unknown'


def _require_login(state):
    """動画レビューはログインを前提にする。未ログインなら送信前に止める。

    止めずに送ると、添付が無いまま回答が返り、それをレビュー結果として保存してしまう。
    REVIEW_ALLOW_ANONYMOUS=1 のときだけ警告して続行する。
    """
    if state == 'in':
        return
    detail = '未ログイン（匿名）' if state == 'out' else 'ログイン状態を確認できない'
    msg = (f'[video-review] {detail}: {_video_profile()} で Google にログインしてください。'
           '匿名の動画アップロードは回数制限があり、動画が添付されないまま'
           '「動画が添付されていません」という回答になることがあります')
    if os.environ.get('REVIEW_ALLOW_ANONYMOUS', '').lower() in ('1', 'true', 'yes'):
        print(msg + '（REVIEW_ALLOW_ANONYMOUS により続行）', flush=True)
        return
    if state == 'out':
        raise RuntimeError(msg)
    print(msg, flush=True)


def _chip_attached(pg, name):
    """添付チップ（aria-label にファイル名を含む要素）が DOM にあるか。

    本文の文字列一致だけだと、アップロードがサーバー側で拒否されても
    チップの文字で「添付済み」に見える。要素の存在で確かめる。
    """
    try:
        return bool(pg.evaluate(
            '(name) => Array.from(document.querySelectorAll("[aria-label]"))'
            '.some(el => (el.getAttribute("aria-label") || "").includes(name))', name))
    except Exception:
        return False


def _wait_attached(pg, path, timeout=3600, poll=3):
    """添付した動画が入力欄に載り、アップロード中表示が消えるまで待つ。

    送信ボタンの有効化は依頼文を入れるまで起きないので、完了判定に使わない。
    時間を超えても例外にせず、警告を出して入力へ進む。
    """
    name = Path(path).name
    stem = Path(path).stem
    end = time.monotonic() + timeout
    started = False
    state = ''
    while time.monotonic() < end:
        pg.wait_for_timeout(poll * 1000)
        if not started:
            print(f'[video-review] 動画のアップロードを待機中: {name}', flush=True)
            started = True
        try:
            body = _body(pg).inner_text()
        except Exception:
            body = ''
        uploading = any(marker in body for marker in UPLOADING_MARKERS)
        flat = _norm_text(body)
        chip = _chip_attached(pg, name)
        attached = chip or _norm_text(stem) in flat or _norm_text(name) in flat
        current = 'uploading' if uploading else ('attached' if attached else 'waiting-attach')
        if current != state:
            print(f'[video-review] {current}', flush=True)
            state = current
        if attached and not uploading:
            print('[video-review] アップロード完了' + ('（チップ確認）' if chip else ''), flush=True)
            return
    print(f'[video-review] アップロード完了を確認できませんでした（{timeout} 秒）。'
          '動画なしで送信を続けます', flush=True)


def _attach_video(pg, path):
    """Google AI に動画を添付する。アップロード完了待ちは呼び出し側が行う。"""
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f'動画が無い: {p}')
    pg.locator('button[aria-label="ファイルとツールを追加し、モデルを選択します"]').first.click()
    pg.wait_for_timeout(1500)
    inputs = pg.locator('input[type=file]')
    target = None
    for i in range(inputs.count()):
        inp = inputs.nth(i)
        accept = inp.get_attribute('accept') or ''
        if not accept:
            target = inp
            break
    if target is None:
        target = inputs.last
    target.set_input_files(str(p))


def submit(script, target, prompt, dry_run=False, timeout=180, video=None,
           upload_timeout=3600):
    """prompt を target に送り、返答本文を返す。dry_run なら prompt をそのまま返す。

    video を渡すと Google AI に動画を添付してから送る。動画のみ別プロファイルを使い、
    upload_timeout は添付待ち（超過しても送信を続ける）、timeout は回答待ちに使う。
    """
    if target not in TARGETS:
        raise ValueError(f'未知の target: {target}')
    if dry_run:
        return prompt
    if video and target != 'google':
        raise ValueError('動画添付は google のみ対応')
    with cdp_lock.profile_lock(_profile_key(target, video is not None)):
        return _submit_locked(script, target, prompt, timeout, video, upload_timeout)


def _connect_browser(cfg, video=False):
    """同じプロファイルの Chrome 起動と CDP 接続だけを直列化する。"""
    with cdp_lock.profile_lock(_profile_key(video=video)):
        _ensure_chrome(cfg['url'], video)
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        try:
            browser = connect_cdp(p, _cdp(video))
        except Exception:
            p.stop()
            raise
        return p, browser


def connect_cdp(p, cdp_url, tries=15, delay=2):
    """Chrome 起動直後は CDP ポートが開くまで数秒かかることがある（ECONNREFUSED）。
    connect_over_cdp を遅延付きでリトライする。失敗時は最後の例外を投げる。"""
    last = None
    for _ in range(tries):
        try:
            return p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            last = e
            time.sleep(delay)
    raise last



def _submit_locked(script, target, prompt, timeout, video, upload_timeout=3600):
    """target 固有のロック取得済みの送信本体。"""
    cfg = TARGETS[target]
    p, browser = _connect_browser(cfg, video is not None)
    try:
        pg = browser.contexts[0].new_page()
        try:
            pg.goto(cfg['url'], wait_until='domcontentloaded')
            pg.wait_for_timeout(8000)
            pg.bring_to_front()
            if video:
                _require_login(_login_state(pg))
                _attach_video(pg, video)
                _wait_attached(pg, video, upload_timeout)
            _enter_prompt(pg, cfg['composer'], prompt, cfg['send'], upload_timeout)
            before = ''
            if target == 'chatgpt':
                before = _body(pg).inner_text()
            _wait_enabled_send(pg, cfg['send'], limit=upload_timeout).click()
            if video:
                print('[video-review] 依頼文を送信し、回答を待機中', flush=True)
            if target == 'google':
                return _google_answer(pg, timeout)
            return _chatgpt_answer(pg, before, timeout)
        finally:
            pg.close()
    finally:
        p.stop()


def close_review_tabs(video=False):
    """レビュー用 Chrome の ChatGPT / Google AI タブを全部閉じる。

    親プロセスが、すべてのレビューの完了後に1回だけ呼ぶ。
    video=True なら動画レビュー用プロファイルのタブを閉じる。
    """
    with cdp_lock.profile_lock(_profile_key(video=video)):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(_cdp(video))
            _close_review_tabs(browser)


def _close_review_tabs(browser):
    """レビュー完了後に、ChatGPT / Google AI のタブを全部閉じる。

    レビュー用プロファイル内の対象タブだけを閉じ、ほかのタブは残す。
    """
    for context in browser.contexts:
        for page in list(context.pages):
            url = page.url
            if 'chatgpt.com' in url or 'google.com/ai' in url:
                try:
                    page.close()
                except Exception:
                    pass


def submit_video(video, prompt, dry_run=False, upload_timeout=3600, timeout=600):
    """完成動画を Google AI に送る。アップロード待ちと回答待ちは別タイムアウト。"""
    if dry_run:
        return submit({}, 'google', prompt, dry_run=True)
    print(f'[video-review] レビューを開始: {Path(video).name}', flush=True)
    answer = submit({}, 'google', prompt, dry_run=False, timeout=timeout,
                    video=video, upload_timeout=upload_timeout)
    if len(answer) <= 20:
        print(f'[video-review] 短い返答: {answer.strip()!r}（動画が添付されていない可能性）', flush=True)
    else:
        print(f'[video-review] レビュー完了 ({len(answer)} chars)', flush=True)
    return answer
