<?php
/**
 * 公式サイトの問い合わせフォームの受付。検査して、会社の受信箱へメールを1通送る。
 *
 * - メールを送信の仕組みに渡せた時だけ成功と返す。それ以外は必ず 4xx / 5xx で失敗と返す。
 * - 問い合わせの中身はサーバーに残さない（記録は日時・受付番号・結果の種類だけ）。
 * - 宛先・差出人・保存場所を、URLや入力や環境変数から変える手段は作らない。
 * - PHP 7.4 以上。設置・試験・戻し方は同じフォルダの README.md。
 */
declare(strict_types=1);

const MAIL_BOX = 'info@rivet-link.com';
const PHONE = '0562-51-3167';
/** 送信コマンド。引数は固定の値だけにし、入力は混ぜない（宛先は本文側の To から読ませる） */
const SENDMAIL = ['/usr/sbin/sendmail', '-t', '-i', '-f' . MAIL_BOX];

/** 許可する送信元 => 送信できた時に戻すページ（JSが無い場合） */
const ORIGINS = [
    'https://rivet-hp-orijinal.vercel.app' => 'https://rivet-hp-orijinal.vercel.app/thanks.html',
    'https://rivet-hp-orijinal-lny6.vercel.app' => 'https://rivet-hp-orijinal-lny6.vercel.app/thanks.html',
    'https://rivet-ai-websaite.pages.dev' => 'https://rivet-ai-websaite.pages.dev/thanks.html',
    // この2つには今 thanks.html が無い。404 に戻すと「届いたのに失敗」に見えるため、公開中の完了ページへ送る。
    'https://rivet-link.com' => 'https://rivet-hp-orijinal.vercel.app/thanks.html',
    'https://www.rivet-link.com' => 'https://rivet-hp-orijinal.vercel.app/thanks.html',
];

/** contact.html の選択肢と同じ値・同じ日本語 */
const CATEGORIES = [
    'ai-training' => '法人向けAI研修について',
    'ai-consulting' => 'AI導入支援について',
    'development' => 'システム・ツール開発について',
    'web-creative' => 'Web制作・クリエイティブについて',
    'recruit' => '採用について',
    'other' => 'その他',
];

/** 上限は script.js の CONTACT_LIMITS と同じ */
const NAME_MAX = 100;
const COMPANY_MAX = 100;
const EMAIL_MAX = 254;
const MESSAGE_MAX = 5000;

/** 同じ接続元からの上限：秒数 => 回数 */
const RATE_LIMITS = [600 => 5, 86400 => 20];
const LOG_KEEP_DAYS = 90;
const LOG_MAX_BYTES = 1000000;

ini_set('display_errors', '0');
ignore_user_abort(true);
main();

function main(): void
{
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    header('X-Robots-Tag: noindex');
    header('Vary: Origin, Accept');

    $origin = request_origin();
    if ($origin !== null) {
        header('Access-Control-Allow-Origin: ' . $origin);
    }

    $method = $_SERVER['REQUEST_METHOD'] ?? '';
    if ($method === 'OPTIONS' && $origin !== null) {
        header('Access-Control-Allow-Methods: POST');
        header('Access-Control-Allow-Headers: Accept, Content-Type');
        http_response_code(204);
        return;
    }
    $notHere = 'このページからは送信できません。株式会社Rivetの公式サイトのお問い合わせページから送信するか、お電話（' . PHONE . '）でご連絡ください。';
    if ($method !== 'POST') {
        header('Allow: POST');
        fail(405, 'method', $notHere);
        return;
    }

    $dir = storage_dir();
    $now = new DateTimeImmutable('now', new DateTimeZone('Asia/Tokyo'));
    $number = $now->format('Ymd-His') . '-' . bin2hex(random_bytes(2));

    if ($origin === null) {
        write_log($dir, $now, $number, '拒否:送信元');
        fail(403, 'origin', $notHere);
        return;
    }

    $input = read_input();
    $errors = validate($input);
    if ($errors !== []) {
        write_log($dir, $now, $number, '拒否:入力');
        fail(422, 'invalid', '次の項目をご確認ください。', $errors);
        return;
    }

    $rate = check_rate($dir, $now->getTimestamp());
    if ($rate === 'over') {
        write_log($dir, $now, $number, '拒否:回数');
        fail(429, 'rate', '短い時間に送信が続いたため、今回は送信できませんでした。しばらく待ってからもう一度送信してください。お急ぎの方は、お電話（' . PHONE . '）でご連絡ください。');
        return;
    }

    if (!send_mail($input, $origin, $now, $number, $rate === 'ok')) {
        write_log($dir, $now, $number, '送信失敗');
        fail(500, 'send_failed', 'お問い合わせを送信できませんでした。ブラウザの「戻る」で入力画面に戻り、少し待ってからもう一度送信するか、お電話（' . PHONE . '）でご連絡ください。');
        return;
    }

    write_log($dir, $now, $number, $input['trap'] ? '受付:疑い' : '受付');
    if (wants_json()) {
        header('Content-Type: application/json; charset=UTF-8');
        echo json_encode(['ok' => true]);
        return;
    }
    header('Location: ' . ORIGINS[$origin], true, 303);
}

