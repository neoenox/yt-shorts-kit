"""ytkit.cdp_lock の回帰テスト。ブラウザは触らない。"""
import os

import pytest

from ytkit import cdp_lock


def test_lock_path_is_stable_and_keyed():
    first = cdp_lock.lock_path(('profile-a', 'Profile 3'))
    assert first == cdp_lock.lock_path(('profile-a', 'Profile 3'))
    assert first != cdp_lock.lock_path(('profile-b', 'Profile 3'))
    assert first.name.startswith('ytkit-cdp-')


def test_profile_lock_blocks_same_key_and_releases():
    key = ('test-profile', str(os.getpid()))
    with cdp_lock.profile_lock(key):
        with pytest.raises(TimeoutError, match='CDP プロファイルが使用中'):
            with cdp_lock.profile_lock(key, timeout=0):
                pass
    with cdp_lock.profile_lock(key, timeout=0):
        pass


def test_different_profile_keys_do_not_block():
    with cdp_lock.profile_lock(('profile-a', str(os.getpid()))):
        with cdp_lock.profile_lock(('profile-b', str(os.getpid())), timeout=0):
            pass


def test_profile_lock_timeout_can_come_from_env(monkeypatch):
    monkeypatch.setenv('YTKIT_CDP_LOCK_TIMEOUT', '0')
    key = ('env-timeout', str(os.getpid()))
    with cdp_lock.profile_lock(key):
        with pytest.raises(TimeoutError, match='CDP プロファイルが使用中'):
            with cdp_lock.profile_lock(key):
                pass
