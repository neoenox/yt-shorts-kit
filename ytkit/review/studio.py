"""YouTube Studio の Ask Studio に質問し、返答を取る。

指定したアカウントの Chrome プロファイルに CDP で接続する。
    STUDIO_CDP_PORT      既定 9222
    STUDIO_PROFILE       既定 C:\\Users\\neoen\\.chrome-gemienox
    STUDIO_PROFILE_DIR   既定 'Profile 3'
    CHROME_PATH          既定 C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe
"""
import os
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from ytkit import cdp_lock

STUDIO_URL = 'https://studio.youtube.com/'
ASK_LABEL = 'Ask Studio'
COMPOSER = '.ytcpCreatorChatPromptInputPromptBox'
SEND = 'ytcp-icon-button[aria-label="送信"]'
DISCARD = 'AI は不正確な情報を表示することがあります'


def _channel_url(channel_id):
    return f'{STUDIO_URL}channel/{channel_id}/analytics/hub_overview'


class ManualSubmissionRequired(RuntimeError):
    """Ask Studio への送信をユーザーに委譲する合図。"""

    def __init__(self, message, sent=False):
        super().__init__(message)
        self.sent = sent


def _switch_account(pg, channel_id):
    """対象チャンネルの Studio 画面へ移動し、URL で切り替えを確認する。"""
    pg.goto(_channel_url(channel_id), wait_until='domcontentloaded')
    pg.wait_for_timeout(12000)
    parsed = urlparse(pg.url)
    host = parsed.hostname or ''
    on_studio = (host == 'studio.youtube.com'
                 or host.endswith('.studio.youtube.com'))
    on_channel = f'/channel/{channel_id}/' in parsed.path
    if not (on_studio and on_channel):
        raise ManualSubmissionRequired(
            f'対象チャンネル（{channel_id}）の Studio 画面に切り替わりませんでした。'
            'ログインが必要な可能性があります')


_port_cache = None


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _port():
    """明示指定がなければ OS から空きポートを取得して固定する。"""
    global _port_cache
    if _port_cache is None:
        explicit = os.environ.get('STUDIO_CDP_PORT')
        _port_cache = int(explicit) if explicit else _free_port()
    return _port_cache


def _cdp():
    return f'http://127.0.0.1:{_port()}'


def _profile_key():
    return (os.environ.get('STUDIO_PROFILE', r'C:\Users\neoen\.chrome-gemienox'),
            os.environ.get('STUDIO_PROFILE_DIR', 'Profile 3'))


def _open_chrome():
    try:
        socket.create_connection(('127.0.0.1', _port()), 1).close()
        return
    except OSError:
        pass
    exe = os.environ.get('CHROME_PATH',
                         r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    profile = os.environ.get('STUDIO_PROFILE',
                             r'C:\Users\neoen\.chrome-gemienox')
    if not Path(exe).exists():
        raise FileNotFoundError(f'Chrome が無い: {exe}')
    args = [exe, f'--remote-debugging-port={_port()}',
            f'--user-data-dir={profile}', '--minimize']
    directory = os.environ.get('STUDIO_PROFILE_DIR', 'Profile 3')
    if directory:
        args.append(f'--profile-directory={directory}')
    args.append(STUDIO_URL)
    subprocess.Popen(args)


def _body(pg):
    target = pg.locator('main').first
    if not target.count():
        target = pg.locator('body:not(browser-skill-overlay body)').first
    return target


def _visible(locator):
    """先頭だけでなく全一致を走査し、可視な最初の要素を返す。"""
    for i in range(locator.count()):
        item = locator.nth(i)
        try:
            if item.is_visible():
                return item
        except Exception:
            continue
    return None


def _open_panel(pg):
    """Ask Studio パネルを開き、入力欄が出るまで待つ。"""
    pg.bring_to_front()
    clicked = False
    end = time.time() + 60
    while time.time() < end:
        composer = pg.locator(COMPOSER)
        if _visible(composer) is not None:
            return
        if not clicked:
            # 実ページでは button "Ask Studio" が本来の開閉ボタン。
            # 同文本の非表示要素（事前描画された見出しなど）を誤クリックしない。
            target = _visible(pg.get_by_role('button', name=ASK_LABEL))
            if target is None:
                target = _visible(pg.get_by_text(ASK_LABEL, exact=True))
            if target is not None:
                try:
                    target.click()
                except Exception:
                    # 可視でも他要素に隠れてクリックできない場合は待たず手動へ。
                    raise ManualSubmissionRequired(
                        'Ask Studio の入力欄が出ませんでした')
                clicked = True
        pg.wait_for_timeout(1000)
    raise ManualSubmissionRequired('Ask Studio の入力欄が出ませんでした')


def _wait_answer(pg, asked, timeout):
    """質問の後ろにある p 要素を返答として取り出す。"""
    end = time.time() + timeout
    while time.time() < end:
        pg.wait_for_timeout(4000)
        ps = pg.locator('p')
        texts = []
        for i in range(ps.count()):
            try:
                texts.append(ps.nth(i).inner_text().strip())
            except Exception:
                continue
        if asked not in texts:
            continue
        idx = texts.index(asked)
        parts = []
        for s in texts[idx + 1:]:
            if not s or s.startswith(DISCARD):
                break
            if s in ('リクエストを確認しています', 'エラーが発生しました。'):
                continue
            if s == asked:
                continue
            parts.append(s)
        if parts:
            return '\n'.join(parts)
    return ''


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
        try:
            return _ask_locked(question, cid, timeout)
        except ManualSubmissionRequired as e:
            print(_manual_message(question, str(e), cid,
                                  sent=getattr(e, 'sent', False)))
            return ''


def _manual_message(question, reason, channel_id, sent=False):
    if sent:
        second = (f'送信は完了している可能性があります。まず {channel_id} の '
                  'Ask Studio 画面で返答を確認し、未送信の場合のみ次のプロンプトを'
                  '貼り付けて送信してください。')
    else:
        second = f'次のプロンプトを {channel_id} の Ask Studio に貼り付けて送信してください。'
    return '\n'.join([
        f'Ask Studio への質問を自動化できませんでした（{reason}）。',
        second,
        '--- プロンプトここから ---',
        question,
        '--- プロンプトここまで ---',
    ])


def _ask_locked(question, channel_id, timeout):
    """プロファイルロック取得済みの本体。"""
    _open_chrome()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        from ytkit.review.browser import connect_cdp
        browser = connect_cdp(p, _cdp())
        studio_pages = [page for page in browser.contexts[0].pages
                        if 'studio.youtube.com' in page.url]
        pg = next((page for page in studio_pages if channel_id in page.url), None)
        created = False
        if pg is None:
            pg = studio_pages[-1] if studio_pages else None
        if pg is None:
            pg = browser.contexts[0].new_page()
            created = True
        try:
            _switch_account(pg, channel_id)
            _open_panel(pg)
            composer = _visible(pg.locator(COMPOSER))
            if composer is None:
                raise ManualSubmissionRequired('Ask Studio の入力欄が出ませんでした')
            composer.fill(question)
            pg.wait_for_timeout(1000)
            send = pg.locator(SEND).first
            end = time.time() + 90
            while time.time() < end:
                if send.get_attribute('disabled') is None:
                    break
                pg.wait_for_timeout(2000)
            if send.get_attribute('disabled') is not None:
                raise ManualSubmissionRequired('送信ボタンが有効になりませんでした')
            send.click()
            answer = _wait_answer(pg, question, timeout)
            if not answer:
                raise ManualSubmissionRequired('返答を取得できませんでした', sent=True)
            return answer
        finally:
            if created:
                pg.close()
