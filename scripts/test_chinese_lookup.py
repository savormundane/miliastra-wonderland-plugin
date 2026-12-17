"""Chinese creator questions and CLI/MCP checks for source-bound lookup."""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import Client, StdioServerParameters
from PIL import Image, ImageDraw

from authoring_io import PLUGIN, read_json, sha, write_json
from miliastra.client.api import analyze
import knowledge
from miliastra.native.scene import OBJECT_ID_START, read_gia, static_gia
from node_contracts import catalog
from platform_profiles import difference, documents, search, show
from resource_catalogue import catalogue, check as check_resources, search as search_resources
from scene_authoring import build as build_scene, capture_catalogue


VISIBLE = 'ClientUIBaseControl.SetVisible'
BUTTON_LISTENER = 'ClientUIPresetButtonControl.AddCursorEventListener'
CURSOR_EVENT = 'Enum.CursorEventType'
COMBINED_QUESTION = '按钮点击后怎么隐藏界面'

API_CASES = (
    ('隐藏控件', (VISIBLE,)),
    ('按钮点击', (BUTTON_LISTENER, CURSOR_EVENT)),
    ('设置位置', ('ClientUIBaseControl.SetAnchoredPosition',)),
    (COMBINED_QUESTION, (BUTTON_LISTENER, CURSOR_EVENT, VISIBLE)),
    ('点按钮时怎么绑定点击事件', (BUTTON_LISTENER, CURSOR_EVENT)),
    ('怎么停用控件，让挂载脚本也停止', ('ClientUIBaseControl.SetActive',)),
    ('怎么监听按键事件', ('ClientUIBaseControl.AddKeyEventListener',)),
    ('怎么接收服务器信号', ('Script.RegisterServerSignalHandler',)),
    ('脚本逐帧更新时应该用哪个回调', ('OnUpdate',)),
    ('完成点击', (CURSOR_EVENT,)),
    ('Lua 能访问 Windows 剪贴板吗', ()),
    ('能把本地PNG直接上传到资源库吗', ()),
)

# The second column is the explicit keyword rewrite for tools that take terms.
DOCUMENT_CASES = (
    ('7.2 里实体的定时器有哪些限制', '定时器', 'mhufb90zbnts', '7.2'),
    ('7.2 的资料里，点击按钮后隐藏控件应参考哪一篇', '控件 可见性', 'mhtakr07vej4', '7.1'),
    ('7.2 的自定义拍照按钮在哪份文档里', '自定义按钮控件', 'mhtpwgitsigc', '7.2'),
    ('7.2 的创建实体端口在哪查', '执行节点 创建实体', 'mhw66orrrfkm', '7.1'),
    ('7.2 能把本地 PNG 上传到资源库吗', '本地 PNG 资源库', None, None),
)
NODE_CASES = (
    ('创建实体要接什么', '创建实体', 'server', True),
    ('启动定时器要哪几个参数', '启动定时器', 'server', True),
    ('定时器到点之后用哪个事件', '定时器触发时', 'server', True),
    ('客户端节点图里能找到创建实体吗', '创建实体', 'client', False),
)
ASSET_CASES = (
    ('这张 PNG 转成图元后有几个控件', {}),
    ('20 个控件以内还有什么预览方案', {'max_controls': 20}),
    ('在游戏里用 Lua 直接加载本地 PNG 要查哪个 API', None),
)


def cli(*args):
    result = subprocess.run(
        [sys.executable, '-X', 'utf8', '-B', str(PLUGIN / 'scripts/qianxing.py'), *args],
        check=True,
        capture_output=True,
        encoding='utf-8',
        timeout=40,
    )
    return json.loads(result.stdout)


