#!/usr/bin/env python3
"""
tools/check_site.py — Rivet公式サイト 夜間自律稼働向け 自動検証スクリプト

機能:
  1. Creative_Studio 共通 qa_check.py の実行＋土台ベースライン（既知 FAIL 26件・docs/pr-*）との差分判定
  2. 全HTMLの meta description / og:image（相対 vs 絶対URL）棚卸し
  3. Python Playwright による実ブラウザ機械検査（320x568 / 360x640 / 390x844 / 1280x720）
     - 自社配信(127.0.0.1)の HTTP 4xx/5xx・JS pageerror・console error と外部リソース(Google Fonts/Unsplash等)の分離
     - 横はみ出し(scrollWidth <= innerWidth + 1)とはみ出し要素の特定
     - スマホメニュー(.menu-toggle)の実寸(>=44x44)・クリック開閉・Escape閉鎖＆フォーカス復帰の自動テスト
     - スクリーンショット保存（必ず worktree 外の --out ディレクトリへ出力）
  4. 変更前/変更後の横並び比較画像生成（--compare モード）

使い方:
  python3 tools/check_site.py --out /tmp/night_rivet_20261218/before --baseline-mode
  python3 tools/check_site.py --out /tmp/night_rivet_20261218/after
  python3 tools/check_site.py --compare before.png after.png out_compare.png --title "スマホメニュー（390px）"
"""
import argparse
import http.server
import json
import os
import re
import socket
import socketserver
import subprocess
import sys
import threading
from html.parser import HTMLParser
from pathlib import Path

COMMON_QA_SCRIPT = (
    Path.home() / "Creative_Studio/.claude/skills/web-production/scripts/qa_check.py"
)

# origin/main (2f3c9ab) に既存で含まれる既知の qa_check FAIL（無関係な既存資産を夜間改変しないため分離）
KNOWN_BASELINE_FAILS = {
    "images/rivet_mascot.png",
    "images/rivet_mascot_cool.png",
    "images/rivet_mascot_front_view.png",
    "images/rivet_mascot_logo_black_green.png",
    "images/rivet_mascot_teaching_cat.png",
    "images/rivet_mascot_teaching_variation_1.png",
    "images/rivet_mascot_teaching_variation_2.png",
    "images/rivet_mascot_teaching_variation_3.png",
    "images/rivet_mascot_teaching_variation_4.png",
    "images/rivet_mascot_teaching_variation_5.png",
    "images/rivet_mascot_with_dog_colleague.png",
    "media-003.html",
}

EXTERNAL_DOMAINS = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "images.unsplash.com",
    "cdnjs.cloudflare.com",
    "unpkg.com",
)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        return


