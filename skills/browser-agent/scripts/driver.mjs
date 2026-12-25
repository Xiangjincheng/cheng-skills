import fs from 'node:fs';
import path from 'node:path';
import { homedir } from 'node:os';
import { randomUUID } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { createRequire } from 'node:module';
import { execute } from './steps.mjs';

const base = process.env.BROWSER_AGENT_HOME,
  tools = process.env.BA_RUNTIME;
const cli = path.join(tools, 'node_modules/.bin/playwright-cli');
const [command, ...argumentsList] = process.argv.slice(2);
const options = {};
function requireThat(ok, message) {
  if (!ok) throw Object.assign(new Error(message), { safe: true });
}
function parseOptions() {
  for (const opt of argumentsList) {
    const match = /^--(session|target|port-file)=(.+)$/.exec(opt);
    if (match) options[match[1]] = match[2];
    else if (opt === '--headed') options.headed = true;
    else requireThat(false, 'invalid_option');
  }
  const allowed = {
    start: ['session', 'headed'],
    stop: ['session'],
    status: ['session'],
    run: ['session', 'target', 'port-file'],
    tabs: ['port-file'],
  };
  requireThat(
    Object.hasOwn(allowed, command) && Object.keys(options).every((k) => allowed[command].includes(k)),
    'usage: setup | start [--headed] | status | stop | run [--session=name or --target=id] | tabs',
  );
  if (options['port-file'])
    requireThat(command === 'tabs' || options.target, 'port_file_requires_attachment');
  if (options.target)
    requireThat(!options.session && /^[0-9a-f]{32}$/i.test(options.target), 'exact_target_id_required');
  requireThat(/^[a-z][a-z0-9-]{0,23}$/.test(options.session ?? 'default'), 'invalid_session');
}
const plain = (o) => o && typeof o === 'object' && !Array.isArray(o);
const str = (s) => typeof s === 'string' && s.length > 0 && s.length <= 2000;
const writeOps = new Set(['click', 'fill', 'select', 'check']);
function web(u) {
  let parsed;
  try {
    parsed = new URL(u);
  } catch {}
  requireThat(
    str(u) &&
      parsed &&
      ['http:', 'https:'].includes(parsed.protocol) &&
      !parsed.username &&
      !parsed.password,
    'invalid_http_url',
  );
  return parsed;
}
function locator(m) {
  requireThat(
    plain(m) &&
      ['role', 'text', 'label', 'placeholder', 'testId', 'css'].filter((k) => str(m[k])).length === 1,
    'one_locator_required',
  );
  requireThat(
    Object.keys(m).every((k) =>
      ['role', 'name', 'text', 'css', 'frame', 'testId', 'label', 'placeholder', 'hidden'].includes(k),
    ),
    'invalid_locator_key',
  );
  if (m.name !== undefined) requireThat(str(m.role) && str(m.name), 'name_needs_role');
  if (m.frame !== undefined) requireThat(str(m.frame), 'bad_frame');
}
function validate(p) {
  requireThat(
    plain(p) && Array.isArray(p.steps) && p.steps.length >= 1 && p.steps.length <= 30,
    'expected_1_to_30_steps',
  );
  requireThat(!('shot' in p) && !('approvedLabel' in p), 'unexpected_field');
  if (p.timeout !== undefined)
    requireThat(
      Number.isInteger(p.timeout) && p.timeout >= 250 && p.timeout <= 45000,
      'timeout_out_of_range',
    );
  requireThat(
    Object.keys(p).every((k) => ['steps', 'timeout', 'origin', 'id', 'resume'].includes(k)),
    'unknown_plan_key',
  );
  if (p.resume !== undefined)
    requireThat(
      !options.target &&
        p.origin &&
        web(p.resume).origin === p.origin &&
        !p.steps.some((s) => writeOps.has(s?.op)) &&
        !p.steps.some((s) => s?.op === 'goto'),
      'resume_read_only_same_origin',
    );
  if (p.origin) requireThat(web(p.origin).origin === p.origin, 'origin_must_be_exact');
  let views = 0,
    shots = 0;
  for (const s of p.steps) {
    requireThat(
      plain(s) && ['goto', 'read', 'snap', 'shot', 'wait', ...writeOps].includes(s.op),
      'unknown_step',
    );
    requireThat(
      Object.keys(s).every((k) =>
        [
          'op',
          'url',
          'value',
          'at',
          'expect',
          'checked',
          'sensitive',
          'approvedLabel',
          'limit',
          'depth',
        ].includes(k),
      ),
      'unknown_step_key',
    );
    if (s.sensitive !== undefined)
      requireThat(
        ['click', 'check'].includes(s.op) && typeof s.sensitive === 'boolean',
        'invalid_sensitive_step',
      );
    if (s.op === 'goto') {
      const u = web(s.url);
      requireThat(!options.target && (!p.origin || p.origin === u.origin), 'navigation_not_allowed');
    }
    if (s.at !== undefined || writeOps.has(s.op) || s.op === 'read') locator(s.at);
    if (s.op === 'fill' || s.op === 'select')
      requireThat(typeof s.value === 'string' && s.value.length <= 8000, 'expected_string_value');
    if (s.op === 'check') requireThat(typeof s.checked === 'boolean', 'expected_checked_boolean');
    if (s.op === 'shot') shots++;
    if (s.op === 'snap' || s.op === 'read') views++;
    if (s.limit !== undefined)
      requireThat(Number.isInteger(s.limit) && s.limit >= 1 && s.limit <= 5000, 'invalid_limit');
    if (s.depth !== undefined)
      requireThat(Number.isInteger(s.depth) && s.depth >= 1 && s.depth <= 12, 'invalid_depth');
    if (s.expect !== undefined || ['click', 'wait'].includes(s.op)) {
      requireThat(plain(s.expect), 'expected_postcondition');
      if (s.expect.url) {
        web(s.expect.url);
        requireThat(Object.keys(s.expect).length === 1, 'expect_url_only');
      } else locator(s.expect);
      if (s.expect.hidden !== undefined)
        requireThat(typeof s.expect.hidden === 'boolean', 'invalid_hidden');
    }
    if (s.approvedLabel !== undefined)
      requireThat(str(s.approvedLabel) && s.sensitive === true, 'approval_needs_sensitive_true');
  }
  requireThat(views <= 4 && shots <= 1, 'too_many_observations');
  if (p.steps.some((s) => writeOps.has(s.op))) {
    requireThat(str(p.id) && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$/.test(p.id), 'write_needs_unique_id');
    requireThat(str(p.origin), 'write_needs_origin');
  }
  if (options.target) requireThat(str(p.origin), 'attachment_needs_origin');
}
let dir, name;
async function pw(...args) {
  const env = {
    ...process.env,
    XDG_CACHE_HOME: path.join(base, 'cache'),
    XDG_CONFIG_HOME: path.join(base, 'config'),
  };
  for (const k of Object.keys(env)) if (k.startsWith('PLAYWRIGHT_')) delete env[k];
  // Never echo raw browser output or full invocation on failure.
  try {
    const r = await promisify(execFile)(cli, ['-s=' + name, '--raw', ...args], {
      cwd: dir,
      timeout: 150000,
      maxBuffer: 1048576,
      env,
    });
    return r.stdout.trim();
  } catch (e) {
    const msg = (e.stdout + e.stderr).trim();
    if (
      msg.startsWith("Browser '" + name + "' is not open.") ||
      msg.startsWith("The browser '" + name + "' is not open,")
    )
      return null;
    requireThat(false, 'cli_error_verify_browser_state');
  }
}
function mode() {
  try {
    return fs.readFileSync(path.join(dir, 'mode'), 'utf8').trim();
  } catch {
    return 'background';
  }
}
async function start(headed) {
  const args = [
    'open',
    '--browser=chrome',
    '--idle-timeout=3600000',
    '--profile=' + path.join(dir, 'profile'),
  ];
  if (headed) args.push('--headed');
  const r = await pw(...args);
  requireThat(r && /opened with pid/.test(r), 'launch_failed_check_chrome_display_or_profile');
  fs.writeFileSync(path.join(dir, 'mode'), headed ? 'visible' : 'background');
}
async function batch(plan) {
  const temp = path.join(dir, 'step-' + randomUUID() + '.js');
  try {
    fs.writeFileSync(
      temp,
      'async page => (' + execute.toString() + ')(page,' + JSON.stringify(plan) + ')',
      { flag: 'wx', mode: 0o600 },
    );
    const call = async () => pw('run-code', '--filename=' + temp);
    let raw = await call(),
      restored = false;
    if (raw === null) {
      if (plan.steps[0].op !== 'goto' && !plan.resume)
        return { ok: false, reason: 'session_closed_reopen_at_known_url', uncertain: false };
      // Only retry when the CLI explicitly says no browser accepted this batch.
      await start(false);
      restored = true;
      if (plan.resume) {
        const safePlan = { ...plan, steps: [{ op: 'goto', url: plan.resume }, ...plan.steps] };
        fs.writeFileSync(
          temp,
          'async page => (' + execute.toString() + ')(page,' + JSON.stringify(safePlan) + ')',
        );
      }
      raw = await call();
    }
    let result;
    try {
      result = JSON.parse(raw);
    } catch {}
    requireThat(typeof result?.ok === 'boolean', 'no_result_check_page_before_retry');
    return { ...result, restored };
  } finally {
    fs.rmSync(temp, { force: true });
  }
}
async function attached(plan) {
  // Read only the explicitly selected Chrome endpoint. Never scan ports or other profiles.
  const portFile =
    options['port-file'] ?? path.join(homedir(), '.config/google-chrome/DevToolsActivePort');
  requireThat(
    path.isAbsolute(portFile) && path.basename(portFile) === 'DevToolsActivePort',
    'invalid_endpoint_path',
  );
  const st = fs.lstatSync(portFile, { throwIfNoEntry: false });
  requireThat(
    st?.isFile() && st.uid === process.getuid() && st.size < 1024,
    'check_chrome_remote_debugging',
  );
  const [port, endpoint] = fs.readFileSync(portFile, 'utf8').trim().split(/\r?\n/);
  requireThat(
    /^[1-9]\d{0,4}$/.test(port) && +port < 65536 && /^\/devtools\/browser\/[a-f0-9-]+$/i.test(endpoint),
    'invalid_debug_endpoint',
  );
  const { chromium } = createRequire(path.join(tools, 'package.json'))('playwright');
  let browser;
  try {
    browser = await chromium.connectOverCDP('ws://127.0.0.1:' + port + endpoint, {
      timeout: 45000,
      noDefaults: true,
    });
    const cdp = await browser.newBrowserCDPSession();
    const tabs = (await cdp.send('Target.getTargets')).targetInfos.filter(
      (t) => t.type === 'page' && /^https?:\/\//.test(t.url),
    );
    if (command === 'tabs') {
      return {
        ok: true,
        tabs: tabs
          .slice(0, 150)
          .map((t) => ({ id: t.targetId, origin: new URL(t.url).origin, title: t.title.slice(0, 75) })),
        total: tabs.length,
      };
    }
    const target = tabs.find((t) => t.targetId.toUpperCase() === options.target.toUpperCase());
    requireThat(
      target && new URL(target.url).origin === plan.origin,
      'target_missing_or_origin_changed',
    );
    for (const context of browser.contexts()) {
      for (const p of context.pages()) {
        if (!p.url().startsWith(plan.origin + '/')) continue;
        const link = await context.newCDPSession(p);
        const info = await link.send('Target.getTargetInfo');
        await link.detach();
        if (info.targetInfo.targetId === target.targetId) return await execute(p, plan);
      }
    }
    requireThat(false, 'target_not_found');
  } catch (e) {
    if (e.safe) throw e;
    requireThat(false, 'cdp_disconnected_check_permission_and_target');
  } finally {
    if (browser) await browser.close().catch(() => {});
  }
}
async function main() {
  parseOptions();
  name = 'ba-' + (options.session ?? 'default');
  dir = path.join(base, options.target || command === 'tabs' ? 'attachment' : name);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  if (command === 'tabs') return attached();
  if (command === 'stop') {
    await pw('close');
    return { ok: true, session: name, closed: true };
  }
  if (command === 'start' || command === 'status') {
    const list = await pw('list');
    const line = list?.split('- ' + name + ':')[1]?.trimStart();
    const active = Boolean(line?.startsWith('- status: open'));
    if (command === 'status') return { ok: true, session: name, active, mode: mode() };
    const desired = options.headed ? 'visible' : 'background';
    if (active) requireThat(mode() === desired, 'stop_session_before_changing_mode');
    else await start(Boolean(options.headed));
    return { ok: true, session: name, mode: desired, alreadyOpen: active };
  }
  let plan;
  try {
    plan = JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch {
    requireThat(false, 'expected_json_on_stdin');
  }
  validate(plan);
  const write = plan.steps.some((s) => writeOps.has(s.op));
  const records = path.join(dir, 'journal');
  fs.mkdirSync(records, { recursive: true, mode: 0o700 });
  const key = write ? path.join(records, plan.id + '.json') : null;
  if (key) {
    requireThat(!fs.existsSync(key), 'duplicate_id_check_previous_result');
    fs.writeFileSync(key, JSON.stringify({ status: 'started', at: new Date().toISOString() }), {
      flag: 'wx',
      mode: 0o600,
    });
  }
  if (plan.steps.some((s) => s.op === 'shot'))
    plan.shot = path.join(dir, 'view-' + randomUUID() + '.png');
  let result;
  try {
    result = options.target ? await attached(plan) : await batch(plan);
  } catch (e) {
    result = { ok: false, reason: e.safe ? e.message : 'runtime_error', uncertain: write };
  }
  if (key) {
    const completed = result.results?.some((r) => writeOps.has(r.op));
    if (!result.ok && !completed && !result.uncertain) fs.unlinkSync(key);
    else
      fs.writeFileSync(
        key,
        JSON.stringify({
          status: result.ok ? 'done' : 'review',
          step: result.step,
          at: new Date().toISOString(),
        }),
      );
  }
  if (!result.ok) {
    fs.writeFileSync(
      path.join(dir, 'last-error.json'),
      JSON.stringify({
        at: new Date().toISOString(),
        step: result.step,
        operation: result.operation,
        reason: result.reason,
        uncertain: result.uncertain,
      }),
      { mode: 0o600 },
    );
  }
  return result;
}
try {
  const r = await main();
  console.log(JSON.stringify(r));
  if (!r.ok) process.exitCode = 1;
} catch (e) {
  console.log(
    JSON.stringify({
      ok: false,
      reason: e.safe ? e.message : 'check_local_runtime_and_session',
      replay: false,
    }),
  );
  process.exitCode = 1;
}
