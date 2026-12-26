"""フォームを実ブラウザで試す。流し方は ../README.md

公開中のURLの名前を手元の模擬サーバーへ向けるので、公開サイトにも本物の受付にも届かない。
SITE_DIR で別の版のサイトを、SHOTS で画像の保存先を指定できる。
"""
import json, os, re, ssl, subprocess, sys, tempfile, unittest, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PORT = 8443
MAIN = "https://rivet-hp-orijinal.vercel.app"
PAGES = "https://rivet-ai-websaite.pages.dev"
SHOTS = os.environ.get("SHOTS")
SITE = Path(os.environ.get("SITE_DIR", HERE.parents[2]))
CDN = ["cdnjs.cloudflare.com", "unpkg.com", "fonts.googleapis.com", "fonts.gstatic.com"]
HOSTS = ["rivet-link.com", MAIN[8:], PAGES[8:]]
# 名前の解決は、手元の3つと見た目用の配信元だけ。ほかは必ず失敗させる
RULES = ", ".join([f"MAP {h}:443 127.0.0.1:{PORT}" for h in HOSTS] + ["MAP * ~NOTFOUND"] + [f"EXCLUDE {h}" for h in CDN + ["127.0.0.1"]])


def local(path, data=None):
    body = None if data is None else json.dumps(data).encode()
    context = ssl._create_unverified_context()
    with urllib.request.urlopen(f"https://127.0.0.1:{PORT}{path}", body, context=context) as r:
        return json.loads(r.read())


