from __future__ import annotations

import argparse
from pathlib import Path


def run_validate_project(parsed_args: argparse.Namespace, workspace_root: Path) -> int:
    """项目存档级综合校验（资源/挂载关系层）。"""
    from engine.validate import ComprehensiveValidator
    from engine.resources import PackageView, build_resource_index_context

    # ANSI 颜色码（仅用于控制台输出，不影响退出码）
    class Colors:
        RED = "\u001b[31m"
        YELLOW = "\u001b[33m"
        GREEN = "\u001b[32m"
        BLUE = "\u001b[34m"
        CYAN = "\u001b[36m"
        RESET = "\u001b[0m"
        BOLD = "\u001b[1m"

    def print_colored(text: str, color: str = Colors.RESET) -> None:
        print(f"{color}{text}{Colors.RESET}")

    package_id_filter = str(getattr(parsed_args, "package_id", "") or "").strip()
    resource_manager, package_index_manager = build_resource_index_context(workspace_root)

    package_infos = package_index_manager.list_packages()
    if not package_infos:
        print_colored("未找到任何项目存档目录（assets/资源库/项目存档/*），跳过项目存档校验。", Colors.YELLOW)
        return 0

    selected_infos: list[dict] = []
    for info in package_infos:
        if not isinstance(info, dict):
            continue
        package_id = str(info.get("package_id") or "").strip()
        if not package_id:
            continue
        if package_id_filter and package_id_filter != package_id:
            continue
        selected_infos.append(info)

    if not selected_infos:
        if package_id_filter:
            print_colored(
                f"未找到指定项目存档：{package_id_filter}（请确认 assets/资源库/项目存档/<package_id> 目录存在）。",
                Colors.YELLOW,
            )
            return 1
        print_colored("未找到可校验的项目存档目录，跳过项目存档校验。", Colors.YELLOW)
        return 0

    print_colored(f"发现 {len(selected_infos)} 个项目存档，开始逐个校验...", Colors.BLUE)

    allowed_categories = {
        "关卡实体",
        "模板",
        "实体摆放",
        "管理配置",
        "自定义变量注册表",
        "节点图挂载",
        "信号系统",
        "结构体系统",
        "资源系统",
    }

    total_errors = 0
    total_warnings = 0

    for info in selected_infos:
        package_id = str(info.get("package_id") or "").strip()
        if not package_id:
            continue

        # 关键：资源索引必须切到“共享 + 当前项目存档”作用域，否则可能串包。
        resource_manager.rebuild_index(active_package_id=package_id)
        # 关键：PackageIndex 派生依赖当前 ResourceManager 作用域；切换后必须失效缓存。
        package_index_manager.invalidate_package_index_cache(package_id)
        package_index = package_index_manager.load_package_index(package_id)
        if package_index is None:
            continue

        package_view = PackageView(package_index, resource_manager)
        validator = ComprehensiveValidator(package_view, resource_manager, verbose=False)
        issues = validator.validate_all()

        display_issues = [issue for issue in issues if issue.category in allowed_categories]

        error_count = sum(1 for issue in display_issues if issue.level == "error")
        warning_count = sum(1 for issue in display_issues if issue.level == "warning")
        info_count = sum(1 for issue in display_issues if issue.level == "info")
        total_issues = len(display_issues)

        total_errors += error_count
        total_warnings += warning_count

        print_colored(f"\n项目存档 '{package_view.name}' ({package_view.package_id})", Colors.BOLD)
        if not display_issues:
            print_colored("  ✅ 未发现与资源挂载或引用关系相关的问题。", Colors.GREEN)
            continue

        print_colored(
            f"  发现 {total_issues} 个问题：错误 {error_count}，警告 {warning_count}，提示 {info_count}。",
            Colors.YELLOW,
        )

        for issue in display_issues:
            if issue.level == "error":
                icon = "❌"
                color = Colors.RED
            elif issue.level == "warning":
                icon = "⚠️"
                color = Colors.YELLOW
            else:
                icon = "ℹ️"
                color = Colors.BLUE
            location_text = issue.location or ""
            header = f"{icon} [{issue.category}] {location_text}".strip()
            print_colored(f"  {header}", color)
            print(f"     {issue.message}")
            suggestion_text = getattr(issue, "suggestion", "")
            if suggestion_text:
                print_colored(f"     💡 {suggestion_text}", Colors.CYAN)

    print()

    print_colored("=" * 70, Colors.CYAN)
    print_colored("综合结果", Colors.CYAN + Colors.BOLD)
    print_colored("=" * 70 + "\n", Colors.CYAN)

    if total_errors == 0:
        print_colored("✅ 验证通过：项目存档级校验没有错误。", Colors.GREEN + Colors.BOLD)
        if total_warnings > 0:
            print_colored(f"⚠️ 共有 {total_warnings} 条警告，请根据上文提示检查。", Colors.YELLOW)
        print()
        return 0

    print_colored(f"❌ 存在 {total_errors} 条错误（均为项目存档级问题）。", Colors.RED + Colors.BOLD)
    if total_warnings > 0:
        print_colored(f"⚠️ 同时存在 {total_warnings} 条警告。", Colors.YELLOW)
    print()
    return 1
