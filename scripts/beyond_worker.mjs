import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {dirname,join} from 'node:path';

function checkLuaExecution(studio) {
 const current = studio.playGet();
 const errors = [];
 if (!current.running) return {status: 'not_checked', mount_error: null, errors};

 // Logs are per player, while the session also exposes the first mount error.
 try {
  for (let player = 1; player <= current.playerCount; player++) {
   const snapshot = player === current.viewPlayerIndex ? current : studio.playSetView(player);
   for (const log of snapshot.logs) {
    if (log.level === 'lua-error') errors.push({message: log.text, player_index: player, time: log.time});
   }
  }
 } finally {
  if (current.playerCount > 1) studio.playSetView(current.viewPlayerIndex, {observe: false});
 }
 if (current.mountError && !errors.some(error => error.message === current.mountError)) {
  errors.unshift({message: current.mountError});
 }
 return {status: errors.length ? 'failed' : 'passed', mount_error: current.mountError, errors};
}

function checkStartup(studio, controls, diagnostics) {
 // Use a clean session. The normal case can hide or destroy controls before its final assertion.
 const names=new Map(Object.keys(controls).map(name=>[name,0]));
 function visit(node) {
  if (names.has(node.name)) names.set(node.name,names.get(node.name)+1);
  for(const child of node.children||[]) visit(child);
 }
 try {
  const snap=studio.playStart({inspect:true});
  if(snap.mountError) throw Error(snap.mountError);
  snap.tree.forEach(visit);
 } catch(error) {
  diagnostics.push({code:'startup_failed',message:error.message});
  return {status:'failed',controls:[],error:error.message};
 } finally {studio.playStop();}
 const rows=Array.from(names,([name,count])=>({name,...controls[name],count,
  status:count===1?'observed':count?'ambiguous':'missing'}));
 const failures=rows.filter(row=>row.status!=='observed');
 for (const row of failures) diagnostics.push({code:'startup_control',...row,
  message:row.instance+'.'+row.role+' 的启动控件 '+row.name+(row.count?' 重名':' 缺失')});
 return {status:failures.length?'failed':'passed',controls:rows};
}

function describeFailure(result) {
 if (result.kind!=='lua') return result;
 const match=result.message.match(/MW\.ACTION\.1\t([^\t]+)\t([^\t]+)\t([1-9]\d*)\t(b[01])\t(b[01]|missing|invalid)/);
 if (!match) return result;
 const [,path,action,occurrence,decision,observed]=match;
 const actual=observed==='b1'?true:observed==='b0'?false:null;
 const reason=observed==='missing'?'未观察到':actual===null?'报告重复或格式有误':'与预期不符';
 return {...result,kind:'decision',expected:decision==='b1',actual,message:path+'.'+action+' 第 '+occurrence+' 次判定'+reason};
}

function failureAt(result, spec) {
 const failure=describeFailure(result);
 if (failure.kind!=='control') return failure;
 // The replay runner stops at the first failure. Its short result can omit
 // the expected value. Only attach a source assertion if it is unambiguous.
 const rows=spec.asserts.filter(a=>a.kind==='control' && (a.at??0)===failure.at);
 if (rows.length!==1) return failure;
 const [a]=rows;
 return {...failure,target:a.name??a.id,field:a.field,expected:a.equals};
}

// Compare the actual drawing. A .text value on a covered or clipped widget is insufficient.
// Keep its original box, background and alignment and blank just one line for each probe.
function checkDrawing(snap, checks, render, image) {
 for (const check of checks) {
  const matches = snap.paint.filter(p => p.name === check.name);
  const source = {target:check.name,frame:snap.frame,time:snap.time};
  if (matches.length !== 1) {
   return {...source,code:'beyond_render_target',message:'Render target missing or ambiguous: '+check.name,
           expected:1,actual:matches.length};
  }
  const item=matches[0];
  for (const [field,expected] of Object.entries(check)) {
   if (field==='name') continue;
   const failure=(actual,reason) => ({...source,code:'beyond_render_assertion_failed',field,expected,actual,
    message:'Render assertion failed: '+check.name+'.'+field+(reason?' — '+reason:'')});
   if (field!=='visible_text') {
    if (item[field]!==expected) return failure(item[field]??null);
    continue;
   }
   const layout=item.textLayout;
   if (item.text!==expected) return failure(item.text??null,'文字不符');
   if (item.kind!=='textbox' || !layout || layout.richLines || !layout.lines?.length) {
    return failure(null,'无法确认可见行，请使用普通文本控件');
   }
   const lines=layout.lines;
   if (layout.fits!==true || layout.visibleLineCount<lines.length ||
       lines.join('').replace(/\s/g,'')!==expected.replace(/\s/g,'')) {
    return failure(lines.slice(0,layout.visibleLineCount),'文字没有完整排下');
   }
   for (const [i,line] of lines.entries()) {
    if (!line.trim()) continue;
    const blank={...item,textLayout:{...layout,lines:lines.map((s,j)=>j===i?'':s)}};
    const without=render(snap.paint.map(p=>p===item?blank:p), snap.canvasWidth,snap.canvasHeight,
                         {background:'transparent'});
    if (Buffer.compare(image.data,without.data)===0) {
     return failure({line:i+1,drawn:false},'第 '+(i+1)+' 行没有改变最终画面，检查遮挡、透明度和位置');
    }
   }
  }
 }
 return null;
}

