#!/usr/bin/env python3
"""外部配信の GSAP / ScrollTrigger / Lenis が読めないときのトップページの試験

通信はすべて遮断し、「読める」とした部品だけ下の小さな代役を返す（本物の動きは確かめない）。
実行: python3 -m unittest discover -s tools -p "test_library_fallback.py" -v
"""
import itertools
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

INDEX_URL = (Path(__file__).resolve().parents[1] / "index.html").as_uri()
PC = {"width": 1280, "height": 800}
MOBILE = {"width": 390, "height": 844}

# timeline().to は最終状態をすぐ反映する。registerPlugin / from / fromTo / to は呼び出しを記録する。
# fromTo は速さ (timeScale) だけを持つ動きを返し、to はその速さの変更だけをすぐ反映する。
FAKE_GSAP = """
window.gsapCalls = { registerPlugin: 0, from: [], fromTo: [], to: [] };
window.gsap = {
    registerPlugin() { gsapCalls.registerPlugin += 1; },
    from(target, vars) { gsapCalls.from.push(Boolean(vars.scrollTrigger)); },
    fromTo(target) {
        let speed = 1;
        const tween = {
            timeScale(value) {
                if (value === undefined) return speed;
                speed = value;
                return tween;
            },
        };
        gsapCalls.fromTo.push({ target, tween });
        return tween;
    },
    to(target, vars) {
        gsapCalls.to.push(Boolean(vars.scrollTrigger));
        if ('timeScale' in vars && target && typeof target.timeScale === 'function') {
            target.timeScale(vars.timeScale);
        }
    },
    utils: { toArray: (selector) => Array.from(document.querySelectorAll(selector)) },
    timeline() {
        const tl = {
            to(selector, vars) {
                document.querySelectorAll(selector).forEach((el) => {
                    if ('opacity' in vars) el.style.opacity = vars.opacity;
                    if ('width' in vars) el.style.width = vars.width;
                    if ('y' in vars) {
                        const y = typeof vars.y === 'number' ? `${vars.y}px` : vars.y;
                        el.style.transform = `translateY(${y})`;
                    }
                });
                if (vars.onComplete) vars.onComplete();
                return tl;
            },
        };
        return tl;
    },
};
"""
FAKE_SCROLL_TRIGGER = "window.ScrollTrigger = { refresh() {} };"
FAKE_LENIS = """
window.lenisCount = 0;
window.Lenis = class {
    constructor() { window.lenisCount += 1; }
    raf() {}
    start() {}
    stop() {}
};
"""
# 部品名: (URL に含まれる文字, 代役)
LIBRARIES = {
    "GSAP": ("/gsap.min.js", FAKE_GSAP),
    "ScrollTrigger": ("/ScrollTrigger.min.js", FAKE_SCROLL_TRIGGER),
    "Lenis": ("/lenis.min.js", FAKE_LENIS),
}
PARTIAL_SETS = [
    names
    for size in range(len(LIBRARIES))
    for names in itertools.combinations(LIBRARIES, size)
]

HERO_VISIBLE = """() => {
    const loader = document.querySelector('.loader');
    const style = loader && getComputedStyle(loader);
    const gone = !loader || style.display === 'none' || style.visibility === 'hidden'
        || loader.getBoundingClientRect().bottom <= 0;
    const seen = (selector) =>
        Number(getComputedStyle(document.querySelector(selector)).opacity) > 0.9;
    const words = Array.from(document.querySelectorAll('.hero-title .word'));
    const settled = words.length > 0 && words.every((word) =>
        Math.abs(new DOMMatrix(getComputedStyle(word).transform).m42) < 0.5);
    return gone && seen('main') && seen('.hero-subtitle') && settled;
}"""


class TestLibraryFallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def open_index(self, viewport, available):
        page = self.browser.new_page(viewport=viewport)
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def handle(route):
            for name in available:
                url_part, body = LIBRARIES[name]
                if url_part in route.request.url:
                    route.fulfill(content_type="text/javascript", body=body)
                    return
            route.abort()

        page.route("https://**/*", handle)
        page.goto(INDEX_URL, wait_until="load")
        return page, errors

    def test_pc_shows_content_when_libraries_are_missing(self):
        for available in PARTIAL_SETS:
            with self.subTest(available=available):
                page, errors = self.open_index(PC, available)
                try:
                    page.wait_for_function(HERO_VISIBLE)
                    # 動くボタンにマウスを乗せてもエラーにならない
                    page.evaluate(
                        "() => document.querySelectorAll('.magnetic').forEach((el) => {"
                        " el.dispatchEvent(new MouseEvent('mousemove'));"
                        " el.dispatchEvent(new MouseEvent('mouseleave')); })"
                    )
                    if "GSAP" in available and "ScrollTrigger" not in available:
                        # スクロール連動の部品が無いのに、要素を隠す動きを始めない
                        self.assertEqual(page.evaluate("gsapCalls.from"), [])
                    self.assertEqual(errors, [])
                finally:
                    page.close()

    def test_mobile_menu_works_when_libraries_are_missing(self):
        for available in PARTIAL_SETS:
            with self.subTest(available=available):
                page, errors = self.open_index(MOBILE, available)
                try:
                    page.click(".menu-toggle")
                    self.assertEqual(
                        page.get_attribute(".menu-toggle", "aria-expanded"), "true"
                    )
                    page.keyboard.press("Escape")
                    self.assertEqual(
                        page.get_attribute(".menu-toggle", "aria-expanded"), "false"
                    )
                    self.assertEqual(errors, [])
                finally:
                    page.close()

    def test_pc_keeps_normal_motion_when_all_libraries_load(self):
        page, errors = self.open_index(PC, tuple(LIBRARIES))
        try:
            page.wait_for_function(HERO_VISIBLE)
            self.assertEqual(page.evaluate("lenisCount"), 1)
            self.assertEqual(page.evaluate("gsapCalls.registerPlugin"), 1)
            self.assertIn(True, page.evaluate("gsapCalls.from"))
            self.assertIn(True, page.evaluate("gsapCalls.to"))
            self.assertFalse(
                page.evaluate("document.body.classList.contains('lightweight-mode')")
            )
            self.assertEqual(errors, [])
        finally:
            page.close()

    def test_pc_pauses_blog_cards_on_hover(self):
        page, errors = self.open_index(PC, tuple(LIBRARIES))
        try:
            speed_after = (
                "(type) => {"
                " const track = document.querySelector('.blog-track');"
                " if (type) track.dispatchEvent(new MouseEvent(type));"
                " return gsapCalls.fromTo.find((call) => call.target === track)"
                ".tween.timeScale(); }"
            )
            self.assertEqual(page.evaluate(speed_after, None), 1)
            self.assertEqual(page.evaluate(speed_after, "mouseenter"), 0)
            self.assertEqual(page.evaluate(speed_after, "mouseleave"), 1)
            self.assertEqual(errors, [])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