class ChineseLookupTests(unittest.TestCase):
    def test_knowledge_diff_recommends_public_regressions_by_impact(self):
        from capability_index import OWNERS

        snapshot = cli("knowledge", "snapshot")
        self.assertEqual(snapshot["sources"]["pixels"]["path"], "references/assets/image-to-primitives.md")
        changes = (
            (
                "client_api",
                {"knowledge", "ui", "assembly", "simulation", "protocol", "storage"},
                "test_formal_symbols_catalogue_and_digest_stay_compatible",
            ),
            (
                "platform_catalogue",
                {"platform", "project", "native"},
                "test_versioned_documents_found_after_keyword_retry",
            ),
            (
                "pixels",
                {"asset_inspection", "native_assets"},
                "test_asset_preview_returns_images_and_counts",
            ),
            ("conflicts", set(OWNERS), "test_scene_preview_reports_positions_and_partial_coverage"),
            (None, set(), None),
        )
        with tempfile.TemporaryDirectory(prefix="miliastra knowledge diff ") as temporary:
            before, after = (Path(temporary) / name for name in ("before.json", "after.json"))
            write_json(before, snapshot)
            for source, affected, case in changes:
                with self.subTest(source=source):
                    sources = dict(snapshot["sources"])
                    if source:
                        sources[source] = {**sources[source], "sha256": "1" * 64}
                    write_json(after, {**snapshot, "sources": sources})
                    report = cli("knowledge", "diff", str(before), str(after))
                    self.assertEqual(report["affected_capabilities"], sorted(affected))
                    self.assertEqual(set(report["coverage_gaps"]), affected)
                    self.assertFalse(report["checks_executed"])
                    self.assertEqual(
                        (report["editor"], report["host"]), ("not_checked", "not_checked")
                    )
                    selectors = report["suggested_cases"]
                    self.assertEqual(
                        report["suggested_suites"], sorted({s.split("::")[0] for s in selectors})
                    )
                    self.assertTrue(
                        all((PLUGIN / "scripts" / f).is_file() for f in report["suggested_suites"])
                    )
                    if case:
                        self.assertTrue(any(s.endswith("." + case) for s in selectors))
                    else:
                        self.assertEqual(selectors, [])
                        self.assertEqual(report["compatibility"], "unchanged")
                    if source == "client_api":
                        self.assertNotIn(
                            "test_native_entity_transform.py", report["suggested_suites"]
                        )
                        self.assertIn("信号", report["coverage_gaps"]["protocol"])

    def test_chinese_api_returns_top_three_with_source_evidence(self):
        for question, expected in API_CASES:
            with self.subTest(question=question):
                result = knowledge.api(question)
                self.assertEqual(result['query'], question)
                self.assertEqual((result['editor'], result['host']), ('not_checked', 'not_checked'))
                rows = result['matches']
                if not expected:
                    self.assertEqual((result['status'], rows), ('not_checked', []))
                    self.assertIn('重查', result['retry_hint'])
                    continue
                top = {row['symbol']: row for row in rows[:3]}
                self.assertEqual(result['status'], 'passed')
                self.assertTrue(set(expected) <= top.keys(), list(top))
                self.assertEqual(len(rows), len({row['symbol'] for row in rows}))
                for symbol in expected:
                    row = top[symbol]
                    source = row['source']
                    self.assertEqual(source['integrity'], 'passed')
                    self.assertIsNone(source['version'])
                    self.assertEqual(source['related_official_document']['source_version'], '7.1')
                    self.assertIn(row['knowledge_status'], ('documented', 'derived', 'unknown'))
                    lines = (PLUGIN / source['path']).read_text(encoding='utf-8-sig').splitlines()
                    self.assertTrue(row['description'])
                    self.assertIn(row['description'], lines[row['line'] - 1].replace('`', ''))
                if CURSOR_EVENT in expected:
                    self.assertEqual(top[CURSOR_EVENT]['matched_values'][0]['value'], 'CursorClick')
                    self.assertFalse(any('SimulateCursorClick' in candidate for candidate in top))

    def test_formal_symbols_catalogue_and_digest_stay_compatible(self):
        exact = knowledge.api(VISIBLE)['matches']
        self.assertEqual(
            [(row['symbol'], row['match_basis']) for row in exact], [(VISIBLE, 'symbol_exact')]
        )
        for query in ('ClientUIBaseControl:SetVisible(false)', 'Check ClientUIBaseControl:SetVisible.'):
            with self.subTest(query=query):
                (match,) = knowledge.api(query)['matches']
                self.assertEqual((match['symbol'], match['match_basis']), (VISIBLE, 'symbol_mention'))
        mentioned = knowledge.api('ClientUIBaseControl:SetVisible 怎么用，能监听按钮点击吗')[
            'matches'
        ]
        self.assertEqual(
            (mentioned[0]['symbol'], mentioned[0]['match_basis']), (VISIBLE, 'symbol_mention')
        )
        fragment = knowledge.api('Color')['matches']
        self.assertEqual(fragment[0]['symbol'], '_G.Color')
        self.assertTrue(all(row['match_basis'] == 'symbol_fragment' for row in fragment))
        (field,) = knowledge.api('ClientUIBaseControl.anchoredPositionX')['matches']
        self.assertEqual(field['type'], 'number')
        self.assertIn('位置', field['description'])
        self.assertTrue(knowledge.api('active')['conflicts'])
        (enumeration,) = knowledge.api(CURSOR_EVENT)['matches']
        self.assertIn('CursorClick', enumeration['values'])
        (member,) = knowledge.api('Enum.CursorEventType.CursorClick')['matches']
        self.assertEqual(
            (member['symbol'], member['matched_values'][0]['value']), (CURSOR_EVENT, 'CursorClick')
        )
        snapshot = knowledge.snapshot()['client_api']
        self.assertEqual(snapshot['enums'][CURSOR_EVENT], enumeration['values'])
        self.assertNotIn('description', snapshot['callbacks']['OnUpdate'])
        self.assertNotIn('enum_members', snapshot)
        with tempfile.TemporaryDirectory(prefix='qianxing knowledge ') as temporary:
            registry = Path(temporary) / 'registry.json'
            data = read_json(knowledge.REGISTRY)
            data['sources']['client_api']['sha256'] = '0' * 64
            write_json(registry, data)
            with (
                patch.object(knowledge, 'REGISTRY', registry),
                self.assertRaisesRegex(ValueError, 'source changed'),
            ):
                knowledge.api('隐藏控件')

    def test_official_usage_tracks_reviewed_member_and_revision(self):
        field = knowledge.api('ClientUIBaseControl.visible', version='7.2')['matches'][0]
        evidence = field['official_rule']
        self.assertEqual((evidence['source_version'], evidence['requested_version'], evidence['inherited']),
                         ('7.1', '7.2', True))
        self.assertEqual(evidence['setter'], 'SetVisible')
        archived = show('7.2', evidence['id'])
        self.assertEqual(archived['source_sha256'], evidence['source_sha256'])
        for query in (evidence['id'], evidence['official_url']):
            matched, = search('7.2', query)['documents']
            self.assertEqual(matched['notes'], archived['notes'])
        setter = knowledge.api('ClientUIBaseControl.SetVisible')['matches'][0]
        self.assertIsNone(setter['official_rule']['requested_version'])
        self.assertEqual(setter['parameter_enforced'], [False])
        self.assertNotIn('official_rule', knowledge.api('game.GetUICanvasSize')['matches'][0])
        self.assertEqual(show('7.2', 'mh6rh59iil2i')['knowledge_status'], 'index_only')
        from platform_profiles import selection
        index, lineage, docs, digest = selection('7.2')
        docs[evidence['id']]['source_sha256'] = '0' * 64
        with patch('platform_profiles.selection', return_value=(index, lineage, docs, digest)):
            self.assertEqual(knowledge.official_api_usage('7.2'), {})
        with patch('platform_profiles.selection', return_value=(index, lineage, docs, '0' * 64)):
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                knowledge.official_api_usage('7.2')
        parsed, _ = knowledge.client_catalogue()
        parsed['fields']['ClientUIBaseControl']['visible']['writable'] = True
        with patch('miliastra.client.api_catalogue.catalogue', return_value=parsed):
            bad = analyze('local c = game.GetClientUIControl(1)\nc.visible = false')
        readonly = [error for error in bad['errors'] if error['reason'] == 'readonly_field']
        self.assertEqual([err['official_rule']['setter'] for err in readonly], ['SetVisible'])

    def test_versioned_documents_found_after_keyword_retry(self):
        for question, terms, expected, source_version in DOCUMENT_CASES:
            with self.subTest(question=question, terms=terms):
                result = search('7.2', terms)
                if expected is None:
                    self.assertEqual(result['matches'], 0)
                    continue
                rows = {row['id']: row for row in result['documents'][:5]}
                self.assertIn(expected, rows)
                selected = rows[expected]
                self.assertEqual(selected['requested_version'], '7.2')
                self.assertEqual(selected['source_version'], source_version)
                self.assertEqual(selected['inherited'], source_version != '7.2')
                self.assertEqual(selected['content_kind'], 'bundled_index')
                self.assertTrue(selected['excerpts'] and selected['official_url'])

    def test_document_questions_keep_relevant_passages_and_version_evidence(self):
        cases = (
            ('定时器怎么用', 'mhufb90zbnts', '7.2', '定时器'),
            ('怎么暂停定时器', 'mhufb90zbnts', '7.2', '暂停定时器'),
            ('我想问一下怎么暂停定时器', 'mhufb90zbnts', '7.2', '暂停定时器'),
            ('在千星奇域里怎么暂停定时器', 'mhufb90zbnts', '7.2', '暂停定时器'),
            ('请问，在千星奇域里，我想问一下怎么暂停定时器', 'mhufb90zbnts', '7.2', '暂停定时器'),
            ('怎么暂停实体定时器', 'mhufb90zbnts', '7.2', '暂停'),
            ('请问，７．２的定时器有哪些用法？', 'mhufb90zbnts', '7.2', '定时器'),
            ('怎么创建实体', 'mhw66orrrfkm', '7.1', '创建实体'),
            ('怎么设置主镜头', 'mhfua005zpeg', '7.2', '主镜头'),
            ('怎么调用 ＳｅｔＶｉｓｉｂｌｅ', 'mhtakr07vej4', '7.1', 'SetVisible'),
            ('ＳｅｔＶｉｓｉｂｌｅ', 'mhtakr07vej4', '7.1', 'SetVisible'),
        )
        for question, document_id, source_version, excerpt in cases:
            with self.subTest(question=question):
                result = search('7.2', question, limit=1)
                self.assertEqual(result['query'], question)
                self.assertEqual(len(result['documents']), 1)
                record = result['documents'][0]
                self.assertEqual(record['id'], document_id)
                self.assertEqual(record['requested_version'], '7.2')
                self.assertEqual(record['source_version'], source_version)
                self.assertEqual(record['inherited'], source_version != '7.2')
                self.assertTrue(record['official_url'])
                source = show('7.2', document_id)
                self.assertEqual(source['content_kind'], 'bundled_index')
                self.assertEqual(source['sha256'], sha((PLUGIN / source['path']).read_bytes()))
                self.assertNotEqual(source['source_sha256'], source['sha256'])
                self.assertIn(excerpt, '\n'.join(record['excerpts']))
                self.assertTrue(all(line in source['content'].splitlines() for line in record['excerpts']))

        for question, document_id, detail in (
            ('动画', 'mh57xz9afh7e', '技能释放'),
            ('存档', 'mhzcw29qjjma', '尾部元素'),
            ('数据复制粘贴', 'mh6fj30p2cmo', '标识码保留'),
            ('全局计时器', 'mhawd6rl5kpy', '分别计时'),
            ('交互按钮界面控件', 'mhwkfsitckrw', '界面控件组触发时'),
            ('复合节点', 'mhty17iqeht0', '虚拟引脚'),
            ('结构体', 'mh3fmi0t99ns', '自定义变量变化时'),
            ('节点图变量', 'mhtshailzs7w', '覆写值'),
        ):
            with self.subTest(question=question):
                record, = search('7.2', question, limit=1)['documents']
                self.assertEqual(record['id'], document_id)
                self.assertEqual(record['content_scope'], 'rule_notes')
                self.assertEqual(record['source_version'], '7.1')
                self.assertTrue(record['inherited'])
                self.assertIn(detail, '\n'.join(record['notes']))

        for document_id in ('mhdbkf04v6y8', 'mh6rh59iil2i'):
            with self.subTest(index_only=document_id):
                record = show('7.2', document_id)
                self.assertEqual(record['content_scope'], 'index_only')
                self.assertNotIn('notes', record)
                self.assertIn('official_url', record['content_hint'])
                self.assertIn('未查到规则依据', record['content_hint'])
                self.assertTrue(record['official_url'])

        for question in (
            '怎么用',
            '定时器量子火星密码怎么用',
            '在千星奇域里我想问一下怎么打开火星传送门',
            '怎么加载本地PNG',
            '怎么调用 game.LoadAnyLocalPNG',
        ):
            with self.subTest(question=question):
                result = search('7.2', question)
                self.assertEqual(result['documents'], [])
                self.assertEqual(result['matches'], 0)
                self.assertIn('平台术语', result['retry_hint'])

    def test_document_search_counts_visible_text_instead_of_link_targets(self):
        attachment = '![配图](https://example.invalid/asset.png)'
        caption = '[PNG 图片](https://example.invalid/guide)'
        plain = '将样例保存为 PNG 图片。'
        documents = {
            'url': {'id': 'url', 'title': '附件', 'content': '参照图片。\n' + attachment},
            'visible': {
                'id': 'visible', 'title': '使用说明',
                'content': '\n'.join((attachment, caption, plain)),
            },
        }
        with (
            patch('platform_profiles.documents', return_value=documents),
            patch('platform_profiles._content', side_effect=lambda record, _: dict(record)),
        ):
            for query in ('PNG', 'ＰＮＧ', 'PNG 图片', '我想问一下怎么用 PNG 图片'):
                with self.subTest(query=query):
                    result = search('7.2', query)
                    self.assertEqual(result['matches'], 1)
                    selected, = result['documents']
                    self.assertEqual(selected['id'], 'visible')
                    self.assertEqual(selected['excerpts'], [caption, plain])

    def test_optional_local_original_is_digest_verified_and_never_required(self):
        raw = '本地全文包含独立测试短语。'.encode('utf-8')
        doc_id = 'fixture'
        original = {
            'id': doc_id, 'title': '样本', 'notes': ['索引说明'],
            'source_path': 'sources/fixture.md', 'source_sha256': sha(raw),
        }
        with (
            tempfile.TemporaryDirectory(prefix='miliastra docs ') as scratch,
            patch('platform_profiles.documents', return_value={doc_id: original}),
        ):
            root = Path(scratch)
            self.assertEqual(show('7.1', doc_id, source_root=root)['content_kind'], 'bundled_index')
            path = root / original['source_path']
            path.parent.mkdir()
            path.write_bytes(raw)
            self.assertEqual(search('7.1', '独立测试短语')['matches'], 0)
            local, = search('7.1', '独立测试短语', source_root=root)['documents']
            self.assertEqual(local['content_kind'], 'local_original')
            self.assertEqual(local['content_scope'], 'original')
            self.assertNotIn('content_hint', local)
            path.write_bytes(b'different')
            with self.assertRaisesRegex(ValueError, 'digest changed'):
                show('7.1', doc_id, source_root=root)
        changed, = difference('7.1', '7.2', 'mhnmcmipncrg')['documents']
        self.assertEqual(changed['status'], 'changed')
        self.assertEqual(changed['diff_scope'], 'available_content')
        self.assertNotEqual(changed['before']['source_sha256'], changed['after']['source_sha256'])

    def test_node_queries_share_only_bundled_definitions_within_each_scope(self):
        import node_contracts

        node_contracts._node_index.cache_clear()
        self.addCleanup(node_contracts._node_index.cache_clear)
        with patch.object(node_contracts, 'compiler_nodes', wraps=node_contracts.compiler_nodes) as parse:
            first = catalog('创建实体', 'server', 1)['nodes'][0]
            first['source']['path'] = ''
            first['inputs'].clear()
            catalog('定时器', 'all', 2)
            second = catalog('创建实体', 'server', 1)['nodes'][0]
            self.assertEqual([call.args for call in parse.call_args_list], [('server',), ('client',)])
        self.assertTrue(second['inputs'])
        self.assertEqual(second['source']['sha256'], sha((PLUGIN / second['source']['path']).read_bytes()))

    def test_chinese_node_questions_keep_the_selected_scope(self):
        for question, term, scope, expected in NODE_CASES:
            with self.subTest(question=question, scope=scope):
                result = catalog(term, scope)
                if expected:
                    self.assertEqual(
                        (result['nodes'][0]['name'], result['nodes'][0]['scope']), (term, scope)
                    )
                    self.assertTrue(result['nodes'][0]['implementation'])
                else:
                    self.assertEqual(result['matches'], 0)
                    self.assertIn('scope=all', result['hint'])
        self.assertEqual(catalog('目标ＧＵＩＤ', 'server'), catalog('目标GUID', 'server'))
        self.assertIn('创建实体', {row['call'] for row in catalog('目标ＧＵＩＤ', 'server')['nodes']})

    def test_compiler_calibration_and_document_provenance(self):
        compiler = catalog('打印字符串', 'server', 1)['nodes'][0]
        self.assertEqual(compiler['source']['source_kind'], 'bundled_graph_code_node_spec')
        self.assertEqual(
            compiler['source']['sha256'], sha((PLUGIN / compiler['implementation']).read_bytes())
        )
        self.assertIsNone(compiler['platform_version'])
        self.assertEqual((compiler['editor'], compiler['host']), ('not_checked', 'not_checked'))
        self.assertNotIn('port_evidence', compiler)

        create = catalog('创建实体', 'server', 1)['nodes'][0]
        ports = create['port_evidence']
        self.assertEqual(ports['source_version'], '7.1')
        self.assertEqual(ports['scope'], 'documented_value_ports')
        self.assertEqual(
            [port['name'] for port in ports['documented_inputs']], ['目标GUID', '单位标签索引列表']
        )
        self.assertEqual(ports['documented_outputs'], [])
        self.assertEqual(
            ports['contract']['sha256'], sha((PLUGIN / ports['contract']['path']).read_bytes())
        )
        self.assertEqual(
            create['inputs'][1:], [('目标GUID', 'GUID'), ('单位标签索引列表', '整数列表')]
        )
        self.assertIsNone(create['platform_version'])
        self.assertTrue(all(port[1] == '流程' for port in create['outputs']))
        documents71 = documents('7.1')
        document = documents71['mhw66orrrfkm']
        self.assertEqual(ports['source_sha256'], document['source_sha256'])
        self.assertGreater(ports['source_line'], 0)
        documents71[document['id']] = {**document, 'source_sha256': '0' * 64}
        with patch('platform_profiles.documents', return_value=documents71):
            with self.assertRaisesRegex(ValueError, 'port evidence differs'):
                catalog('创建实体', 'server', 1)
            self.assertEqual(catalog('打印字符串', 'server', 1)['nodes'][0]['name'], '打印字符串')

        for version in ('7.1', '7.2', '7.3'):
            with self.subTest(version=version):
                source = catalogue(version)['resources'][0]['source']
                document = show(version, 'mh4imrrhzdzi')
                for key in (
                    'source_kind',
                    'source_version',
                    'inherited',
                    'applicability',
                    'mirror_url',
                    'commit',
                ):
                    self.assertEqual(source.get(key), document.get(key))

    def test_documented_graph_nodes_distinguish_creation_removal_and_event_mounts(self):
        from graph_validation import check
        from node_build import metadata

        prefab = catalog('创建元件', 'server', 1)['nodes'][0]
        self.assertEqual(prefab['port_evidence']['documented_outputs'], [{'name': '创建后实体', 'type': '实体'}])
        self.assertIn('没有 GUID', prefab['description'])
        destroyed = catalog('实体销毁时', 'server', 1)['nodes'][0]
        self.assertEqual(destroyed['description'], destroyed['port_evidence']['usage'])
        self.assertIn('关卡实体', destroyed['description'])
        self.assertNotIn('普通实体', destroyed['description'])
        self.assertEqual((destroyed['port_evidence']['id'], destroyed['port_evidence']['source_line']),
                         ('mhn7ko01v3yw', 104))
        self.assertEqual(catalog('实体移除/销毁时', 'server', 1)['nodes'][0]['port_evidence']['documented_outputs'],
                         [{'name': '事件源GUID', 'type': 'GUID'}])

        source = (
            '"""\ngraph_id: official_ports\ngraph_name: OfficialPorts\ngraph_type: server\n"""\n'
            'class Demo:\n'
            '    def on_实体创建时(self, 事件源实体, 事件源GUID):\n'
            '        新实体 = 创建元件(self.game, 元件ID=1, 位置=(0.0, 0.0, 0.0))\n'
            '        移除实体(self.game, 目标实体=新实体)\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'demo.py'
            refs = metadata(path, source)['official_node_references']
            self.assertEqual({r['call'] for r in refs}, {'实体创建时', '创建元件', '移除实体'})
            self.assertTrue(all(r['official_url'].startswith('https://act.mihoyo.com/') for r in refs))
            path.write_text(source.replace('        移除实体(', '        错误结果 = 移除实体('), encoding='utf-8')
            failure = check(path)
            self.assertEqual(failure['status'], 'failed')
            diag, = failure['diagnostics']
            self.assertEqual(diag['code'], 'graph.no_value_output')
            self.assertEqual(diag['port_evidence']['source_version'], '7.1')

    def test_platform_73_records_and_declared_rules(self):
        from platform_profiles import check as check_platform, profile, selection

        index, lineage, docs, _ = selection('7.3')
        self.assertEqual(lineage, ['7.3', '7.2', '7.1'])
        for ident in ('mhsqkq95pkk2', 'mhb4giryqciu', 'mhbfkcr7jrp2', 'mhtz0294z98y'):
            self.assertEqual(docs[ident]['source_version'], '7.3')
            self.assertNotIn(ident, documents('7.2'))
        changed = {row['id']: row['status'] for row in difference('7.2', '7.3')['documents']}
        self.assertEqual(changed['mhsqkq95pkk2'], 'added')
        self.assertEqual(changed['mhn9vpia00qc'], 'changed')
        self.assertEqual(changed['mh74ae9fsg8i'], 'unchanged')
        self.assertIn('16', ' '.join(show('7.3', 'mhn9vpia00qc')['notes']))
        for query, ident in (('10000147', 10000147), ('安娜丝塔夏', 10000149)):
            (character,) = search_resources('7.3', query, 'character')['resources']
            self.assertEqual(character['id'], ident)
        self.assertEqual(search_resources('7.2', '10000147', 'character')['matches'], 0)
        self.assertEqual(knowledge.official_api_usage('7.3').keys(), knowledge.official_api_usage('7.2').keys())
        for name in ('取余运算', '余运算', '激活实体组件上的基础运动器'):
            node, = catalog(name, 'server', 1)['nodes']
            self.assertIn(name, node['aliases'])

        beyond = profile('7.3', 'beyond')['limits']
        self.assertEqual((beyond['level_players'], beyond['level_factions']), (16, 30))
        self.assertNotIn('level_players', profile('7.3', 'classic')['limits'])
        objects = [
            {'id': 'level', 'kind': 'level_capacity', 'players': 16, 'factions': 30,
             'spawn_points': 30, 'revive_points': None},
            {'id': 'text', 'kind': 'text_outline', 'control': 'popup', 'outline': True, 'characters': 2166},
            {'id': 'notice', 'kind': 'player_notification',
             'members': [{'name': 'score', 'type': 'int', 'list': False}]},
            {'id': 'mirror', 'kind': 'mirror_archive', 'enabled_templates': 1,
             'initializes_on_enter': True, 'published_change': 'additive'},
            {'id': 'photo', 'kind': 'photo_button', 'trigger': 'photo_close', 'cooldown_origin': 'photo_close'},
        ]
        spec = {'schema': 2, 'version': '7.3', 'mode': 'beyond', 'objects': objects}
        result = check_platform(spec)
        self.assertEqual({row['status'] for row in result['checks']}, {'passed', 'not_checked'})
        self.assertEqual([row['rule'] for row in result['checks'] if row['status'] == 'not_checked'],
                         ['player_notification.data_size'])
        self.assertIn('mhsqkq95pkk2', result['sources'])
        broken = [
            {**objects[0], 'players': 17},
            {**objects[1], 'characters': 2167},
            {**objects[2], 'members': [{'name': 'who', 'type': 'player_credential', 'list': False}]},
            {**objects[3], 'initializes_on_enter': False},
        ]
        failed = check_platform({**spec, 'objects': broken})
        self.assertEqual({row['rule'] for row in failed['checks'] if row['status'] == 'failed'},
                         {'level_capacity.players', 'text_outline.length',
                          'player_notification.member_types', 'mirror_archive.initialization'})
        self.assertTrue(all(row.get('message') for row in failed['checks'] if row['status'] == 'failed'))
        older = check_platform({**spec, 'version': '7.2', 'objects': objects[:4]})
        self.assertEqual({row['status'] for row in older['checks']}, {'not_checked'})
        classic = check_platform({**spec, 'mode': 'classic', 'objects': objects[:1]})
        self.assertEqual({row['status'] for row in classic['checks']}, {'not_checked'})

    def test_media_lookup_preserves_version_and_read_only_evidence(self):
        for query in ('10000002', ' １００００００２ '):
            with self.subTest(query=query):
                (character,) = search_resources('7.2', query)['resources']
                self.assertEqual((character['type'], character['id']), ('character', 10000002))
        self.assertEqual(search_resources('7.2', '1000000', 'character')['matches'], 0)

        sound = search_resources('7.2', '界面音效 按钮点击', 'sound', 'beyond', limit=1)[
            'resources'
        ][0]
        self.assertEqual(
            (sound['type'], sound['category'], sound['version']), ('sound', '界面音效', '7.1')
        )
        self.assertEqual(sound['applicability'], 'historical_observation')
        self.assertIsNone(sound['mode'])
        (latest,) = search_resources('7.2', '10019173', 'effect', 'beyond')['resources']
        self.assertEqual(search_resources('7.2', '１００１９１７３', 'effect', 'beyond')['resources'], [latest])
        self.assertEqual(latest['category'], '限时特效')
        self.assertEqual(latest['reported_duration_s'], 2.91)
        self.assertTrue(latest['name_truncated'])
        self.assertEqual(latest['source']['source_client_version'], '7.2.0')
        self.assertEqual(
            latest['source']['frame_sha256'],
            '277380216ac195602b4ec7f3a3f7863163d575c7550644d857d5f639ef574009',
        )
        self.assertEqual(
            latest['source']['sha256'], sha((PLUGIN / latest['source']['path']).read_bytes())
        )
        self.assertEqual((latest['native_write_evidence'], latest['host']), ('none', 'not_checked'))
        self.assertEqual(search_resources('7.1', '10019173', 'effect')['matches'], 0)
        with tempfile.TemporaryDirectory(prefix='miliastra resource observation ') as temporary:
            usage = Path(temporary) / 'uses.json'
            write_json(
                usage,
                {
                    'schema': 2,
                    'version': '7.2',
                    'mode': 'beyond',
                    'uses': [{'type': 'effect', 'id': latest['id'], 'accept_declared': True}],
                },
            )
            checked = check_resources(usage)
            self.assertEqual(checked['status'], 'failed')
            self.assertEqual(checked['errors'][0]['error'], 'resource absent')

    def test_lua_type_hints_remain_unverified(self):
        navigation = (
            'local focused = game.GetControllerFocus(); '
            'local mode, target = focused:GetControllerNavigation(Enum.ControllerNavigationDir.Left); '
            'target:SetVisible(true)'
        )
        report = analyze(navigation)
        self.assertEqual(
            (report['status'], report['derived_types']), ('not_checked', 'not_checked')
        )
        self.assertEqual(report['errors'], [])
        self.assertIn('unknown_receiver_type', {row['reason'] for row in report['unresolved']})
        self.assertTrue(any(call['return_basis'] == 'derived' for call in report['calls']))
        self.assertFalse(any(call['name'] == 'SetVisible' for call in report['calls']))

        advised = analyze('game.GetClientUIControl(1):SetVisible("false")')
        self.assertEqual((advised['status'], advised['errors']), ('not_checked', []))
        call = next(row for row in advised['calls'] if row['name'] == 'SetVisible')
        self.assertEqual(
            (call['parameter_basis'], call['parameter_enforced']), (['derived'], [False])
        )
        self.assertEqual(analyze('script:EnableUpdate("false")')['status'], 'failed')
        passed = analyze('game.GetClientUIControl(1):SetVisible(false)')
        self.assertEqual((passed['status'], passed['derived_types']), ('passed', 'not_checked'))

    def test_model_size_requires_measurement_bound_to_the_native_sample(self):
        with tempfile.TemporaryDirectory(prefix='qianxing dimensions ') as temporary:
            root = Path(temporary)
            sample, models, measurement, layout, uses = (
                root / name
                for name in (
                    'sample.gia',
                    'models.json',
                    'measurement.json',
                    'layout.json',
                    'uses.json',
                )
            )
            template, dimensions = 20001038, [2, 4, 8]
            witness = static_gia(
                [
                    {
                        'record_id': OBJECT_ID_START,
                        'template_id': template,
                        'name': 'Fixture',
                        'position_m': [0, 0, 0],
                        'rotation_deg': [0, 0, 0],
                        'scale': [1, 1, 1],
                    }
                ]
            )
            sample.write_bytes(witness)
            capture_catalogue(sample, models, '7.2', 'beyond')
            model_data = read_json(models)
            record = {'template_id': template, 'dimensions_m': dimensions}
            target = {'version': '7.2', 'mode': 'beyond', 'catalogues': [models.name]}
            write_json(
                layout,
                {
                    **target,
                    'schema': 1,
                    'objects': [
                        {
                            'key': 'sample',
                            'name': 'Fixture',
                            'template_id': template,
                            'position_m': [0, 0, 0],
                            'size_m': [6, 2, 12],
                        }
                    ],
                },
            )
            write_json(
                uses,
                {
                    **target,
                    'schema': 2,
                    'uses': [{'type': 'model', 'id': template, 'dimensions': dimensions}],
                },
            )

            valid = {
                'sample_sha256': sha(witness),
                'version': '7.2',
                'mode': 'beyond',
                'method': 'Synthetic fixture',
            }
            for provenance in (
                {},
                {**valid, 'sample_sha256': '0' * 64},
                {**valid, 'version': '7.1'},
                {**valid, 'mode': 'classic'},
                {**valid, 'method': ''},
                valid,
            ):
                with self.subTest(provenance=provenance):
                    measurement.write_text(json.dumps({**record, **provenance}), encoding='utf-8')
                    model_data['resources'][0].update(
                        dimensions=dimensions,
                        dimensions_source={
                            'path': measurement.name,
                            'sha256': sha(measurement.read_bytes()),
                        },
                    )
                    models.write_text(json.dumps(model_data), encoding='utf-8')
                    output = root / 'result'
                    if provenance != valid:
                        self.assertEqual(check_resources(uses)['status'], 'not_checked')
                        with self.assertRaisesRegex(ValueError, 'bound to the native sample'):
                            build_scene(layout, output)
                        self.assertFalse(output.exists())
                    else:
                        self.assertEqual(check_resources(uses)['status'], 'passed')
                        build_scene(layout, output)
                        (result,) = read_gia((output / 'scene.gia').read_bytes(), static_only=True)
                        self.assertEqual(result['scale'], [3, 0.5, 1.5])

    def test_mcp_matches_cli_and_routes_asset_questions(self):
        async def run(root):
            project = root / '素材 工程'
            outputs = root / '输出 目录'
            project.mkdir()
            outputs.mkdir()
            filename = '图标 样本.png'
            with Image.new('RGBA', (16, 16)) as image:
                draw = ImageDraw.Draw(image)
                draw.ellipse((1, 1, 14, 14), fill='#d03244')
                draw.rectangle((6, 4, 9, 11), fill='#ffffff')
                image.save(project / filename)

            server = StdioServerParameters(
                command=sys.executable,
                args=[
                    '-X',
                    'utf8',
                    '-B',
                    str(PLUGIN / 'scripts/qianxing.py'),
                    'mcp',
                    'serve',
                    '--project',
                    str(project),
                    '--output-root',
                    str(outputs),
                ],
            )
            async with Client(server) as client:
                result = await client.call_tool('api_lookup', {'symbol': 'OnLevelUpdate', 'version': '7.2'})
                self.assertFalse(result.is_error, result)
                self.assertEqual(result.structured_content['result'], cli('knowledge', 'api', 'OnLevelUpdate', '--version', '7.2'))
                for question in (COMBINED_QUESTION, 'ClientUIBaseControl:SetVisible(false)', 'game.LoadAnyLocalPNG'):
                    response = await client.call_tool('api_lookup', {'symbol': question})
                    self.assertFalse(response.is_error, response)
                    self.assertEqual(
                        response.structured_content['result'], cli('knowledge', 'api', question)
                    )
                missing_query = '无匹配内容的测试词zzz'
                for query in ('控件 可见性', '我想问一下怎么暂停定时器', 'ＳｅｔＶｉｓｉｂｌｅ', '存档', '预设按钮控件', missing_query):
                    response = await client.call_tool(
                        'docs_search', {'version': '7.2', 'query': query}
                    )
                    self.assertFalse(response.is_error, response)
                    docs = response.structured_content['result']['matches']
                    self.assertEqual(docs, cli('docs', 'search', query, '--version', '7.2'))
                    if query == '存档':
                        self.assertEqual(docs['documents'][0]['content_scope'], 'rule_notes')
                        self.assertIn('尾部元素', '\n'.join(docs['documents'][0]['notes']))
                    if query == '预设按钮控件':
                        self.assertEqual(docs['documents'][0]['content_scope'], 'index_only')
                        self.assertIn('未查到规则依据', docs['documents'][0]['content_hint'])
                    if query == missing_query:
                        self.assertEqual(docs['matches'], 0)
                        self.assertEqual(docs['documents'], [])
                        self.assertIn('平台术语', docs['retry_hint'])
                response = await client.call_tool(
                    'nodes_lookup', {'query': '创建实体', 'scope': 'server'}
                )
                self.assertFalse(response.is_error, response)
                self.assertEqual(
                    response.structured_content['result'],
                    cli('nodes', '创建实体', '--scope', 'server'),
                )
                response = await client.call_tool(
                    'resources_lookup', {'version': '7.2', 'query': '１００００００２',
                                         'mode': 'classic', 'resource_type': 'character'}
                )
                self.assertFalse(response.is_error, response)
                self.assertEqual(
                    response.structured_content['result'],
                    cli('resources', 'search', '１００００００２', '--version', '7.2',
                        '--mode', 'classic', '--type', 'character', '--limit', '20'),
                )

                for index, (question, options) in enumerate(ASSET_CASES):
                    with self.subTest(question=question):
                        if options is None:
                            unknown = await client.call_tool('api_lookup', {'symbol': question})
                            self.assertFalse(unknown.is_error, unknown)
                            result = unknown.structured_content['result']
                            self.assertEqual(
                                (result['status'], result['matches']), ('not_checked', [])
                            )
                            continue
                        reply = await client.call_tool(
                            'asset_preview',
                            {
                                'input': filename,
                                'output': f'预览 {index}',
                                **options,
                            },
                        )
                        self.assertFalse(reply.is_error, reply)
                        report = reply.structured_content['result']
                        self.assertGreater(len(report['candidates']), 1)
                        self.assertTrue(
                            all(type(row['controls']) is int for row in report['candidates'])
                        )
                        self.assertTrue(any(item.type == 'image' for item in reply.content))
                        if 'max_controls' in options:
                            self.assertTrue(
                                any(row['within_budget'] for row in report['candidates'])
                            )

        with tempfile.TemporaryDirectory(prefix='qianxing Chinese lookup ') as temporary:
            asyncio.run(asyncio.wait_for(run(Path(temporary)), timeout=90))


if __name__ == '__main__':
    unittest.main()
