# お問い合わせフォームの受付

`contact.html` の送信 → この受付（Cloudflare Workers）→ `info@rivet-link.com` へ日本語の通知メール。
確認済みの宛先への送信なので、メールの追加料金はかからない（2026-12-26 公式の料金ページで確認）。

## 決まり
- お礼画面へ進むのは、メールの送信が成功したときだけ。
- 迷惑送信と判断したときも「届いたふり」はせず、電話を案内する。
- 問い合わせの中身は保存しない・記録に残さない。お客様への自動返信はしない。

## テスト
`node --test tools/contact-worker/handler.test.mjs`

## 最初の公開（社長の承認のあと・この順）
1. 作業前の DNS を控える：`dig` で `rivet-link.com` の MX・TXT・A、`_dmarc.rivet-link.com` の TXT
2. 宛先の登録：`npx wrangler email routing addresses create info@rivet-link.com`
   → 届いた確認メールのボタンを、受信箱を見られる人が押す
3. 送信専用の名前を足す：`npx wrangler email sending enable contact-form.rivet-link.com`
   （Email Routing は有効にしない。会社のメールの受信先が変わるおそれがある）
4. 1 と見比べる。`rivet-link.com` の MX・TXT・A が同じで、`_dmarc.rivet-link.com` が増えていないこと
   → 違ったら：`npx wrangler email sending disable contact-form.rivet-link.com` を実行し、増えた `_dmarc.rivet-link.com` は
   Cloudflare の DNS 画面で消して（外しても残るため）、もう一度 1 と見比べる。残すと会社の普段のメールが拒否されるおそれがある
5. このフォルダで `npx wrangler deploy`
6. 下のコマンドでテストを1通送り、受信・日本語・返信先を確かめる（迷惑メールの箱も見る）
   ```sh
   curl -sS https://rivet-contact.rivet-link.workers.dev/ \
     -H 'Origin: https://rivet-hp-orijinal.vercel.app' -H 'Content-Type: application/json' \
     --data '{"name":"送信テスト","company":"","email":"test@example.com","category":"other","message":"公開前の送信テストです。"}'
   ```
   `foo..bar@…` のような古い携帯の形のアドレスでも1通試す（本番で断られるなら画面の案内を足す）
7. 届いたのを見てから、サイト側の PR をマージする
8. 本番のページからもう1通送って確かめる

## 止め方
`wrangler.jsonc` の `CONTACT_MAIL_ENABLED` を `"false"` にして `npx wrangler deploy`。画面には電話の案内が出る。
サイト側だけを前の版へ戻さない（届かないのにお礼画面が出る、直す前の形に戻ってしまう）。

## 知っておくこと
- 「送れた」は Cloudflare が引き受けた時点。受信側で迷惑メールに入ることがあるので、公開後しばらくはその箱も見る
- 制限は同じ接続元で1分3件まで。大量のいたずらが来たら受付を止め、Turnstile（人間確認）を足す

## 変えるとき
- 宛先：`handler.mjs` の `RECIPIENT` と `wrangler.jsonc` の `destination_address` の両方（先に手順 2）
- サイトのドメイン：`handler.mjs` の `ORIGINS`
- 種別：`contact.html` と `handler.mjs` の `CATEGORIES`（ずれるとテストが落ちる）
