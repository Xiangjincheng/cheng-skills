// Local-only fixture. No personal browser profile or real site is used.
import { mkdtempSync, rmSync, existsSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { setTimeout as pause } from 'node:timers/promises';
import assert from 'node:assert/strict';

const root = mkdtempSync(join(tmpdir(), 'browser-agent-test-'));
const wrapper = fileURLToPath(new URL('browser.sh', import.meta.url));
const env = { ...process.env, BROWSER_AGENT_HOME: join(root, 'store') };
const html =
  '<!doctype html><meta charset=utf-8><title>Test</title>' +
  '<p id="ready"></p><button disabled>Next</button><main></main>' +
  '<button onclick="this.innerText=\'Gone\'">Delete</button><button onclick="document.querySelector(\'#count\').innerText++">Count</button>' +
  '<p id="count">0</p><label>Password<input type="password"></label>' +
  '<iframe srcdoc="<button onclick=&quot;this.innerText=\'Done\'&quot;>Inside</button>"></iframe>' +
  '<script>document.querySelector("#ready").innerText=localStorage.getItem("memo")||"new";' +
  'setTimeout(()=>document.querySelector("button").outerHTML=\x60<button onclick="formFields()">Next</button>\x60,450);' +
  'function formFields(){document.querySelector("main").innerHTML=\x60<label>Memo<input></label><select aria-label="Region"><option>A</option><option>B</option></select><label>Enabled<input type=checkbox></label><button onclick="save()">Save</button><p id="msg"></p>\x60}' +
  'function save(){localStorage.setItem("memo",document.querySelector("main input").value);setTimeout(()=>document.querySelector("#msg").innerText="Saved",120)}<\/script>';
const server = createServer((req, res) => {
  res.setHeader('Content-Type', 'text/html;charset=utf-8');
  res.end(html);
});
server.listen(0, '127.0.0.1');
await once(server, 'listening');
const origin = 'http://127.0.0.1:' + server.address().port;
const url = origin + '/';
async function call(args, data) {
  const child = spawn('bash', [wrapper, ...args], {
    env,
    cwd: root,
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  let output = '';
  child.stdout.on('data', (c) => (output += c));
  child.stdin.end(data ? JSON.stringify(data) : '');
  const [exit] = await once(child, 'close');
  if (args[0] === 'setup') {
    assert.equal(exit, 0);
    return;
  }
  const value = JSON.parse(output);
  assert.equal(value.ok, exit === 0);
  return value;
}
const run = (steps, extra = {}) => call(['run'], { origin, steps, ...extra });
const click = (name, text) => ({ op: 'click', at: { role: 'button', name }, expect: { text } });
let external;
try {
  await call(['setup']);
  const plan = [
    { op: 'goto', url },
    { ...click('Next', 'Memo'), expect: { label: 'Memo' } },
    { op: 'fill', at: { label: 'Memo' }, value: 'sample-note' },
    { op: 'select', at: { label: 'Region' }, value: 'B' },
    { op: 'check', at: { label: 'Enabled' }, checked: true },
    click('Save', 'Saved'),
    { op: 'click', at: { frame: 'iframe', text: 'Inside' }, expect: { frame: 'iframe', text: 'Done' } },
    { op: 'snap', at: { role: 'main' }, limit: 350 },
    { op: 'shot', at: { role: 'main' } },
  ];
  const result = await run(plan, { id: 'first' });
  assert.equal(result.ok, true, JSON.stringify(result));
  assert(!result.results[7].view.includes('sample-note'));
  assert(result.results[7].view.includes('Saved'));
  const image = result.results[8].file;
  assert.equal(statSync(image).size > 200, true);
  assert.equal(statSync(image).mode & 0o077, 0);
  assert.equal((await run(plan, { id: 'first' })).reason, 'duplicate_id_check_previous_result');
  console.log('OK: dynamic form, iframe, scoped snapshot, private screenshot');
  assert.equal((await run([click('Delete', 'Gone')], { id: 'risk' })).reason, 'confirmation_required');
  assert.equal(
    (await run([{ op: 'fill', at: { label: 'Password' }, value: 'dummy' }], { id: 'pw' })).reason,
    'manual_input_required',
  );
  assert.equal(
    (await run([{ op: 'click', at: { role: 'button' }, expect: { text: 'No' } }], { id: 'amb' }))
      .reason,
    'ambiguous_locator',
  );
  assert.equal(
    (await run([click('Count', 'Saved')], { id: 'stale' })).reason,
    'postcondition_already_true',
  );
  const timeout = () => run([click('Count', 'not-present')], { id: 'counter', timeout: 850 });
  assert.equal((await timeout()).uncertain, true);
  assert.equal((await timeout()).reason, 'duplicate_id_check_previous_result');
  assert.equal((await run([{ op: 'read', at: { css: '#count' } }])).results[0].value, '1');
  console.log('OK: confirmation, password, ambiguity, stale result, timeout without replay');
  assert.equal((await call(['stop'])).ok, true);
  const reopened = await run([{ op: 'read', at: { css: '#ready' } }], { resume: url });
  assert(reopened.restored && reopened.results.at(-1).value === 'sample-note');
  console.log('OK: session restart and local storage');
  const profile = join(root, 'fixture-chrome'),
    portFile = join(profile, 'DevToolsActivePort');
  external = spawn(
    'google-chrome',
    [
      '--headless',
      '--no-first-run',
      '--disable-background-networking',
      '--remote-debugging-port=0',
      '--remote-debugging-address=127.0.0.1',
      '--user-data-dir=' + profile,
      url,
    ],
    { stdio: 'ignore', env },
  );
  for (let i = 0; i < 60 && !existsSync(portFile); i++) await pause(100);
  assert(existsSync(portFile));
  const endpoint = '--port-file=' + portFile;
  let target;
  for (let i = 0; i < 8 && !target; i++) {
    await pause(150);
    const state = await call(['tabs', endpoint]);
    target = state.tabs?.find((t) => t.origin === origin);
  }
  assert(target);
  const readAttached = (other) =>
    call(['run', endpoint, '--target=' + target.id], {
      origin: other,
      steps: [{ op: 'read', at: { css: '#ready' } }],
    });
  assert.equal((await readAttached(origin)).results[0].value, 'new');
  assert.equal((await readAttached('https://example.org')).reason, 'target_missing_or_origin_changed');
  assert.equal(external.exitCode, null);
  console.log('OK: CDP selected tab, origin protection and disconnect');
} finally {
  if (external && external.exitCode === null && external.signalCode === null) {
    const closed = once(external, 'close');
    external.kill('SIGTERM');
    await closed;
  }
  await call(['stop']).catch(() => {});
  server.closeAllConnections();
  server.close();
  rmSync(root, { recursive: true, force: true, maxRetries: 4, retryDelay: 250 });
}
