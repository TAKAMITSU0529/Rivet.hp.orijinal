// Rivet公式サイトのお問い合わせ受付。
// 決まり：「受け付けました」と返すのは、メールの送信が成功したときだけ。
//        迷惑送信と判断したときも、届いたふりはしない（本物のお客様が当たると黙って消えるため）。
export const RECIPIENT = 'info@rivet-link.com';
export const SENDER = 'notification@contact-form.rivet-link.com';
const ORIGINS = new Set([
  'https://rivet-hp-orijinal.vercel.app',
  'https://rivet-hp-orijinal-lny6.vercel.app',
  'https://rivet-link.com',
  'https://www.rivet-link.com'
]);
export const CATEGORIES = {
  'ai-training': '法人向けAI研修について',
  'ai-consulting': 'AI導入支援について',
  'development': 'システム・ツール開発について',
  'web-creative': 'Web制作・クリエイティブについて',
  'recruit': '採用について',
  'other': 'その他'
};
const MAX_BODY = 65536; // 日本語5000字をフォーム形式で送ると約45KBになる
const PHONE = '0562-51-3167';
const MESSAGES = {
  invalid: '入力内容をご確認ください。お名前、メールアドレス、お問い合わせ種別、お問い合わせ内容（5000字以内）が必要です。',
  rejected: `送信を受け付けできませんでした。お手数ですが、お電話（${PHONE}）でご連絡ください。`,
  busy: '短い時間に送信が重なったため、受け付けできませんでした。1分ほどたってから、もう一度送信してください。',
  failed: `送信の完了を確認できませんでした。時間をおいてもう一度送信していただくか、お電話（${PHONE}）でご連絡ください。`,
  closed: `ただいま、フォームでの受付を止めています。お手数ですが、お電話（${PHONE}）でご連絡ください。`
};

const oneLine = (value, max, required) => {
  if (value === undefined || value === null) value = '';
  if (typeof value !== 'string') throw new Error('invalid');
  const text = value.replace(/\t+/g, ' ').trim();
  if ((required && !text) || text.length > max || /[\u0000-\u001f\u007f\u2028\u2029]/u.test(text)) throw new Error('invalid');
  return text;
};

export function prepareEmail(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('invalid');
  const name = oneLine(data.name, 100, true);
  const company = oneLine(data.company, 200, false);
  const email = oneLine(data.email, 254, true).normalize('NFKC'); // 全角の＠や英数字を半角にそろえる
  if (!/^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/.test(email)) throw new Error('invalid');
  if (typeof data.category !== 'string' || !Object.hasOwn(CATEGORIES, data.category)) throw new Error('invalid');
  const category = CATEGORIES[data.category];
  if (typeof data.message !== 'string') throw new Error('invalid');
  const message = data.message.replace(/\r\n?|[\u000b\u000c\u2028\u2029]/g, '\n').trim();
  if (!message || message.length > 5000 || /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/u.test(message)) throw new Error('invalid');
  return {
    to: RECIPIENT,
    from: { email: SENDER, name: 'Rivet公式サイト' },
    replyTo: email,
    subject: `【Rivet公式サイト】${category}／${name}様`,
    text: [
      'Rivet公式サイトのフォームから、お問い合わせが届きました。',
      'このメールに返信すると、お客様に届きます。',
      '',
      `お名前：${name}`,
      `会社名：${company || '（記入なし）'}`,
      `メールアドレス：${email}`,
      `種別：${category}`,
      '',
      '内容：',
      message,
      '',
      '----',
      'お客様への自動返信は送っていません。',
      'サイトでは「2営業日以内にご連絡」とご案内しています。'
    ].join('\n')
  };
}

async function readBody(request, isJson) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error('invalid');
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY) { await reader.cancel(); throw new Error('invalid'); }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  return isJson ? JSON.parse(text) : Object.fromEntries(new URLSearchParams(text));
}

const page = (message) => `<!DOCTYPE html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>お問い合わせ | Rivet</title><body style="font-family:sans-serif;line-height:1.8;max-width:36rem;margin:15vh auto;padding:0 1.5rem;color:#1a1a1a"><p>${message}</p><p>ブラウザの「戻る」で入力画面に戻れます。</p></body></html>`;

export async function handleContact(request, env) {
  const origin = request.headers.get('Origin');
  const allowed = ORIGINS.has(origin);
  const type = (request.headers.get('Content-Type') || '').toLowerCase();
  const isJson = type.startsWith('application/json');
  const isForm = type.startsWith('application/x-www-form-urlencoded'); // JSが動かないブラウザの通常送信
  const headers = {
    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Vary': 'Origin',
    ...(allowed ? { 'Access-Control-Allow-Origin': origin } : {})
  };
  const fail = (status, code) => isForm
    ? new Response(page(MESSAGES[code]), { status, headers: { ...headers, 'Content-Type': 'text/html; charset=utf-8' } })
    : Response.json({ success: false, code, message: MESSAGES[code] }, { status, headers });

  if (request.method === 'OPTIONS' && allowed) {
    return new Response(null, { status: 204, headers: { ...headers, 'Access-Control-Allow-Methods': 'POST', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400' } });
  }
  if (request.method !== 'POST') return fail(405, 'rejected');
  if (!allowed) return fail(403, 'rejected');
  if (!isJson && !isForm) return fail(415, 'rejected');
  if (env.CONTACT_MAIL_ENABLED !== 'true' || !env.CONTACT_EMAIL || !env.CONTACT_RATE_LIMITER) return fail(503, 'closed');

  let mail;
  try {
    const data = await readBody(request, isJson);
    if (data && data.company_url) return fail(422, 'rejected');
    mail = prepareEmail(data);
  } catch { return fail(400, 'invalid'); }

  try {
    const { success } = await env.CONTACT_RATE_LIMITER.limit({ key: 'rivet-contact:' + (request.headers.get('CF-Connecting-IP') || 'unknown') });
    if (!success) return fail(429, 'busy');
    await env.CONTACT_EMAIL.send(mail);
  } catch (error) {
    // お客様の情報は記録に残さない。原因の種類だけを残す。
    console.error('contact mail failed', typeof error?.code === 'string' ? error.code : 'unknown');
    return fail(502, 'failed');
  }
  return isForm
    ? new Response(null, { status: 303, headers: { ...headers, Location: `${origin}/thanks.html` } })
    : Response.json({ success: true }, { headers });
}
