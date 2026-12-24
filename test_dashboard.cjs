'use strict';
// Exercise the controller without a desktop display.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const html = fs.readFileSync('index.html', 'utf8');
const appJs = fs.readFileSync('app.js', 'utf8');
const styleCss = fs.readFileSync('style.css', 'utf8');

// Static security & accessibility assertions on HTML/CSS/JS assets.
const cspMatch = html.match(/http-equiv="Content-Security-Policy"\s+content="([^"]+)"/);
assert(cspMatch, 'Missing Content-Security-Policy meta tag');
assert(!cspMatch[1].includes('unsafe-inline'), 'CSP must not permit unsafe-inline');
assert(cspMatch[1].includes("default-src 'none'"), 'CSP must include default-src none');
assert(html.includes('class="skip-link"'), 'Missing skip link');
assert(html.includes('name="viewport"'), 'Missing responsive viewport meta tag');
assert(styleCss.includes(':focus-visible'), 'Missing focus-visible accessibility styles');
for (const sink of ['innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(']) {
  assert(!appJs.includes(sink), `Forbidden DOM/JS sink present in app.js: ${sink}`);
}

const calls = [];
const noop = () => {};
const ctx = new Proxy(
  { createLinearGradient: () => ({ addColorStop: noop }) },
  { get: (o, k) => o[k] || noop },
);

class Element {
  children = [];
  attrs = {};
  style = { setProperty: noop };
  classList = { toggle: noop };
  clientWidth = 400;
  clientHeight = 100;
  value = '';
  textContent = '';
  hidden = false;
  open = false;
  constructor(tag) { this.tag = tag; }
  append(...kids) { this.children.push(...kids); }
  get childElementCount() { return this.children.length; }
  get lastChild() { return this.children.at(-1); }
  replaceChildren(...kids) { this.children = kids; }
  querySelector(tag) {
    return this.children.find(n => n.tag === tag) || this.children[0]?.querySelector(tag);
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  getContext() { return ctx; }
  close() { this.open = false; }
  showModal() { this.open = true; }
  click() { if (this.onclick) this.onclick(); }
}

const ids = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m => [m[1], new Element()]));
ids.period.value = '60';
const groups = {};
for (const [q, n] of Object.entries({ 'article > canvas': 4, section: 4, 'nav button': 4, th: 6, tbody: 1 })) {
  groups[q] = Array.from({ length: n }, () => new Element());
}

const document = {
  getElementById: id => ids[id],
  createElement: t => new Element(t),
  querySelectorAll: q => groups[q] || [],
  querySelector: q => (groups[q] || [])[0],
  createDocumentFragment: () => new Element('fragment'),
  documentElement: new Element('html'),
};

const sandbox = {
  document,
  devicePixelRatio: 1,
  getComputedStyle: () => ({ getPropertyValue: () => '#66ccff' }),
  window: {
    webkit: { messageHandlers: { pulse: { postMessage: s => calls.push(JSON.parse(s)) } } },
  },
};

vm.runInNewContext(appJs, sandbox);
const d = JSON.parse(fs.readFileSync(0, 'utf8'));

assert.equal(calls[0].action, 'connect');
assert.equal(calls[0].host, '');

sandbox.update(d);
assert.equal(ids.host.textContent, d.host);
assert.equal(ids.cores.childElementCount, d.cores.length);
assert.equal(calls.at(-1).action, 'ready');

// Pause freezes UI updates and resume restores latest sample.
ids.pause.click();
assert.equal(ids.pause.getAttribute('aria-pressed'), 'true');
sandbox.update({ ...d, host: 'changed' });
assert.equal(ids.host.textContent, d.host);
ids.pause.click();
assert.equal(ids.pause.getAttribute('aria-pressed'), 'false');
assert.equal(ids.host.textContent, 'changed');

// Processes filtering, sorting, and confirmation flow.
const tabs = groups['nav button'];
tabs[1].click();
ids.search.value = 'absent-check-xyz';
ids.search.oninput();
assert.equal(ids.count.textContent, '0 processes');
ids.search.value = '';
ids.search.oninput();

const headers = groups.th;
headers[0].click();
assert.equal(headers[0].getAttribute('aria-sort'), 'ascending');
headers[0].onkeydown({ key: ' ', preventDefault: noop });
assert.equal(headers[0].getAttribute('aria-sort'), 'descending');

const rows = () => groups.tbody[0].lastChild.children;
const action = rows().find(r => r.lastChild.lastChild);
assert(action, 'Expected at least one local process with End action');
action.lastChild.lastChild.click();
assert(ids.confirm.open);
ids.back.click();
assert(!ids.confirm.open);

// Trigger terminate confirmation sends end signal payload.
const countBeforeEnd = calls.length;
action.lastChild.lastChild.click();
ids.end.click();
assert.equal(calls.length, countBeforeEnd + 1);
assert.equal(calls.at(-1).action, 'end');
assert.equal(calls.at(-1).force, false);

// XSS payloads render purely as textContent without spawning child nodes inside table cells.
const xss = '<img src=x onerror="alert(1)">';
sandbox.update({
  ...d,
  host: xss,
  procs: [[4242, xss, 'ray', 1.2, 4096, 123.0]],
});
tabs[0].click();
assert.equal(ids.host.textContent, xss);
tabs[1].click();
assert.equal(rows()[0].children[0].textContent, xss);
assert.equal(rows()[0].children[0].children.length, 0);

// Storage & Sensors fallback when empty.
tabs[2].click();
assert(ids.drives.childElementCount > 0);
tabs[3].click();
sandbox.update({ ...d, drives: [], temps: [] });
assert.equal(ids.temps.children[0].textContent, 'No temperature sensors reported by Linux.');
tabs[2].click();
assert.equal(ids.drives.children[0].textContent, 'No mounted disks reported.');

// Reject SSH injection payloads inside switcher dialog without emitting connect.
const callsBeforeInvalid = calls.length;
ids.hosts.click();
assert(ids.switcher.open);
for (const badHost of ['', '   ', '-V', '-oProxyCommand=id', 'ray@-V', 'host;id', 'host:99999', 'a b']) {
  ids.target.value = badHost;
  ids.connect.click();
  assert.equal(calls.length, callsBeforeInvalid, `Invalid host "${badHost}" should not send connect`);
  assert(!ids['target-error'].hidden, `Invalid host "${badHost}" should display target error`);
}

// Accept valid host and valid host:port; remote mode hides End buttons.
ids.target.value = 'ray@yeet:2222';
ids.connect.click();
assert(!ids.switcher.open);
assert.equal(calls.at(-1).host, 'ray@yeet:2222');
sandbox.update(d);
tabs[1].click();
assert(rows().every(r => !r.lastChild.lastChild));

// Notice behavior for signal vs error.
sandbox.notice('Signal sent');
assert.equal(ids.live.textContent, 'Live');
sandbox.notice('SSH disconnected');
assert.equal(ids.live.textContent, 'Offline');

// Accent cycling via data-accent attribute and bounded 901-sample history.
tabs[0].click();
ids.colors.click();
assert.equal(document.documentElement.getAttribute('data-accent'), '1');
ids.period.value = '300';
ids.period.onchange();

for (let i = 0; i < 950; i++) {
  sandbox.update(d);
}
assert.equal(vm.runInNewContext('samples.length', sandbox), 901);

console.log('Dashboard controls passed');
