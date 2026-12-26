"""Choose CI work from the event and the complete Git diff, including removed paths."""

from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Keep module and class fixtures together. Unclassified and newly discovered tests
# run in core, including unittest's synthetic import-error tests.
SHARDS = ("host", "game", "core")


def shard(module):
    if module in {"test_mcp_native_workflow", "test_agent_protocols", "test_native_entity_transform"}:
        return "host"
    if module in {"test_game_existing", "test_game_systems", "test_play", "test_game_versions", "test_creator_journeys"}:
        return "game"
    return "core"


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def run_shard(group):
    if group not in SHARDS:
        raise ValueError(f"Unknown test group: {group}")
    # Use the same discovery as the serial full suite. Never filter by a fixed
    # filename list: load_tests hooks and failures must be represented too.
    discovered = unittest.defaultTestLoader.discover(str(ROOT / "scripts"))
    selected = unittest.TestSuite(test for test in cases(discovered)
                                  if shard(type(test).__module__) == group)
    if not selected.countTestCases():
        raise ValueError(f"Empty test group: {group}")
    result = unittest.TextTestRunner(verbosity=2).run(selected)
    return 0 if result.wasSuccessful() else 1


# PRs check adapter contracts with Python fixtures. Only Release installs real hosts.
ADAPTERS = (
    ".claude-plugin/*", ".mcp.json", "mcp.json",
    "plugin.json", "package.json", "cordis.patch.yml", "locale/*", "docs/dsh/*",
    "install.ps1", "pyproject.toml", "uv.lock", "scripts/runtime-*", "scripts/runtime_policy.py", "scripts/install*",
    "scripts/check-install.ps1", "scripts/configure_runtime.py", "scripts/dsh-*",
    "scripts/test_dsh_host.py", "scripts/mcp_launcher.cjs", "scripts/mcp_worker.py",
    "scripts/miliastra/mcp/*", "scripts/marketplace_release.py", "distribution.json",
)
LOCKS = ("pyproject.toml", "uv.lock", "scripts/runtime-requirements.lock", ".github/sync_runtime.py")
STATIC = ("site/*", "docs/*", ".github/*", "public-files.txt", "scripts/README.md", "scripts/test_gil.mjs")
# npm can include root README files even when package.json does not list them.
NPM_INPUTS = (
    "package.json", "plugin.json", "cordis.patch.yml", "public-files.txt", "distribution.json",
    "PUBLIC_SOURCES.json", "LICENSE", "THIRD_PARTY_NOTICES.md", "VISION.md",
    ".gitignore", ".npmignore", "*/.npmignore", "scripts/*_release.py", "scripts/check_public_scope.py",
)

# These consumers compile component definitions.
COMPONENT_TESTS = "test_components test_compositions test_game_build test_interfaces"
MCP_CAPABILITIES = "test_mcp_native_workflow.NativeWorkflowTests.test_tool_metadata_and_compact_capabilities"
SUITES = {
    f"{COMPONENT_TESTS} {MCP_CAPABILITIES}": ("miliastra/client/components.py", "miliastra/client/interfaces.py"),
    COMPONENT_TESTS: ("production_core.py", "miliastra/production/*", "game_*"),
    "test_creator_journeys test_game_versions": ("game_*", "production_core.py", "miliastra/production/*", "miliastra/client/final.py",
                              "authoring_io.py", "portable_*", "delivery_verify.py", "miliastra/native/*",
                              "joint_simulator.py", "lua_host.*", "miliastra/play/*"),
    "test_game_existing": ("game_existing.py", "game_read.py", "game_update.py", "game_build.py", "miliastra/native/*"),
    "test_game_systems": ("game_systems.py", "game_rules.py", "game_build.py", "game_changes.py", "game_update.py"),
    "test_playtest test_interfaces": ("playtest*", "preview_player*", "qianxing_playtest.py", "miliastra/client/observations.py"),
    "test_playtest test_components test_compositions": ("miliastra/client/component_review.py",),
    "test_playtest test_game_build test_interfaces": ("miliastra/client/regressions.py",),
    "test_client_types test_chinese_lookup": ("miliastra/client/luals.py", "miliastra/client/check.py"),
    "test_chinese_lookup": ("knowledge*", "platform-sources.json", "capabilit*"),
    "test_playtest test_release_behaviors test_client_types": ("client_preview.py", "client_worker.mjs", "miliastra/client/runtime/*", "miliastra/client/draw.py", "miliastra/client/ui_tree.py"),
    "test_log_diagnostics": ("log_diagnostics.py",),
    "test_ui_gia test_upstream_tools": ("miliastra/native/ui_gia.py",),
    "test_upstream_tools test_native_entity_transform test_native_lint": ("scene_pixel_art.py",),
    "test_native_entity_transform test_native_lint": ("miliastra/native/*", "scene_*"),
    "test_release_behaviors test_ui_gia": ("asset*", "miliastra/assets/*", "pixel_to_lua.py"),
    "test_mcp_native_workflow": ("miliastra/mcp/*", "mcp_worker.py", "project_index.py", "portable_delivery.py"),
    "test_playtest test_release_behaviors test_client_types": ("client_simulator.*", "lua_host.*", "joint_simulator.py"),
    "test_play": ("miliastra/play/*", "game_play.py", "lua_host.*", "joint_simulator.py"),
    "test_release": ("validation-contract.json",),
    "test_distribution test_release": ("*_release.py", "check_repository.py"),
    "test_public_scope": ("check_public_scope.py",),
}


