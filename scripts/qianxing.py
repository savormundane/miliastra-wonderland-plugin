"""千星奇域插件命令行：按做、改、查、试分组，各命令转给对应模块。"""
from pathlib import Path
import argparse,json,subprocess,sys
from importlib import import_module
from authoring_io import missing_input
from capability_index import TASK_ENTRYPOINTS, route

DELEGATED = {
    'assets': 'miliastra.assets.pipeline',
    'graph': 'graph_validation',
    'workflow': 'qianxing_workflow',
    'level': 'level_authoring',
    'simulate': 'client_simulator',
    'native': 'miliastra.native.core',
    'storage': 'miliastra.storage',
    'client': 'miliastra.client.assembly',
    'experiment': 'experiments',
    'verify': 'delivery_verify',
    'docs': 'platform_profiles',
    'platform': 'platform_profiles',
    'project': 'project_index',
    'logs': 'log_diagnostics',
    'ids': 'id_registry',
    'ui': 'miliastra.native.ui',
    'resources': 'resource_catalogue',
    'mcp': 'miliastra.mcp.bridge',
    'knowledge': 'knowledge',
    'diagnose': 'project_diagnosis',
    'scene': 'scene_authoring',
    'game': 'game_update',
}

# One overview for people and agents: what to run for making, changing, looking up and checking.
GROUPS = [
    ('做：生成关卡、模型、逻辑和界面', [
        ('produce', '制作：交给它游戏描述、制作配置或读回、更新任务，出完整交付'),
        ('game', '游戏描述：build 出整关，read 读回已有关卡，update 把改动写回，play 自动试玩'),
        ('scene', '场景：布局、白盒元件建模、像素画和网页预览'),
        ('build', '编译 Graph Code 节点图'),
        ('level', '绑定客户端脚本、导出脚本'),
        ('assets', '素材：预览、生成、拟合和导入'),
        ('client', '客户端 Lua 组装和检查'),
        ('storage', '存档结构'),
    ]),
    ('改：改已有关卡', [
        ('native', '原生改动：查看、对比、生成计划、写入'),
        ('ui', '原生界面布局的检查和更新'),
    ]),
    ('查：节点、接口、资料和关卡内容', [
        ('nodes', '按名字或用途查节点'),
        ('api', '查客户端宿主接口'),
        ('docs', '查平台文档'),
        ('knowledge', '查固定版本的接口和文档来源'),
        ('resources', '查资源和官方物件目录'),
        ('inspect', '查关卡：结构、对象和变量、场景、客户端绑定一次读出'),
        ('project', '查关卡对象之间的引用，列出界面组件'),
        ('ids', '查已登记的 ID'),
        ('plan', '按任务类型给出步骤'),
        ('workflow', '选择开发流程'),
        ('platform', '查看平台配置'),
        ('capabilities', '列出能力和验证情况'),
        ('doctor', '检查安装'),
    ]),
    ('试：检查和试玩', [
        ('graph', '编译前检查节点图源码'),
        ('simulate', '客户端 Lua 启动检查、按步骤运行的联合场景、画面预览、鼠标试玩和复盘'),
        ('verify', '校验交付目录'),
        ('diagnose', '只读检查'),
        ('logs', '诊断运行日志'),
        ('experiment', '运行和对照实验'),
    ]),
    ('其他', [
        ('mcp', '运行本地 MCP 服务，或直接调用一次固定操作'),
    ]),
]
SUMMARY = {name: text for _, rows in GROUPS for name, text in rows}