function runRegressions(studio, cases, diagnostics) {
 const rows=[];
 for (const [id, spec] of Object.entries(cases)) {
  // playRunCase starts a new session. No input, timer or Lua state crosses case boundaries.
  const row={id,name:spec.name||id,status:'failed',executed:0,expected:spec.asserts.length};
  try {
   const {render_checks:paintChecks,...test}=spec;
   const result=studio.playRunCase(test);
   const lua=checkLuaExecution(studio);
   const checks=result.results;
   row.executed=checks.length;
   const index=checks.findIndex(r=>!r.ok);
   if (index>=0) {
    const failure=failureAt(checks[index],test);
    row.failure={index:index+1,at:failure.at,kind:failure.kind,target:failure.target,field:failure.field,message:failure.message,
     expected:failure.expected,actual:failure.actual};
   } else if (lua.status!=='passed') {
    row.failure={message:lua.errors[0]?.message||'无法核对 Lua 执行状态'};
   } else if (!result.passed || row.executed!==row.expected || !row.executed) {
    row.failure={message:'未完整执行用例中的全部断言'};
   } else if (paintChecks) {
    const snap=studio.playGet({inspect:true,paint:true});
    const drawn=drawCase(snap.paint,snap.canvasWidth,snap.canvasHeight,{background:'transparent'});
    const problem=checkDrawing(snap,paintChecks,drawCase,drawn);
    row.render_assertions={status:problem?'failed':'passed',expected:paintChecks.length};
    if (problem) row.failure={kind:'render',at:snap.time,...problem};
    else row.status='passed';
   } else row.status='passed';
  } catch(error) {
   row.failure={message:error.message};
  } finally {studio.playStop();}
  if(row.failure) diagnostics?.push({code:'regression_failed',case:id,...row.failure,
   message:'回归用例 '+id+' 未通过。'+(row.failure.message||'请核对期望值和实际值。')});
  rows.push(row);
 }
 return {status:rows.every(r=>r.status==='passed')?'passed':'failed',cases:rows};
}

const job=JSON.parse(readFileSync(process.argv[2],'utf8'));
const studioEntry = job.entry
 ? pathToFileURL(job.entry)
 : new URL('../vendor/beyond/studio/index.js', import.meta.url);
const {createStudio}=await import(studioEntry.href);
const directory=dirname(process.argv[3]);
const drawCase=Object.values(job.regressions||{}).some(test=>test.render_checks)
 ? (await import(new URL('./host-png.js', studioEntry))).renderPaintPng : null;
