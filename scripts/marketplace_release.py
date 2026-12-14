"""Generate marketplace entries, the DeepSeek Harness Bundle, and Skill discovery files."""

import argparse
import json
import re

from check_repository import REPO, ROOT, SEMVER
from package_release import distribution_exclusions

DSH_PACKAGE = 'dsh-miliastra-wonderland'
# DSH includes prereleases when checking engines.dsh. Exclude the next minor from its first prerelease.
DSH_ENGINE = '>=0.2.2-rc.5 <0.4.0-0'
DSH_ICON = 'assets/icon.png'
DSH_KEYWORDS = [
    'miliastra-wonderland', '千星奇域', '原神', 'genshin-impact', 'genshin-ugc', 'dsh', 'dsh-plugin',
    'deepseek-harness', 'mcp', 'lua', 'node-graph', 'gil', 'gia', 'ai-assisted-development',
]
DSH_DETAILS = {lang: f'docs/dsh/overview.{lang}.md' for lang in ('en', 'zh')}
GITHUB = f'https://github.com/{REPO}'
CLAUDE = '.claude-plugin/marketplace.json'
AGENT = '.github/plugin/marketplace.json'
CODEX = '.agents/plugins/marketplace.json'


def read_json(root, relative):
    return json.loads((root / relative).read_text(encoding='utf-8-sig'))


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + '\n'


def marketplace_files(root):
    core = read_json(root, 'plugin.json')
    version, identity = core['version'], core['name']
    if not re.fullmatch(SEMVER, version):
        raise ValueError('Invalid public plugin version')
    display_name = read_json(root, '.codex-plugin/plugin.json')['interface']['displayName']
    claude = read_json(root, '.claude-plugin/plugin.json')
    if 'displayName' in claude:
        raise ValueError('Claude Code 2.1.62 does not accept displayName in its plugin manifest')
    description = claude['description']
    english_description = "Look up node ports, diagnose Lua errors, compile graphs, review level edits, and create UI assets within a control budget for Genshin Impact's Miliastra Wonderland."
    entry = {'name': identity, 'source': './', 'description': description}
    catalog = {'name': identity, 'owner': core['author'], 'plugins': [entry]}
    codex = {
        'name': catalog['name'],
        'interface': {'displayName': display_name},
        'plugins': [{
            'name': identity,
            'source': {'source': 'local', 'path': './'},
            'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'},
            'category': 'Productivity',
        }],
    }
    excluded_prefixes, excluded_files = distribution_exclusions(root, required=True)
    for path in excluded_prefixes + excluded_files:
        if path.startswith(('!', '#')) or any(char in path for char in '*?[]{}()'):
            raise ValueError(f'Cordis distribution exclusions must use literal paths: {path!r}')
    exclusions = [f'!{prefix}**' for prefix in excluded_prefixes]
    exclusions.extend(f'!{path}' for path in excluded_files)
    bundle = {
        'name': DSH_PACKAGE,
        'version': version,
        'description': english_description,
        'keywords': DSH_KEYWORDS,
        'icon': './' + DSH_ICON,
        'license': core['license'],
        'repository': {'type': 'git', 'url': f'git+{GITHUB}.git'},
        'publishConfig': {'access': 'public'},
        'engines': {'dsh': DSH_ENGINE},
        'files': [
            'cordis.patch.yml', 'plugin.json', 'locale/', 'assets/', 'docs/', 'references/',
            'skills/', 'scripts/', 'samples/', 'vendor/', 'pyproject.toml', 'uv.lock',
            'LICENSE', 'THIRD_PARTY_NOTICES.md', 'PUBLIC_SOURCES.json', 'VISION.md',
        ] + exclusions,
        'dsh': {'bundle': {'patch': './cordis.patch.yml'}},
        'exports': {'./locale/*.json': './locale/*.json', './package.json': './package.json'},
    }
    claude_catalog = {
        'name': catalog['name'],
        'owner': catalog['owner'],
        'metadata': {'description': description},
        'plugins': [{**entry, 'category': 'productivity', 'tags': claude.get('keywords', [])}],
    }
    skill_files = {}
    if (root / 'scripts/capability_index.py').is_file():
        from capability_index import DOMAINS, SKILL_DESCRIPTIONS, SKILL_RULES

        if set(DOMAINS.values()) != SKILL_DESCRIPTIONS.keys():
            raise ValueError('Skill discovery metadata must cover exactly the registered domains')
        if not SKILL_RULES.keys() <= SKILL_DESCRIPTIONS.keys():
            raise ValueError('Skill rules must belong to a registered Skill')

        def skill_text(name, summary):
            text = f'---\nname: {name}\ndescription: {json.dumps(summary, ensure_ascii=False)}\n---\n'
            rules = SKILL_RULES.get(name, ())
            if rules:
                text += '\n' + ''.join(f'- {rule}\n' for rule in rules)
            return text

        skill_files = {
            f'skills/{name}/SKILL.md': skill_text(name, summary)
            for name, summary in SKILL_DESCRIPTIONS.items()
        }
    return {CLAUDE: json_text(claude_catalog), AGENT: json_text(catalog),
            CODEX: json_text(codex), 'package.json': json_text(bundle),
            'locale/en.json': json_text({'meta': {
                'title': display_name, 'description': english_description, 'detail': DSH_DETAILS['en'],
            }}),
            'locale/zh.json': json_text({'meta': {
                'title': '千星奇域开发插件',
                'description': description,
                'detail': DSH_DETAILS['zh'],
            }}), **skill_files}


def check_marketplace(root):
    errors = []
    for relative, expected in marketplace_files(root).items():
        path = root / relative
        if not path.is_file() or path.read_text(encoding='utf-8-sig') != expected:
            errors.append(f'{relative}: regenerate with scripts/marketplace_release.py')
    for relative in (
        'cordis.patch.yml', 'scripts/dsh-paths.mjs', 'scripts/dsh-runtime-check.mjs',
        'scripts/mcp_launcher.cjs',
    ):
        if not (root / relative).is_file():
            errors.append(f'{relative}: missing plugin entry')
    for relative in (DSH_ICON, *DSH_DETAILS.values()):
        if not (root / relative).is_file():
            errors.append(f'{relative}: missing DeepSeek Harness display resource')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        for relative, contents in marketplace_files(ROOT).items():
            target = ROOT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding='utf-8')
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'Marketplace preparation failed: {error}\n')


if __name__ == '__main__':
    main()