def overview():
    lines = ['用法：python scripts/qianxing.py 命令 ...（命令后加 -h 看参数）', '']
    for title, rows in GROUPS:
        lines.append(title)
        lines.extend(f'  {name:<13}{text}' for name, text in rows)
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def command_parser():
    p=argparse.ArgumentParser(description='千星奇域插件命令行');sub=p.add_subparsers(dest='command',required=True)
    plan=sub.add_parser('plan');plan.add_argument('--kind',choices=TASK_ENTRYPOINTS,default='game');plan.add_argument('--interface',choices=['lua','html','native','none'],default='lua');plan.add_argument('--multiplayer',action='store_true');plan.add_argument('--format',choices=['gia','gil','both','source'],default='gil')
    plan.add_argument('--task-mode',choices=['feature','fix','ui','assets','delivery'])
    plan.add_argument('--target-domain', choices=['editor','graph','client','gil','assets'], help='共享诊断的对象范围')
    find=sub.add_parser('nodes');find.add_argument('query',nargs='?',default='');find.add_argument('--scope',choices=['all','client','server'],default='all');find.add_argument('--limit',type=int,default=20)
    view=sub.add_parser('inspect');view.add_argument('input');view.add_argument('--out');view.add_argument('--terrain-id',type=int,help='另读这块地形的栅格')
    make=sub.add_parser('build');make.add_argument('spec',help='节点图 .py，或多图构建配置 JSON；只出 GIA，写进 GIL 用 produce 的 graphs 阶段');make.add_argument('--out',required=True)
    production=sub.add_parser('produce');production.add_argument('spec');production.add_argument('--out',required=True)
    search=sub.add_parser('api');search.add_argument('query');search.add_argument('--limit',type=int,default=20)
    production.add_argument('--next',action='store_true',dest='next_output')
    production.add_argument('--summary',action='store_true')
    view.add_argument('--collection',action='store_true')
    view.add_argument('--raw',action='store_true',help='只列头部、顶层字段和尾部，主解析器读不了的文件也能看')
    for name in DELEGATED:
        sub.add_parser(name, help=SUMMARY[name])
    doctor_parser=sub.add_parser('doctor');doctor_parser.add_argument('--compare',metavar='PLUGIN_ROOT')
    doctor_parser.add_argument('--trial', metavar='WORK_DIR', help='在指定临时目录里制作月亮棋，按位置下两局并检查成品，完成后清理')
    capability=sub.add_parser('capabilities');capability.add_argument('--evidence')
    capability.add_argument(
        '--tests-root', type=Path, metavar='TEST_DIR',
        help='核对 --evidence 用的开发测试目录',
    )
    capability.add_argument('--platform');capability.add_argument('--mode',choices=['classic','beyond'])
    return p, sub.choices


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8')
    p, _ = command_parser()
    if not argv or argv in (['-h'], ['--help']):
        print(overview(), end='')
        return 0
    try:
        if argv and argv[0] in DELEGATED:
            module = DELEGATED[argv[0]]
            value = import_module(module).main(argv[1:])
            if isinstance(value, dict):
                print(json.dumps(value, ensure_ascii=False, indent=2))
                return 1 if argv[:2] == ['game', 'play'] and value.get('status') == 'failed' else 0
            return value
        a=p.parse_args(argv)
        if a.command in ('doctor','capabilities'):
            from capabilities import doctor,capabilities
            value = doctor(a.compare) if a.command == 'doctor' else capabilities(
                a.evidence, tests_root=a.tests_root, platform=a.platform, mode=a.mode,
            )
            if a.command == 'doctor' and a.trial:
                from game_draft import trial
                from miliastra.mcp.workspace import directory
                value['trial'] = trial(directory(a.trial))
        elif a.command=='produce':
            from production_core import produce,produce_summary
            value=produce(a.spec,a.out,a.next_output)
            if a.summary:value=produce_summary(value)
        elif a.command=='api':
            from knowledge import search_api_text
            value=search_api_text(a.query,a.limit)
        elif a.command=='plan':value=route(a.kind,a.interface,a.multiplayer,a.format,a.task_mode,a.target_domain)
        elif a.command=='nodes':
            from node_contracts import catalog
            value=catalog(a.query,a.scope,a.limit)
        elif a.command=='build':
            from node_build import build
            value=build(a.spec,a.out,gia_only=True)
        else:
            from level_report import report as inspect_file
            path=Path(a.input)
            paths=sorted(path.glob('*.gil'))+sorted(path.glob('*.gia')) if path.is_dir() else [path]
            try:
                if a.raw:
                    from level_inventory import raw_layout
                    reports=[{'file':str(p.resolve()),'raw':raw_layout(p.read_bytes())} for p in paths]
                else:
                    reports=[inspect_file(p, a.terrain_id) for p in paths]
            except FileNotFoundError as exc:
                raise missing_input(exc.filename or path, str(exc)) from exc
            value={'schema':'miliastra-inspect/v2','files':reports} if path.is_dir() or a.collection else {'schema':'miliastra-inspect/v2',**reports[0]}
            if a.out:
                with Path(a.out).open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
        print(json.dumps(value,ensure_ascii=False,indent=2));return 2 if a.command=='doctor' and value['status']=='failed' else 0
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,ImportError,subprocess.SubprocessError) as exc:
        detail={}
        if hasattr(exc,'production_evidence'):detail['evidence']=exc.production_evidence
        if hasattr(exc,'diagnostics'):detail['diagnostics']=exc.diagnostics
        print(json.dumps({'error':str(exc),**detail},ensure_ascii=False) if detail else str(exc),file=sys.stderr)
        return 2
if __name__=='__main__':raise SystemExit(main())
