// 受付の試験。流し方は ../README.md
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRelay, setPhpIniEntries, DATA } from './php.mjs';

const ORIGIN = 'https://rivet-hp-orijinal.vercel.app';
const GOOD = { name: '試験 太郎', company: '株式会社サンプル', email: 'test@example.com', category: 'ai-consulting', message: '本文 ①㎡ 👨‍👩‍👧\r\n2行目', company_url: '' };
const form = (values = {}) => new URLSearchParams({ ...GOOD, ...values }).toString();
const json = { accept: 'application/json', origin: ORIGIN };

/** 回数の記録を、指定した秒数だけ昔のことにする */
function age(relay, seconds) {
    const data = JSON.parse(relay.php.readFileAsText(`${DATA}/rate.json`));
    for (const key in data.hits) data.hits[key] = data.hits[key].map((t) => t - seconds);
    relay.php.writeFile(`${DATA}/rate.json`, JSON.stringify(data));
}

for (const version of ['7.4', '8.0']) {
    const start = () => createRelay(version);
    const it = (name, run) => test(`PHP ${version}: ${name}`, run);

    it('届いた時だけ成功。件名・本文・差出人・返信先が正しい', async () => {
        const relay = await start();
        const res = await relay.request({ headers: json, body: form() });
        assert.equal(res.httpStatusCode, 200);
        assert.deepEqual(res.json, { ok: true });
        assert.equal(res.headers['access-control-allow-origin'][0], ORIGIN);
        assert.equal(relay.mails.length, 1);
        const { headers, text, head } = relay.mails[0];
        assert.deepEqual(headers.to, ['info@rivet-link.com']);
        assert.deepEqual(headers.from, ['info@rivet-link.com']);
        assert.deepEqual(headers['reply-to'], ['test@example.com']);
        assert.deepEqual(headers.subject, ['【サイト問い合わせ】AI導入支援について｜試験 太郎 様（株式会社サンプル）']);
        assert.deepEqual(relay.commands, [['/usr/sbin/sendmail', '-t', '-i', '-finfo@rivet-link.com']]);
        assert.ok(text.includes('■ お問い合わせ内容\r\n本文 ①㎡ 👨‍👩‍👧\r\n2行目\r\n'), text);
        assert.match(text, /受付番号：\d{8}-\d{6}-[0-9a-f]{4}\r\n受付日時：\d+年\d+月\d+日 \d\d:\d\d（日本時間）\r\n送信元：rivet-hp-orijinal\.vercel\.app/);
        assert.ok(!text.includes('192.0.2.1') && !text.includes('管理者へ'));
        assert.ok(head.split(/\r?\n/).every((line) => line.length <= 76 && /^[\x20-\x7e]*$/.test(line)));
    });

    it('送信コマンドが0以外で終わったら500。成功と返さない', async () => {
        const relay = await start();
        // 75 は「一時的な失敗」。PHPの mail() はこれを成功と返すので使わない
        for (const [i, code] of [1, 64, 69, 75, 78, 127, 255].entries()) {
            relay.exitCode = code;
            const res = await relay.request({ headers: json, body: form(), ip: `192.0.2.${i + 10}` });
            assert.equal(res.httpStatusCode, 500, `終了コード ${code}`);
            assert.equal(res.json.ok, false);
            const direct = await relay.request({ headers: { origin: ORIGIN }, body: form(), ip: `192.0.2.${i + 10}` });
            assert.equal(direct.httpStatusCode, 500, `終了コード ${code}`);
            assert.equal(direct.headers.location, undefined);
        }
        assert.equal(relay.mails.length, 0);
        const page = await relay.request({ headers: { origin: ORIGIN }, body: form() });
        assert.equal(page.httpStatusCode, 500);
        assert.match(page.text, /送信できませんでした/);
        assert.match(page.text, /tel:0562513167/);
        assert.equal(page.headers.location, undefined);
    });

    it('送信コマンドを呼ぶ機能が止められているサーバーでは500', async () => {
        const relay = await start();
        await setPhpIniEntries(relay.php, { disable_functions: 'proc_open' });
        const res = await relay.request({ headers: json, body: form() });
        assert.equal(res.httpStatusCode, 500);
        assert.equal(res.json.ok, false);
        assert.equal(relay.commands.length, 0);
    });

    it('見えない欄が埋まっていても、印を付けて届ける', async () => {
        const relay = await start();
        const res = await relay.request({ headers: json, body: form({ company_url: 'https://example.com', company: '' }) });
        assert.deepEqual(res.json, { ok: true });
        assert.deepEqual(relay.mails[0].headers.subject, ['【自動送信の疑い】【サイト問い合わせ】AI導入支援について｜試験 太郎 様']);
        assert.ok(relay.mails[0].text.startsWith('【ご注意】'));
        assert.ok(relay.mails[0].text.includes('■ 会社名\r\n入力なし'));
    });

    it('JSなしは303で送信元の完了ページへ戻す', async () => {
        const relay = await start();
        for (const [origin, to] of [
            [ORIGIN, `${ORIGIN}/thanks.html`],
            ['https://rivet-hp-orijinal-lny6.vercel.app', 'https://rivet-hp-orijinal-lny6.vercel.app/thanks.html'],
            ['https://rivet-ai-websaite.pages.dev', 'https://rivet-ai-websaite.pages.dev/thanks.html'],
            ['https://rivet-link.com', `${ORIGIN}/thanks.html`],
            ['https://www.rivet-link.com', `${ORIGIN}/thanks.html`]
        ]) {
            const res = await relay.request({ headers: { origin }, body: form() });
            assert.equal(res.httpStatusCode, 303);
            assert.deepEqual(res.headers.location, [to]);
        }
        assert.equal(relay.mails.length, 5);
        const referer = await relay.request({ headers: { referer: `${ORIGIN}/contact.html` }, body: form(), ip: '192.0.2.2' });
        assert.equal(referer.httpStatusCode, 303);
    });

    it('途中に大量の空白があっても、すぐに断る。前後の空白は今までどおり切る', async () => {
        const relay = await start();
        const began = Date.now();
        const res = await relay.request({ headers: json, body: form({ message: `a${' '.repeat(40000)}b` }) });
        assert.equal(res.httpStatusCode, 422);
        assert.ok(Date.now() - began < 3000, `${Date.now() - began}ミリ秒`);
        assert.equal((await relay.request({ headers: json, body: form({ message: ' \u3000\n ' }) })).httpStatusCode, 422);
        assert.equal((await relay.request({ headers: json, body: form({ name: '\u3000 試験  太郎 \u3000' }) })).httpStatusCode, 200);
        assert.match(relay.mails[0].headers.subject[0], /｜試験  太郎 様/);
    });

    it('許可していない送信元・GETは送らない', async () => {
        const relay = await start();
        for (const headers of [
            { origin: 'https://example.com' }, { origin: 'null', referer: `${ORIGIN}/contact.html` }, {},
            { origin: `${ORIGIN}.example.com` }, { referer: `${ORIGIN}.example.com/` }, { origin: ORIGIN.replace('https', 'http') }
        ]) {
            const res = await relay.request({ headers: { accept: 'application/json', ...headers }, body: form() });
            assert.equal(res.httpStatusCode, 403);
            assert.equal(res.headers['access-control-allow-origin'], undefined);
        }
        assert.equal((await relay.request({ method: 'GET', headers: json })).httpStatusCode, 405);
        assert.equal((await relay.request({ method: 'OPTIONS', headers: json })).httpStatusCode, 204);
        assert.equal(relay.mails.length, 0);
    });

    it('入力の検査：理由を返し、送らない', async () => {
        const relay = await start();
        const errors = async (values, body = form(values)) => {
            const res = await relay.request({ headers: json, body });
            assert.equal(res.httpStatusCode, 422);
            return res.json.errors;
        };
        assert.deepEqual(Object.keys(await errors({}, '')), ['name', 'email', 'category', 'message']);
        assert.deepEqual(await errors({ name: ' \u3000 ' }), { name: 'お名前を入力してください。' });
        assert.deepEqual(await errors({ name: 'あ'.repeat(101) }), { name: 'お名前は100文字以内で入力してください。' });
        assert.deepEqual(await errors({ company: 'あ'.repeat(101) }), { company: '貴社名は100文字以内で入力してください。' });
        assert.deepEqual(Object.keys(await errors({ category: 'x' })), ['category']);
        assert.deepEqual(await errors({ message: '😀'.repeat(5001) }), { message: 'お問い合わせ内容は5000文字以内で入力してください（今は5001文字です）。' });
        for (const email of ['test', 'test@example', 'a@b@example.com', 'テスト@example.com', 'a@example.com\r\nBcc: b@example.com', `a@${'b'.repeat(60)}.${`${'c'.repeat(60)}.`.repeat(4)}com`]) {
            assert.deepEqual(Object.keys(await errors({ email })), ['email'], email);
        }
        assert.deepEqual(Object.keys(await errors({}, form().replace('name=', 'name[]='))), ['name']);
        assert.deepEqual(Object.keys(await errors({}, `${form({ message: '' })}%FF%FE`.replace('company_url=%FF', 'company_url=&message=%FF'))), ['message']);
        assert.equal(relay.mails.length, 0);
        const page = await relay.request({ headers: { origin: ORIGIN }, body: form({ name: '', email: '<script>' }) });
        assert.match(page.text, /<li>お名前を入力してください。<\/li><li>メールアドレスの形/);
        assert.ok(!page.text.includes('<script>'));
    });

    it('上限ちょうどの入力は、切らずに全文が届く。件名だけ短くする', async () => {
        const relay = await start();
        const message = '😀㎡'.repeat(2500);
        await relay.request({ headers: json, body: form({ name: '名'.repeat(100), message }) });
        assert.ok(relay.mails[0].text.includes(message));
        assert.ok(relay.mails[0].text.includes('名'.repeat(100)));
        assert.ok(relay.mails[0].headers.subject[0].includes(`｜${'名'.repeat(29)}… 様`));
    });

    it('改行でヘッダーを足せない。昔の携帯アドレスにも返信できる', async () => {
        const relay = await start();
        await relay.request({ headers: json, body: form({ name: '太郎\r\nBcc: x@example.com', company: 'A\nCc: y@example.com' }) });
        await relay.request({ headers: json, body: form({ email: 'a..b.@example.com' }) });
        assert.deepEqual(Object.keys(relay.mails[0].headers).filter((k) => /cc/.test(k)), []);
        assert.ok(relay.mails[0].headers.subject[0].includes('太郎 Bcc: x@example.com 様'));
        assert.deepEqual(relay.mails[1].headers['reply-to'], ['"a..b."@example.com']);
    });

    it('回数制限：10分で5回まで。別の接続元は止めない。IPv6は/64で数える', async () => {
        const relay = await start();
        const status = async (ip) => (await relay.request({ headers: json, body: form(), ip })).httpStatusCode;
        for (let i = 0; i < 5; i++) assert.equal(await status('192.0.2.1'), 200);
        assert.equal(await status('192.0.2.1'), 429);
        assert.equal(await status('192.0.2.9'), 200);
        for (let i = 0; i < 5; i++) assert.equal(await status(`2001:db8::${i + 1}`), 200);
        assert.equal(await status('2001:db8::ffff'), 429);
        assert.equal(relay.mails.length, 11);

        // 10分たてば送れ、1日で記録が消える
        age(relay, 601);
        assert.equal(await status('192.0.2.1'), 200);
        age(relay, 86401);
        await status('192.0.2.50');
        assert.equal(Object.keys(JSON.parse(relay.php.readFileAsText(`${DATA}/rate.json`)).hits).length, 1);
        relay.php.writeFile(`${DATA}/rate.json`, '{壊れた');
        assert.equal(await status('192.0.2.1'), 200);
    });

    it('回数制限：間を空けても1日20回まで', async () => {
        const relay = await start();
        const status = async () => (await relay.request({ headers: json, body: form() })).httpStatusCode;
        for (let i = 0; i < 20; i++) {
            if (i > 0 && i % 5 === 0) age(relay, 601);
            assert.equal(await status(), 200, `${i + 1}回目`);
        }
        age(relay, 601);
        assert.equal(await status(), 429);
        assert.equal(relay.mails.length, 20);
    });

    it('回数制限：::ffff: の形で渡るIPv4も、1つずつ別の接続元として数える', async () => {
        const relay = await start();
        const status = async (ip) => (await relay.request({ headers: json, body: form(), ip })).httpStatusCode;
        for (let i = 1; i <= 6; i++) assert.equal(await status(`::ffff:192.0.2.${i}`), 200);
        for (let i = 0; i < 4; i++) assert.equal(await status('::ffff:192.0.2.1'), 200);
        assert.equal(await status('192.0.2.1'), 429);
    });

    it('記録が上限を超えたら「拒否」だけ書くのをやめ、「受付」「送信失敗」は残す', async () => {
        const relay = await start();
        await relay.request({ headers: json, body: form() });
        const file = `${DATA}/${relay.php.listFiles(DATA).find((f) => f.startsWith('log-'))}`;
        relay.php.writeFile(file, 'x'.repeat(1000001) + '\n');
        await relay.request({ headers: { origin: 'https://example.com' }, body: form() });
        await relay.request({ headers: json, body: '' });
        await relay.request({ headers: json, body: form() });
        await relay.request({ headers: json, body: form({ company_url: 'x' }) });
        relay.exitCode = 1;
        await relay.request({ headers: json, body: form() });
        const lines = relay.php.readFileAsText(file).trim().split('\n').slice(1);
        assert.deepEqual(lines.map((line) => line.split('\t')[2]), ['受付', '受付:疑い', '送信失敗']);
    });

    it('保存するのは日時・番号・結果だけ。中身とIPは残さず、90日で消す', async () => {
        const relay = await start();
        relay.php.mkdir(DATA);
        relay.php.writeFile(`${DATA}/log-20200101.txt`, 'old');
        await relay.request({ headers: json, body: form() });
        relay.exitCode = 1;
        await relay.request({ headers: json, body: form() });
        await relay.request({ headers: json, body: '' });
        const files = relay.php.listFiles(DATA);
        assert.equal(files.length, 2, files.join());
        const all = files.map((f) => relay.php.readFileAsText(`${DATA}/${f}`)).join('\n');
        for (const secret of ['試験', 'サンプル', 'example.com', '本文', '192.0.2.1']) assert.ok(!all.includes(secret));
        const log = relay.php.readFileAsText(`${DATA}/${files.find((f) => f.startsWith('log-'))}`);
        assert.match(log, /^\S+ \S+\t\S+\t受付\n\S+ \S+\t\S+\t送信失敗\n\S+ \S+\t\S+\t拒否:入力\n$/);
        assert.ok(relay.mails[0].text.includes(log.split('\t')[1]));
    });

    it('保存場所が使えなくても問い合わせは届け、メールで知らせる', async () => {
        const relay = await start();
        relay.php.writeFile(DATA, 'フォルダではない');
        const res = await relay.request({ headers: json, body: form() });
        assert.deepEqual(res.json, { ok: true });
        assert.ok(relay.mails[0].text.includes('【管理者へ】回数制限の保存場所'));
    });

    it('URLや入力から宛先・差出人・保存場所を変えられない', async () => {
        const relay = await start();
        const extra = 'to=x@example.com&MAIL_BOX=x@example.com&dir=/tmp&test=1&mailer=x&debug=1';
        await relay.request({ headers: json, body: `${form()}&${extra}`, url: `/forms/contact.php?${extra}` });
        assert.deepEqual(relay.mails[0].headers.to, ['info@rivet-link.com']);
        assert.ok(!relay.mails[0].raw.includes('x@example.com') && !relay.commands[0].join(' ').includes('example'));
    });
}

