# 問い合わせフォームの受付

`contact.html` のフォームを受け取り、`info@rivet-link.com` へメールを1通送る小さなPHPです。
メールを送信の仕組みに渡せた時だけ成功と返し、画面はその時だけ `thanks.html` へ進みます。

| ファイル | 役目 |
|---|---|
| `contact.php` | 受付の本体。サーバーに置くのはこの1つだけ |
| `stopped-form.txt` | 受付を止める時に、フォームと置き換える案内 |
| `tests/` | 試験。サーバーには置かない |

公開リポジトリなので、サーバーのユーザー名・絶対パス・担当者名・社内の連絡先は書かないでください。

## 決まり

- 置き場所：`https://rivet-link.com/forms/contact.php`（PHP 7.4以上）
- 送信元：`contact.php` の `ORIGINS` にあるURLだけ。Vercelの確認用URLからは送れません（正しい動き）。サイトのURLが増えたらここに足します。
- 回数：同じ接続元から10分に5回、1日に20回まで。
- サーバーに残すもの：公開フォルダの1つ外にできる `contact-relay-data` に、次の2つだけ。
  - `log-日付.txt`：日時・受付番号・結果の種類。90日を過ぎた分は、次に送信があった時に消えます。
  - `rate.json`：接続元のハッシュと時刻。1日を過ぎた分は、次に送信があった時に消えます。
- 名前・メールアドレス・本文・IPアドレスはサーバーに残しません。相手への自動返信もしません。
- 種別・上限・文を変える時は `contact.html`・`script.js`・`contact.php` をそろえます（試験で食い違いが分かります）。

## 公開の順番（必ずこの順）

それぞれの段階の前に、責任者の承認を取ります。

1. サーバーの準備を見る
   - Web側のPHPが7.4以上であること。
   - Web側のPHPで `proc_open` が使えること（設定の `disable_functions` に入っていないこと）。
   - 送信コマンドが `/usr/sbin/sendmail` にあること。違う場所なら `contact.php` の `SENDMAIL` を直してから置きます。どちらかが欠けると、受付は毎回「送信できませんでした」と返します（届いたとは見せません）。
   - 通信がCloudflareなどを経由していないこと。経由していると全員が同じ接続元に見え、回数制限が本物の問い合わせまで止めます。経由しているなら、設置の前に数え方を直します。
2. `contact.php` だけを、公開フォルダの中の `forms/` に置く
   - ブラウザで開くと「送信できませんでした」の画面が出ること（送信以外は断るのが正しい動き）。
   - もとのサイトの表示が変わっていないこと。
3. 架空データで1通だけ試し、ふだん読んでいる受信箱に届くことを見る

   ```sh
   curl -i https://rivet-link.com/forms/contact.php \
     -H 'Origin: https://rivet-hp-orijinal.vercel.app' -H 'Accept: application/json' \
     --data-urlencode 'name=試験 太郎' --data-urlencode 'email=test@example.com' \
     --data-urlencode 'category=other' --data-urlencode 'message=設置の試験です'
   ```

   - `{"ok":true}` が返り、メールが迷惑メールに入っていないこと。
   - メールに「【管理者へ】回数制限の保存場所…」が無いこと。
   - `contact-relay-data` が公開フォルダの外にあり、記録の受付番号がメールと合うこと。
4. サイトを公開する（`main` へのマージでVercelの2つ、続けて `pages.dev` を手動で）
   - `pages.dev` には `.vercelignore` が効きません。公開するフォルダから `tools/` を外してください。
   - `pages.dev` が古いままだと、そこだけ受付につながらないままになります。
5. 3つの公開URLのフォームから架空データで1通ずつ送り、3通とも届くことを見る。1通でも届かなければ完了にしません。

## 届いているかの確かめ方

成功は「自社のメールサーバーが預かった」までです。送信コマンドの終了コードが0の時だけ成功とし、75（一時的な失敗）を含むほかの値はすべて失敗と返します。75の後にサーバーが送り直した時は、失敗と出たのに届くことや、同じ内容が2通届くことがあります。
預かった後に受信箱までの間で消えた分は、この受付では分かりません。
月に1回と、PHP・WordPress・DNS・メール設定を変えた後に、架空データで1通送って受信箱を見ます。
記録に「受付」があるのにメールに無い受付番号が、途中で消えた問い合わせです。
記録がその日に約1MBを超えると「拒否」の行だけ書かなくなります。「受付」と「送信失敗」は書き続けます。

## 戻し方

- 受付の不具合：`contact.php` を直前の版に戻す。
- すぐ直らない時：`contact.html` の `<form …>` から `</form>` までを `stopped-form.txt` の中身に置き換え、3つの公開先すべてに出す。
- **Vercelの「前の版に戻す」で、この受付を入れる前の版に戻さないこと。** フォームが受付につながらなくなります。

## 試験

本物のPHP（WebAssembly版の7.4と8.0）で `contact.php` をそのまま動かします。メールの送信コマンドは試験側で必ず偽物に替わり、`contact.php` には切り替えの仕組みがありません。
ブラウザの試験は公開URLの名前を手元のサーバーへ向けるので、本物には届きません。

```sh
# 道具はリポジトリの外に入れる
mkdir -p /tmp/php-wasm && (cd /tmp/php-wasm && npm init -y && npm i @php-wasm/node@3.1.72 @php-wasm/universal@3.1.72)
export PHP_WASM_DIR=/tmp/php-wasm

node --test --test-force-exit tools/contact-relay/tests/relay.test.mjs
python3 tools/contact-relay/tests/browser_test.py   # Playwright と openssl が必要。約3分
```
