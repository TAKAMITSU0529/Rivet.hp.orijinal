// 本物のPHP（WebAssembly版）で contact.php をそのまま動かす。送信コマンドは必ず偽物に置き換わる。
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import fs from 'node:fs';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';

const modules = process.env.PHP_WASM_DIR;
if (!modules) throw new Error('PHP_WASM_DIR に @php-wasm/node を入れたフォルダを指定してください（README参照）');
const require = createRequire(path.join(modules, 'package.json'));
const load = (name) => import(pathToFileURL(require.resolve(name)).href);
const { loadNodeRuntime } = await load('@php-wasm/node');
const { PHP, setPhpIniEntries } = await load('@php-wasm/universal');

export { setPhpIniEntries };
export const HOME = '/home/site/example.test';
export const DATA = `${HOME}/contact-relay-data`;
const SCRIPT = `${HOME}/public_html/forms/contact.php`;
const source = fs.readFileSync(new URL('../contact.php', import.meta.url), 'utf8');

export async function createRelay(version = '8.0') {
    const php = new PHP(await loadNodeRuntime(version, { emscriptenOptions: { processId: 1 } }));
    php.mkdir(path.posix.dirname(SCRIPT));
    php.writeFile(SCRIPT, source);
    const relay = { php, mails: [], commands: [], exitCode: 0 };
    php.setSpawnHandler((command, args = []) => {
        relay.commands.push([command, ...args]);
        const child = new EventEmitter();
        Object.assign(child, { pid: 1, stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough(), kill() {} });
        const chunks = [];
        // 渡される値はPHPのメモリそのもので、すぐ上書きされる。受け取った時点で写す
        const write = child.stdin.write.bind(child.stdin);
        child.stdin.write = (chunk, ...rest) => write(Buffer.from(Uint8Array.from(chunk)), ...rest);
        child.stdin.on('data', (chunk) => chunks.push(chunk));
        child.stdin.on('end', () => {
            if (relay.exitCode === 0) relay.mails.push(parseMail(Buffer.concat(chunks).toString('latin1')));
            child.stdout.end();
            child.stderr.end();
            child.emit('exit', relay.exitCode);
            child.emit('close', relay.exitCode);
        });
        setImmediate(() => child.emit('spawn'));
        return child;
    });
    let queue = Promise.resolve();
    relay.request = ({ method = 'POST', headers = {}, body = '', ip = '192.0.2.1', url = '/forms/contact.php' }) => {
        const run = () => php.run({
            scriptPath: SCRIPT, relativeUri: url, method, body: new TextEncoder().encode(body),
            headers: { 'content-type': 'application/x-www-form-urlencoded', ...headers },
            $_SERVER: { REMOTE_ADDR: ip, DOCUMENT_ROOT: `${HOME}/public_html` }
        });
        const result = queue.then(run);
        queue = result.catch(() => {});
        return result;
    };
    return relay;
}

const decodeWords = (text) => text.replace(/\r?\n[ \t]+/g, '').replace(/=\?UTF-8\?B\?([^?]*)\?=/g, (_, b) => Buffer.from(b, 'base64').toString('utf8'));

function parseMail(raw) {
    const [head, ...rest] = raw.split(/\r?\n\r?\n/);
    const headers = {};
    for (const line of head.replace(/\r?\n[ \t]+/g, '\u0000').split(/\r?\n/)) {
        const [, name, value] = line.match(/^([^:]+): ?(.*)$/s);
        (headers[name.toLowerCase()] ||= []).push(decodeWords(value.replaceAll('\u0000', '')));
    }
    return { raw, head, headers, text: Buffer.from(rest.join('\n\n'), 'base64').toString('utf8') };
}