/** 許可一覧にある送信元だけを返す。Origin が無い古いブラウザは Referer で見る。 */
function request_origin(): ?string
{
    $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
    if ($origin === '' && preg_match('~\Ahttps://[^/?#]+~', $_SERVER['HTTP_REFERER'] ?? '', $m)) {
        $origin = $m[0];
    }
    return isset(ORIGINS[$origin]) ? $origin : null;
}

function wants_json(): bool
{
    return strpos($_SERVER['HTTP_ACCEPT'] ?? '', 'application/json') !== false;
}

/** @return array{name:string,company:string,email:string,category:string,message:string,trap:bool} */
function read_input(): array
{
    $input = [];
    foreach (['name', 'company', 'email', 'category', 'message'] as $key) {
        $value = $_POST[$key] ?? '';
        // 配列や壊れた文字は「空」として扱い、入力不足で断る
        $value = is_string($value) && preg_match('//u', $value) ? $value : '';
        if ($key === 'message') {
            $value = str_replace(["\r\n", "\r"], "\n", $value);
        } else {
            // 1行の欄に混ざった改行・制御文字は空白にする（ヘッダーの差し込み防止）
            $value = trim_text(preg_replace('/[\p{Cc}\x{2028}\x{2029}]+/u', ' ', $value));
        }
        $input[$key] = $value;
    }
    $trap = $_POST['company_url'] ?? '';
    $input['trap'] = $trap !== '';
    return $input;
}

function trim_text(string $value): string
{
    // 後ろ側は空白の並びの先頭からだけ調べる（途中に大量の空白があっても遅くならない）
    return preg_replace('/\A[\s\p{Z}\x{FEFF}]++|(?<![\s\p{Z}\x{FEFF}])[\s\p{Z}\x{FEFF}]++\z/u', '', $value);
}

function length(string $value): int
{
    return (int) preg_match_all('/./us', $value);
}

/** 画面（script.js）と同じ文を返す */
function validate(array $input): array
{
    $errors = [];
    if ($input['name'] === '') {
        $errors['name'] = 'お名前を入力してください。';
    } elseif (length($input['name']) > NAME_MAX) {
        $errors['name'] = 'お名前は' . NAME_MAX . '文字以内で入力してください。';
    }
    if (length($input['company']) > COMPANY_MAX) {
        $errors['company'] = '貴社名は' . COMPANY_MAX . '文字以内で入力してください。';
    }
    if ($input['email'] === '') {
        $errors['email'] = 'メールアドレスを入力してください。';
    } elseif (strlen($input['email']) > EMAIL_MAX || !is_email($input['email'])) {
        $errors['email'] = 'メールアドレスの形をご確認ください（例：name@example.com）。';
    }
    if (!isset(CATEGORIES[$input['category']])) {
        $errors['category'] = 'お問い合わせ種別を選んでください。';
    }
    $count = length($input['message']);
    if (trim_text($input['message']) === '') {
        $errors['message'] = 'お問い合わせ内容を入力してください。';
    } elseif ($count > MESSAGE_MAX) {
        $errors['message'] = 'お問い合わせ内容は' . MESSAGE_MAX . '文字以内で入力してください（今は' . $count . '文字です）。';
    }
    return $errors;
}

/** ブラウザの type="email" と同じ形＋ドメインに点が必要。昔の携帯の「..」や「.@」も通す。 */
function is_email(string $value): bool
{
    $label = '[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?';
    return preg_match('/\A[a-zA-Z0-9.!#$%&\'*+\/=?^_`{|}~-]+@' . $label . '(?:\.' . $label . ')+\z/', $value) === 1;
}

/** 公開フォルダの1つ外。公開フォルダの中になる置き方なら使わない。 */
function storage_dir(): ?string
{
    $dir = dirname(__DIR__, 2) . '/contact-relay-data';
    $root = $_SERVER['DOCUMENT_ROOT'] ?? '';
    $public = $root === '' ? false : realpath($root);
    if ($public === false || strpos($dir . '/', rtrim($public, '/') . '/') === 0) {
        return null;
    }
    if (!is_dir($dir) && !@mkdir($dir, 0700)) {
        return null;
    }
    return is_writable($dir) ? $dir : null;
}

