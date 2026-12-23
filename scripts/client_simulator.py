"""simulate：客户端 Lua 启动检查、联合场景和重放用随包的 Lua 5.3.6 运行时；画面预览、试玩和复盘用 Studio。"""
from pathlib import Path
import argparse,hashlib,json,subprocess,sys


def check_startup(path, mapping=None, timeout=10):
 path=Path(path).resolve()
 raw=path.read_bytes()
 report={'schema':2,'layer':'lua_model','scope':'startup','source':str(path),
         'input_sha256':hashlib.sha256(raw).hexdigest(),'mapping':mapping,'logs':[],
         'checks':{'startup':{'status':'not_checked'}},'diagnostics':[],
         'editor':'not_checked','host':'not_checked'}
 bindings=None
 if path.suffix.lower()=='.gil':
  from level_authoring import inspect_bindings
  from joint_simulator import script_from_gil
  bindings=inspect_bindings(raw)
  names=[s['name'] for s in bindings['scripts']]
  if not names and not bindings['diagnostics'] and mapping is None:
   report.update(status='not_applicable',diagnostics=[{
    'code':'lua_no_scripts','message':'这份关卡没有内嵌的客户端 Lua，可直接用客户端 Lua 文件检查启动。',
    'source':str(path),
   }])
   report['checks']['startup']['status']='not_applicable'
   return report
  if mapping is None and len(names)==1:
   mapping=names[0]
  if names.count(mapping)!=1:
   report.update(status='failed',diagnostics=[{
    'code':'lua_mapping_required','message':'请按关卡内实际存在的脚本名称指定 mapping；可用名称见 available_mappings。',
    'source':str(path),'expected':mapping,'available_mappings':names,
   }])
   return report
  source,_=script_from_gil(raw,mapping,bindings=bindings)
 elif path.suffix.lower()=='.lua' and mapping is None:
  source=raw.decode('utf-8-sig')
 else:
  raise ValueError('启动检查接受 Lua 或 GIL 文件；只有 GIL 使用 mapping 选择内嵌脚本。')
 report['mapping']=mapping
 report['source_sha256']=hashlib.sha256(source.encode('utf-8')).hexdigest()
 from lua_host import LuaHost, LuaHostError
 templates={t['template_guid']:{'name':t['name'],'kind':t.get('kind','container')} for t in (bindings or {}).get('templates',[])}
 try:
  with LuaHost(source,mapping=mapping or 'main.lua',templates=templates,timeout=timeout) as host:
   startup=host.state()
 except LuaHostError as exc:
  # The two lines of the generated template table come before the author's first line.
  shift=2 if source.startswith('-- qianxing-template-alias:') else 0
  message=str(exc)
  if shift:
   import re
   message=re.sub(r'(\w+:)(\d+):',lambda m:f'{m.group(1)}{max(1,int(m.group(2))-shift)}:',message)
  diagnostic={'code':'lua_model_failed','message':message,'phase':'startup'}
  if exc.line is not None:diagnostic['line']=max(1,exc.line-shift)
  report.update(status='failed',diagnostics=[{**diagnostic,'source':str(path),'mapping':mapping}])
 else:
  report.update(status='passed',logs=startup['logs'],live_controls=startup['live_controls'])
 report['checks']['startup']['status']=report['status']
 return report


def main(argv=None):
 args=list(sys.argv[1:] if argv is None else argv)
 parser=argparse.ArgumentParser(prog='qianxing.py simulate',description='试：客户端 Lua 启动检查、联合场景、画面预览、鼠标试玩和复盘')
 sub=parser.add_subparsers(dest='operation',required=True)
 check=sub.add_parser('check',help='按模拟的启动流程运行单个脚本')
 check.add_argument('input');check.add_argument('--mapping');check.add_argument('--timeout',type=float,default=10)
 joint=sub.add_parser('run',help='检查 schema 2 的客户端和原生节点图场景')
 joint.add_argument('input');joint.add_argument('--out');joint.add_argument('--timeout',type=float,default=10)
 replay=sub.add_parser('replay',help='按失败报告里的场景和输入原样重跑')
 replay.add_argument('input');replay.add_argument('--out');replay.add_argument('--timeout',type=float,default=10)
 preview=sub.add_parser('preview',help='渲染超限模式场景，可带断言')
 preview.add_argument('input');preview.add_argument('--out',required=True);preview.add_argument('--backend')
 play=sub.add_parser('play',help='打开单人界面软件试玩窗口，用鼠标操作实际挂载的 Lua')
 play.add_argument('input',help='界面预览配置的 JSON 路径')
 play.add_argument('--level',help='配置使用 @level 时，指定本轮生成的最终 GIL')
 play.add_argument('--record',metavar='DIR',help='从启动开始记录，保存到新的目录')
 review=sub.add_parser('review',help='在指定版本按原坐标、原时间步重放桌面试玩记录')
 review.add_argument('input',help='本次要运行的界面预览配置')
 review.add_argument('--recording',required=True,help='已保存的 recording.json')
 review.add_argument('--out',required=True,help='新的复盘目录')
 review.add_argument('--level',help='配置使用 @level 时指定最终 GIL')
 review.add_argument('--compare',action='store_true',help='明确对照其他版本。需要相同画布')
 parsed=parser.parse_args(args)
 path=Path(parsed.input).resolve()
 try:
  if parsed.operation=='check':
   result=check_startup(path,parsed.mapping,parsed.timeout)
  elif parsed.operation=='play':
   from beyond_backend import run as run_beyond
   result=run_beyond(path,None,None,preview=True,interactive=True,final_gil=parsed.level,record=parsed.record)
  elif parsed.operation=='review':
   from beyond_backend import run as run_beyond
   result=run_beyond(path,None,parsed.out,preview=True,final_gil=parsed.level,
                     recording=parsed.recording,compare=parsed.compare)
  elif parsed.operation=='preview':
   from beyond_backend import run as run_beyond
   result=run_beyond(path,parsed.backend,parsed.out,preview=True)
  else:
   from joint_simulator import run as run_joint, load_scenario, SimulationFailure
   if parsed.out and Path(parsed.out).exists():
    raise ValueError('Output exists; use a new report path')
   try:
    spec,base,inputs=load_scenario(path,replay=parsed.operation=='replay')
    result=run_joint(spec,base,parsed.timeout,expected_inputs=inputs)
   except SimulationFailure as exc:
    result=exc.detail
   if parsed.out:
    with Path(parsed.out).open('x',encoding='utf-8') as stream:
     json.dump(result,stream,ensure_ascii=False,indent=2)
 except (ValueError,OSError,TypeError,KeyError,ImportError,subprocess.SubprocessError) as exc:
  result={'status':'failed','checks':{},'diagnostics':[
   {'code':'simulation_input_or_runtime','message':str(exc),'source':str(path)}
  ]}
 print(json.dumps(result,ensure_ascii=False,indent=2))
 return 0 if result['status'] in ('passed','closed') else 2


if __name__=='__main__':
 raise SystemExit(main())