def matches(path, patterns):
    return any(fnmatchcase(path, pattern) for pattern in patterns)


def needs_npm_check(paths):
    return any(matches(path, NPM_INPUTS) or ("/" not in path and path.lower().startswith("readme"))
               for path in paths)


def plan(event, paths=(), *, draft=False, version_changed=False):
    """Return the Python selection and whether to build a release candidate."""
    if event == "workflow_dispatch" or (event == "push" and version_changed):
        return "all", True
    if event == "schedule":
        return "all", False
    if event != "pull_request" or draft:
        return "", False

    tests = set()
    for path in paths:
        if path in (".github/ci_plan.py", ".github/workflows/ci.yml", ".github/dsh_acceptance.py"):
            tests.add("all")
            continue
        adapter = matches(path, ADAPTERS)
        if not adapter and (matches(path, STATIC) or ("/" not in path and path.endswith(".md"))):
            continue
        if path == "PUBLIC_SOURCES.json":
            tests.add("test_public_scope")
            continue
        if path.startswith(("references/", "skills/")):
            tests.add("test_chinese_lookup")
            continue
        name = path.removeprefix("scripts/")
        if path.startswith("scripts/") and re.fullmatch(r"test_\w+\.py", name) and not adapter:
            tests.add(name[:-3] if (Path(__file__).resolve().parents[1] / path).is_file() else "all")
            continue
        groups = [group for group, patterns in SUITES.items() if path.startswith("scripts/") and matches(name, patterns)]
        for group in groups:
            tests.update(group.split())
        if not groups:
            # Shared production code and unclassified changes retain the full Python suite.
            tests.add("test_agent_protocols" if adapter else "all")
    # A mixed PR can select both a single MCP test and its entire module.
    selected = sorted(t for t in tests if "." not in t or t.partition(".")[0] not in tests)
    return ("all" if "all" in tests else " ".join(selected)), False


def for_revision(event, base, head="HEAD", *, draft=False):
    paths = []
    changed = False
    if event in ("push", "pull_request") and not draft:
        if not re.fullmatch(r"[0-9a-f]{40}", base) or not base.strip("0"):
            if event == "pull_request":
                raise ValueError("Missing pull request base")
            changed = True
        elif event == "pull_request":
            diff = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", base, head])
            paths = [os.fsdecode(p) for p in diff.split(b"\0") if p]
        else:
            old, new = (json.loads(subprocess.check_output(["git", "show", f"{rev}:plugin.json"]))["version"]
                        for rev in (base, head))
            changed = old != new
    return plan(event, paths, draft=draft, version_changed=changed), paths


def main():
    selection, paths = for_revision(os.environ["GITHUB_EVENT_NAME"], os.environ.get("BASE", ""),
                                    draft=os.environ.get("DRAFT") == "true")
    tests, packages = selection
    # Only ready PRs have paths. Candidate builds already verify their own TGZ.
    npm_check = needs_npm_check(paths)
    locks = tests == "all" or any(p in LOCKS for p in paths)
    gil = tests == "all" or any(p.endswith((".js", ".mjs", ".cjs")) for p in paths)
    lint = tests == "all" or any(p.startswith(".github/workflows/") for p in paths)
    print(f"Python: {tests or 'repository only'}, npm check: {npm_check}, release candidate: {packages}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"tests={tests}", file=output)
        groups = SHARDS if tests == "all" else ("selected",)
        print(f"groups={json.dumps(groups)}", file=output)
        for key, enabled in (("packages", packages), ("npm_check", npm_check),
                             ("locks", locks), ("gil", gil), ("lint", lint)):
            print(f"{key}={str(enabled).lower()}", file=output)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "run":
        sys.exit(run_shard(sys.argv[2]))
    main()