class ContactForm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        key, cert = f"{cls.tmp.name}/key.pem", f"{cls.tmp.name}/cert.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                        "-days", "2", "-subj", "/CN=localhost"], check=True, capture_output=True)
        cls.server = subprocess.Popen(["node", str(HERE / "server.mjs")], stdout=subprocess.PIPE, text=True,
                                      env={**os.environ, "TLS_KEY": key, "TLS_CERT": cert, "PORT": str(PORT), "SITE_DIR": str(SITE)})
        assert cls.server.stdout.readline().strip() == "ready"
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(args=[f"--host-resolver-rules={RULES}"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.kill()
        cls.server.wait()
        cls.server.stdout.close()
        cls.tmp.cleanup()

    def open(self, mode="php", exit_code=0, js=True, width=1280, site=MAIN):
        local("/__control", {"mode": mode, "exitCode": exit_code})
        context = self.browser.new_context(ignore_https_errors=True, java_script_enabled=js, viewport={"width": width, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(8000)
        self.page_errors = []
        page.on("pageerror", lambda e: self.page_errors.append(str(e)))
        page.goto(f"{site}/contact.html")
        if js:
            page.wait_for_selector("body.loaded")
        return page

    def fill(self, page, **extra):
        values = {"name": "試験 太郎", "company": "株式会社サンプル", "email": "test@example.com", "message": "①㎡ 😀\n2行目", **extra}
        for key, value in values.items():
            page.fill(f"#{key}", value)
        page.select_option("#category", "ai-consulting")

    def press(self, page):
        page.click(".submit-btn")

    def shot(self, page, name):
        if SHOTS:
            page.wait_for_timeout(1200)
            page.screenshot(path=f"{SHOTS}/{name}.png")

    def assert_failed(self, page, heading, timeout=8000):
        """失敗が見え、入力が残り、もう一度押せて、完了ページへ進んでいない"""
        status = page.locator("[data-form-status]")
        status.wait_for(state="visible", timeout=timeout)
        self.assertEqual(status.locator("strong").inner_text(), heading)
        self.assertEqual(status.locator("a").get_attribute("href"), "tel:0562513167")
        self.assertIn("入力内容はこの画面に残っています", status.inner_text())
        self.assertIn("contact", page.url)
        self.assertEqual(page.input_value("#name"), "試験 太郎")
        self.assertEqual(page.input_value("#message"), "①㎡ 😀\n2行目")
        self.assertIsNone(page.get_attribute(".submit-btn", "aria-disabled"))
        self.assertEqual(page.inner_text(".submit-btn .btn-text"), "もう一度送信する")
        self.assertTrue(status.evaluate("e => { const r = e.getBoundingClientRect(); return document.activeElement === e && r.top >= 0 && r.bottom <= innerHeight }"))
        # 「もう一度送信する」まで画面に入っている
        self.assertTrue(page.locator(".submit-btn").evaluate("e => e.getBoundingClientRect().bottom <= innerHeight"))
        self.assertEqual(self.page_errors, [])

    def test_success_only_after_mail_is_delivered(self):
        for site in (MAIN, PAGES):
            page = self.open(site=site)
            self.fill(page)
            self.press(page)
            page.wait_for_url(re.compile(r"/thanks"))
            state = local("/__mails")
            self.assertEqual(len(state["mails"]), 1)
            self.assertEqual(state["mails"][0]["headers"]["subject"], ["【サイト問い合わせ】AI導入支援について｜試験 太郎 様（株式会社サンプル）"])
            self.assertIn("①㎡ 😀\r\n2行目", state["mails"][0]["text"])
            self.assertIn("送信元：" + site[8:], state["mails"][0]["text"])
            self.assertEqual(self.page_errors, [])

    def test_send_failure_then_retry(self):
        page = self.open(exit_code=1)
        self.fill(page)
        self.press(page)
        self.assert_failed(page, "送信できませんでした")
        self.assertEqual(local("/__mails")["mails"], [])
        self.shot(page, "failed-1280")
        local("/__control", {})
        self.press(page)
        page.wait_for_url(re.compile(r"/thanks"))
        self.assertEqual(len(local("/__mails")["mails"]), 1)

    def test_no_answer_and_unfinished_answer_time_out(self):
        for mode in ("hang", "stall"):
            page = self.open(mode)
            self.fill(page)
            self.press(page)
            self.assert_failed(page, "送信できたか確認できませんでした", 25000)
            self.assertIn("時間がかかりすぎた", page.inner_text("[data-form-status]"))

    def test_unreadable_answers_are_not_success(self):
        for mode in ("html", "html403", "odd", "drop"):
            page = self.open(mode)
            self.fill(page)
            self.press(page)
            self.assert_failed(page, "送信できたか確認できませんでした")

    def test_rate_limit(self):
        page = self.open(exit_code=1)
        self.fill(page)
        for _ in range(5):
            self.press(page)
            self.assert_failed(page, "送信できませんでした")
        self.press(page)
        page.get_by_text("短い時間に送信が続いた").wait_for()
        self.assert_failed(page, "送信できませんでした")

    def test_hidden_field_is_marked_and_delivered(self):
        page = self.open()
        self.fill(page)
        page.eval_on_selector("[name=company_url]", "e => e.value = 'https://example.com'")
        self.press(page)
        page.wait_for_url(re.compile(r"/thanks"))
        self.assertTrue(local("/__mails")["mails"][0]["headers"]["subject"][0].startswith("【自動送信の疑い】"))

    def test_double_press_sends_once(self):
        page = self.open("slow")
        self.fill(page)
        page.dblclick(".submit-btn")
        page.press("#name", "Enter")
        self.assertEqual(page.get_attribute(".submit-btn", "aria-disabled"), "true")
        self.assertEqual(page.inner_text(".submit-btn .btn-text"), "送信中…")
        page.wait_for_url(re.compile(r"/thanks"))
        state = local("/__mails")
        self.assertEqual((state["posts"], len(state["mails"])), (1, 1))

    def test_back_button_then_send_again(self):
        page = self.open()
        self.fill(page)
        self.press(page)
        page.wait_for_url(re.compile(r"/thanks"))
        page.go_back()
        page.wait_for_selector("body.loaded")
        self.assertIsNone(page.get_attribute(".submit-btn", "aria-disabled"))
        self.assertEqual(page.inner_text(".submit-btn .btn-text"), "SEND MESSAGE")
        self.fill(page)
        self.press(page)
        page.wait_for_url(re.compile(r"/thanks"))
        self.assertEqual(len(local("/__mails")["mails"]), 2)

    def test_restored_page_is_not_stuck_in_sending(self):
        page = self.open("hang")
        self.fill(page)
        self.press(page)
        self.assertEqual(page.inner_text(".submit-btn .btn-text"), "送信中…")
        page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
        self.assertIsNone(page.get_attribute(".submit-btn", "aria-disabled"))
        self.assertEqual(page.inner_text(".submit-btn .btn-text"), "SEND MESSAGE")

    def test_field_errors(self):
        page = self.open()
        self.press(page)
        self.assertEqual(page.locator(".form-error:visible").all_inner_texts(),
                         ["お名前を入力してください。", "メールアドレスを入力してください。", "お問い合わせ種別を選んでください。", "お問い合わせ内容を入力してください。"])
        self.assertEqual(page.evaluate("document.activeElement.id"), "name")
        self.assertIn("contact", page.url)
        self.fill(page, email="test@example", message="あ" * 5001)
        self.assertEqual(page.locator(".form-error:visible").count(), 0)
        self.press(page)
        self.assertEqual(page.locator(".form-error:visible").all_inner_texts(),
                         ["メールアドレスの形をご確認ください（例：name@example.com）。", "お問い合わせ内容は5000文字以内で入力してください（今は5001文字です）。"])
        self.assertEqual(local("/__mails")["posts"], 0)
        # 画面の検査をすり抜けても、受付の返した理由が同じ場所に出る
        self.fill(page)
        page.evaluate("document.querySelector('#category option:checked').value = 'x'")
        self.press(page)
        page.locator("#category-error:visible").wait_for()
        self.assertEqual(page.evaluate("document.activeElement.id"), "category")

    def test_without_javascript(self):
        for site in (MAIN, PAGES):
            page = self.open(js=False, site=site)
            self.fill(page)
            self.press(page)
            page.wait_for_url(re.compile(re.escape(site) + "/thanks"))
            self.assertEqual(len(local("/__mails")["mails"]), 1)
        self.shot(page, "nojs-thanks-1280")
        page = self.open(js=False, exit_code=1, width=390)
        self.shot(page, "nojs-form-390")
        self.fill(page)
        self.press(page)
        page.get_by_role("heading", name="送信できませんでした").wait_for()
        self.assertEqual(page.locator("a").get_attribute("href"), "tel:0562513167")
        self.assertEqual(local("/__mails")["mails"], [])
        self.shot(page, "nojs-failed-390")

    def test_other_origin_is_refused(self):
        page = self.open()
        page.goto(f"{MAIN}/thanks.html")
        call = "() => fetch('https://rivet-link.com/forms/contact.php', {method: 'POST', body: new URLSearchParams({name: 'x'})}).then(r => r.status, () => 'blocked')"
        self.assertEqual(page.evaluate(call), 422)
        page.goto("https://rivet-link.com/forms/contact.php")
        page.set_content("<iframe sandbox='allow-scripts'></iframe>")  # 送信元が null になる
        self.assertEqual(page.frames[1].evaluate(call), "blocked")

    def test_layout(self):
        for width in (320, 390, 768, 1280):
            page = self.open("slow", exit_code=1, width=width)
            self.press(page)
            self.shot(page, f"fields-{width}")
            self.fill(page)
            self.press(page)
            self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.cursor-outline')).backdropFilter"), "none")
            self.shot(page, f"sending-{width}")
            self.assert_failed(page, "送信できませんでした")
            self.shot(page, f"failed-{width}")
            self.assertEqual(page.evaluate("[...document.querySelectorAll('.form-card, .form-card .form-status, .form-card .btn')].filter(e => e.getBoundingClientRect().right > innerWidth).length"), 0)
            # 電話番号が1行で、画面からはみ出さない
            self.assertTrue(page.locator(".phone-link").evaluate("e => { const r = document.createRange(); r.selectNodeContents(e.lastChild); const b = r.getBoundingClientRect(); return b.height < 60 && b.left >= 0 && b.right <= innerWidth && document.documentElement.scrollWidth <= innerWidth }"))
            text = page.locator(".submit-btn .btn")
            self.assertLessEqual(text.evaluate("e => e.scrollWidth - e.clientWidth"), 1)

    def test_other_pages_have_no_script_errors(self):
        page = self.open()
        for file in sorted(SITE.glob("*.html")):
            page.goto(f"{MAIN}/{file.name}")
            self.assertEqual(self.page_errors, [], file.name)

    def test_stopped_version(self):
        html = (SITE / "contact.html").read_text(encoding="utf-8")
        part = (HERE.parent / "stopped-form.txt").read_text(encoding="utf-8")
        html, count = re.subn(r"            <form .*?</form>\n", lambda _: part, html, flags=re.S)
        self.assertEqual(count, 1)
        page = self.open()
        page.route("**/contact.html", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8"))
        page.goto(f"{MAIN}/contact.html")
        page.wait_for_selector("body.loaded")
        self.assertEqual(page.locator("form").count(), 0)
        page.get_by_text("フォームでの受付を停止しています").scroll_into_view_if_needed()
        self.shot(page, "stopped-1280")
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
