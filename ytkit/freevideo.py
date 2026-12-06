"""FreeVideo（ローカル ComfyUI）の HTTP API。画面操作はしない。

グラフは FreeVideo アプリ自身が実行したもの（/history の prompt）と同じ2ノード構成。
サーバーはランチャーの「Launch FreeVideo」で起動しておく（既定 http://127.0.0.1:8188）。

完了ポーリングは wait()（互換用）と wait_for_clip() / watch_jobs() を提供する。
各プロジェクトは自前で /history をポーリングせず、これらを呼ぶこと。
"""
import json
import os
import random
import shutil
import time
import urllib.request
from pathlib import Path

DEFAULT_BASE = 'http://127.0.0.1:8188'
DEFAULT_OUTPUT_ROOT = Path(os.environ.get('FREEVIDEO_OUTPUT_ROOT', 'output'))


def _base(base):
    return base or os.environ.get('FREEVIDEO_URL') or DEFAULT_BASE


def _output_root(output_root):
    return Path(output_root or os.environ.get('FREEVIDEO_OUTPUT_ROOT') or DEFAULT_OUTPUT_ROOT)


def get(path, base=None, timeout=30):
    return json.loads(urllib.request.urlopen(_base(base) + path, timeout=timeout).read())


def post(path, body, base=None, timeout=60):
    req = urllib.request.Request(_base(base) + path, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    return json.loads(raw) if raw.strip() else {}


# 生成コストのプロファイル。テロップの背後など、細部が見えない背景向け。
# fast / fastest は refine パスを丸ごと省き、ステップ数とアップスケールも下げる。
QUALITY = {
    'balanced': dict(two_pass=True, base_steps=8, refine_steps=1, upscale_factor='2'),
    'fast': dict(two_pass=False, base_steps=6),
    'fastest': dict(two_pass=False, base_steps=4),
}


def graph(text, width, height, seconds, seed=None, quality='balanced', **overrides):
    """FreeVideoGenerate + FreeVideoMedia の2ノード。

    quality:
      balanced … two_pass 8+1 ステップ、2倍アップスケール。
      fast     … 一パス 6 ステップ（refine とアップスケールなし）。
      fastest  … 一パス 4 ステップ。

    同じプロンプト/seed/544x960/5秒で実測したサンプリング時間:
      balanced(refine=3) 207.4s / refine=2 192.9s (-7%) / refine=1 186.8s (-10%)。
    画質は refine=3 と 1 でほぼ差が無かったため、balanced は refine=1 を採用。
    運用では balanced のみを使用。fast / fastest は一パスの実験用として残している。
    two_pass を切ると base_steps だけの一パス生成になる（ノード側の仕様）。
    overrides で base_steps など個別の値を上書きできる（例: base_steps=5）。
    """
    try:
        profile = QUALITY[quality]
    except KeyError:
        raise ValueError(f'未知の quality: {quality}（{", ".join(QUALITY)}）') from None
    opts = {**profile, **overrides}
    inputs = dict(
        text=text, width=width, height=height, seconds=float(seconds),
        seed=seed if seed is not None else random.randint(1, 2 ** 48),
        force_regenerate=False, preview=False,
        refine_from='', continue_from='', frames=0,
        first_frame_reference=False, voice_reference=False, hide_tail=False,
        step_cache='none', allow_empty_prompt=False,
        media=['2', 0],
    )
    inputs.update(opts)
    if not inputs.get('two_pass'):
        # refine パスを使わないときは、ComfyUI に余計なノード引数を渡さない。
        inputs.pop('refine_steps', None)
    return {
        '1': {'class_type': 'FreeVideoGenerate', 'inputs': inputs},
        '2': {'class_type': 'FreeVideoMedia', 'inputs': {'assets': '[]', 'audio_use': 'reference'}},
    }


def queue_state(base=None):
    """(実行中の数, 待ちの数)"""
    q = get('/queue', base)
    return len(q['queue_running']), len(q['queue_pending'])


def wait(pid, base=None, limit=3600, poll=15):
    """完了まで待つ。(history の entry, status_str)。サーバーが落ちたら (None, 'server_down')。"""
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            h = get('/history/' + pid, base)
        except Exception:
            h = {}
        if pid in h:
            return h[pid], status_of(h[pid])
        try:
            get('/queue', base)
        except Exception:
            return None, 'server_down'
        time.sleep(poll)
    return None, 'timeout'


def video_of(entry, output_root=None):
    """完了した entry から出力 mp4 のパスを返す。無ければ None。"""
    root = _output_root(output_root)
    for node in entry.get('outputs', {}).values():
        for item in node.get('images', []):
            if str(item.get('filename', '')).endswith('.mp4'):
                return root / item.get('subfolder', '') / item['filename']
    return None


# ---- 完了ポーリング（各プロジェクトはここを参照する）


# ComfyUI が history に残す失敗ステータス。これらは完了とみなさない。
ERROR_STATUSES = ('error', 'failed', 'cancelled', 'canceled')


def status_of(entry):
    """history entry の status_str（無ければ None）。"""
    return ((entry or {}).get('status') or {}).get('status_str')


def status_messages(entry):
    """history entry に添付されたエラー消息のリスト（ログ用）。"""
    msgs = ((entry or {}).get('status') or {}).get('messages') or []
    return [str(m) for m in msgs]


class ClipFailed(RuntimeError):
    """ジョブが失敗した、サーバーが落ちた、または出力 mp4 が使えない。"""

    def __init__(self, pid, status, entry=None, reason=''):
        self.pid = pid
        self.status = status
        self.entry = entry
        self.reason = reason
        detail = reason or ', '.join(status_messages(entry))
        super().__init__('FreeVideo %s: %s%s' % (
            pid[:8], status, ' (%s)' % detail[:300] if detail else ''))


def wait_for_clip(pid, dest=None, *, base=None, output_root=None, limit=3600,
                  poll=15, min_bytes=1, log=None):
    """1 ジョブの完了を /history/<pid> でポーリングする。

    成功した mp4 のパスを返す。dest を渡すとそこへコピーして dest を返す
    （親ディレクトリは作る）。失敗・サーバー停止・タイムアウト・出力不備は
    ClipFailed を投げるので、呼び出し側は status_str を自分で判定しなくてよい。

    log を渡すと各ポールの進捗を 1 行ずつ callable に渡す（監視用）。
    """
    t0 = time.time()
    entry = None
    status = None
    while time.time() - t0 < limit:
        try:
            h = get('/history/' + pid, base)
        except Exception:
            h = {}
        if isinstance(h, dict) and pid in h:
            entry = h[pid]
            status = status_of(entry)
            if status == 'success':
                src = video_of(entry, output_root)
                if src is None or not src.is_file() or src.stat().st_size < min_bytes:
                    raise ClipFailed(pid, 'output_missing', entry,
                                     '出力 mp4 が見つからないか空です: %s' % src)
                if dest is None:
                    return src
                dest = Path(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                return dest
            if status in ERROR_STATUSES:
                raise ClipFailed(pid, status, entry)
        # history に現れない間はサーバー生存を確認して、落ちていたら即座に返す。
        try:
            get('/queue', base)
        except Exception:
            raise ClipFailed(pid, 'server_down', entry) from None
        if log:
            log('%s: %s' % (pid[:8], status or 'waiting'))
        time.sleep(poll)
    raise ClipFailed(pid, 'timeout', entry)


def watch_jobs(jobs, out_dir, *, base=None, output_root=None, interval=60,
               timeout=14400, log=None, rotate_old=True):
    """name -> prompt_id のジョブを、毎周期まとめてポーリングする。

    未完了の全ジョブを同じ周期で確認するので、1本が履歴に出ないまま止まっても、
    後続の完了済みクリップは待たされない。<out_dir>/<name>.mp4 へ保存し、
    既存の mp4 は <out_dir>/old/ へ退避してから置く（rotate_old=True）。
    例外は投げず、戻り値 {'ok': {name: Path}, 'failed': {name: status}} で返す。
    セッションをまたぐ監視では、呼び出し側が log に print を渡して進捗を残すこと。
    """
    outdir = Path(out_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    pending = dict(jobs)
    ok, failed = {}, {}
    waiting = set()
    t0 = time.time()
    if log:
        log('watching %d jobs -> %s (interval %ss)' % (len(jobs), outdir, interval))

    while pending:
        missing = False
        for name in list(pending):
            pid = pending[name]
            try:
                h = get('/history/' + pid, base)
            except Exception:
                h = {}
            entry = h.get(pid) if isinstance(h, dict) else None
            if entry is None:
                missing = True
                if name not in waiting:
                    waiting.add(name)
                    if log:
                        log('%s: waiting' % name)
                continue
            waiting.discard(name)
            status = status_of(entry)
            if status == 'success':
                src = video_of(entry, output_root)
                try:
                    usable = src is not None and src.is_file() and src.stat().st_size > 0
                except OSError:
                    usable = False
                if not usable:
                    failed[name] = 'output_missing'
                    del pending[name]
                    if log:
                        log('%s: output_missing (%s)' % (name, src))
                    continue
                dest = outdir / ('%s.mp4' % name)
                if rotate_old and dest.exists():
                    old = outdir / 'old'
                    old.mkdir(exist_ok=True)
                    shutil.move(str(dest), str(old / ('%s_%d.mp4' % (name, int(time.time())))))
                shutil.copy2(src, dest)
                ok[name] = dest
                del pending[name]
                if log:
                    log('%s: saved <- %s (%d bytes)' % (name, src.name, src.stat().st_size))
            elif status in ERROR_STATUSES:
                failed[name] = status
                del pending[name]
                if log:
                    log('%s: %s' % (name, ClipFailed(pid, status, entry)))
        if not pending:
            break
        # 履歴にまだ出ないジョブがあるときだけ、サーバー生存を1回確認する。
        if missing:
            try:
                get('/queue', base)
            except Exception:
                for name in pending:
                    failed[name] = 'server_down'
                    if log:
                        log('%s: server_down' % name)
                return {'ok': ok, 'failed': failed}
        if time.time() - t0 >= timeout:
            break
        time.sleep(interval)

    for name in pending:
        failed[name] = 'timeout'
        if log:
            log('%s: TIMEOUT' % name)
    return {'ok': ok, 'failed': failed}