def serve_dir(root: Path):
    handler = lambda *a, **kw: QuietHandler(*a, directory=str(root), **kw)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    class ReuseTCPServer(socketserver.TCPServer):
        allow_reuse_address = True

    httpd = ReuseTCPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def run_qa_check_diff(root: Path):
    """Creative_Studio 共通 qa_check.py を実行し、docs/pr-* と既知ベースラインを分離する。"""
    if not COMMON_QA_SCRIPT.exists():
        return {"available": False, "new_fails": [], "known_fails": [], "ignored_pr_fails": []}

    proc = subprocess.run(
        [sys.executable, str(COMMON_QA_SCRIPT), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    lines = proc.stdout.splitlines()
    fails = []
    i = 0
    while i < len(lines):
        m = re.match(r"^\s*\[FAIL\]\s+(.+?)\s*$", lines[i])
        if m:
            f_path = m.group(1).strip()
            msg = lines[i + 1].strip() if i + 1 < len(lines) else ""
            fails.append((f_path, msg))
            i += 2
            continue
        i += 1

    ignored_pr, known, new_fails = [], [], []
    for f_path, msg in fails:
        if f_path.startswith("docs/pr-"):
            ignored_pr.append((f_path, msg))
        elif f_path in KNOWN_BASELINE_FAILS:
            # media-003.html の既知 ToDo 誤検知以外は新規 FAIL とみなす
            if f_path == "media-003.html" and "ToDo" not in msg:
                new_fails.append((f_path, msg))
            else:
                known.append((f_path, msg))
        else:
            new_fails.append((f_path, msg))

    return {
        "available": True,
        "exit_code": proc.returncode,
        "total_raw_fails": len(fails),
        "ignored_pr_fails": ignored_pr,
        "known_fails": known,
        "new_fails": new_fails,
    }


class MetaParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.metas = []

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            self.metas.append(dict(attrs))


def audit_meta(root: Path):
    summary = []
    for html_path in sorted(root.glob("*.html")):
        p = MetaParser()
        p.feed(html_path.read_text(encoding="utf-8", errors="replace"))
        desc = None
        og_img = None
        for m in p.metas:
            if (m.get("name") or "").lower() == "description":
                desc = m.get("content", "")
            if (m.get("property") or "").lower() == "og:image":
                og_img = m.get("content", "")
        og_status = "none"
        if og_img:
            og_status = "absolute" if og_img.startswith(("http://", "https://")) else "relative"
        summary.append(
            {
                "file": html_path.name,
                "has_description": bool(desc and desc.strip()),
                "og_image": og_img or "",
                "og_image_status": og_status,
            }
        )
    return summary


def is_external_url(url: str) -> bool:
    return any(d in url for d in EXTERNAL_DOMAINS)


def run_browser_checks(root: Path, pages: list[str], out_dir: Path, shot_menu: bool = False):
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    httpd, port = serve_dir(root)
    viewports = [(320, 568), (360, 640), (390, 844), (1280, 720)]
    results = []

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            for rel in pages:
                for w, h in viewports:
                    ctx = browser.new_context(
                        viewport={"width": w, "height": h},
                        device_scale_factor=2,
                    )
                    pg = ctx.new_page()
                    own_errors = []
                    ext_warnings = []
                    own_http_errors = []

                    def on_console(msg):
                        if msg.type == "error":
                            txt = msg.text
                            if any(d in txt for d in EXTERNAL_DOMAINS) or "ERR_NAME_NOT_RESOLVED" in txt:
                                ext_warnings.append(f"console: {txt[:140]}")
                            else:
                                own_errors.append(f"console: {txt[:160]}")

                    def on_response(resp):
                        if resp.status >= 400:
                            u = resp.url
                            if u.startswith(f"http://127.0.0.1:{port}/"):
                                own_http_errors.append(f"HTTP {resp.status}: {u}")
                            elif is_external_url(u):
                                ext_warnings.append(f"external HTTP {resp.status}: {u[:120]}")

                    pg.on("console", on_console)
                    pg.on("pageerror", lambda e: own_errors.append(f"pageerror: {str(e)[:160]}"))
                    pg.on("response", on_response)

                    url = f"http://127.0.0.1:{port}/{rel}"
                    try:
                        pg.goto(url, wait_until="domcontentloaded", timeout=20000)
                        try:
                            pg.wait_for_load_state("networkidle", timeout=6000)
                        except Exception:
                            ext_warnings.append("networkidle timeout (外部フォント/画像待機の可能性)")
                    except Exception as e:
                        own_errors.append(f"goto失敗: {str(e)[:160]}")
                        results.append(
                            {
                                "page": rel,
                                "width": w,
                                "height": h,
                                "own_errors": own_errors,
                                "own_http_errors": own_http_errors,
                                "ext_warnings": ext_warnings,
                                "overflow_px": None,
                                "offenders": [],
                                "broken_own_imgs": [],
                                "menu_check": None,
                            }
                        )
                        ctx.close()
                        continue

                    # ローダー終了・初期表示待機
                    pg.wait_for_timeout(1400)
                    # スクロールリビール発火（ページ下部まで一度通してから先頭へ戻す）
                    pg.evaluate(
                        """async () => {
                          const prev = document.documentElement.style.scrollBehavior;
                          document.documentElement.style.scrollBehavior = 'auto';
                          const step = Math.max(window.innerHeight * 0.9, 400);
                          const maxH = Math.min(document.documentElement.scrollHeight, 25000);
                          for (let y = 0; y <= maxH; y += step) {
                            window.scrollTo(0, y);
                            await new Promise(r => setTimeout(r, 60));
                          }
                          window.scrollTo(0, 0);
                          document.documentElement.style.scrollBehavior = prev;
                        }"""
                    )
                    pg.wait_for_timeout(500)

                    metrics = pg.evaluate(
                        """() => {
                          const docW = document.documentElement.scrollWidth;
                          const winW = window.innerWidth;
                          const overflowPx = Math.max(0, Math.round(docW - winW));
                          const offenders = [];
                          if (overflowPx > 1) {
                            document.querySelectorAll('body *').forEach(el => {
                              const r = el.getBoundingClientRect();
                              if (r.right > winW + 1 && r.width > 0 && offenders.length < 8) {
                                const id = el.id ? '#' + el.id : '';
                                const cls = el.className && typeof el.className === 'string'
                                  ? '.' + el.className.trim().split(/\\s+/).slice(0,2).join('.') : '';
                                offenders.push(`${el.tagName.toLowerCase()}${id}${cls}(right=${Math.round(r.right)},w=${Math.round(r.width)})`);
                              }
                            });
                          }
                          const brokenOwnImgs = [];
                          document.querySelectorAll('img').forEach(img => {
                            const src = img.getAttribute('src') || '';
                            if (!src.startsWith('http://') && !src.startsWith('https://')) {
                              if (img.complete && img.naturalWidth === 0) {
                                brokenOwnImgs.push(src);
                              }
                            }
                          });
                          const toggle = document.querySelector('.menu-toggle');
                          let toggleRect = null;
                          if (toggle) {
                            const r = toggle.getBoundingClientRect();
                            toggleRect = {
                              width: Math.round(r.width),
                              height: Math.round(r.height),
                              display: getComputedStyle(toggle).display,
                            };
                          }
                          return { overflowPx, offenders, brokenOwnImgs, toggleRect };
                        }"""
                    )

                    slug = rel.replace("/", "_").removesuffix(".html")
                    # ファーストビュー撮影
                    pg.screenshot(path=str(out_dir / f"{slug}_{w}_top.png"), full_page=False)
                    # フルページ撮影（index.html の Media セクションも個別に撮れるよう）
                    pg.screenshot(path=str(out_dir / f"{slug}_{w}_full.png"), full_page=True)
                    if rel == "index.html":
                        media_el = pg.query_selector("#media")
                        if media_el:
                            try:
                                media_el.scroll_into_view_if_needed()
                                pg.wait_for_timeout(400)
                                media_el.screenshot(path=str(out_dir / f"index_media_{w}.png"))
                                pg.evaluate("window.scrollTo(0, 0)")
                                pg.wait_for_timeout(200)
                            except Exception:
                                pass

                    # スマホメニュー自動検査（390px かつ .menu-toggle 存在時）
                    menu_check = None
                    if w == 390 and metrics["toggleRect"] is not None:
                        tr = metrics["toggleRect"]
                        menu_check = {
                            "toggle_width": tr["width"],
                            "toggle_height": tr["height"],
                            "size_ok": tr["width"] >= 44 and tr["height"] >= 44,
                            "opened": False,
                            "nav_links_visible": 0,
                            "closed_by_escape": False,
                            "focus_restored": False,
                        }
                        if tr["width"] > 0 and tr["height"] > 0:
                            try:
                                pg.locator(".menu-toggle").click(timeout=3000)
                                pg.wait_for_timeout(350)
                                open_state = pg.evaluate(
                                    """() => {
                                      const t = document.querySelector('.menu-toggle');
                                      const drawer = document.querySelector('.mobile-nav-drawer, .mobile-menu, [data-mobile-menu]');
                                      const expanded = t && t.getAttribute('aria-expanded') === 'true';
                                      const openCls = document.body.classList.contains('menu-open') || (drawer && drawer.classList.contains('is-open'));
                                      let visibleLinks = 0;
                                      if (drawer) {
                                        drawer.querySelectorAll('a').forEach(a => {
                                          const r = a.getBoundingClientRect();
                                          if (r.width > 0 && r.height > 0) visibleLinks++;
                                        });
                                      }
                                      return { opened: Boolean(expanded || openCls), visibleLinks };
                                    }"""
                                )
                                menu_check["opened"] = open_state["opened"]
                                menu_check["nav_links_visible"] = open_state["visibleLinks"]
                                if shot_menu and open_state["opened"]:
                                    pg.screenshot(
                                        path=str(out_dir / f"{slug}_{w}_menu_open.png"),
                                        full_page=False,
                                    )
                                pg.keyboard.press("Escape")
                                pg.wait_for_timeout(300)
                                close_state = pg.evaluate(
                                    """() => {
                                      const t = document.querySelector('.menu-toggle');
                                      const drawer = document.querySelector('.mobile-nav-drawer, .mobile-menu, [data-mobile-menu]');
                                      const expanded = t && t.getAttribute('aria-expanded') === 'true';
                                      const openCls = document.body.classList.contains('menu-open') || (drawer && drawer.classList.contains('is-open'));
                                      const focusRestored = document.activeElement === t;
                                      return { closed: !expanded && !openCls, focusRestored };
                                    }"""
                                )
                                menu_check["closed_by_escape"] = close_state["closed"]
                                menu_check["focus_restored"] = close_state["focusRestored"]
                            except Exception as e:
                                menu_check["error"] = str(e)[:120]

                    results.append(
                        {
                            "page": rel,
                            "width": w,
                            "height": h,
                            "own_errors": own_errors,
                            "own_http_errors": own_http_errors,
                            "ext_warnings": ext_warnings,
                            "overflow_px": metrics["overflowPx"],
                            "offenders": metrics["offenders"],
                            "broken_own_imgs": metrics["brokenOwnImgs"],
                            "menu_check": menu_check,
                        }
                    )
                    ctx.close()
            browser.close()
    finally:
        httpd.shutdown()

    return results


def make_comparison_image(before_path: Path, after_path: Path, out_path: Path, title: str):
    """変更前・変更後の2枚のPNGを横並びに合成する（見やすく枠・見出し付き）。"""
    from PIL import Image, ImageDraw, ImageFont

    b_img = Image.open(before_path).convert("RGB")
    a_img = Image.open(after_path).convert("RGB")

    # 横幅が大きすぎる場合は見やすいサイズにリサイズ（最大片側 720px）
    max_side_w = 720
    max_h_cap = 1600

    def fit(im):
        w, h = im.size
        if h > max_h_cap:
            im = im.crop((0, 0, w, max_h_cap))
            w, h = im.size
        if w > max_side_w:
            nh = int(h * (max_side_w / w))
            im = im.resize((max_side_w, nh), Image.Resampling.LANCZOS)
        return im

    b_img = fit(b_img)
    a_img = fit(a_img)

    pad = 24
    header_h = 56
    sub_h = 34
    gap = 28
    canvas_w = pad * 2 + b_img.width + gap + a_img.width
    body_h = max(b_img.height, a_img.height)
    canvas_h = header_h + sub_h + body_h + pad

    canvas = Image.new("RGB", (canvas_w, canvas_h), (246, 247, 249))
    draw = ImageDraw.Draw(canvas)

    font_candidates = [
        "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    font_title = font_sub = None
    for fp in font_candidates:
        if Path(fp).exists():
            try:
                font_title = ImageFont.truetype(fp, 22)
                font_sub = ImageFont.truetype(fp, 16)
                break
            except Exception:
                pass
    if font_title is None:
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    # 上部タイトルバー
    draw.rectangle([0, 0, canvas_w, header_h], fill=(20, 24, 31))
    draw.text((pad, 16), title, fill=(255, 255, 255), font=font_title)

    # BEFORE / AFTER ラベル
    bx = pad
    ax = pad + b_img.width + gap
    by = header_h + sub_h

    draw.rectangle([bx, header_h + 6, bx + b_img.width, by - 4], fill=(226, 232, 240))
    draw.text((bx + 12, header_h + 10), "変更前 (BEFORE)", fill=(51, 65, 85), font=font_sub)

    draw.rectangle([ax, header_h + 6, ax + a_img.width, by - 4], fill=(16, 185, 129))
    draw.text((ax + 12, header_h + 10), "変更後 (AFTER)", fill=(255, 255, 255), font=font_sub)

    canvas.paste(b_img, (bx, by))
    canvas.paste(a_img, (ax, by))
    draw.rectangle([bx, by, bx + b_img.width - 1, by + b_img.height - 1], outline=(203, 213, 225), width=2)
    draw.rectangle([ax, by, ax + a_img.width - 1, by + a_img.height - 1], outline=(16, 185, 129), width=2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    print(f"比較画像を保存: {out_path} ({out_path.stat().st_size / 1024:.1f}KB)")


def main():
    ap = argparse.ArgumentParser(description="Rivet公式サイト 自動検証スクリプト")
    ap.add_argument("--root", default=".", help="サイトルートディレクトリ")
    ap.add_argument("--out", default="/tmp/night_rivet_shots", help="スクショ出力先（worktree外を推奨）")
    ap.add_argument("--pages", default="", help="検査対象HTML（カンマ区切り）。空なら主要ページ")
    ap.add_argument("--all-pages", action="store_true", help="ルート直下の全HTMLを検査")
    ap.add_argument("--shot-menu", action="store_true", help="390pxスマホメニュー開状態のスクショも保存")
    ap.add_argument("--baseline-mode", action="store_true", help="既知バグ検出確認モード（FAILでも終了コード0）")
    ap.add_argument("--json-out", default="", help="JSONレポート出力先")
    ap.add_argument("--compare", nargs=3, metavar=("BEFORE", "AFTER", "OUT"), help="比較画像合成モード")
    ap.add_argument("--title", default="変更前 → 変更後 比較", help="比較画像タイトル")
    args = ap.parse_args()

    if args.compare:
        make_comparison_image(Path(args.compare[0]), Path(args.compare[1]), Path(args.compare[2]), args.title)
        return

    root = Path(args.root).resolve()
    out_dir = Path(args.out).resolve()

    if args.all_pages:
        pages = [p.name for p in sorted(root.glob("*.html"))]
    elif args.pages:
        pages = [p.strip() for p in args.pages.split(",") if p.strip()]
    else:
        default_pages = [
            "index.html",
            "contact.html",
            "about.html",
            "service-ai.html",
            "privacy.html",
            "thanks.html",
            "media-001.html",
        ]
        # media-006.html 以降があれば最新記事も自動追加
        extra_media = sorted(
            p.name for p in root.glob("media-*.html")
            if re.match(r"^media-(\d+)\.html$", p.name) and int(re.match(r"^media-(\d+)\.html$", p.name).group(1)) >= 6
        )
        pages = [p for p in default_pages if (root / p).exists()] + extra_media

    qa_res = run_qa_check_diff(root)
    meta_res = audit_meta(root)
    browser_res = run_browser_checks(root, pages, out_dir, shot_menu=args.shot_menu)

    failures = []
    for f_path, msg in qa_res.get("new_fails", []):
        failures.append(f"[qa_check 新規FAIL] {f_path}: {msg}")

    for r in browser_res:
        tag = f"{r['page']} @{r['width']}px"
        for e in r["own_errors"]:
            failures.append(f"[自社JS/Consoleエラー] {tag}: {e}")
        for e in r["own_http_errors"]:
            failures.append(f"[自社HTTPエラー] {tag}: {e}")
        if r["overflow_px"] is not None and r["overflow_px"] > 1:
            failures.append(f"[横はみ出し] {tag}: +{r['overflow_px']}px offenders={r['offenders']}")
        for img in r["broken_own_imgs"]:
            failures.append(f"[自社画像読込失敗] {tag}: {img}")
        mc = r["menu_check"]
        if mc is not None:
            if not mc["size_ok"]:
                failures.append(
                    f"[スマホメニュー寸法不足] {tag}: {mc['toggle_width']}x{mc['toggle_height']}px (要 >=44x44)"
                )
            elif not (mc["opened"] and mc["nav_links_visible"] > 0 and mc["closed_by_escape"] and mc["focus_restored"]):
                failures.append(f"[スマホメニュー動作不良] {tag}: {mc}")

    report = {
        "root": str(root),
        "qa_check": qa_res,
        "meta_summary": {
            "total_html": len(meta_res),
            "missing_description": [m["file"] for m in meta_res if not m["has_description"]],
            "og_image_relative": [m["file"] for m in meta_res if m["og_image_status"] == "relative"],
            "og_image_absolute": [m["file"] for m in meta_res if m["og_image_status"] == "absolute"],
            "og_image_none": [m["file"] for m in meta_res if m["og_image_status"] == "none"],
        },
        "browser_results": browser_res,
        "failures": failures,
    }

    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 64)
    print(f" Rivet 自動検証レポート ({len(pages)}ページ × 320px/360px/390px/1280px)")
    print("=" * 64)
    print(
        f" qa_check.py 差分判定: 新規FAIL {len(qa_res.get('new_fails', []))}件"
        f" / 既知ベースライン分離 {len(qa_res.get('known_fails', []))}件"
        f" / docs/pr-*除外 {len(qa_res.get('ignored_pr_fails', []))}件"
    )
    print(
        f" メタ棚卸し: HTML {len(meta_res)}件 / description欠落 {len(report['meta_summary']['missing_description'])}件"
        f" / og:image 絶対URL {len(report['meta_summary']['og_image_absolute'])}件"
        f" / 相対 {len(report['meta_summary']['og_image_relative'])}件"
    )
    print("-" * 64)
    if failures:
        print(f" 検出された FAIL ({len(failures)}件):")
        for f in failures:
            print(f"   - {f}")
    else:
        print(" 新規 FAIL: 0件（全機械検査 PASS）")
    print(f" スクショ出力先: {out_dir}")
    print("=" * 64)

    if failures and not args.baseline_mode:
        sys.exit(1)


if __name__ == "__main__":
    main()
