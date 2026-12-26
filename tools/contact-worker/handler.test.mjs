import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { handleContact, prepareEmail, CATEGORIES, RECIPIENT } from './handler.mjs';

const ORIGIN = 'https://rivet-hp-orijinal.vercel.app';
const form = { name: '確認 太郎', company: '', email: 'test@example.com', category: 'ai-consulting', message: '日本語のテスト\n2行目です。', company_url: '' };
const post = (body = form, headers = {}) => new Request('https://contact.example/', {
  method: 'POST', headers: { Origin: ORIGIN, 'Content-Type': 'application/json', ...headers }, body: typeof body === 'string' ? body : JSON.stringify(body)
});
const FORM = { 'Content-Type': 'application/x-www-form-urlencoded' };
const setup = (over = {}) => {
  const sent = [];
  return { sent, env: { CONTACT_MAIL_ENABLED: 'true', CONTACT_EMAIL: { send: async (m) => { sent.push(m); } }, CONTACT_RATE_LIMITER: { limit: async () => ({ success: true }) }, ...over } };
};

test('通知メールは日本語で、宛先は固定、返信先はお客様', () => {
  const mail = prepareEmail({ ...form, to: 'attacker@example.com' });
  assert.equal(mail.to, RECIPIENT);
  assert.equal(mail.replyTo, 'test@example.com');
  assert.equal(mail.subject, '【Rivet公式サイト】AI導入支援について／確認 太郎様');
  assert.match(mail.text, /会社名：（記入なし）/);
  assert.match(mail.text, /内容：\n日本語のテスト\n2行目です。/);
  assert.doesNotMatch(mail.text, /attacker|ai-consulting/);
});
test('全角で打ったメールアドレスは半角にそろえる', () => {
  assert.equal(prepareEmail({ ...form, email: 'ｔｅｓｔ＠example.com' }).replyTo, 'test@example.com');
});
test('貼り付けで混ざるタブや縦タブは直して受ける', () => {
  const mail = prepareEmail({ ...form, name: '確認\t太郎', message: '1行目\u000b2行目' });
  assert.match(mail.subject, /確認 太郎様/); assert.match(mail.text, /1行目\n2行目/);
});
test('成功を返したときは必ず1通ある（JSON・通常送信）', async () => {
  let { sent, env } = setup();
  let res = await handleContact(post(), env);
  assert.equal(res.status, 200); assert.equal((await res.json()).success, true); assert.equal(sent.length, 1);
  assert.equal(res.headers.get('Access-Control-Allow-Origin'), ORIGIN);
  ({ sent, env } = setup());
  res = await handleContact(post(new URLSearchParams({ ...form, message: 'あ'.repeat(5000) }).toString(), FORM), env);
  assert.equal(res.status, 303); assert.equal(res.headers.get('Location'), ORIGIN + '/thanks.html'); assert.equal(sent.length, 1);
});
test('失敗・拒否は、成功扱いにせず1通も送らない', async () => {
  const cases = [
    [post({ ...form, company_url: 'x' }), {}, 422],
    [post(form, { Origin: 'https://other.example' }), {}, 403],
    [post(form, { 'Content-Type': 'text/plain' }), {}, 415],
    [new Request('https://contact.example/'), {}, 405],
    [post('{'), {}, 400], [post('null'), {}, 400], [post('[]'), {}, 400], [post('x'.repeat(70000)), {}, 400],
    [post({ ...form, name: ' ' }), {}, 400], [post({ ...form, name: 'a\r\nBcc: x@example.com' }), {}, 400],
    [post({ ...form, email: 'x@example.com\r\nBcc:y@example.com' }), {}, 400], [post({ ...form, email: 'a@b' }), {}, 400],
    [post({ ...form, category: 'toString' }), {}, 400], [post({ ...form, message: 'あ'.repeat(5001) }), {}, 400], [post({ ...form, message: 1 }), {}, 400],
    [post(), { CONTACT_MAIL_ENABLED: 'false' }, 503], [post(), { CONTACT_RATE_LIMITER: { limit: async () => ({ success: false }) } }, 429]
  ];
  for (const [req, over, status] of cases) {
    const { sent, env } = setup(over);
    const res = await handleContact(req, env);
    assert.equal(res.status, status); assert.equal((await res.json()).success, false); assert.equal(sent.length, 0);
  }
});
test('送信の失敗は失敗と返し、内部の情報を出さない', async () => {
  const { env } = setup({ CONTACT_EMAIL: { send: async () => { throw new Error('private-detail'); } } });
  for (const req of [post(), post(new URLSearchParams(form).toString(), FORM)]) {
    const res = await handleContact(req, env);
    assert.equal(res.status, 502); assert.doesNotMatch(await res.text(), /private-detail/);
  }
});
test('事前確認は許可した公式サイトにだけ答える', async () => {
  const ask = (Origin) => handleContact(new Request('https://contact.example/', { method: 'OPTIONS', headers: { Origin } }), setup().env);
  assert.equal((await ask(ORIGIN)).status, 204);
  assert.equal((await ask('https://other.example')).headers.get('Access-Control-Allow-Origin'), null);
});
test('画面の種別と受付の種別が一致する', () => {
  const html = readFileSync(new URL('../../contact.html', import.meta.url), 'utf8');
  const options = Object.fromEntries([...html.matchAll(/<option value="([^"]+)">([^<]+)</g)].map((m) => [m[1], m[2]]));
  assert.deepEqual(options, CATEGORIES);
});
