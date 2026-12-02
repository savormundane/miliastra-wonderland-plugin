from __future__ import annotations

import argparse
from pathlib import Path


def run_validate_ui(parsed_args: argparse.Namespace, workspace_root: Path) -> int:
    from engine.resources import build_resource_index_context

    from app.cli.ui_variable_validator import format_ui_issues_text, validate_ui_source_dir

    _resource_manager, package_index_manager = build_resource_index_context(workspace_root)

    package_id_filter = str(getattr(parsed_args, "package_id", "") or "").strip()
    package_infos = package_index_manager.list_packages()
    if not package_infos:
        print("未找到任何项目存档目录（assets/资源库/项目存档/*），跳过 UI 校验。")
        return 0

    allowed_scopes = {"ps", "lv", "p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8"}
    all_issues: list = []

    for info in package_infos:
        if not isinstance(info, dict):
            continue
        package_id = str(info.get("package_id") or "").strip()
        if not package_id:
            continue
        if package_id_filter and package_id_filter != package_id:
            continue

        ui_source_dir = (
            workspace_root / "assets" / "资源库" / "项目存档" / package_id / "管理配置" / "UI源码"
        )
        issues = validate_ui_source_dir(
            ui_source_dir,
            allowed_scopes=allowed_scopes,
            workspace_root=workspace_root,
            package_id=package_id,
        )
        all_issues.extend(issues)

    print(format_ui_issues_text(all_issues))
    return 0 if not all_issues else 1
