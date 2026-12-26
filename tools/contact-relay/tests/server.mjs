// 実ブラウザ試験用の模擬サーバー。公開中のURLの名前のまま、手元のHTTPSで
// サイト（SITE_DIR）と受付（本物の contact.php）を出す。外へは何も送らない。
// 操作は /__control に { mode, exitCode } をPOST、届いたメールは GET /__mails。
import https from 'node:https';
import fs from 'node:fs';
import path from 'node:path';
import { createRelay, DATA } from './php.mjs';

const site = path.resolve(process.env.SITE_DIR || new URL('../../../', import.meta.url).pathname);
const types = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.svg': 'image/svg+xml' };
const relay = await createRelay('8.0');
let mode = 'php';
let posts = 0;

https.createServer({ key: fs.readFileSync(process.env.TLS_KEY), cert: fs.readFileSync(process.env.TLS_CERT) }, async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = Buffer.concat(chunks).toString('utf8');
    const url = new URL(req.url, 'https://local');

    if (url.pathname === '/__control') {
        ({ mode, exitCode: relay.exitCode } = { mode: 'php', exitCode: 0, ...JSON.parse(body) });
        relay.mails.length = 0;
        posts = 0;
        if (relay.php.fileExists(`${DATA}/rate.json`)) relay.php.unlink(`${DATA}/rate.json`);
        return res.end('{}');
    }
    if (url.pathname === '/__mails') {
        return res.end(JSON.stringify({ posts, mails: relay.mails.map(({ headers, text }) => ({ headers, text })) }));
    }
    if (req.headers.host === 'rivet-link.com') {
        if (url.pathname !== '/forms/contact.php') return res.writeHead(404).end();
        posts += 1;
        const cors = { 'access-control-allow-origin': req.headers.origin || '*' };
        if (mode === 'hang') return; // 応答しない
        if (mode === 'stall') return res.writeHead(200, { ...cors, 'content-type': 'application/json' }).write('{"ok":');
        if (mode === 'html') return res.writeHead(200, { ...cors, 'content-type': 'text/html' }).end('<h1>Blocked</h1>');
        if (mode === 'html403') return res.writeHead(403, { 'content-type': 'text/html' }).end('<h1>Blocked</h1>');
        if (mode === 'odd') return res.writeHead(200, { ...cors, 'content-type': 'application/json' }).end('null');
        if (mode === 'drop') return req.socket.destroy();
        if (mode === 'slow') await new Promise((done) => setTimeout(done, 1500));
        const result = await relay.request({ method: req.method, headers: req.headers, body, url: req.url });
        return res.writeHead(result.httpStatusCode, result.headers).end(Buffer.from(result.bytes));
    }
    // pages.dev は「拡張子なし」へ転送する
    if (req.headers.host.endsWith('.pages.dev') && url.pathname.endsWith('.html')) {
        return res.writeHead(308, { location: url.pathname.slice(0, -5) }).end();
    }
    let file = path.join(site, decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname));
    if (!path.extname(file)) file += '.html';
    if (!file.startsWith(site) || !fs.existsSync(file)) return res.writeHead(404).end();
    res.writeHead(200, { 'content-type': types[path.extname(file)] || 'application/octet-stream' }).end(fs.readFileSync(file));
}).listen(Number(process.env.PORT || 8443), '127.0.0.1', () => console.log('ready'));