if(job.gil){
 const {importGia}=await import(new URL('./gia/codec.js', studioEntry));
 const imported=importGia(Buffer.from(job.gil.envelope,'base64'));
 if(imported.warnings.length!==1) throw Error('Unexpected conversion warnings: '+imported.warnings.join('; '));
 job.project=imported.project;
 job.project.canvasId=job.gil.canvas;
 job.project.meta.assetType='server-control-template';
 job.project.meta.sourceFormat='gil-subtree';
 const byGuid=new Map();
 function visit(node){if(node.guid)byGuid.set(node.guid,node);for(const child of node.children||[])visit(child)}
 visit(job.project.root);
 if(job.gil.guids.length!==byGuid.size || job.gil.guids.some(g=>!byGuid.has(g)))throw Error('Converted GUID inventory differs');
 for(const script of job.scripts){script.controlId=byGuid.get(script.control_guid).id;script.controlAsset='server-control-template';delete script.control_guid}
 if (job.gil.templates_envelope) {
  const templates = importGia(Buffer.from(job.gil.templates_envelope, 'base64'));
  const client = templates.project;
  const indices = new Set(client.root.children.map(node => node.guid));
  const expected = Object.values(job.gil.template_indices);
  if (templates.warnings.length !== 1 || indices.size !== expected.length || expected.some(guid => !indices.has(guid))) {
   throw Error('动态模板的 GUID 与关卡绑定不一致。');
  }
  client.canvasId = job.gil.canvas;
  job.project = {format: 'qxqy-simulator-save', version: 4, activeAssetType: 'server-control-template',
   assets: {server: job.project, client}};
 }
 writeFileSync(join(directory,'converted-project.json'),JSON.stringify(job.project,null,2));
}
const studio=createStudio(job.project);
try {
 for(const script of job.scripts) studio.patch({op:'addScript',...script});
 if (process.argv[4] === '--regressions') {
  writeFileSync(process.argv[3],JSON.stringify(runRegressions(studio,job.regressions)),{flag:'wx'});
 } else if (job.recording) {
  const {replaySession} = await import('./playtest_session.mjs');
  const {renderPaintPng} = await import(new URL('./host-png.js', studioEntry));
  replaySession(studio, renderPaintPng, process.argv[3], job.recording, job.observedControls, job.traceActions);
 } else if (process.argv[4] === '--play') {
  const {playFrames} = await import('./preview_player.mjs');
  const {renderPaintPng} = await import(new URL('./host-png.js', studioEntry));
  await playFrames(studio, renderPaintPng, process.argv[3], job.observedControls, job.traceActions);
 } else {
 const diagnostics=[];
 const startup=job.startupControls?checkStartup(studio,job.startupControls,diagnostics):null;
 const regressions=job.regressions?runRegressions(studio,job.regressions,diagnostics):null;
 let result;
 try {
  result=studio.playRunCase(job.case);
 } catch(error) {
  result={passed:false,results:[]};
  diagnostics.push({code:'beyond_execution_failed',message:error.message});
 }
 const failedIndex=result.results.findIndex(row=>!row.ok);
 if(failedIndex>=0){
  const first=failureAt(result.results[failedIndex],job.case);
  diagnostics.push({code:'beyond_assertion_failed',message:first.message||'Beyond case assertion failed',
   assertion_index:failedIndex+1,kind:first.kind,time:result.failedAt,frame:result.frame,
   target:first.target,field:first.field,expected:first.expected,actual:first.actual});
 }
 const assertions={status:failedIndex>=0?'failed':result.results.length?'passed':'not_checked',
  executed:result.results.length};
 let lua = {status: 'not_checked', mount_error: null, errors: []};
 try {
  lua = checkLuaExecution(studio);
  if (lua.status === 'passed' && !result.snapshot) lua.status = 'not_checked';
 } catch (error) {
  diagnostics.push({code: 'beyond_lua_check_failed', message: error.message});
 }
 if (lua.status === 'failed') {
  diagnostics.push({
   code: 'beyond_lua_error',
   message: lua.errors[0].message,
   error_count: lua.errors.length,
  });
 }
 let rendering='not_checked';
 let previewGenerated=false;
 if(job.render){
  try {
   const {renderPaintPng}=await import(new URL('./host-png.js', studioEntry));
   const snap=studio.playGet({inspect:true,paint:true});
   const rendered=renderPaintPng(snap.paint,snap.canvasWidth,snap.canvasHeight,{background:'transparent'});
   writeFileSync(join(directory,'preview.png'),rendered.data);
   previewGenerated=true;
   if(result.passed && job.render_checks.length){
    const problem=checkDrawing(snap,job.render_checks,renderPaintPng,rendered);
    rendering=problem?'failed':'passed';
    if (problem) diagnostics.push(problem);
   }
   writeFileSync(join(directory,'render.json'),JSON.stringify({
    layer:'software_preview',checks:job.render_checks,status:rendering,
    width:rendered.width,height:rendered.height,paint:snap.paint,tree:snap.tree
   },null,2));
   result.logs=snap.logs||result.snapshot?.logs||[];
  } catch(error) {
   rendering='failed';
   diagnostics.push({code:'beyond_render_failed',message:error.message});
  }
 }
 result.passed=result.passed && diagnostics.length===0;
 result.diagnostics=diagnostics;
 result.checks={assertions,lua,render_assertions:{status:rendering},preview:{generated:previewGenerated}};
 if(regressions) result.checks.regressions=regressions;
 if(startup) result.checks.startup=startup;
 result.logs??=result.snapshot?.logs||[];
 writeFileSync(process.argv[3],JSON.stringify(result),{flag:'wx'});
 }
} finally {studio.playStop();}
