"""ytkit.review の回帰テスト。ブラウザは触らない。"""
import json

from ytkit.review import build_report, build_prompt, build_video_prompt, load_script
from ytkit.review import browser, report, studio

HONNOJI = {
    'title': 'テスト動画',
    'head': 'テスト',
    'hook': 'フック文',
    'scenes': [
        {'text': '本文1', 'big': '大見出し1', 'sub': 'テロップ1', 'src': '出典1'},
        {'text': '本文2', 'big': '大見出し2', 'src': '出典2'},
    ],
    'claims': [
        {'id': 'c1', 'statement': '主張1', 'source_url': 'https://example.com', 'evidence_note': '確認済み'},
    ],
    'needs_research': ['未確認項目'],
}

RAKUTEN = {
    'title': '楽天テスト',
    'hook': 'フック',
    'scenes': [
        {'narration': 'ナレーション', 'caption': ['テロップA', 'テロップB'], 'visual': '模式図'},
    ],
    'claims': [{'id': 'c2', 'statement': '主張2', 'source_url': 'https://example.org'}],
    'needs_research': [],
}


def _write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')


def test_honnoji_adapter(tmp_path):
    p = tmp_path / 'short_x.json'
    _write_json(p, HONNOJI)
    got = load_script(p, 'honnoji_json', 'honnoji', 'x')
    assert got['project'] == 'honnoji'
    assert got['title'] == 'テスト動画'
    assert got['scenes'][0]['caption'] == 'テロップ1'
    assert got['scenes'][0]['source'] == '出典1'
    assert got['claims'][0]['id'] == 'c1'
    assert got['needs_research'] == ['未確認項目']


def test_rakuten_adapter(tmp_path):
    p = tmp_path / 'result.json'
    _write_json(p, RAKUTEN)
    got = load_script(p, 'rakuten_result', 'rakuten', 'y')
    assert got['title'] == '楽天テスト'
    assert got['scenes'][0]['text'] == 'ナレーション'
    assert got['scenes'][0]['caption'] == 'テロップA / テロップB'
    assert got['claims'][0]['source_url'] == 'https://example.org'


def test_markdown_adapter(tmp_path):
    p = tmp_path / 'SAMPLE_SCRIPT.md'
    p.write_text('# 英語版\n## Scene 1\nFirst line.\nSecond line.\n## Scene 2\nAnother line.\n', encoding='utf8')
    got = load_script(p, 'markdown', 'detour-lab', 'ocean')
    assert got['title'] == '英語版'
    assert len(got['scenes']) == 2
    assert got['scenes'][0]['text'] == 'First line.'
    assert got['claims'] == []


def test_unknown_adapter(tmp_path):
    p = tmp_path / 'x.json'
    _write_json(p, {})
    try:
        load_script(p, 'nope', 'p', 's')
    except ValueError as e:
        assert '未知の adapter' in str(e)
    else:
        raise AssertionError('ValueError が出ない')


def test_prompt_contains_script_and_marker():
    script = dict(HONNOJI, project='honnoji', slug='x')
    for target in ('chatgpt', 'google'):
        text = build_prompt(script, target)
        assert '本文1' in text
        assert '主張1' in text
        assert '===ここまでが台本です===' in text
        assert '表は使わないでください' in text
        assert '書き直さないでください' in text


def test_prompt_unknown_target():
    try:
        build_prompt({'scenes': []}, 'gemini')
    except ValueError as e:
        assert '未知の target' in str(e)
    else:
        raise AssertionError('ValueError が出ない')


def test_browser_dry_run_does_not_touch_browser():
    script = {'project': 'p', 'slug': 's', 'title': 't', 'scenes': [], 'claims': []}
    prompt = 'テスト用プロンプト'
    assert browser.submit(script, 'chatgpt', prompt, dry_run=True) == prompt


def test_report_collects_verdict_and_count(tmp_path):
    root = tmp_path / 'proj'
    out = root / 'out'
    out.mkdir(parents=True)
    (out / 'review_chatgpt_demo.md').write_text(
        '総評: 直してから公開\n重大度: 高\n重大度: 中\n', encoding='utf8')
    (out / 'review_google_demo.md').write_text(
        '総評: 公開可\n重大度: 低\n', encoding='utf8')
    html_path = tmp_path / 'index.html'
    result = report.build_report([str(root)], str(html_path))
    doc = html_path.read_text(encoding='utf8')
    assert result['rows'] == 2
    assert '修正必要' in doc
    assert '公開可' in doc
    assert 'review_chatgpt_demo.md' in doc


def test_report_marks_missing_project(tmp_path):
    root = tmp_path / 'empty'
    root.mkdir()
    out = tmp_path / 'list.html'
    result = report.build_report([str(root)], str(out))
    assert result['rows'] == 0


def test_browser_port_auto_assigned(monkeypatch):
    """明示指定がなければ OS から空きポートを取得する。"""
    from ytkit.review import browser
    monkeypatch.delenv('REVIEW_CDP_PORT', raising=False)
    monkeypatch.setattr(browser, '_port_cache', None)
    port = browser._port()
    assert 1024 < port < 65536
    assert browser._port() == port  # 同じ実行内では固定される


def test_browser_port_explicit(monkeypatch):
    from ytkit.review import browser
    monkeypatch.setenv('REVIEW_CDP_PORT', '9333')
    monkeypatch.setattr(browser, '_port_cache', None)
    assert browser._port() == 9333


def test_studio_port_auto_assigned(monkeypatch):
    from ytkit.review import studio
    monkeypatch.delenv('STUDIO_CDP_PORT', raising=False)
    monkeypatch.setattr(studio, '_port_cache', None)
    port = studio._port()
    assert 1024 < port < 65536
    assert studio._port() == port


