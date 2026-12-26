"""Let players on this computer play a level: from start to end, several times, well and badly, and along the routes
whoever made it wrote down.

`game build` and `game update` do this with every level they make. The report lies beside the level as trial.json.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from authoring_io import read_json, schema, write_json

REPORT = 'trial.json'
SIGNS = ('==', '>=', '<=', '>', '<')


def checked_goals(goals: Any) -> dict[str, Any]:
    """`goals` of a game description: how to tell a win and a loss the level does not settle with its own nodes."""
    if not isinstance(goals, dict) or not goals or set(goals) - {'win', 'lose'}:
        raise ValueError('goals 写 win 和 lose，说明怎样算赢、怎样算输')
    for name, goal in goals.items():
        label = f'goals.{name}'
        schema(goal, ('text', 'variable', 'on', *SIGNS), (), label)
        if ('text' in goal) == ('variable' in goal):
            raise ValueError(f'{label} 写 text（画面上出现的字）或 variable（变量名）中的一个')
        if 'text' in goal:
            words = goal['text'] if isinstance(goal['text'], list) else [goal['text']]
            if set(goal) != {'text'} or not words or not all(isinstance(one, str) and one.strip() for one in words):
                raise ValueError(f'{label}.text 须是一段或几段文字')
        elif not isinstance(goal['variable'], str) or goal.get('on', 'player') not in ('player', 'level') or not any(sign in goal for sign in SIGNS) \
                or not all(type(goal[sign]) in (int, float, bool) for sign in SIGNS if sign in goal):
            raise ValueError(f'{label} 的变量须写 on（player 或 level）和比较，例如 {{"variable": "分数", ">=": 10}}')
    return goals


def trial(level: Path, goals: Any = None, routes: Any = None, *, base: Path | None = None, budget: float = 30) -> dict[str, Any]:
    """Play LEVEL and write the report beside it, compared with the level it was made from when BASE is given.

    What goes wrong here never takes away the level that was made.
    """
    from miliastra.play.report import compare, examine, lost
    from miliastra.play.routes import checked

    try:
        raw, goals = level.read_bytes(), checked_goals(goals) if goals else None
        routes = checked(routes) if routes else None
        with played(base, goals, budget) as before:
            report, before = examine(raw, goals=goals, budget=budget), before()
        if before and lost(report, before):          # the players may only have run out of time
            report = examine(raw, goals=goals, budget=budget * 2)
        if before:
            report = compare(report, before)
        # 'goals' includes inferred endings. Keep the request separately so removing
        # an explicit goal cannot reuse a trial run with that goal.
        report['requested_goals'] = goals
        if routes:
            walked(report, raw, routes)
    except Exception as exc:
        report = {'plays': [], 'endings': {}, 'problems': [], 'error': f'{type(exc).__name__}: {exc}'}
    write_json(level.with_name(REPORT), report)
    return brief(report)


def walked(report: dict[str, Any], raw: bytes, routes: dict[str, Any]) -> None:
    """Go along the routes and count a route that does not end as written as an error of the level."""
    from miliastra.play.book import Book
    from miliastra.play.routes import play

    report['routes'] = play(Book(raw), routes)
    failed = [{'level': 'error', 'kind': 'route', 'where': f"路线「{row['name']}」", 'text': row['message']} for row in report['routes'] if row['status'] != 'passed']
    report['problems'] = failed + report['problems']


@contextmanager
def played(base: Path | None, goals: Any, budget: float) -> Iterator[Callable[[], dict[str, Any] | None]]:
    """Plays BASE in a process of its own meanwhile, unless the report of an earlier trial lies beside it."""
    if base is None:
        yield lambda: None
        return
    kept = base.with_name(REPORT)
    if kept.is_file():
        found = read_json(kept)
        if 'requested_goals' in found and found['requested_goals'] == goals and found.get('level_sha256') == hashlib.sha256(base.read_bytes()).hexdigest():
            yield lambda: found
            return
    with tempfile.TemporaryDirectory(prefix='miliastra-trial-') as folder:
        out, given = Path(folder) / 'report.json', Path(folder) / 'goals.json'
        command = [sys.executable, str(Path(__file__).with_name('qianxing.py')), 'game', 'play', str(base), '--budget', str(budget), '--out', str(out)]
        if goals:
            write_json(given, goals)
            command += ['--goals', str(given)]
        work = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def wait() -> dict[str, Any] | None:
            try:
                work.wait(budget * 2 + 30)
            except subprocess.TimeoutExpired:
                return None
            return read_json(out) if out.is_file() else None

        try:
            yield wait
        finally:
            if work.poll() is None:
                work.kill()
            work.wait()


def brief(report: dict[str, Any]) -> dict[str, Any]:
    """The part of a report whoever made the level has to see."""
    from miliastra.play.report import told

    if 'error' in report:
        return {'report': REPORT, 'error': '自动试玩没有跑起来：' + report['error']}
    fresh = [row['level'] for row in report['problems'] if not row.get('before')]
    return {'report': REPORT, 'errors': fresh.count('error'), 'warnings': fresh.count('warning'), 'found': told(report)[:16]}


def play(path: str | Path, out: str | Path | None = None, *, goals: str | Path | None = None, routes: str | Path | dict | None = None,
         seconds: float = 900, budget: float = 45, players: int | None = None) -> dict[str, Any]:
    """Play a level file, or the level of a `game build` with the goals and routes of its description."""
    from miliastra.play.report import examine, told
    from miliastra.play.routes import checked

    path = Path(path).resolve()
    inputs = [Path(one) for one in (goals, routes) if one and not isinstance(one, dict)]
    given = read_json(goals) if goals else None
    ways = routes if isinstance(routes, dict) else read_json(routes) if routes else None
    if path.is_dir():
        description = path / 'source' / 'game.json'
        inputs.append(description)
        if description.is_file():
            game = read_json(description)
            given = game.get('goals') if given is None else given
            ways = game.get('routes') if ways is None else ways
        path = path / 'level' / 'level.gil'
    if path.suffix.lower() != '.gil' or not path.is_file():
        raise ValueError('game play 需要一个关卡 GIL，或者 game build 的输出目录')
    if out:
        target = Path(out).resolve()
        for source in [path, *inputs]:
            if target == source.resolve() or (target.exists() and source.exists() and target.samefile(source)):
                raise ValueError(f'试玩报告不能覆盖输入文件：{source}')
    raw, ways = path.read_bytes(), checked(ways) if ways else None
    report = examine(raw, goals=checked_goals(given) if given else None, seconds=seconds, budget=budget, players=players)
    if ways:
        walked(report, raw, ways)
    errors = [row['text'] for row in report['problems'] if row['level'] == 'error']
    report = {'kind': 'game_play', 'status': 'failed' if errors else 'passed', 'level': str(path), 'found': told(report), **report}
    if errors:
        report['error'] = errors[0]
    if out:
        write_json(out, report)
    return report


def open_page(path: str | Path, *, port: int = 0, browser: bool = True) -> dict[str, Any]:
    """Play a level by hand in the browser of this computer while it runs here."""
    from authoring_io import sha
    from miliastra.play.live import serve

    path = Path(path).resolve()
    title, ident, out = path.stem, None, path.parent
    if path.is_dir():
        description = path / 'source' / 'game.json'
        title = read_json(description).get('name', path.name) if description.is_file() else path.name
        manifest = path / 'level' / 'manifest.json'
        version = read_json(manifest).get('version') if manifest.is_file() else None
        from game_history import playtest_entry
        if version and (entry := playtest_entry(path, version['level_sha256'])):
            # A game played on its scripted screen opens the offline page that runs those scripts.
            page = path / entry['path']
            if browser:
                import webbrowser
                webbrowser.open(page.as_uri())
            return {'status': 'opened', 'url': page.as_uri(), 'scope': entry['scope']}
        if version:
            ident = {key: version[key] for key in ('work_id', 'revision', 'level_sha256')}
        path, out = path / 'level' / 'level.gil', path / 'feedback'
    if path.suffix.lower() != '.gil' or not path.is_file():
        raise ValueError('game play --open 需要一个关卡 GIL，或者 game build 的输出目录')
    raw = path.read_bytes()
    return serve(raw, title, ident or {'level_sha256': sha(raw)}, port=port, browser=browser, out=out)