/**
 * 接続元ごとの回数を見る。IPは、このサーバーで作った乱数を混ぜたハッシュにして1日で消す。
 * 保存できない時は 'unavailable'。本物の問い合わせを止めないため送信は続け、メールに注意を書く。
 */
function check_rate(?string $dir, int $now): string
{
    $file = $dir === null ? false : @fopen($dir . '/rate.json', 'c+');
    if ($file === false || !flock($file, LOCK_EX)) {
        return 'unavailable';
    }
    @chmod($dir . '/rate.json', 0600);
    $data = json_decode((string) stream_get_contents($file), true);
    if (!is_array($data) || !is_string($data['salt'] ?? null) || !is_array($data['hits'] ?? null)) {
        $data = ['salt' => bin2hex(random_bytes(32)), 'hits' => []];
    }

    $keep = max(array_keys(RATE_LIMITS));
    foreach ($data['hits'] as $key => $times) {
        $times = array_values(array_filter((array) $times, static function ($t) use ($now, $keep) {
            return $t > $now - $keep;
        }));
        if ($times === []) {
            unset($data['hits'][$key]);
        } else {
            $data['hits'][$key] = $times;
        }
    }

    $ip = (string) @inet_pton($_SERVER['REMOTE_ADDR'] ?? '');
    // IPv4 が ::ffff:192.0.2.1 の形で渡るサーバーでは、IPv4 に戻してから数える
    if (strlen($ip) === 16 && strpos($ip, str_repeat("\0", 10) . "\xff\xff") === 0) {
        $ip = substr($ip, 12);
    }
    // IPv6 は1契約に /64 が配られるため、前半だけで数える
    $id = hash_hmac('sha256', strlen($ip) === 16 ? substr($ip, 0, 8) : $ip, $data['salt']);
    $hits = $data['hits'][$id] ?? [];
    $result = 'ok';
    foreach (RATE_LIMITS as $seconds => $max) {
        $recent = array_filter($hits, static function ($t) use ($now, $seconds) {
            return $t > $now - $seconds;
        });
        if (count($recent) >= $max) {
            $result = 'over';
        }
    }
    if ($result === 'ok') {
        $data['hits'][$id] = array_merge($hits, [$now]);
    }

    $json = json_encode($data);
    $saved = ftruncate($file, 0) && rewind($file) && fwrite($file, $json) === strlen($json);
    fclose($file);
    return $saved || $result === 'over' ? $result : 'unavailable';
}

/** 日時・受付番号・結果の種類だけを残す。名前・メール・本文・IPは書かない。 */
function write_log(?string $dir, DateTimeImmutable $now, string $number, string $result): void
{
    if ($dir === null) {
        return;
    }
    $oldest = 'log-' . $now->modify('-' . LOG_KEEP_DAYS . ' days')->format('Ymd') . '.txt';
    foreach (glob($dir . '/log-*.txt') ?: [] as $path) {
        if (basename($path) < $oldest) {
            @unlink($path);
        }
    }
    $path = $dir . '/log-' . $now->format('Ymd') . '.txt';
    // 外から記録を埋められても、メールとの照合に使う「受付」「送信失敗」は必ず残す
    if (strpos($result, '拒否') === 0 && is_file($path) && filesize($path) > LOG_MAX_BYTES) {
        return;
    }
    @file_put_contents($path, $now->format('Y-m-d H:i:s') . "\t" . $number . "\t" . $result . "\n", FILE_APPEND | LOCK_EX);
    @chmod($path, 0600);
}

function send_mail(array $input, string $origin, DateTimeImmutable $now, string $number, bool $rateWorks): bool
{
    $category = CATEGORIES[$input['category']];
    $subject = ($input['trap'] ? '【自動送信の疑い】' : '') . '【サイト問い合わせ】' . $category . '｜' . shorten($input['name'], 30) . ' 様'
        . ($input['company'] === '' ? '' : '（' . shorten($input['company'], 40) . '）');

    $lines = [];
    if ($input['trap']) {
        $lines[] = '【ご注意】人には見えない欄に入力がありました。自動送信の迷惑メールか、ブラウザの自動入力の可能性があります。本物のお問い合わせのこともあるので、内容を読んでから返信してください。';
        $lines[] = '';
    }
    array_push(
        $lines,
        '公式サイトのフォームからお問い合わせが届きました。',
        'このメールに返信すると、下のメールアドレスに届きます。',
        '',
        '■ 種別',
        $category,
        '',
        '■ お名前',
        $input['name'] . ' 様',
        '',
        '■ 会社名',
        $input['company'] === '' ? '入力なし' : $input['company'],
        '',
        '■ メールアドレス',
        $input['email'],
        '',
        '■ お問い合わせ内容',
        $input['message'],
        '',
        '----------',
        '受付番号：' . $number,
        '受付日時：' . $now->format('Y年n月j日 H:i') . '（日本時間）',
        '送信元：' . substr($origin, strlen('https://')),
        'お客様への自動返信は送っていません。'
    );
    if (!$rateWorks) {
        $lines[] = '【管理者へ】回数制限の保存場所に書き込めませんでした。設置手順の保存場所を確認してください。';
    }
    $body = str_replace("\n", "\r\n", implode("\n", $lines));

    return hand_over(implode("\n", [
        'To: ' . MAIL_BOX,
        'Subject: ' . encode_header($subject),
        'From: ' . MAIL_BOX,
        'Reply-To: ' . reply_address($input['email']),
        'MIME-Version: 1.0',
        'Content-Type: text/plain; charset=UTF-8',
        'Content-Transfer-Encoding: base64',
        // 受信側の不在通知などが、お客様へ自動で返信しないようにする
        'Auto-Submitted: auto-generated',
        '',
        chunk_split(base64_encode($body), 76, "\n"),
    ]));
}