def test_studio_dry_run():
    from ytkit.review import ask_studio
    assert ask_studio('テスト質問', dry_run=True) == 'テスト質問'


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


def _studio_switch_page(url_after):
    """_switch_account 用の偽ページ。goto 後に url_after へ遷移したことにする。"""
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

    return Page(url_after)


def test_studio_switches_channel():
    """正しい Studio チャンネル URL なら切り替え成功とみなす。"""
    pg = _studio_switch_page('https://studio.youtube.com/channel/UC123/analytics/hub_overview')
    studio._switch_account(pg, 'UC123')
    assert pg.visited[0] == (studio._channel_url('UC123'), 'domcontentloaded')

    wrong = _studio_switch_page('https://studio.youtube.com/channel/UC999/analytics/hub_overview')
    try:
        studio._switch_account(wrong, 'UC123')
    except studio.ManualSubmissionRequired as e:
        assert '切り替わりませんでした' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')


def test_studio_switch_account_rejects_accountchooser_with_channel_id_in_query():
    """ログイン画面の continue パラメータに ID があっても成功とみなさない。"""
    login_url = ('https://accounts.google.com/v3/signin/accountchooser?continue='
                 'https%3A%2F%2Fstudio.youtube.com%2Fchannel%2FUCN123%2Fanalytics%2Fhub_overview')
    assert 'UCN123' in login_url  # 旧判定（URL 全体の部分文字列）なら通ってしまう
    pg = _studio_switch_page(login_url)
    try:
        studio._switch_account(pg, 'UCN123')
    except studio.ManualSubmissionRequired as e:
        assert 'UCN123' in str(e)
        assert '切り替わりませんでした' in str(e)
        assert 'ログインが必要な可能性があります' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert pg.visited[0] == (studio._channel_url('UCN123'), 'domcontentloaded')


def test_studio_switch_account_checks_host_and_accepts_subdomain():
    """チャンネルパスがあっても別ホストは拒否し、Studio のサブドメインは許可する。"""
    for url in ('https://www.youtube.com/channel/UC123/analytics/hub_overview',
                'https://evil.example.com/channel/UC123/analytics/hub_overview'):
        try:
            studio._switch_account(_studio_switch_page(url), 'UC123')
        except studio.ManualSubmissionRequired as e:
            assert '切り替わりませんでした' in str(e)
        else:
            raise AssertionError(f'ManualSubmissionRequired が出ない: {url}')

    pg = _studio_switch_page(
        'https://foo.studio.youtube.com/channel/UC123/analytics/hub_overview')
    studio._switch_account(pg, 'UC123')  # 例外を出さないこと


def test_studio_ask_locked_selects_target_tab(monkeypatch):
    """Ask Studio のタブ選択をブラウザなしで固定する。"""
    import playwright.sync_api
    from ytkit.review import browser, studio

    def run(urls):
        calls = []

        class FakeNode:
            def __init__(self, selector):
                self.selector = selector

            def is_visible(self):
                return True

            def fill(self, text):
                calls.append(('fill', self.selector, text))

            def get_attribute(self, name):
                return None

            def click(self):
                calls.append(('click', self.selector))

        class FakeLocator:
            def __init__(self, selector):
                self.selector = selector

            def count(self):
                return 1

            def nth(self, i):
                assert i == 0
                return FakeNode(self.selector)

            @property
            def first(self):
                return FakeNode(self.selector)

        class FakePage:
            def __init__(self, url):
                self.url = url
                self.closed = False

            def locator(self, selector):
                return FakeLocator(selector)

            def wait_for_timeout(self, ms):
                pass

            def close(self):
                self.closed = True

        pages = [FakePage(url) for url in urls]

        class FakeContext:
            def __init__(self):
                self.pages = pages
                self.created = []

            def new_page(self):
                page = FakePage('about:blank')
                self.pages.append(page)
                self.created.append(page)
                return page

        context = FakeContext()
        browser_obj = type('B', (), {'contexts': [context]})()

        class FakePlaywright:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        switched = []
        opened = []
        sequence = []
        monkeypatch.setattr(playwright.sync_api, 'sync_playwright', FakePlaywright)
        monkeypatch.setattr(browser, 'connect_cdp', lambda p, cdp: browser_obj)
        monkeypatch.setattr(studio, '_open_chrome', lambda: None)
        monkeypatch.setattr(studio, '_switch_account',
                            lambda pg, cid: (switched.append((pg, cid)), sequence.append('switch')))
        monkeypatch.setattr(studio, '_open_panel',
                            lambda pg: (opened.append(pg), sequence.append('open')))
        monkeypatch.setattr(studio, '_wait_answer', lambda pg, asked, timeout: '回答')
        assert studio._ask_locked('テスト質問', 'UC123', 30) == '回答'
        return pages, context, switched, opened, sequence, calls

    target = 'https://studio.youtube.com/channel/UC123/videos'
    other = 'https://studio.youtube.com/channel/UC999/analytics/hub_overview'

    # (a) 対象チャンネルIDを含むタブは、最後の Studio タブより優先される。
    pages, context, switched, opened, sequence, calls = run(
        [target, 'https://example.com/', other])
    assert switched == [(pages[0], 'UC123')]
    assert opened == [pages[0]]
    assert context.created == []
    assert sequence == ['switch', 'open']
    assert all(not p.closed for p in pages)

    # (b) 対象がなければ最後の Studio タブを使う。
    pages, context, switched, opened, sequence, calls = run(
        [other, 'https://example.com/', 'https://studio.youtube.com/'])
    assert switched == [(pages[2], 'UC123')]
    assert opened == [pages[2]]
    assert context.created == []
    assert all(not p.closed for p in pages)

    # (c) Studio タブがなければ新規ページを作り、切り替えてからパネルを開く。
    pages, context, switched, opened, sequence, calls = run(
        ['https://example.com/', 'https://www.google.com/ai/'])
    assert len(context.created) == 1
    new_page = context.created[0]
    assert switched == [(new_page, 'UC123')]
    assert opened == [new_page]
    assert sequence == ['switch', 'open']
    assert new_page.closed
    assert all(not p.closed for p in pages if p is not new_page)
    assert ('fill', studio.COMPOSER, 'テスト質問') in calls
    assert ('click', studio.SEND) in calls


