// Play one screen of client controls and scripts in the plugin's runtime: an autotest case, its regressions and
// the startup check. Writes what happened as JSON; the plugin draws pictures from the paint lists it holds.
import { readFileSync, writeFileSync } from 'node:fs';
import { Session } from './miliastra/client/runtime/session.mjs';

const WASM = readFileSync(new URL('./miliastra/client/runtime/lua/lua.wasm', import.meta.url));
export const session = job => new Session({ wasm: WASM, project: job.project, scripts: job.scripts });

function luaErrors(play) {
  const snap = play.snapshot();
  const errors = snap.logs.filter(log => log.level === 'lua-error').map(log => ({ message: log.text, time: log.time }));
  if (snap.mountError && !errors.some(e => e.message === snap.mountError)) errors.unshift({ message: snap.mountError });
  return { status: errors.length ? 'failed' : 'passed', mount_error: snap.mountError, errors };
}

async function startup(play, controls, diagnostics) {
  // A clean start: the case may hide or destroy controls before its last check.
  const names = new Map(Object.keys(controls).map(name => [name, 0]));
  try {
    const snap = await play.start();
    if (snap.mountError) throw Error(snap.mountError);
    const visit = node => { if (names.has(node.name)) names.set(node.name, names.get(node.name) + 1); (node.children || []).forEach(visit); };
    snap.tree.forEach(visit);
  } catch (error) {
    diagnostics.push({ code: 'startup_failed', message: error.message });
    return { status: 'failed', controls: [], error: error.message };
  }
  const rows = Array.from(names, ([name, count]) => ({ name, ...controls[name], count, status: count === 1 ? 'observed' : count ? 'ambiguous' : 'missing' }));
  for (const row of rows.filter(r => r.status !== 'observed')) diagnostics.push({ code: 'startup_control', ...row,
    message: row.instance + '.' + row.role + ' 的启动控件 ' + row.name + (row.count ? ' 重名' : ' 缺失') });
  return { status: rows.every(r => r.status === 'observed') ? 'passed' : 'failed', controls: rows };
}

function decision(result) {
  if (result.kind !== 'lua') return result;
  const match = result.message.match(/MW\.ACTION\.1\t([^\t]+)\t([^\t]+)\t([1-9]\d*)\t(b[01])\t(b[01]|missing|invalid)/);
  if (!match) return result;
  const [, path, action, occurrence, wanted, observed] = match;
  const actual = observed === 'b1' ? true : observed === 'b0' ? false : null;
  const reason = observed === 'missing' ? '未观察到' : actual === null ? '报告重复或格式有误' : '与预期不符';
  return { ...result, kind: 'decision', expected: wanted === 'b1', actual, message: path + '.' + action + ' 第 ' + occurrence + ' 次判定' + reason };
}

function failureAt(result, spec) {
  const failure = decision(result);
  if (failure.kind !== 'control') return failure;
  const rows = spec.asserts.filter(a => a.kind === 'control' && (a.at ?? 0) === failure.at);
  if (rows.length !== 1) return failure;
  return { ...failure, target: rows[0].name ?? rows[0].id, field: rows[0].field, expected: rows[0].equals };
}

async function regressions(play, cases, diagnostics) {
  const rows = [];
  for (const [id, spec] of Object.entries(cases)) {
    // Each case starts a new session: no input, timer or Lua state crosses cases.
    const row = { id, name: spec.name || id, status: 'failed', executed: 0, expected: spec.asserts.length };
    try {
      const { render_checks: drawn, ...test } = spec;
      const result = await play.runCase(test);
      const lua = luaErrors(play);
      row.executed = result.results.length;
      const index = result.results.findIndex(r => !r.ok);
      if (index >= 0) {
        const f = failureAt(result.results[index], test);
        row.failure = { index: index + 1, at: f.at, kind: f.kind, target: f.target, field: f.field, message: f.message, expected: f.expected, actual: f.actual };
      } else if (lua.status !== 'passed') row.failure = { message: lua.errors[0]?.message || '无法核对 Lua 执行状态' };
      else if (!result.passed || row.executed !== row.expected || !row.executed) row.failure = { message: '未完整执行用例中的全部断言' };
      else if (drawn) { row.status = 'drawing'; row.render_checks = drawn; row.snapshot = play.snapshot({ paint: true }); }
      else row.status = 'passed';
    } catch (error) {
      row.failure = { message: error.message };
    }
    if (row.failure) diagnostics?.push({ code: 'regression_failed', case: id, ...row.failure, message: '回归用例 ' + id + ' 未通过。' + (row.failure.message || '请核对期望值和实际值。') });
    rows.push(row);
  }
  return { status: rows.every(r => r.status === 'passed' || r.status === 'drawing') ? 'passed' : 'failed', cases: rows };
}

export async function run(job) {
  const play = session(job), diagnostics = [];
  const started = job.startupControls ? await startup(play, job.startupControls, diagnostics) : null;
  const regressed = job.regressions ? await regressions(play, job.regressions, diagnostics) : null;
  let result;
  try {
    result = await play.runCase(job.case);
  } catch (error) {
    result = { passed: false, results: [] };
    diagnostics.push({ code: 'execution_failed', message: error.message });
  }
  const failed = result.results.findIndex(row => !row.ok);
  if (failed >= 0) {
    const first = failureAt(result.results[failed], job.case);
    diagnostics.push({ code: 'assertion_failed', message: first.message || '用例断言未通过', assertion_index: failed + 1, kind: first.kind,
      time: result.failedAt, frame: result.frame, target: first.target, field: first.field, expected: first.expected, actual: first.actual });
  }
  let lua = { status: 'not_checked', mount_error: null, errors: [] };
  if (play.rt) {
    lua = luaErrors(play);
    if (lua.status === 'failed') diagnostics.push({ code: 'lua_error', message: lua.errors[0].message, error_count: lua.errors.length });
  }
  const snap = play.rt ? play.snapshot({ paint: true, inspect: true }) : null;
  return {
    passed: result.passed && diagnostics.length === 0, failedAt: result.failedAt ?? null, frame: result.frame ?? 0, results: result.results,
    diagnostics, logs: snap?.logs || [],
    checks: { assertions: { status: failed >= 0 ? 'failed' : result.results.length ? 'passed' : 'not_checked', executed: result.results.length }, lua,
      ...(regressed ? { regressions: regressed } : {}), ...(started ? { startup: started } : {}) },
    snapshot: snap,
  };
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, '/').split('/').pop())) {
  const job = JSON.parse(readFileSync(process.argv[2], 'utf8'));
  if (process.argv[4] === '--play') {
    const { playFrames } = await import('./preview_player.mjs');
    await playFrames(session(job), job.observedControls, job.traceActions);
  } else if (process.argv[4] === '--regressions') {
    writeFileSync(process.argv[3], JSON.stringify(await regressions(session(job), job.regressions || {})), { flag: 'wx' });
  } else if (job.recording) {
    const { replaySession } = await import('./playtest_session.mjs');
    await replaySession(session(job), process.argv[3], job.recording, job.observedControls, job.traceActions);
  } else {
    writeFileSync(process.argv[3], JSON.stringify(await run(job)), { flag: 'wx' });
  }
}
