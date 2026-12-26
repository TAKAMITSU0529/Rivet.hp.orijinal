#!/usr/bin/env python3
"""tools/media/build_media.py 単体テスト（ITEM-03）"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MEDIA_DIR = Path(__file__).resolve().parent
ROOT_DIR = MEDIA_DIR.parents[1]
sys.path.insert(0, str(MEDIA_DIR))
import build_media as bm  # noqa: E402


class DummyImages:
    def __init__(self, mapping=None):
        self.mapping = mapping or {}

    def use(self, name):
        return self.mapping.get(name)


class TestBuildMedia(unittest.TestCase):
    def test_og_image_absolute_default_and_custom(self):
        tpl = (ROOT_DIR / "media-template.html").read_text(encoding="utf-8")
        d = dict(
            title="テスト記事",
            tags=["AI活用"],
            tag="AI活用",
            date_dot="2026.12.18",
            minutes=3,
            lead="リード文",
            body="<div class=\"media-section\"><p>本文</p></div>",
            cover="images/media/006/01.webp",
            excerpt="リード文",
            source="2026-12-18_test.md",
        )
        out_default = bm.page_html(tpl, d)
        self.assertIn(
            '<meta property="og:image" content="https://rivet-link.com/images/media/006/01.webp">',
            out_default,
        )

        d_custom = dict(d, site_url="https://rivet-ai-websaite.pages.dev/")
        out_custom = bm.page_html(tpl, d_custom)
        self.assertIn(
            '<meta property="og:image" content="https://rivet-ai-websaite.pages.dev/images/media/006/01.webp">',
            out_custom,
        )

        d_no_cover = dict(d, cover=None)
        out_no_cover = bm.page_html(tpl, d_no_cover)
        self.assertNotIn('property="og:image"', out_no_cover)

    def test_nested_lists_ul_and_ol(self):
        md_lines = [
            "## 入れ子テスト",
            "- 親項目1",
            "  - 子項目1-a",
            "  - 子項目1-b",
            "- 親項目2",
            "  1. 手順A",
            "  2. 手順B",
            "",
            "1. 番号親1",
            "   - 番号子a",
            "2. 番号親2",
        ]
        _, body_html, _, _ = bm.render(md_lines, DummyImages())
        self.assertIn(
            "<ul><li>親項目1<ul><li>子項目1-a</li><li>子項目1-b</li></ul></li>"
            "<li>親項目2<ol><li>手順A</li><li>手順B</li></ol></li></ul>",
            body_html,
        )
        self.assertIn(
            "<ol><li>番号親1<ul><li>番号子a</li></ul></li><li>番号親2</li></ol>",
            body_html,
        )

    def test_single_level_list_with_blank_lines_preserved(self):
        md_lines = [
            "## 単層テスト",
            "1. 項目一",
            "",
            "2. 項目二",
        ]
        _, body_html, _, _ = bm.render(md_lines, DummyImages())
        self.assertIn("<ol><li>項目一</li><li>項目二</li></ol>", body_html)

    def test_emoji_stripped_symbols_kept(self):
        cleaned = bm.clean("🚀 AI導入のコツ ✨ ― 現場 → 成果・改善")
        self.assertEqual(cleaned, "AI導入のコツ ― 現場 → 成果・改善")

    def test_placeholder_image_memo_stripped_and_recorded(self):
        bm.DROPPED_PLACEHOLDERS.clear()
        md_lines = [
            "## テスト",
            "本文の前段です。",
            "[画像：「社長の頭の中」フォルダのスクリーンショット]",
            "[図解: システム構成図]",
            "本文の後段です。",
        ]
        _, body_html, _, _ = bm.render(md_lines, DummyImages())
        self.assertNotIn("スクリーンショット", body_html)
        self.assertNotIn("システム構成図", body_html)
        self.assertIn("本文の前段です。", body_html)
        self.assertIn("本文の後段です。", body_html)
        self.assertEqual(len(bm.DROPPED_PLACEHOLDERS), 2)

    def test_cli_rejects_draft_status(self):
        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "2026-12-18_draft.md"
            md_path.write_text(
                "---\nstatus: 下書き\n---\n# テスト下書き\n\n## 見出し\n本文です。\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(MEDIA_DIR / "build_media.py"), str(md_path), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("下書き", proc.stderr + proc.stdout)

    def test_cli_dry_run_with_cover_and_nested_list(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            img_path = td_path / "cover.png"
            Image.new("RGB", (800, 450), (16, 185, 129)).save(img_path)
            md_path = td_path / "2026-12-18_sample.md"
            md_path.write_text(
                "---\ntags: [AI活用]\n---\n# 表紙ありテスト記事\n\n"
                "![表紙](cover.png)\n\n"
                "リード文です。\n\n"
                "## セクション\n- 親\n  - 子\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(MEDIA_DIR / "build_media.py"),
                    str(md_path),
                    "--site-url",
                    "https://rivet-link.com",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
            self.assertIn("表紙: images/media/", proc.stdout)
            self.assertIn("--dry-run のため書き込みなし", proc.stdout)

    def test_links_tel_and_same_site(self):
        self.assertEqual(bm.inline("[0000-00-0000](tel:0000000000)"), '<a href="tel:0000000000">0000-00-0000</a>')
        self.assertEqual(bm.inline("[次の記事](media-008.html)"), '<a href="media-008.html">次の記事</a>')
        self.assertIn('target="_blank"', bm.inline("[外部](https://example.com/a)"))
        self.assertNotIn("<a ", bm.inline("[悪い例](javascript:alert)"))

    def test_title_break(self):
        self.assertEqual(bm.title_html("題<A>です"), "題&lt;A&gt;です")
        self.assertEqual(bm.title_html("AIの題", "AIの/題"), "<span>AIの</span><span>題</span>")
        with self.assertRaises(SystemExit):
            bm.title_html("AIの題", "AIの/別の題")

    def test_cta_default_and_tel(self):
        self.assertIn('href="contact.html"', bm.cta_html())
        self.assertIn('href="tel:0000000000"', bm.cta_html("0000-00-0000"))

    def test_tall_figure_class(self):
        imgs = DummyImages({"c.png": "x/01.webp", "f.png": "x/02.webp", "w.png": "x/03.webp"})
        imgs.tall = {"x/02.webp"}
        _, body, cover, _ = bm.render(["![表紙](c.png)", "", "## 見出し", "", "![縦](f.png)", "", "![横](w.png)"], imgs)
        self.assertEqual(cover, "x/01.webp")
        self.assertIn('<figure class="media-figure is-tall"><img src="x/02.webp"', body)
        self.assertIn('<figure class="media-figure"><img src="x/03.webp"', body)

    def run_dry(self, front):
        """設定欄の文字列から仮の原稿を作り、--dry-run で動かした結果を返す。"""
        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "2026-12-26_front-matter-sample.md"
            md_path.write_text(front + "# 見本の題\n\n本文です。\n", encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(MEDIA_DIR / "build_media.py"), str(md_path), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )

    def assert_rejected_as_draft(self, front):
        proc = self.run_dry(front)
        self.assertNotEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertIn("設定欄が下書きです", proc.stderr + proc.stdout)

    def test_cli_rejects_draft_status_list(self):
        for items in (["下書き"], ["draft"], ["未公開"], ["非公開"], ["AI活用", "下書き"]):
            with self.subTest(items=items):
                front = "---\nstatus:\n" + "".join(f"  - {x}\n" for x in items) + "---\n"
                self.assert_rejected_as_draft(front)

    def test_cli_rejects_quoted_draft_true(self):
        for value in ("true", '"true"', "'true'"):
            with self.subTest(value=value):
                self.assert_rejected_as_draft(f"---\ndraft: {value}\n---\n")

    def test_cli_accepts_non_draft(self):
        fronts = (
            "",
            "---\ndraft: false\n---\n",
            '---\ndraft: "false"\n---\n',
            "---\nstatus:\n  - 公開\n---\n",
        )
        for front in fronts:
            with self.subTest(front=front):
                proc = self.run_dry(front)
                self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
                self.assertIn("--dry-run のため書き込みなし", proc.stdout)

    def test_parse_tags_list_unchanged(self):
        _, tags, _, meta = bm.parse(
            '---\ntags:\n  - AI活用\n  - "業務改善"\nstatus:\n  - 公開\n---\n# 見本の題\n\n本文です。\n'
        )
        self.assertEqual(tags, ["AI活用", "業務改善"])
        self.assertEqual(meta["status"], "公開")

    def test_draft_writes_nothing(self):
        def snapshot(root):
            return {
                str(p.relative_to(root)): p.read_bytes() if p.is_file() else None
                for p in root.rglob("*")
            }

        for front in ("status:\n  - 下書き\n", 'draft: "true"\n'):
            with self.subTest(front=front), \
                    tempfile.TemporaryDirectory() as root_td, tempfile.TemporaryDirectory() as src_td:
                # 判定が壊れても本物のサイトに書かないよう、書き出し先を一時フォルダに替える
                root = Path(root_td)
                for name in ("media-template.html", "index.html"):
                    shutil.copyfile(ROOT_DIR / name, root / name)
                md_path = Path(src_td) / "2026-12-26_front-matter-sample.md"
                md_path.write_text(f"---\n{front}---\n# 見本の題\n\n本文です。\n", encoding="utf-8")
                before = snapshot(root)
                with mock.patch.object(bm, "ROOT", root), \
                        mock.patch.object(sys, "argv", ["build_media.py", str(md_path)]):
                    with self.assertRaises(SystemExit) as cm:
                        bm.main()
                self.assertIn("設定欄が下書きです", str(cm.exception.code))
                self.assertEqual(snapshot(root), before)


if __name__ == "__main__":
    unittest.main()
