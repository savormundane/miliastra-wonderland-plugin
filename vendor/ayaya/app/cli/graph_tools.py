import argparse
from pathlib import Path

from engine.utils.workspace import init_settings_for_workspace


def main():
    parser = argparse.ArgumentParser(description="Headless Graph Code validation")
    parser.add_argument("action", choices=["validate-file", "validate-project", "validate-ui"])
    parser.add_argument("file", nargs="?")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--package-id", default="")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    init_settings_for_workspace(workspace_root=root, load_user_settings=False)

    if args.action == "validate-file":
        from app.cli.commands.graph_validation import run_validate_file

        if not args.file:
            parser.error("file required")
        return run_validate_file(args, root)
    if args.action == "validate-project":
        from app.cli.commands.project_tools import run_validate_project

        return run_validate_project(args, root)
    from app.cli.commands.ui_tools import run_validate_ui

    return run_validate_ui(args, root)


if __name__ == "__main__":
    raise SystemExit(main())
