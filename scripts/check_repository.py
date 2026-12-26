"""Minimal read-only checks for the public repository; no external dependencies."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from html import unescape
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = (
    "plugin.json",
    ".claude-plugin/plugin.json",
)
REQUIRED_FILES = (
    "README.md",
    "LICENSE",
    ".github/CONTRIBUTING.md",
    ".github/SECURITY.md",
    "CHANGELOG.md",
    "docs/installation.md",
    "references/README.md",
)
SEMVER = r"\d+\.\d+\.\d+"
REPO = "savormundane/miliastra-wonderland-plugin"
SOURCE_ARCHIVE = f"https://github.com/{REPO}/archive/refs/heads/main.zip"
INSTALL_TAG = rf"https://raw\.githubusercontent\.com/{REPO}/v({SEMVER})/install\.ps1\b"
ZIP_VERSION = rf"\bMiliastra-Wonderland-({SEMVER})-(?:agent-plugins-)?windows-x64\.zip\b"
INSTALLER_VERSION = r"\[string\]\$Version\s*=\s*'([^']+)'"
CHANGELOG_VERSION = rf"^##[ \t]+v?({SEMVER})(?=\s|$)"
DOC_VERSIONS = {
    "README.md": {
        "current version": rf"\*\*当前版本 `({SEMVER})`\*\*",
        "download tag": rf"https://github\.com/{REPO}/releases/download/v({SEMVER})/",
        "ZIP filename": ZIP_VERSION,
    },
    "README.en.md": {
        "current version": rf"\*\*Current version `({SEMVER})`\*\*",
    },
    "docs/installation.md": {
        "release tag": rf"https://github\.com/{REPO}/releases/tag/v({SEMVER})\b",
        "install command tag": INSTALL_TAG,
        "ZIP filename": ZIP_VERSION,
    },
}
RELEASE_TAG = rf"https://github\.com/{REPO}/releases/tag/v({SEMVER})\b"
SOURCE_ARCHIVE_TAG = rf"https://github\.com/{REPO}/archive/refs/tags/v({SEMVER})\.(?:zip|tar\.gz)\b"
SOURCE_DOC_VERSIONS = {
    "README.md": {
        "current version": DOC_VERSIONS["README.md"]["current version"],
        "release tag": RELEASE_TAG,
    },
    "README.en.md": {
        "current version": DOC_VERSIONS["README.en.md"]["current version"],
        "release tag": RELEASE_TAG,
    },
    "docs/installation.md": {
        "release tag": RELEASE_TAG,
        "source archive tag": SOURCE_ARCHIVE_TAG,
        "local ZIP filename": ZIP_VERSION,
    },
}
DESTINATION = r'(<[^\n<>]+>|(?:[^()\s]|\([^()\n]*\))+)'
LINK_RE = re.compile(
    r'(?<!\\)\]\(\s*' + DESTINATION + r'''(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)'''
)
REFERENCE_RE = re.compile(r'^ {0,3}\[[^]\n]+\]:\s*' + DESTINATION, re.M)
FENCE_RE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
CODE_RE = re.compile(r'(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)')
PUBLIC_CASE = re.compile(r"(test_\w+\.py)::([A-Za-z_]\w*)\.(test_\w+)", re.ASCII)


def markdown_visible_lines(text):
    fence = None
    for line in re.sub(r'<!--[\s\S]*?(?:-->|$)', '', text).splitlines():
        delimiter = FENCE_RE.match(line)
        if fence is not None:
            if (
                delimiter
                and delimiter[1][0] == fence[0]
                and len(delimiter[1]) >= len(fence)
                and not delimiter[2].strip()
            ):
                fence = None
            continue
        if delimiter:
            fence = delimiter[1]
            continue
        if line.startswith(('    ', '\t')):
            continue
        yield line


def markdown_destinations(text):
    text = '\n'.join(CODE_RE.sub('', line) for line in markdown_visible_lines(text))
    for pattern in (LINK_RE, REFERENCE_RE):
        for match in pattern.finditer(text):
            yield match[1]


def markdown_anchors(text):
    """Find local heading fragments and explicit anchors in first-party Markdown."""
    anchors = set()
    slugs = Counter()
    previous = ''
    for line in markdown_visible_lines(text):
        anchors.update(re.findall(r'''<(?:a|h[1-6])\b[^>]*\b(?:id|name)=["']([^"']+)''', line, re.I))
        heading = re.match(r'^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$', line)
        if heading:
            label = heading[1]
        elif previous and re.fullmatch(r' {0,3}(?:=+|-+)\s*', line):
            label = previous
        else:
            previous = line.strip()
            continue
        label = re.sub(r'!?\[([^\]]+)\]\([^\n]+?\)', r'\1', label)
        label = unescape(re.sub(r'<[^>]+>', '', label)).strip().lower().replace(' ', '-')
        slug = ''.join(ch for ch in label if ch in '-_' or unicodedata.category(ch)[0] in 'LMN')
        suffix = slugs[slug]
        while (anchor := f'{slug}-{suffix}' if suffix else slug) in anchors:
            suffix += 1
        anchors.add(anchor)
        slugs[slug] = suffix + 1
        previous = ''
    return anchors


def check_task_routes(root: Path) -> list[str]:
    from capability_index import DOMAINS, TASK_ENTRYPOINTS, describe
    from miliastra.mcp.bridge import OPERATIONS
    from qianxing import command_parser

    errors = []
    _, cli = command_parser()
    for task, route in TASK_ENTRYPOINTS.items():
        if route['domain'] not in DOMAINS:
            errors.append(f'task {task}: unknown domain {route["domain"]}')
        for name in route['mcp']:
            if name not in OPERATIONS:
                errors.append(f'task {task}: unknown MCP operation {name}')
        for command in route['cli']:
            if not command.strip() or command.split()[0] not in cli:
                errors.append(f'task {task}: unknown CLI route {command}')
    for capability, contract in describe()['capabilities'].items():
        for locator in ('entry', 'guide'):
            if not (root / contract[locator]).is_file():
                errors.append(f'capability {capability}: missing {locator} {contract[locator]}')
    return errors


def check_public_regressions(root: Path) -> list[str]:
    from capability_index import OWNERS

    registry = root / "scripts/validation-contract.json"
    try:
        contract = json.loads(registry.read_text(encoding="utf-8-sig"))
        checks = contract["public_checks"]
        if contract["schema"] != 1 or not isinstance(checks, dict) or not checks:
            raise ValueError("expected public regression catalogue")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"{registry.name}: {exc}"]

    errors = []
    references = set()
    for capability, entry in checks.items():
        if capability not in OWNERS or not isinstance(entry, dict):
            errors.append(f"{registry.name}: invalid capability {capability}")
            continue
        gap = entry.get("gap")
        if not isinstance(gap, str) or not gap.strip():
            errors.append(f"{registry.name}: missing coverage scope for {capability}")
        cases = entry.get("cases", [])
        if not isinstance(cases, list) or not all(isinstance(case, str) for case in cases):
            errors.append(f"{registry.name}: invalid cases for {capability}")
            continue
        if len(cases) != len(set(cases)):
            errors.append(f"{registry.name}: duplicate cases for {capability}")
        references.update(cases)

    modules = {}
    for reference in sorted(references):
        selector = PUBLIC_CASE.fullmatch(reference)
        if selector is None:
            errors.append(f"{registry.name}: invalid case selector {reference}")
            continue
        filename, cls, method = selector.groups()
        if filename not in modules:
            path = registry.with_name(filename)
            try:
                if not path.resolve().is_relative_to(root):
                    raise ValueError("test file outside the repository")
                tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=filename)
            except (OSError, SyntaxError, ValueError) as exc:
                errors.append(f"{registry.name}: cannot read {filename}: {exc}")
                modules[filename] = None
            else:
                modules[filename] = {
                    (decl.name, case.name)
                    for decl in tree.body
                    if isinstance(decl, ast.ClassDef)
                    and any(
                        isinstance(base, ast.Name)
                        and base.id == "TestCase"
                        or isinstance(base, ast.Attribute)
                        and base.attr == "TestCase"
                        for base in decl.bases
                    )
                    for case in decl.body
                    if isinstance(case, ast.FunctionDef)
                }
        if modules[filename] is not None and (cls, method) not in modules[filename]:
            errors.append(f"{registry.name}: missing case {reference}")
    return errors


def check(root: Path = ROOT) -> list[str]:
    root = root.resolve()
    errors: list[str] = []
    if (root / "scripts/knowledge.py").is_file() or (
        root / "scripts/validation-contract.json"
    ).exists():
        errors.extend(check_public_regressions(root))
    if (root / 'scripts/capability_index.py').is_file():
        errors.extend(check_task_routes(root))
    manifests: dict[str, dict] = {}
    for relative in MANIFESTS:
        path = root / relative
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("manifest must be an object")
            manifests[relative] = data
        except (OSError, ValueError) as exc:
            errors.append(f"{relative}: cannot parse manifest: {exc}")

    versions = {path: data.get("version") for path, data in manifests.items()}
    if any(
        not isinstance(value, str) or not re.fullmatch(SEMVER, value) for value in versions.values()
    ):
        errors.append(f"Invalid plugin versions: {versions}")
    elif len(set(versions.values())) != 1:
        errors.append(f"Plugin manifest versions differ: {versions}")
    version = versions.get("plugin.json")
    identities = {path: data.get("name") for path, data in manifests.items()}
    if (
        any(
            not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
            for name in identities.values()
        )
        or len(set(identities.values())) > 1
    ):
        errors.append(f"Invalid Miliastra Wonderland plugin identity: {identities}")

    if isinstance(version, str) and re.fullmatch(SEMVER, version):
        readme = root / "README.md"
        source_release = readme.is_file() and not re.search(
            DOC_VERSIONS["README.md"]["download tag"], readme.read_text(encoding="utf-8-sig")
        )
        for relative, patterns in (SOURCE_DOC_VERSIONS if source_release else DOC_VERSIONS).items():
            path = root / relative
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8-sig")
            if source_release and (
                re.search(DOC_VERSIONS["README.md"]["download tag"], text)
                or re.search(INSTALL_TAG, text)
            ):
                errors.append(f"{relative}: source release must use local ZIP packaging")
            for label, pattern in patterns.items():
                found = set(re.findall(pattern, text))
                if not found and label in {"source archive tag", "local ZIP filename"}:
                    continue
                if (
                    source_release
                    and label == "release tag"
                    and not found
                    and SOURCE_ARCHIVE in text
                ):
                    continue
                if found != {version}:
                    details = ", ".join(sorted(found)) if found else "missing"
                    errors.append(
                        f"{relative}: {label} must match plugin.json ({version}); found {details}"
                    )

    installer = root / "install.ps1"
    defaults = (
        re.findall(INSTALLER_VERSION, installer.read_text(encoding="utf-8-sig"))
        if installer.is_file()
        else []
    )
    if defaults != [version]:
        errors.append("install.ps1 default version must match plugin.json")

    changelog = root / "CHANGELOG.md"
    if changelog.is_file():
        released = re.search(CHANGELOG_VERSION, changelog.read_text(encoding="utf-8-sig"), re.M)
        if released is None or released[1] != version:
            errors.append("CHANGELOG.md first released version must match plugin.json")

    for relative in REQUIRED_FILES:
        if not (root / relative).is_file():
            errors.append(f"Missing required file: {relative}")

    if (root / ".claude-plugin/marketplace.json").exists() or (root / "package.json").exists():
        from marketplace_release import check_marketplace

        try:
            errors.extend(check_marketplace(root))
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            errors.append(f"Marketplace configuration: {exc}")

    backend = root / "vendor/beyond"
    if (backend / "native-canvas.json").exists():
        from beyond_backend import read_bundle_revision, verify_bundle_files
        from beyond_native import read_native_lock, verify_native_files

        try:
            pin = root / "scripts/beyond-revision.json"
            _, manifest = read_bundle_revision(backend, pin)
            for platform in ("win32", "linux"):
                native_lock = read_native_lock(backend, platform=platform)
                verify_native_files(backend, native_lock)
                verify_bundle_files(backend, manifest, native_lock)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"Beyond distribution: {exc}")

    docs = list(root.glob("*.md"))
    for directory in ("docs", "skills", "references", "samples", "scripts", ".github"):
        docs.extend((root / directory).rglob("*.md"))
    provenance = root / "PUBLIC_SOURCES.json"
    raw_paths = set()
    if provenance.is_file():
        try:
            registry = json.loads(provenance.read_text(encoding="utf-8-sig"))
            if (
                isinstance(registry, dict)
                and "version" in registry
                and isinstance(version, str)
                and registry["version"] != version
            ):
                errors.append(
                    f"PUBLIC_SOURCES.json: version must match plugin.json ({version}); "
                    f"found {registry['version']}"
                )
            rows = registry["permission_unverified_files"]
            licensed = registry.get("licensed_files", [])
            excluded = registry.get("excluded_unverified_files", [])
            groups = registry["groups"]
            if (
                not isinstance(rows, list)
                or not isinstance(licensed, list)
                or not isinstance(excluded, list)
                or not isinstance(groups, dict)
            ):
                raise ValueError("invalid source groups or permission records")
            records = [(row, "redistribution_permission_unverified") for row in rows]
            records.extend((row, "redistribution_permission_granted") for row in licensed)
            records.extend((row, "redistribution_permission_unverified") for row in excluded)
            excluded_paths = {row["path"] for row in excluded}
            for row, expected_status in records:
                relative = row["path"]
                if (
                    not isinstance(relative, str)
                    or not relative
                    or "\\" in relative
                    or ":" in relative
                    or relative.startswith("/")
                    or ".." in PurePosixPath(relative).parts
                    or PurePosixPath(relative).as_posix() != relative
                    or relative in raw_paths
                ):
                    raise ValueError(f"invalid or duplicate recorded path {relative!r}")
                raw_paths.add(relative)
                digest = row["sha256"]
                group = groups.get(row.get("group"))
                if (
                    not isinstance(group, dict)
                    or not isinstance(digest, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", digest)
                ):
                    errors.append(f"{relative}: incomplete source or permission record")
                    continue
                granted = expected_status == "redistribution_permission_granted"
                if row.get("status") != expected_status or bool(group.get("license")) != granted:
                    errors.append(f"{relative}: source group and permission record disagree")
                target = root / relative
                if relative in excluded_paths:
                    if target.exists() or target.is_symlink():
                        errors.append(f"{relative}: excluded source must stay outside the distribution")
                    continue
                if (
                    not target.resolve().is_relative_to(root)
                    or not target.is_file()
                    or hashlib.sha256(target.read_bytes()).hexdigest() != digest
                ):
                    errors.append(
                        f"{relative}: file missing or differs from recorded source digest"
                    )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"PUBLIC_SOURCES.json: {exc}")
    anchors = {}
    for path in sorted(set(docs)):
        relative = path.relative_to(root).as_posix()
        if (
            relative in raw_paths
            or relative.startswith(("references/platform/official/", "references/platform/7.2/", "references/platform/7.3/"))
            or "vendor" in path.relative_to(root).parts
            or not path.is_file()
        ):
            continue
        for raw in markdown_destinations(path.read_text(encoding="utf-8-sig")):
            destination, _, fragment = raw.strip().strip("<>").partition('#')
            target = unquote(destination.split("?", 1)[0])
            if re.match(r"^(?:file:|[a-z]:[\\/])", target, re.I):
                errors.append(f"{path.relative_to(root)}: machine-local link {raw}")
                continue
            if (
                re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I)
                or target.startswith("//")
            ):
                continue
            resolved = (path.parent / target).resolve() if target else path.resolve()
            if not resolved.is_relative_to(root) or not resolved.exists():
                errors.append(f"{path.relative_to(root)}: invalid link {raw}")
                continue
            first_party = resolved.relative_to(root).as_posix()
            if (fragment and resolved.suffix.lower() == '.md' and resolved.is_file()
                and first_party not in raw_paths and not first_party.startswith(
                    ('vendor/', 'references/platform/official/', 'references/platform/7.2/', 'references/platform/7.3/'))):
                if resolved not in anchors:
                    anchors[resolved] = markdown_anchors(resolved.read_text(encoding='utf-8-sig'))
                if unquote(fragment) not in anchors[resolved]:
                    errors.append(f'{path.relative_to(root)}: missing Markdown anchor {raw}')

    return errors


if __name__ == "__main__":
    failures = check()
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)
    print(
        "PASS: manifests, installer, changelog, documentation, local links and public regression cases"
    )