def test_studio_ask_locked_fills_visible_composer_not_first(monkeypatch):
    """先頭の入力欄が非表示でも可視のほうへ入力し、TimeoutError を漏らさない。"""
    import playwright.sync_api
    from ytkit.review import browser, studio

    _studio_fake_clock(monkeypatch)
    calls = []

    class ComposerNode:
        def __init__(self, name, visible):
            self.name = name
            self._visible = visible

        def is_visible(self):
            return self._visible

        def fill(self, text):
            if not self._visible:
                # 旧コードの .first.fill() 相当: 非表示要素では Playwright が待たされる。
                raise playwright.sync_api.TimeoutError('element is not visible')
            calls.append(('fill', self.name, text))

    class ComposerLocator:
        def __init__(self, nodes):
            self._nodes = nodes

        def count(self):
            return len(self._nodes)

        def nth(self, i):
            return self._nodes[i]

        @property
        def first(self):
            return self._nodes[0]

    hidden = ComposerNode('hidden', False)
    visible = ComposerNode('visible', True)

    class SendNode:
        def get_attribute(self, name):
            assert name == 'disabled'
            return None

        def click(self):
            calls.append(('click', 'send'))

    class FakePage:
        def __init__(self):
            self.url = 'https://studio.youtube.com/channel/UC123/videos'
            self.closed = False

        def locator(self, selector):
            if selector == studio.COMPOSER:
                return ComposerLocator([hidden, visible])
            assert selector == studio.SEND
            return type('Loc', (), {'first': SendNode()})()

        def wait_for_timeout(self, ms):
            pass

        def close(self):
            self.closed = True

    page = FakePage()
    context = type('Ctx', (), {'pages': [page]})()
    browser_obj = type('B', (), {'contexts': [context]})()

    class FakePlaywright:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(playwright.sync_api, 'sync_playwright', FakePlaywright)
    monkeypatch.setattr(browser, 'connect_cdp', lambda p, cdp: browser_obj)
    monkeypatch.setattr(studio, '_open_chrome', lambda: None)
    monkeypatch.setattr(studio, '_switch_account', lambda pg, cid: None)
    monkeypatch.setattr(studio, '_open_panel', lambda pg: None)
    monkeypatch.setattr(studio, '_wait_answer', lambda pg, asked, timeout: '回答')
    assert studio._ask_locked('可視プロンプト', 'UC123', 30) == '回答'
    assert calls == [('fill', 'visible', '可視プロンプト'), ('click', 'send')]


def test_studio_cli_dry_run(tmp_path, capsys):
    from ytkit.review import __main__ as cli
    q = tmp_path / 'q.md'
    q.write_text('チャンネルの調子を教えて', encoding='utf8')
    rc = cli.main(['studio', '--question-file', str(q), '--slug', 'x', '--dry-run'])
    assert rc == 0
    assert 'チャンネルの調子を教えて' in capsys.readouterr().out


