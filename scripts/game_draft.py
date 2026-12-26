"""From an in-memory, self-contained game to the same checked delivery as a file project."""
import json
from pathlib import Path
import tempfile

from authoring_io import PLUGIN, read_json, sha_file, write_json
from game_systems import SECTIONS


DRAFT_KEYS = {'schema', 'name', 'intent', 'trials', 'goals', 'ui', 'players', 'scene', 'spawn', 'behaviors', 'rules', 'signals', *SECTIONS}
MAX_SOURCE_BYTES = 256 * 1024


def validate(game, screen_lua=None):
    """The inline route owns exactly two fixed input names. No jobs, imports or builders."""
    if not isinstance(game, dict) or game.get('schema') != 'miliastra-game/v1' or set(game) - DRAFT_KEYS:
        raise ValueError('请提交自包含的 miliastra-game/v1 描述。需要外部文件时用已有工程制作。')
    if not isinstance(game.get('name'), str) or not game['name'].strip():
        raise ValueError('作品需要名称')
    scene, ui = game.get('scene', {}), game.get('ui', {})
    if not isinstance(scene, dict) or not isinstance(ui, dict) or not isinstance(scene.get('models', {}), dict):
        raise ValueError('场景、模型和界面直接写在描述内，不接受文件路径')
    if not isinstance(screen_lua, (str, type(None))) or screen_lua is not None and (
            not screen_lua.strip() or '\x00' in screen_lua):
        raise ValueError('界面脚本需要非空 Lua 源码')
    if ('script' in ui) != (screen_lua is not None) or ui.get('script', 'screen.lua') != 'screen.lua':
        raise ValueError('使用界面脚本时请同时提交 screen_lua，ui.script 固定为 screen.lua')
    if len((screen_lua or '').encode()) > MAX_SOURCE_BYTES:
        raise ValueError('界面脚本超过 256 KiB，请改用工程文件')

    def visit(obj, depth):
        if depth > 36:
            raise ValueError('游戏描述嵌套过深')
        if isinstance(obj, dict):
            if {'logic', 'builder', 'catalogues', 'graph', 'source_path', 'backend', 'picture'} & obj.keys():
                raise ValueError('内联草稿不能引用外部文件或构建脚本')
            for item in obj.values():
                visit(item, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                visit(item, depth + 1)

    visit(game, 0)
    if len(json.dumps(game, ensure_ascii=False, allow_nan=False).encode()) > MAX_SOURCE_BYTES:
        raise ValueError('游戏描述超过 256 KiB，请改用工程文件')


def create(game, output, screen_lua=None, *, input=None, sha256=None):
    from production_core import produce

    validate(game, screen_lua)
    with tempfile.TemporaryDirectory(prefix='mw-draft-') as work:
        source = Path(work)
        if screen_lua is not None:
            (source / 'screen.lua').write_bytes(screen_lua.encode('utf-8'))
        write_json(source / 'game.json', game)
        if input is not None:
            from game_update import update
            manifest = Path(input).resolve()
            if manifest.name != 'manifest.json' or manifest.parent.name != 'level' or not manifest.is_file():
                raise ValueError('续改需要上一版 level/manifest.json')
            if sha256 is not None and sha_file(manifest) != sha256:
                raise ValueError('上一版已经变化')
            return update(source / 'game.json', manifest.parent.parent, output)
        return produce(source / 'game.json', output)


def trial(root):
    """Check a real miss and hit on a newly written level without keeping a project."""
    from PIL import Image

    sample = PLUGIN / 'samples/creator-demos/lantern'
    with tempfile.TemporaryDirectory(prefix='mw-test-', dir=root) as work:
        folder = Path(work) / 'trial'
        made = create(read_json(sample / 'game.json'), folder, (sample / 'screen.lua').read_text(encoding='utf-8'))
        level = folder / 'level'
        digest = sha_file(level / 'level.gil')
        # Simulated pointer events alone can reach a control even when the cursor is hidden.
        auto = made['trial']
        if auto.get('error') or auto['errors'] or read_json(level / 'trial.json')['level_sha256'] != digest:
            raise ValueError('小灯自动试玩失败：' + (auto.get('error') or '、'.join(auto['found'])))
        preview = level / 'beyond'
        report = read_json(preview / 'external-simulation.json')
        if (report['gil_binding']['sha256'] != digest or report['status'] != 'passed'
                or report['checks']['assertions'] != {'status': 'passed', 'executed': 3}
                or report['rendering'] != 'passed'):
            raise ValueError('没有从这份成品确认点灯效果')
        with Image.open(preview / 'preview.png') as image:
            # The message alone would miss a broken or covered lamp.
            if image.size != (1600, 900) or image.convert('RGB').getpixel((800, 450)) != (255, 202, 92):
                raise ValueError('点击后灯芯没有显示预期的亮色')
        return {'status': 'passed', 'schema': 1, 'sample': '一盏小灯', 'level_sha256': digest,
                'verified': {'write': 'passed', 'readback': 'passed', 'startup': 'passed',
                             'interaction': 'passed', 'window': 'not_checked', 'editor': 'not_checked'},
                'result': '点夜空没有亮，点灯笼后灯芯和文字都改变了。临时样本已清理。',
                'scope': 'software_preview'}
