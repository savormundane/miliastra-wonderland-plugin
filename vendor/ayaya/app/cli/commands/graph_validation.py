from __future__ import annotations

import argparse
from pathlib import Path


def run_validate_file(parsed_args: argparse.Namespace, workspace_root: Path) -> int:
    from engine.validate import validate_file as validate_node_graph_file
    from engine.validate.node_graph_validator import format_validate_file_report
    from engine.validate.node_graph_validator import strict_parse_file

    raw_path = Path(parsed_args.file)
    target_path = raw_path if raw_path.is_absolute() else (workspace_root / raw_path)
    target_path = target_path.resolve()

    if bool(getattr(parsed_args, "strict", False)):
        # strict fail-closed：对齐资源加载/批量导出链路。
        # 注意：strict 失败会抛异常（不吞异常），由 CLI 直接以非 0 退出并输出 traceback。
        strict_parse_file(target_path)

    passed, errors, warnings = validate_node_graph_file(target_path)
    print(
        format_validate_file_report(
            file_path=target_path,
            passed=passed,
            errors=errors,
            warnings=warnings,
        )
    )

    return 0 if passed else 1
