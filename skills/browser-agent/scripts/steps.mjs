// Serialized as one Playwright CLI run-code batch. Keep self-contained and data-only.
export async function execute(page, plan) {
  const out = [];
  let step = 0,
    operation = '',
    attempted = false;
  const ms = plan.timeout ?? 8000;
  const shorten = (s, n) => (s.length <= n ? s : s.slice(0, n) + '…');
  function locate(root, match) {
    if (match.role) return root.getByRole(match.role, { name: match.name, exact: true });
    if (match.label) return root.getByLabel(match.label, { exact: true });
    if (match.text) return root.getByText(match.text, { exact: true });
    if (match.placeholder) return root.getByPlaceholder(match.placeholder, { exact: true });
    if (match.testId) return root.getByTestId(match.testId);
    return root.locator(match.css);
  }
  const find = (m) => locate(m.frame ? page.frameLocator(m.frame) : page, m);
  function summary() {
    return {
      step,
      operation,
      origin: /^https?:\/\//.test(page.url())
        ? page.url().split('/').slice(0, 3).join('/').split(/[?#]/)[0]
        : 'non-web',
    };
  }
  async function expect(check) {
    if (check.url) {
      await page.waitForURL((u) => u.href === check.url, { timeout: ms, waitUntil: 'commit' });
    } else {
      await find(check).waitFor({ state: check.hidden ? 'hidden' : 'visible', timeout: ms });
    }
  }
  function failure(error) {
    const reason = String(error?.message || error);
    if (reason.includes('strict mode violation')) return 'ambiguous_locator';
    if (/Timeout|timed out/i.test(reason)) return 'timeout';
    if (/closed|disconnect|target crashed/i.test(reason)) return 'connection_lost';
    if (/net::|Navigation/i.test(reason)) return 'navigation_failed';
    return 'action_failed';
  }
  try {
    page.setDefaultTimeout(ms);
    for (const s of plan.steps) {
      step++;
      operation = s.op;
      attempted = false;
      const el = s.at ? find(s.at) : null;
      let result = {};
      if (plan.origin && s.op !== 'goto' && !page.url().startsWith(plan.origin + '/'))
        return { ok: false, ...summary(), reason: 'origin_changed', results: out };
      switch (s.op) {
        case 'goto': {
          const r = await page.goto(s.url, { waitUntil: 'domcontentloaded', timeout: ms });
          if (r && r.status() >= 400)
            return { ok: false, ...summary(), reason: 'http_' + r.status(), results: out };
          if (s.expect) await expect(s.expect);
          result.status = r?.status();
          break;
        }
        case 'snap': {
          const view = el ?? page.locator('body');
          const snapshot = await view.ariaSnapshot({ timeout: ms, depth: s.depth ?? 5 });
          const limit = s.limit ?? 1800;
          // Do not return form input values in the default observation.
          const safe = snapshot.replace(
            /^(\s*- (?:textbox|searchbox|combobox|spinbutton).*?): .+$/gm,
            '$1: [hidden]',
          );
          result.view = shorten(safe, limit);
          result.truncated = safe.length > limit;
          break;
        }
        case 'read': {
          const value = await el.innerText({ timeout: ms });
          result.value = shorten(value, s.limit ?? 1000);
          break;
        }
        case 'wait':
          await expect(s.expect);
          break;
        case 'shot': {
          await (el ?? page).screenshot({
            path: plan.shot,
            timeout: ms,
            mask: [page.locator('input,textarea,[contenteditable=true]')],
          });
          result.file = plan.shot;
          break;
        }
        case 'fill': {
          await el.waitFor({ state: 'visible', timeout: ms });
          if (
            await el.evaluate((e) =>
              e.matches(
                'input[type=password],input[type=file],[autocomplete^=cc-],[autocomplete*=password],[autocomplete=one-time-code]',
              ),
            )
          )
            return { ok: false, ...summary(), reason: 'manual_input_required', results: out };
          attempted = true;
          await el.fill(s.value, { timeout: ms });
          if ((await el.inputValue({ timeout: ms })) !== s.value) throw Error('value mismatch');
          if (s.expect) await expect(s.expect);
          break;
        }
        case 'select': {
          attempted = true;
          await el.selectOption({ label: s.value }, { timeout: ms });
          if ((await el.locator('option:checked').innerText({ timeout: ms })).trim() !== s.value)
            throw Error('value mismatch');
          if (s.expect) await expect(s.expect);
          break;
        }
        case 'click':
        case 'check': {
          await el.waitFor({ state: 'visible', timeout: ms });
          const info = await el.evaluate(
            (e) => {
              const b = e.closest('button,a,input,[role=button]') || e;
              return [
                b.getAttribute('aria-label'),
                b.getAttribute('title'),
                b.innerText,
                b.matches('input[type=submit],input[type=button]') ? b.value : '',
              ]
                .filter(Boolean)
                .join(' ')
                .trim();
            },
            undefined,
            { timeout: ms },
          );
          const risky =
            /付款|支付|购买|买入|下单|订购|续费|充值|转账|删除|销毁|移除|清空|重置|注销|发布|发送|授权|提交订单|确认订单|订阅|部署|开通|确认提交|\b(pay|buy|purchase|checkout|place order|delete|remove|destroy|transfer|deploy|subscribe|send|publish|authorize|reset)\b/i.test(
              info,
            );
          if (
            (risky || s.sensitive) &&
            (s.approvedLabel !== info || !info || !plan.origin || plan.steps.length !== 1)
          )
            return {
              ok: false,
              ...summary(),
              reason: 'confirmation_required',
              label: shorten(info, 120),
              results: out,
            };
          // A previously satisfied check cannot prove the change happened.
          if (
            s.op === 'click' &&
            (s.expect.url
              ? page.url() === s.expect.url
              : (await find(s.expect).isVisible()) !== Boolean(s.expect.hidden))
          )
            return { ok: false, ...summary(), reason: 'postcondition_already_true', results: out };
          if (!page.url().startsWith(plan.origin + '/'))
            return { ok: false, ...summary(), reason: 'origin_changed', results: out };
          attempted = true;
          if (s.op === 'check') {
            await el.setChecked(s.checked, { timeout: ms });
            if ((await el.isChecked({ timeout: ms })) !== s.checked) throw Error('checkbox mismatch');
          } else await el.click({ timeout: ms });
          if (s.expect) await expect(s.expect);
          break;
        }
      }
      out.push({ step, op: s.op, ok: true, ...result });
    }
    return { ok: true, ...summary(), results: out };
  } catch (error) {
    return { ok: false, ...summary(), reason: failure(error), uncertain: attempted, results: out };
  }
}
