"""Levels the editor saved, for tests that need the editor's own bytes (maintainers and CI only).

They are the asset hub's official templates. Point MILIASTRA_HUB at a checkout of savormundane/miliastra-wonderland-hub;
without it the tests that need them are skipped.
"""
from pathlib import Path
import os
import unittest

LEVELS = {
    'signals': 'official-16/闹鬼城堡大逃亡.gil',      # sixteen signals
    'structures': 'official-8/灵异猎人.gil',          # eight structures
    'variables': 'official-3/夜行者与提灯.gil',       # graph variables of eleven types, and the client notifies the server
    'client': 'official-12/谜镜大逃离.gil',           # skill and filter graphs
    'small': 'official-7/无限蹦蹦派对.gil',
    'graphs': 'official-17/飞飞羽球大对抗.gil',
}


def hub():
    root = os.environ.get('MILIASTRA_HUB')
    return Path(root) / 'assets' if root else None


def editor_level(kind):
    """The path of a saved level of this kind, or a skip when no hub checkout is given."""
    root = hub()
    path = root / LEVELS[kind] if root else None
    if path is None or not path.is_file():
        raise unittest.SkipTest('需要 MILIASTRA_HUB 指向资产中心仓库')
    return path


def editor_levels():
    root = hub()
    if root is None or not root.is_dir():
        raise unittest.SkipTest('需要 MILIASTRA_HUB 指向资产中心仓库')
    return sorted(root.glob('official-*/*.gil'))