test('画面と受付で、種別・上限・文がそろっている', () => {
    const read = (file) => fs.readFileSync(new URL(file, import.meta.url), 'utf8');
    const [php, html, js] = [read('../contact.php'), read('../../../contact.html'), read('../../../script.js')];
    const inPhp = [...php.matchAll(/^    '([a-z-]+)' => '(.+)',$/gm)].map((m) => [m[1], m[2]]);
    const inHtml = [...html.matchAll(/<option value="([^"]+)">(.+)<\/option>/g)].map((m) => [m[1], m[2]]);
    assert.equal(inHtml.length, 6);
    assert.deepEqual(inPhp, inHtml);
    const limits = js.match(/CONTACT_LIMITS = \{ name: (\d+), company: (\d+), email: (\d+), message: (\d+) \}/).slice(1);
    assert.deepEqual(limits, ['NAME', 'COMPANY', 'EMAIL', 'MESSAGE'].map((k) => php.match(new RegExp(`const ${k}_MAX = (\\d+);`))[1]));
    for (const text of ['お名前を入力してください。', 'メールアドレスを入力してください。', 'メールアドレスの形をご確認ください（例：name@example.com）。', 'お問い合わせ種別を選んでください。', 'お問い合わせ内容を入力してください。']) {
        assert.ok(php.includes(text) && js.includes(text), text);
    }
});
