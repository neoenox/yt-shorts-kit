"""CDP ブラウザ操作を、Chrome プロファイル単位で直列化する。

同じ ``user-data-dir`` / ``profile-directory`` を複数のプロセスが同時に触ると、
タブを閉じ合ったり、2 つ目の ``--remote-debugging-port`` が開かなかったりする。
OS のファイルロックで同じプロファイルの操作を 1 つだけにする。
ロックファイルは消さない（待ち側が開いている inode を壊さないため）。
"""
import contextlib
import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

if os.name == 'nt':
    import msvcrt
else:
    import fcntl

DEFAULT_TIMEOUT = 600


def lock_path(key):
    """プロファイル識別子から、安定したロックファイルのパスをつくる。"""
    digest = hashlib.sha1(str(key).encode('utf8')).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f'ytkit-cdp-{digest}.lock'


def _try_lock(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        if os.name == 'nt':
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    if os.name == 'nt':
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def profile_lock(key, timeout=None):
    """同じ key の CDP 操作を待ってから実行する。

    key は (user-data-dir, profile-directory) のようなタプルを渡す。
    timeout が None なら環境変数 YTKIT_CDP_LOCK_TIMEOUT（既定 600 秒）を使う。
    取れなければ TimeoutError。
    """
    if timeout is None:
        timeout = int(os.environ.get('YTKIT_CDP_LOCK_TIMEOUT', DEFAULT_TIMEOUT))
    path = lock_path(key)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        end = time.monotonic() + timeout
        while not _try_lock(fd):
            if time.monotonic() >= end:
                raise TimeoutError(
                    f'CDP プロファイルが使用中です（{path}）。'
                    '別プロファイルを使うか、先の操作が終わるまで待ってください'
                )
            time.sleep(0.5)
        try:
            os.lseek(fd, 1, os.SEEK_SET)
            os.ftruncate(fd, 1)
            os.write(fd, f'{os.getpid()} {os.path.basename(sys.argv[0])}\n'.encode('utf8'))
        except OSError:
            pass
        try:
            yield path
        finally:
            _unlock(fd)
    finally:
        os.close(fd)