/**
 * 送信コマンドへ渡し、終了コードが0の時だけ成功とする。
 * mail() は終了コード75（一時的な失敗）でも成功と返すため使わない。
 */
function hand_over(string $mail): bool
{
    if (!function_exists('proc_open')) {
        return false;
    }
    $null = ['file', '/dev/null', 'w'];
    $process = @proc_open(SENDMAIL, [['pipe', 'r'], $null, $null], $pipes);
    if (!is_resource($process)) {
        return false;
    }
    for ($sent = 0; $sent < strlen($mail); $sent += $bytes) {
        $bytes = @fwrite($pipes[0], substr($mail, $sent));
        if (!$bytes) {
            // 途中で切れたメールを送らせない
            proc_terminate($process);
            break;
        }
    }
    fclose($pipes[0]);
    return proc_close($process) === 0 && $sent === strlen($mail);
}

function shorten(string $value, int $max): string
{
    return length($value) <= $max ? $value : preg_replace('/\A(.{' . ($max - 1) . '}).*\z/us', '$1…', $value);
}

/** RFC 2047。文字の途中で切らないように、39バイト以下ずつ区切る（件名の行を規格の76文字以内に収める）。 */
function encode_header(string $value): string
{
    $parts = [''];
    foreach (preg_split('//u', $value, -1, PREG_SPLIT_NO_EMPTY) as $char) {
        if (strlen(end($parts)) + strlen($char) > 39) {
            $parts[] = '';
        }
        $parts[count($parts) - 1] .= $char;
    }
    return implode("\n ", array_map(static function ($part) {
        return '=?UTF-8?B?' . base64_encode($part) . '?=';
    }, $parts));
}

/** 「..」や末尾の点を含む昔の携帯アドレスは、引用符で囲まないと返信先として読めない */
function reply_address(string $email): string
{
    [$local, $domain] = explode('@', $email);
    $plain = preg_match('/\A[^.]+(?:\.[^.]+)*\z/', $local) === 1;
    return ($plain ? $local : '"' . $local . '"') . '@' . $domain;
}

/** $message と $errors は、このファイルに書いた固定の文と数字だけ */
function fail(int $status, string $code, string $message, array $errors = []): void
{
    http_response_code($status);
    if (wants_json()) {
        header('Content-Type: application/json; charset=UTF-8');
        echo json_encode(['ok' => false, 'code' => $code, 'errors' => (object) $errors], JSON_UNESCAPED_UNICODE);
        return;
    }
    header('Content-Type: text/html; charset=UTF-8');
    header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'");
    $list = '';
    if ($errors !== []) {
        $list = '<ul><li>' . implode('</li><li>', $errors) . '</li></ul><p>ブラウザの「戻る」で入力画面に戻れます。</p>';
    }
    echo <<<HTML
<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>送信できませんでした | 株式会社Rivet</title>
<style>
body{margin:0;background:#fff;color:#1a1a1a;font:16px/1.8 "Hiragino Sans","Noto Sans JP","Yu Gothic",sans-serif}
main{max-width:560px;margin:0 auto;padding:64px 24px}
.notice{border-left:3px solid #b42318;padding-left:20px;overflow-wrap:anywhere}
h1{margin:0 0 16px;font-size:24px;line-height:1.5;color:#b42318}
p{margin:0 0 16px}ul{margin:0 0 16px;padding-left:1.4em}
a{display:inline-flex;align-items:center;min-height:44px;font-size:18px;font-weight:700;color:#047857;white-space:nowrap}
</style>
</head>
<body><main><div class="notice">
<h1>送信できませんでした</h1>
<p>{$message}</p>
{$list}
<a href="tel:0562513167">0562-51-3167</a>
</div></main></body>
</html>
HTML;
}
