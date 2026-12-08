const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { test } = require('node:test');
const { JSDOM } = require(require.resolve('jsdom', { paths: [resolve(__dirname, '../mobile')] }));

const html = readFileSync(resolve(__dirname, 'index.html'), 'utf8');
const script = readFileSync(resolve(__dirname, 'lead-form.js'), 'utf8');
const settle = () => new Promise(setImmediate);

function setup(t, fetcher) {
  const dom = new JSDOM(html, { url: 'https://player-pro.ru/', runScripts: 'outside-only' });
  t.after(() => dom.window.close());
  const calls = [];
  dom.window.fetch = (url, options) => {
    calls.push({ url, options, body: JSON.parse(options.body) });
    return fetcher(url, options);
  };
  dom.window.eval(script);
  const form = dom.window.document.getElementById('lead-form');
  form.elements.namedItem('name').value = 'Тестовый контакт';
  form.elements.namedItem('contact').value = 'test@example.com';
  form.elements.namedItem('message').value = 'Нужен показ продукта';
  form.elements.namedItem('consent').checked = true;
  return { dom, form, calls, status: dom.window.document.getElementById('lead-status'),
    submit: () => form.dispatchEvent(new dom.window.Event('submit', { bubbles: true, cancelable: true })) };
}

const accepted = (_url, options) => Promise.resolve({ ok: true, status: 201,
  json: async () => ({ accepted: true, id: JSON.parse(options.body).submission_id }) });

test('current demo and lead CTAs still lead to the request form', () => {
  assert.match(html, /href="#contact">Войти в демо/);
  assert.match(html, /Оставьте заявку - вернёмся с демо-доступом/);
  assert.doesNotMatch(html, /onsubmit="return false/);
});

test('sends one same-origin JSON request and shows success only after acknowledgement', async (t) => {
  const state = setup(t, accepted);
  state.submit();
  await settle();
  assert.equal(state.calls.length, 1);
  assert.equal(state.calls[0].url, '/api/v1/leads');
  assert.equal(state.calls[0].options.credentials, 'omit');
  assert.equal(state.calls[0].body.consent_version, 'lead-2026-12-08');
  assert.match(state.calls[0].body.submission_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.match(state.status.textContent, /Заявка принята/);
  assert.equal(state.form.elements.namedItem('contact').value, '');
  assert.equal(state.form.getAttribute('aria-busy'), 'false');
});

test('does not send without explicit consent', async (t) => {
  const state = setup(t, accepted);
  state.form.elements.namedItem('consent').checked = false;
  state.submit();
  await settle();
  assert.equal(state.calls.length, 0);
});

test('blocks duplicate clicks while saving', async (t) => {
  let complete;
  const state = setup(t, (url, options) => new Promise((resolve) => {
    complete = () => resolve(accepted(url, options));
  }));
  state.submit();
  state.submit();
  assert.equal(state.calls.length, 1);
  assert.equal(state.form.elements.namedItem('contact').disabled, true);
  complete();
  await settle();
  assert.equal(state.form.elements.namedItem('contact').disabled, false);
});

test('keeps form data and submission id across a network retry', async (t) => {
  let attempt = 0;
  const state = setup(t, (url, options) => ++attempt === 1 ? Promise.reject(new Error('offline')) : accepted(url, options));
  state.submit();
  await settle();
  assert.match(state.status.textContent, /Нет ответа/);
  assert.equal(state.form.elements.namedItem('contact').value, 'test@example.com');
  state.submit();
  await settle();
  assert.equal(state.calls[0].body.submission_id, state.calls[1].body.submission_id);
  assert.match(state.status.textContent, /Заявка принята/);
});

for (const code of [409, 422, 429, 503]) {
  test(`HTTP ${code} never displays success or clears the contact`, async (t) => {
    const state = setup(t, async () => ({ ok: false, status: code, json: async () => ({ detail: '<script>bad</script>' }) }));
    state.submit();
    await settle();
    assert.equal(state.status.getAttribute('role'), 'alert');
    assert.doesNotMatch(state.status.textContent, /Заявка принята/);
    assert.equal(state.form.elements.namedItem('contact').value, 'test@example.com');
    assert.equal(state.status.querySelector('script'), null);
  });
}

test('a successful HTTP response with invalid body is not treated as confirmation', async (t) => {
  const state = setup(t, async () => ({ ok: true, status: 200, json: async () => ({}) }));
  state.submit();
  await settle();
  assert.equal(state.status.getAttribute('role'), 'alert');
  assert.equal(state.form.elements.namedItem('contact').value, 'test@example.com');
});
