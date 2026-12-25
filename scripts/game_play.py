"""Let players on this computer play a level: from start to end, several times, well and badly.

`game build` and `game update` do this with every level they make. The report lies beside the level as trial.json.
"""
from __future__ import annotations

from pathlib import Path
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


def trial(level: Path, goals: Any = None, **settings: Any) -> dict[str, Any]:
    """Play LEVEL and write the report beside it. What goes wrong here never takes away the level that was made."""
    from miliastra.play.report import examine

    try:
        report = examine(level.read_bytes(), goals=checked_goals(goals) if goals else None, **settings)
    except Exception as exc:
        report = {'plays': [], 'endings': {}, 'problems': [], 'error': f'{type(exc).__name__}: {exc}'}
    write_json(level.with_name(REPORT), report)
    return brief(report)


def brief(report: dict[str, Any]) -> dict[str, Any]:
    """The part of a report whoever made the level has to see."""
    from miliastra.play.report import told

    if 'error' in report:
        return {'report': REPORT, 'error': '自动试玩没有跑起来：' + report['error']}
    return {'report': REPORT, 'errors': sum(row['level'] == 'error' for row in report['problems']),
            'warnings': sum(row['level'] == 'warning' for row in report['problems']), 'found': told(report)[:16]}


def play(path: str | Path, out: str | Path | None = None, *, goals: str | Path | None = None, seconds: float = 900, budget: float = 45,
         players: int | None = None) -> dict[str, Any]:
    """Play a level file, or the level of a `game build` with the goals of its description."""
    from miliastra.play.report import examine, told

    path = Path(path).resolve()
    given = read_json(goals) if goals else None
    if path.is_dir():
        description = path / 'source' / 'game.json'
        if given is None and description.is_file():
            given = read_json(description).get('goals')
        path = path / 'level' / 'level.gil'
    if path.suffix.lower() != '.gil' or not path.is_file():
        raise ValueError('game play 需要一个关卡 GIL，或者 game build 的输出目录')
    report = examine(path.read_bytes(), goals=checked_goals(given) if given else None, seconds=seconds, budget=budget, players=players)
    report = {'status': 'passed', 'level': str(path), 'found': told(report), **report}
    if out:
        write_json(out, report)
    return report