def test_custom_prompt_template(tmp_path, capsys):
    """任意のプロンプトの {{ARTICLE}} を本文で置換する。"""
    from ytkit.review import __main__ as cli
    article = tmp_path / 'article.md'
    article.write_text('記事本文ABC', encoding='utf8')
    tpl = tmp_path / 'prompt.md'
    tpl.write_text('校閲してください:\n{{ARTICLE}}\n', encoding='utf8')
    rc = cli.main(['custom', str(article), '--prompt-file', str(tpl),
                   '--slug', 'x', '--target', 'chatgpt', '--dry-run',
                   '--out-dir', str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert '校閲してください' in out
    assert '記事本文ABC' in out
    assert '{{ARTICLE}}' not in out


def test_close_review_tabs_closes_only_targets(monkeypatch):
    """ChatGPT / Google AI のタブだけを閉じ、ほかは残す。"""
    from ytkit.review import browser

    class FakePage:
        def __init__(self, url):
            self.url = url
            self.closed = False

        def close(self):
            self.closed = True

    pages = [
        FakePage('https://chatgpt.com/'),
        FakePage('https://www.google.com/ai/'),
        FakePage('https://youtube.com/studio'),
    ]
    context = type('Ctx', (), {'pages': pages})()
    browser._close_review_tabs(type('B', (), {'contexts': [context]})())
    assert [p.closed for p in pages] == [True, True, False]


def test_video_prompt_has_review_items():
    text = build_video_prompt('テスト動画')
    assert 'テスト動画' in text
    assert '時刻つきで書き起こしてください' in text
    assert '字幕と音声の一致' in text
    assert '公開可' in text and '修正必要' in text


def test_video_prompt_lists_all_nine_items_without_praise():
    text = build_video_prompt('テスト動画')
    items = [
        '(1) 音声の読み間違い・音割れ・無音。',
        '(2) 字幕の表記そのものの違和感。',
        '(3) 字幕と音声の一致と、タイミングのズレ。',
        '(4) 文字の重なり・はみ出し・見切れ・折り返し。',
        '(5) 事実関係と、根拠より強い断定。',
        '(6) 冒頭1〜3秒の引き。',
        '(7) AI映像の不自然さ（文字・人物・現代物の混入）。',
        '(8) 背景映像とテーマの不一致。',
        '(9) 画面下端や右端のUI被り。',
    ]
    for item in items:
        assert item in text, item
    assert '要約・称賛・励ましは不要です。問題点だけを書いてください。' in text


def test_video_dry_run_does_not_touch_browser(tmp_path):
    from ytkit.review import submit_video
    video = tmp_path / 'a.mp4'
    video.write_bytes(b'x')
    prompt = '動画レビュー用プロンプト'
    assert submit_video(str(video), prompt, dry_run=True) == prompt


def test_video_report_pattern(tmp_path):
    root = tmp_path / 'proj'
    out = root / 'out'
    out.mkdir(parents=True)
    (out / 'review_google_video_demo.md').write_text(
        '総評: 公開可\n重大度: 低\n', encoding='utf8')
    rows = report.collect([str(root)])
    assert len(rows) == 1
    assert rows[0]['target'] == 'google-video'
    assert rows[0]['slug'] == 'demo'


def test_both_targets_spawn_two_processes(tmp_path, monkeypatch):
    """--target both は2つの子プロセスを起こし、両方の完了を待つ。"""
    import subprocess
    from ytkit.review import __main__ as cli

    path = tmp_path / 'script.json'
    _write_json(path, HONNOJI)
    calls = []

    class FakeProc:
        def __init__(self, argv, env=None):
            calls.append((argv, env))
            self.argv = argv

        def wait(self):
            return 0

        @property
        def returncode(self):
            return 0

    monkeypatch.setattr(subprocess, 'Popen', FakeProc)
    monkeypatch.setattr(cli, 'finish', lambda **kwargs: None)
    rc = cli.main(['run', str(path), '--adapter', 'honnoji_json',
                   '--project', 'p', '--slug', 's', '--target', 'both',
                   '--out-dir', str(tmp_path)])
    assert rc == 0
    assert len(calls) == 2
    assert '--target' in calls[0][0] and calls[0][0][calls[0][0].index('--target') + 1] == 'chatgpt'
    assert '--target' in calls[1][0] and calls[1][0][calls[1][0].index('--target') + 1] == 'google'
    assert calls[0][1]['REVIEW_CDP_PORT'] == calls[1][1]['REVIEW_CDP_PORT']


def test_ensure_chrome_uses_review_profile_dir(tmp_path, monkeypatch):
    chrome = tmp_path / 'chrome.exe'
    chrome.write_bytes(b'')
    monkeypatch.setenv('CHROME_PATH', str(chrome))
    monkeypatch.setenv('REVIEW_PROFILE', str(tmp_path / 'profile'))
    monkeypatch.setenv('REVIEW_PROFILE_DIR', 'Profile 7')
    monkeypatch.setattr(browser, '_port', lambda video=False: 12345)

    def refuse(*args, **kwargs):
        raise OSError('not listening')

    monkeypatch.setattr(browser.socket, 'create_connection', refuse)
    calls = []
    monkeypatch.setattr(browser.subprocess, 'Popen', lambda args: calls.append(args))

    browser._ensure_chrome('https://chatgpt.com/')
    assert calls[0][0] == str(chrome)
    assert '--remote-debugging-port=12345' in calls[0]
    assert f'--user-data-dir={tmp_path / "profile"}' in calls[0]
    assert '--profile-directory=Profile 7' in calls[0]


def test_profile_key_separates_targets():
    assert browser._profile_key('chatgpt') != browser._profile_key('google')
    assert browser._profile_key() != browser._profile_key('chatgpt')


def test_finish_closes_tabs_only_when_opted_in(monkeypatch):
    from ytkit.review import runner

    called = []
    monkeypatch.setattr(runner, 'close_review_tabs',
                        lambda video=False: called.append(video))
    monkeypatch.delenv('REVIEW_CLOSE_TABS', raising=False)
    runner.finish()
    assert called == []
    monkeypatch.setenv('REVIEW_CLOSE_TABS', '1')
    runner.finish()
    runner.finish(video=True)
    assert called == [False, True]


def test_video_profile_and_port_are_isolated(monkeypatch):
    """動画レビューは台本レビューと別プロファイル・別ポートを使う。"""
    from ytkit.review import browser

    for name in ('REVIEW_CDP_PORT', 'REVIEW_VIDEO_CDP_PORT',
                 'REVIEW_PROFILE', 'REVIEW_VIDEO_PROFILE',
                 'REVIEW_PROFILE_DIR', 'REVIEW_VIDEO_PROFILE_DIR'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(browser, '_port_cache', None)
    monkeypatch.setattr(browser, '_video_port_cache', None)
    ports = iter((9401, 9402))
    monkeypatch.setattr(browser, '_free_port', lambda: next(ports))
    assert browser._port() == 9401
    assert browser._port(True) == 9402
    assert browser._port() == 9401  # それぞれ同じ実行内で固定される
    assert browser._cdp(True).endswith(':9402')
    assert browser._profile_key() != browser._profile_key(video=True)

    monkeypatch.setenv('REVIEW_PROFILE', 'script-profile')
    monkeypatch.setenv('REVIEW_VIDEO_PROFILE', 'video-profile')
    assert browser._profile_key('google') != browser._profile_key('google', True)


def test_video_cli_passes_separate_timeouts(tmp_path, monkeypatch):
    from ytkit.review import __main__ as cli
    video = tmp_path / 'short.mp4'
    video.write_bytes(b'movie')
    calls = []
    monkeypatch.setattr(cli, 'run_one',
                        lambda *args, **kwargs: calls.append((args, kwargs)))
    cli.main(['video', str(video), '--slug', 'x', '--out-dir', str(tmp_path)])
    assert calls[0][0][5] == str(video)
    assert calls[0][1] == {'upload_timeout': 3600, 'timeout': 600}
    cli.main(['video', str(video), '--slug', 'x', '--upload-timeout', '7200',
              '--timeout', '900'])
    assert calls[1][1] == {'upload_timeout': 7200, 'timeout': 900}


def test_wait_attached_matches_split_filename(monkeypatch, capsys):
    """本文でファイル名が分割されても添付済みと判定し、進捗を出す。"""
    class FakeBody:
        def __init__(self, page):
            self.page = page

        def inner_text(self):
            return 'short_solo_geminids / 2026.mp4' if self.page.ticks >= 2 else ''

    class FakePage:
        def __init__(self):
            self.ticks = 0

        def wait_for_timeout(self, ms):
            self.ticks += 1

    page = FakePage()
    monkeypatch.setattr(browser, '_body', lambda pg: FakeBody(pg))
    browser._wait_attached(page, 'short_solo_geminids2026.mp4', timeout=60, poll=1)
    assert page.ticks == 2
    out = capsys.readouterr().out
    assert 'アップロードを待機中' in out
    assert 'アップロード完了' in out


def test_wait_attached_timeout_only_warns_and_continues(monkeypatch, capsys):
    class FakePage:
        def locator(self, selector):
            raise AssertionError('ブラウザに触れない')

        def wait_for_timeout(self, ms):
            pass

    browser._wait_attached(FakePage(), 'short.mp4', timeout=0)
    out = capsys.readouterr().out
    assert 'アップロード完了を確認できませんでした' in out
    assert '動画なしで送信を続けます' in out


def _login_page(service_login, account):
    """ログイン状態の判定に必要な locator().count() だけを持つ偽ページ。"""

    class Locator:
        def __init__(self, count):
            self._count = count

        def count(self):
            return self._count

    class Page:
        def locator(self, selector):
            if 'ServiceLogin' in selector:
                return Locator(service_login)
            return Locator(account)

        def wait_for_timeout(self, ms):
            pass

    return Page()


def test_login_state_detects_anonymous():
    assert browser._login_state(_login_page(1, 0)) == 'out'


def test_login_state_detects_signed_in():
    assert browser._login_state(_login_page(0, 1)) == 'in'


def test_require_login_blocks_anonymous(monkeypatch, capsys):
    """未ログインのまま動画を送ると「添付されていない」回答をレビューとして保存してしまう。"""
    monkeypatch.delenv('REVIEW_ALLOW_ANONYMOUS', raising=False)
    try:
        browser._require_login('out')
    except RuntimeError as e:
        assert 'ログイン' in str(e)
        assert '回数制限' in str(e)
    else:
        raise AssertionError('RuntimeError が出ない')
    out = capsys.readouterr().out
    assert out == ''  # 止めるときはログを出さず例外に集約する


def test_require_login_warns_for_unknown_state(monkeypatch, capsys):
    monkeypatch.delenv('REVIEW_ALLOW_ANONYMOUS', raising=False)
    browser._require_login('unknown')  # 判定できないだけでは止めない
    out = capsys.readouterr().out
    assert 'ログイン状態を確認できない' in out


def test_require_login_allows_anonymous_with_opt_in(monkeypatch, capsys):
    monkeypatch.setenv('REVIEW_ALLOW_ANONYMOUS', '1')
    browser._require_login('out')
    out = capsys.readouterr().out
    assert 'REVIEW_ALLOW_ANONYMOUS' in out


def test_submit_locked_stops_before_upload_when_anonymous(tmp_path, monkeypatch):
    video = tmp_path / 'short.mp4'
    video.write_bytes(b'movie')
    order = []

    class FakePage:
        def goto(self, *args, **kwargs):
            pass

        def wait_for_timeout(self, ms):
            pass

        def bring_to_front(self):
            pass

        def close(self):
            pass

    class FakeContext:
        def __init__(self, page):
            self.page = page

        def new_page(self):
            return self.page

    class FakeBrowser:
        def __init__(self, page):
            self.contexts = [FakeContext(page)]

    class FakePlaywright:
        def stop(self):
            pass

    monkeypatch.delenv('REVIEW_ALLOW_ANONYMOUS', raising=False)
    monkeypatch.setattr(browser, '_connect_browser',
                        lambda cfg, video=False: (FakePlaywright(), FakeBrowser(FakePage())))
    monkeypatch.setattr(browser, '_login_state', lambda pg, limit=10: 'out')
    monkeypatch.setattr(browser, '_attach_video',
                        lambda pg, path: order.append('attach'))
    monkeypatch.setattr(browser, '_enter_prompt',
                        lambda *args, **kwargs: order.append('enter'))
    try:
        browser._submit_locked({}, 'google', 'prompt', 600, str(video), 3600)
    except RuntimeError as e:
        assert 'ログイン' in str(e)
    else:
        raise AssertionError('RuntimeError が出ない')
    assert order == []  # 添付も送信もしない


def test_wait_attached_accepts_chip_without_body_text(monkeypatch, capsys):
    """本文にファイル名が出なくても、添付チップがあれば完了とみなす。"""
    class FakePage:
        def evaluate(self, expression, arg=None):
            return arg == 'short.mp4'

        def wait_for_timeout(self, ms):
            pass

    monkeypatch.setattr(browser, '_body', lambda pg: type('B', (), {'inner_text': lambda self: ''})())
    browser._wait_attached(FakePage(), 'short.mp4', timeout=10, poll=1)
    out = capsys.readouterr().out
    assert 'アップロード完了（チップ確認）' in out


def test_submit_locked_waits_for_upload_before_prompt(tmp_path, monkeypatch):
    """添付→アップロード完了待ち→入力の順で進める（入力が消されるのを防ぐ）。"""
    video = tmp_path / 'short.mp4'
    video.write_bytes(b'movie')
    order = []

    class FakeNode:

        @property
        def first(self):
            return self

        @property
        def last(self):
            return self

        def click(self):
            order.append('attach')

        def count(self):
            return 1

        def nth(self, i):
            return self

        def is_visible(self):
            return True

        def get_attribute(self, name):
            return '' if name == 'accept' else None

        def set_input_files(self, path):
            order.append('set-files')

        def fill(self, text):
            order.append('fill')

    class FakePage:
        @property
        def first(self):
            return FakeNode()

        @property
        def last(self):
            return FakeNode()

        def goto(self, *args, **kwargs):
            pass

        def wait_for_timeout(self, ms):
            pass

        def bring_to_front(self):
            pass

        def locator(self, selector):
            return FakeNode()

        def close(self):
            pass

    class FakeContext:
        def __init__(self, page):
            self.page = page

        def new_page(self):
            return self.page

    class FakeBrowser:
        def __init__(self, page):
            self.contexts = [FakeContext(page)]

    class FakePlaywright:
        def stop(self):
            pass

    class FakeSend:
        def click(self):
            order.append('send')

    page = FakePage()
    monkeypatch.setattr(browser, '_connect_browser',
                        lambda cfg, video=False: (FakePlaywright(), FakeBrowser(page)))
    monkeypatch.setattr(browser, '_login_state', lambda pg, limit=10: 'in')
    monkeypatch.setattr(browser, '_wait_attached',
                        lambda pg, path, timeout=3600: order.append('wait-attach'))
    monkeypatch.setattr(browser, '_enter_prompt',
                        lambda pg, selector, prompt, send_selector, limit=300: order.append('enter'))
    monkeypatch.setattr(browser, '_wait_enabled_send',
                        lambda pg, selector, limit=240: FakeSend())
    monkeypatch.setattr(browser, '_google_answer', lambda pg, timeout: '回答')
    answer = browser._submit_locked({}, 'google', 'prompt', 600, str(video), 3600)
    assert answer == '回答'
    assert order == ['attach', 'set-files', 'wait-attach', 'enter', 'send']


def _panel_fake(composer_at=None, role_visible=(), text_visible=()):
    """_open_panel 用の偽ページ。composer_at 回目の待ちで入力欄が出る。"""
    clicks = []

    class Node:
        def __init__(self, visible, name):
            self._visible = visible
            self.name = name

        def is_visible(self):
            return self._visible

        def click(self):
            clicks.append(self.name)

    class Locator:
        def __init__(self, nodes):
            self._nodes = nodes

        def count(self):
            return len(self._nodes)

        def nth(self, i):
            return self._nodes[i]

    class Composer:
        def count(self):
            return 1 if (composer_at is not None and page.ticks >= composer_at) else 0

        def nth(self, i):
            return Node(True, 'composer')

    class Page:
        def __init__(self):
            self.ticks = 0

        def bring_to_front(self):
            pass

        def wait_for_timeout(self, ms):
            assert ms == 1000
            self.ticks += 1

        def locator(self, selector):
            assert selector == studio.COMPOSER
            return Composer()

        def get_by_role(self, role, name=None):
            assert (role, name) == ('button', studio.ASK_LABEL)
            return Locator([Node(v, f'role{i}') for i, v in enumerate(role_visible)])

        def get_by_text(self, text, exact=False):
            assert (text, exact) == (studio.ASK_LABEL, True)
            return Locator([Node(v, f'text{i}') for i, v in enumerate(text_visible)])

    page = Page()
    return page, clicks


def _studio_fake_clock(monkeypatch):
    """time.time() を呼ぶたびに進む偽時計（実時間は使わない）。"""
    now = [0]

    def fake_time():
        now[0] += 1
        return now[0]

    monkeypatch.setattr(studio, 'time', type('T', (), {
        'time': staticmethod(fake_time),
    })())
    return now


def test_studio_open_panel_clicks_only_visible_ask_label(monkeypatch):
    """先頭の同文本が非表示でも、可視な要素だけを1回だけクリックする。"""
    _studio_fake_clock(monkeypatch)

    # ボタンが無く、get_by_text の先頭が非表示 → 後の一致を1回だけクリック。
    page, clicks = _panel_fake(composer_at=1, text_visible=(False, True))
    studio._open_panel(page)
    assert clicks == ['text1']
    assert page.ticks == 1

    # ボタンが可視なら、同文本ではなくボタンを1回だけクリック。
    page, clicks = _panel_fake(composer_at=1, role_visible=(True,),
                               text_visible=(False, True))
    studio._open_panel(page)
    assert clicks == ['role0']
    assert page.ticks == 1


def test_studio_open_panel_waits_for_slow_composer(monkeypatch):
    """入力欄が数ポール後に出ても、再クリックせず待って成功する。"""
    _studio_fake_clock(monkeypatch)
    page, clicks = _panel_fake(composer_at=4, text_visible=(True,))
    studio._open_panel(page)  # 例外を出さずに戻ること
    assert page.ticks == 4
    assert clicks == ['text0']


def test_studio_open_panel_nothing_appears_fails_within_budget(monkeypatch):
    """何も出ない場合は有限のポール回数で手動依頼に落とす。"""
    now = _studio_fake_clock(monkeypatch)
    page, clicks = _panel_fake(composer_at=None, role_visible=(False,),
                               text_visible=(False, False))
    try:
        studio._open_panel(page)
    except studio.ManualSubmissionRequired as e:
        assert '入力欄' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert clicks == []
    assert 50 <= page.ticks < 200
    assert now[0] < 200


def test_studio_open_panel_timeout_asks_manual(monkeypatch):
    """ラベルはあるが入力欄が出ない場合は待機の末に手動依頼する。"""
    from ytkit.review import studio

    class Locator:
        def count(self):
            return 1

        def nth(self, i):
            assert i == 0
            return self

        @property
        def first(self):
            return self

        def is_visible(self):
            return True

        def click(self):
            pass

    class Page:
        def __init__(self):
            self.ticks = 0

        def locator(self, selector):
            class MissingComposer:
                def count(self):
                    return 0

                def nth(self, i):
                    raise AssertionError('composer が無いのに nth が呼ばれた')

                @property
                def first(self):
                    return type('N', (), {
                        'is_visible': lambda self: False,
                    })()

            return MissingComposer()

        def get_by_role(self, role, name=None):
            assert (role, name) == ('button', studio.ASK_LABEL)
            return type('Empty', (), {'count': lambda self: 0})()

        def get_by_text(self, text, exact=False):
            return Locator()

        def bring_to_front(self):
            pass

        def wait_for_timeout(self, ms):
            self.ticks += 1

    now = [0]

    def fake_time():
        now[0] += 1
        return now[0]

    monkeypatch.setattr(studio, 'time', type('T', (), {
        'time': staticmethod(fake_time),
    })())
    page = Page()
    try:
        studio._open_panel(page)
    except studio.ManualSubmissionRequired as e:
        assert '入力欄' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert page.ticks > 0


def test_studio_open_panel_missing_label_asks_manual_without_click(monkeypatch, capsys):
    """Ask Studio ラベルが無いときは何もクリックせず手動依頼へフォールバックする。"""
    import playwright.sync_api
    from ytkit.review import studio

    now = [0]

    def fake_time():
        now[0] += 1
        return now[0]

    monkeypatch.setattr(studio, 'time', type('T', (), {
        'time': staticmethod(fake_time),
    })())

    clicks = []

    def refuse_click(*args, **kwargs):
        clicks.append(args)
        raise playwright.sync_api.TimeoutError('Timeout 30000ms exceeded')

    class Node:
        def __init__(self, count):
            self._count = count
            self.first = self

        def count(self):
            return self._count

        def nth(self, i):
            return self

        def is_visible(self):
            return False

        def click(self):
            refuse_click()

    class Page:
        def locator(self, selector):
            assert selector == studio.COMPOSER
            return Node(0)

        def get_by_role(self, role, name=None):
            assert (role, name) == ('button', studio.ASK_LABEL)
            return Node(0)

        def get_by_text(self, text, exact=False):
            assert text == studio.ASK_LABEL and exact is True
            return Node(0)

        def bring_to_front(self):
            pass

        def wait_for_timeout(self, ms):
            pass

    page = Page()
    try:
        studio._open_panel(page)
    except studio.ManualSubmissionRequired as e:
        assert '入力欄' in str(e)
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert clicks == []  # 存在しないラベルをクリックして 30 秒待たない

    # ask を通すとプロンプト全文が出る（traceback で終わらない）。
    monkeypatch.setenv('STUDIO_CHANNEL_ID', 'UC123')
    monkeypatch.setattr(studio, '_ask_locked',
                        lambda q, cid, t: studio._open_panel(page))
    assert studio.ask('ラベル欠落プロンプト') == ''
    out = capsys.readouterr().out
    assert 'ラベル欠落プロンプト' in out
    assert ('Ask Studio への質問を自動化できませんでした'
            '（Ask Studio の入力欄が出ませんでした）。') in out
    assert '--- プロンプトここから ---' in out
    assert 'UC123' in out
    assert '貼り付けて送信してください' in out


def test_studio_click_timeout_falls_back_to_full_prompt(monkeypatch, capsys):
    """可視ボタンの click が失敗しても traceback ではなく手動用プロンプトを出す。"""
    import playwright.sync_api
    from ytkit.review import browser, studio

    _studio_fake_clock(monkeypatch)
    clicks = []

    class LabelLocator:
        def count(self):
            return 1

        def nth(self, i):
            assert i == 0
            return self

        def is_visible(self):
            return True

        def click(self):
            clicks.append('click')
            raise playwright.sync_api.TimeoutError('Timeout 30000ms exceeded')

    class EmptyLocator:
        def count(self):
            return 0

        def nth(self, i):
            raise AssertionError('要素が無いのに nth が呼ばれた')

    class FakePage:
        def __init__(self):
            self.url = 'https://studio.youtube.com/channel/UC123/videos'
            self.closed = False

        def bring_to_front(self):
            pass

        def locator(self, selector):
            assert selector == studio.COMPOSER
            return EmptyLocator()

        def get_by_role(self, role, name=None):
            assert (role, name) == ('button', studio.ASK_LABEL)
            return LabelLocator()

        def get_by_text(self, text, exact=False):
            raise AssertionError('ボタンが見つかったので get_by_text は不要')

        def wait_for_timeout(self, ms):
            pass

        def close(self):
            self.closed = True

    page = FakePage()
    context = type('Ctx', (), {'pages': [page]})()
    browser_obj = type('B', (), {'contexts': [context]})()

    class FakePlaywright:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(playwright.sync_api, 'sync_playwright', FakePlaywright)
    monkeypatch.setattr(browser, 'connect_cdp', lambda p, cdp: browser_obj)
    monkeypatch.setattr(studio, '_open_chrome', lambda: None)
    monkeypatch.setattr(studio, '_switch_account', lambda pg, cid: None)
    monkeypatch.setenv('STUDIO_CHANNEL_ID', 'UC123')

    assert studio.ask('クリック失敗プロンプト') == ''
    out = capsys.readouterr().out
    assert clicks == ['click']
    assert ('Ask Studio への質問を自動化できませんでした'
            '（Ask Studio の入力欄が出ませんでした）。') in out
    assert '--- プロンプトここから ---\nクリック失敗プロンプト\n--- プロンプトここまで ---' in out
    assert 'Traceback' not in out

    # click 以外の技術エラーは手動フォールバックに変換しない。
    def boom():
        raise playwright.sync_api.TimeoutError('bring_to_front failed')

    page.bring_to_front = boom
    try:
        studio.ask('技術エラー用プロンプト')
    except playwright.sync_api.TimeoutError:
        pass
    else:
        raise AssertionError('TimeoutError が伝播しない')
    assert '技術エラー用プロンプト' not in capsys.readouterr().out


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
    assert 'Ask Studio への質問を自動化できませんでした' in out
    assert '送信できませんでした' not in out
    assert '送信は完了している可能性があります。' not in out


def test_studio_ask_propagates_technical_errors(monkeypatch, capsys):
    """CDP 接続失敗などの技術エラーは手動フォールバックに変換しない。"""
    from ytkit.review import studio

    failure = TimeoutError('CDP 接続失敗')

    def boom(q, cid, t):
        raise failure

    monkeypatch.setenv('STUDIO_CHANNEL_ID', 'UC123')
    monkeypatch.setattr(studio, '_ask_locked', boom)
    try:
        studio.ask('質問文')
    except TimeoutError as e:
        assert e is failure
    else:
        raise AssertionError('TimeoutError が伝播しない')
    out = capsys.readouterr().out
    assert '質問文' not in out
    assert '貼り付けて送信してください' not in out


def test_studio_ask_locked_manual_fallbacks(monkeypatch, capsys):
    """送信不可・返答なしの分岐をブラウザなしで覆う。"""
    import playwright.sync_api
    from ytkit.review import browser, studio

    now = [0]

    def fake_time():
        now[0] += 1
        return now[0]

    monkeypatch.setattr(studio, 'time', type('T', (), {
        'time': staticmethod(fake_time),
    })())

    def run(disabled, answer):
        calls = []

        class FakeNode:
            def __init__(self, selector):
                self.selector = selector

            def is_visible(self):
                return True

            def fill(self, text):
                calls.append(('fill', self.selector, text))

            def get_attribute(self, name):
                return disabled if name == 'disabled' else None

            def click(self):
                calls.append(('click', self.selector))

        class FakeLocator:
            def __init__(self, selector):
                self.selector = selector

            def count(self):
                return 1

            def nth(self, i):
                assert i == 0
                return FakeNode(self.selector)

            @property
            def first(self):
                return FakeNode(self.selector)

        class FakePage:
            def __init__(self):
                self.url = 'https://studio.youtube.com/channel/UC123/videos'
                self.closed = False

            def locator(self, selector):
                return FakeLocator(selector)

            def wait_for_timeout(self, ms):
                pass

            def close(self):
                self.closed = True

        page = FakePage()
        context = type('Ctx', (), {'pages': [page]})()
        browser_obj = type('B', (), {'contexts': [context]})()

        class FakePlaywright:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        monkeypatch.setattr(playwright.sync_api, 'sync_playwright', FakePlaywright)
        monkeypatch.setattr(browser, 'connect_cdp', lambda p, cdp: browser_obj)
        monkeypatch.setattr(studio, '_open_chrome', lambda: None)
        monkeypatch.setattr(studio, '_switch_account',
                            lambda pg, cid: calls.append('switch'))
        monkeypatch.setattr(studio, '_open_panel',
                            lambda pg: calls.append('open'))
        monkeypatch.setattr(studio, '_wait_answer', lambda pg, asked, t: answer)
        return page, calls

    # 送信ボタンが無効なまま → 手動依頼（送信ボタンは押さない）。
    page, calls = run('', '回答')
    try:
        studio._ask_locked('テスト質問', 'UC123', 30)
    except studio.ManualSubmissionRequired as e:
        assert '送信ボタン' in str(e)
        assert e.sent is False
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert not page.closed
    assert ('click', studio.SEND) not in calls

    # 送信は成功したが返答が空 → 再送信を促さない文言で手動依頼。
    page, calls = run(None, '')
    try:
        studio._ask_locked('テスト質問', 'UC123', 30)
    except studio.ManualSubmissionRequired as e:
        assert str(e) == '返答を取得できませんでした'
        assert e.sent is True
    else:
        raise AssertionError('ManualSubmissionRequired が出ない')
    assert ('click', studio.SEND) in calls

    # ask を通すとフォールバックのプロンプトが stdout に出る。
    monkeypatch.setenv('STUDIO_CHANNEL_ID', 'UC123')
    run(None, '')
    capsys.readouterr()
    assert studio.ask('返答待ちプロンプト') == ''
    out = capsys.readouterr().out
    assert '返答待ちプロンプト' in out
    assert 'Ask Studio への質問を自動化できませんでした（返答を取得できませんでした）。' in out
    assert '次のプロンプトを UC123 の Ask Studio に貼り付けて送信してください。' not in out
    assert ('送信は完了している可能性があります。まず UC123 の Ask Studio 画面で'
            '返答を確認し、未送信の場合のみ次のプロンプトを貼り付けて送信してください。') in out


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
