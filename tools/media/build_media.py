#!/usr/bin/env python3
"""Rivet 公式サイト Media 記事ビルダー

社長が渡した「原稿（Markdown）＋画像」から、
  - media-NNN.html（記事ページ）
  - images/media/NNN/*.webp（画像。横1600pxまで縮めて WebP 化）
  - index.html の Media 欄の先頭カード
を作る。手順の全体は同じフォルダの README.md。

使い方:
  python3 tools/media/build_media.py <原稿.md または 原稿の入ったフォルダ> [--tag AI活用] [--date 2026-12-09]
         [--image-dir <画像を探す追加フォルダ>] [--dry-run] [--force]

原稿の書き方（Obsidian のままでよい）:
  - 「# タイトル」が記事の題（無ければ止まる）
  - 先頭の設定欄（--- で囲んだ YAML）と、題の直後の社内メモの引用（> 元ネタ… > 生成：…）は載せない
  - 本文中の「tags: #a #b」の行も載せない（タグとして使う）
  - 最初の「## 見出し」より前の文章がリード文
  - 画像は ![[画像.png]]（Obsidian）か ![説明](画像.png)。最初の画像は表紙とカードに使い、本文には出さない
  - 画像の直後の「*斜体の一文*」は画像の説明（キャプション）になる
  - 日付はファイル名先頭の YYYY-MM-DD（無ければ設定欄の date/created、それも無ければ今日）
  - 設定欄に draft: true、または status に「下書き」「draft」「未公開」があれば作らずに止まる
  - リンクは https:// のほか、電話 [0000-00-0000](tel:0000000000) と、同じサイトの記事 [題](media-007.html) も使える
  - 設定欄の title_break に「/」区切りで題を書くと、題の改行が語の途中で切れなくなる（つなげると題と同じになること）
  - --tel を付けると、記事横の相談ボタンが電話になる（付けなければ今までどおり contact.html）
"""
import argparse, datetime, hashlib, html, re, sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
VAULT_IMG_DIRS = [
    Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/valt/07_🎨_コンテンツ素材/画像生成",
    Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/valt/07_🎨_コンテンツ素材",
]
INTERNAL = re.compile(r"(^(元ネタ|生成|社内メモ|メモ|音声メモ|録音|下書き|tags?)\s*[：:]|/x-post)", re.I)  # 「ラベル：」で始まる行だけを社内メモとみなす
BODY_INTERNAL = re.compile(r"(^(元ネタ|生成|社内メモ)\s*[：:]|/x-post)")  # 本文の途中の引用でも、これがあれば載せない
PLACEHOLDER_IMG_LINE = re.compile(r"^\[(画像|図|図解|写真|スクショ|スクリーンショット)\s*[：:].+\]$")
DROPPED = []
DROPPED_PLACEHOLDERS = []
TAGS_LINE = re.compile(r"^tags?:\s*(#\S+(\s+#\S+)*)\s*$", re.I)
DRAFT_STATUS = re.compile(r"(下書き|draft|未公開|非公開)", re.I)
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
CARD_MARK = "<!-- MEDIA:AUTO-CARDS (build_media.py が新しい記事をここに足す) -->"
DEFAULT_SITE_URL = "https://rivet-link.com"
# 絵文字（社長判定「絵文字はチープ」）。記号の ― ・ → などは残す
EMOJI = re.compile("[\U0001F000-\U0001FAFF\uFE0F\u200D\u20E3"
                   "⌚⌛⏩⏪⏫⏬⏰⏳◽◾☔☕♈♉♊♋♌♍♎♏♐♑♒♓♿⚓⚡⚪⚫⚽⚾⛄⛅⛎⛔⛪⛲⛳⛵⛺⛽✅✊✋✨❌❎❓❔❕❗➕➖➗➰➿⬛⬜⭐⭕]")


def esc(s):
    return html.escape(s, quote=True)


def clean(s):
    return re.sub(r"\s{2,}", " ", EMOJI.sub("", s)).strip()


def resolve_og_image(cover, site_url=DEFAULT_SITE_URL):
    """og:image 用の絶対URLを組み立てる（表紙が無ければ空文字）。"""
    if not cover:
        return ""
    if re.match(r"^https?://", cover, re.I):
        return cover
    base = (site_url or DEFAULT_SITE_URL).rstrip("/")
    return f"{base}/{cover.lstrip('/')}"


def inline(s):
    """Markdown の行内記法 → HTML（先にエスケープしてから置換するので、原稿の < > & は無害になる）。"""
    s = esc(clean(s))
    codes = []

    def keep_code(m):  # `コード` の中身は後の置換から守る
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"
    s = re.sub(r"`([^`]+)`", keep_code, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    # 和文は前後が文字でも強調にする（*強調*）。** は上で処理済み
    s = re.sub(r"(?<!\*)\*(?![\s*])(.+?)(?<![\s*])\*(?!\*)", r"<em>\1</em>", s)
    links = []

    def keep_link(html_a):
        links.append(html_a)
        return f"\x01{len(links) - 1}\x01"
    s = re.sub(r"\[([^\]]+)\]\((tel:[0-9+\-]+|media-\d{3}\.html)\)",  # 電話と、同じサイトの記事（別タブにしない）
               lambda m: keep_link(f'<a href="{m.group(2)}">{m.group(1)}</a>'), s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
               lambda m: keep_link(f'<a href="{m.group(2)}" target="_blank" rel="noopener">{m.group(1)}</a>'), s)
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)   # [[ノート|表示名]] → 表示名
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)              # [[ノート]] → ノート
    # 地の文の URL をリンクに。URL に使える半角の文字だけを拾う（直後の日本語を巻き込まない）
    def bare(m):
        url = m.group(0)
        tail = ""
        while url and url[-1] in ".,;:!?)":
            tail = url[-1] + tail
            url = url[:-1]
        return keep_link(f'<a href="{url}" target="_blank" rel="noopener">{url}</a>') + tail
    s = re.sub(r"https?://(?:[A-Za-z0-9\-._~:/?#\[\]@!$'()*+,;=%]|&amp;)+", bare, s)
    s = re.sub(r"\x01(\d+)\x01", lambda m: links[int(m.group(1))], s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", s)
    return s


def title_html(title, title_break=""):
    """題を語のまとまりごとに <span> で包み、途中で改行されないようにする。区切りの指定が無ければ題のまま。"""
    if not title_break:
        return esc(title)
    parts = [clean(x) for x in title_break.strip().strip("'\"").split("/") if x.strip()]
    if "".join(parts) != title:
        sys.exit(f"title_break をつなげた文が題と違います。\n  題: {title}\n  区切り: {''.join(parts)}")
    return "".join(f"<span>{esc(x)}</span>" for x in parts)


def cta_html(tel=""):
    """記事横の相談ボタン。tel があれば電話、無ければお問い合わせページ。"""
    if tel:
        return ('<p>15分で、今の流れと<br>止まっている所を伺います。<br>準備は不要です。</p>\n'
                f'                            <a href="tel:{re.sub(r"[^0-9+]", "", tel)}" class="media-cta-btn">電話 {esc(tel)}</a>')
    return ('<p>自社の業務にAIを入れるなら、<br>どこから始めるかを一緒に考えます。</p>\n'
            '                            <a href="contact.html" class="media-cta-btn">無料相談する →</a>')


class Images:
    def __init__(self, src_dirs, out_dir, rel_dir, dry):
        self.src_dirs, self.out_dir, self.rel_dir, self.dry = src_dirs, out_dir, rel_dir, dry
        self.done, self.missing, self.sources, self.ambiguous = {}, [], {}, []
        self.tall = set()  # 縦長の図（PCで大きくなりすぎないよう幅を抑える）

    def find(self, name):
        name = unquote(name.split("|")[0].strip())
        p = Path(name).expanduser()
        if p.is_absolute() and p.exists():
            return p
        for d in self.src_dirs:          # 原稿と同じフォルダ → 指定フォルダ → Obsidian の素材の順
            if (d / name).exists():
                return d / name
        for d in self.src_dirs:
            hits = sorted(h for h in d.rglob(Path(name).name) if h.is_file()) if d.exists() else []
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:  # 同じ名前の別画像が複数ある＝どれか決められないので使わない
                self.ambiguous.append(f"{name}（{len(hits)}件: " + " / ".join(str(h) for h in hits[:3]) + "）")
                return None
        return None

    def use(self, name):
        name = unquote(name.split("|")[0].strip())
        if name in self.done:
            return self.done[name]
        src = self.find(name)
        if not src or src.suffix.lower() not in IMG_EXT:
            self.missing.append(name)
            return None
        out_name = f"{len(self.done) + 1:02d}.webp"
        if not self.dry:
            from PIL import Image, ImageOps
            self.out_dir.mkdir(parents=True, exist_ok=True)
            im = ImageOps.exif_transpose(Image.open(src))  # スマホ写真の回転情報を反映
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            if im.width > 1600:
                im = im.resize((1600, round(im.height * 1600 / im.width)))
            im.save(self.out_dir / out_name, "WEBP", quality=82, method=6)
            if im.height > im.width:
                self.tall.add(f"{self.rel_dir}/{out_name}")
        rel = f"{self.rel_dir}/{out_name}"
        self.done[name] = rel
        self.sources[rel] = src
        return rel


def parse(md_text):
    lines = md_text.replace("\r\n", "\n").split("\n")
    title, tags, meta = None, [], {}
    i = 0

    def skip_blank():
        nonlocal i
        while i < len(lines) and not lines[i].strip():
            i += 1

    def add_tags(text):
        for t in re.findall(r"#([^\s#]+)", text):
            if t not in tags:
                tags.append(t)

    skip_blank()
    # Obsidian の設定欄（--- で囲んだ YAML）。載せない
    if i < len(lines) and lines[i].strip() == "---":
        j = i + 1
        while j < len(lines) and lines[j].strip() != "---":
            k, _, v = lines[j].partition(":")
            key = k.strip().lower()
            if v.strip():
                meta[key] = v.strip()
            elif key in ("tags", "status"):  # tags:\n  - a\n  - b（status も同じ形で読む）
                vals = []
                while j + 1 < len(lines) and lines[j + 1].strip().startswith("- "):
                    j += 1
                    vals.append(lines[j].strip()[2:])
                meta[key] = " ".join(vals)
            j += 1
        i = j + 1
        for x in re.split(r"[\s,]+", meta.get("tags", "").strip("[]")):
            x = x.strip().strip("'\"").lstrip("#")
            if x and x not in tags:
                tags.append(x)
    # 題の前の「tags: #…」行（設定欄なしの原稿）
    skip_blank()
    while i < len(lines) and TAGS_LINE.match(lines[i].strip()):
        add_tags(lines[i]); i += 1; skip_blank()
    if i < len(lines) and lines[i].startswith("# "):
        title = re.sub(r"^\d{4}-\d{2}-\d{2}[_\s]+", "", clean(lines[i][2:]))  # 題の頭の日付は外す
        i += 1
    # 題の直後の引用ブロック：1行でも社内メモの印があれば、その引用ブロックを丸ごと載せない
    while True:
        skip_blank()
        if i < len(lines) and re.fullmatch(r"-{3,}", lines[i].strip()):
            i += 1
            continue
        if i < len(lines) and lines[i].strip().startswith(">"):
            j = i
            while j < len(lines) and lines[j].strip().startswith(">"):
                j += 1
            block = [l.strip().lstrip(">").strip() for l in lines[i:j]]
            if any(INTERNAL.search(b) for b in block):
                for b in block:
                    m = re.search(r"tags?:\s*(.+)", b, re.I)
                    if m:
                        add_tags(m.group(1))
                i = j
                continue
        break
    body = []
    for ln in lines[i:]:
        if TAGS_LINE.match(ln.strip()):  # 本文中・末尾の tags 行は載せない
            add_tags(ln)
            continue
        body.append(ln)
    return title, tags, body, meta


def render(body, images):
    """本文を (リードHTML, 本文HTML, 表紙の画像, 文字数) にする。"""
    blocks, para, quote, table, code = [], [], [], [], None
    lst = None  # (tag, start, items)
    last_ol_num = 0

    def flush_para():
        if para:
            blocks.append(("p", "<br>\n".join(inline(x) for x in para)))
            para.clear()

    def flush_list():
        nonlocal lst
        if lst:
            tag, start, items = lst
            attr = f' start="{start}"' if tag == "ol" and start != 1 else ""
            rendered_items = []
            for it in items:
                sub_html = ""
                for sub_tag, sub_start, sub_items in it["subs"]:
                    sub_attr = f' start="{sub_start}"' if sub_tag == "ol" and sub_start != 1 else ""
                    sub_html += (
                        f"<{sub_tag}{sub_attr}>"
                        + "".join(f"<li>{inline(x)}</li>" for x in sub_items)
                        + f"</{sub_tag}>"
                    )
                rendered_items.append(f"<li>{inline(it['text'])}{sub_html}</li>")
            blocks.append(("list", f"<{tag}{attr}>" + "".join(rendered_items) + f"</{tag}>"))
            lst = None

    def flush_quote():
        if quote and any(BODY_INTERNAL.search(q) for q in quote):
            DROPPED.append(" / ".join(quote)[:60])
            quote.clear()
            return
        if quote:
            parts, items = [], []
            for q in quote + [None]:
                if q is not None and re.match(r"[-*+]\s+", q):
                    items.append(re.sub(r"^[-*+]\s+", "", q))
                    continue
                if items:
                    parts.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
                    items = []
                if q:
                    parts.append(f"<p>{inline(q)}</p>")
            blocks.append(("quote", '<blockquote class="media-quote">' + "".join(parts) + "</blockquote>"))
            quote.clear()

    def flush_table():
        if table:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table
                    if not re.fullmatch(r"\|?[\s:|-]+\|?", r.strip())]
            if rows:
                head, *rest = rows
                h = "".join(f"<th>{inline(c)}</th>" for c in head)
                b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rest)
                blocks.append(("table", f'<div class="media-table-wrap"><table class="media-table"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'))
            table.clear()

    def flush_all():
        flush_para(); flush_list(); flush_quote(); flush_table()

    for raw in body:
        ln = raw.rstrip()
        s = ln.strip()
        if code is not None:                       # ``` の中
            if s.startswith("```"):
                blocks.append(("code", '<pre class="media-code"><code>' + esc("\n".join(code)) + "</code></pre>"))
                code = None
            else:
                code.append(ln)
            continue
        if s.startswith("```"):
            flush_all()
            code = []
            continue
        img = re.fullmatch(r"!\[\[([^\]]+)\]\]", s) or re.fullmatch(r"!\[([^\]]*)\]\(<?([^)>]+?)>?(?:\s+(?:\"[^\"]*\"|'[^']*'|“[^”]*”|「[^」]*」|\([^)]*\)))?\)", s)
        if img:
            flush_all()
            name = img.group(1) if s.startswith("![[") else img.group(2)
            alt = "" if s.startswith("![[") else img.group(1)
            rel = images.use(name)
            if rel:
                blocks.append(("img", (rel, alt)))
            continue
        if not s:
            flush_para(); flush_quote(); flush_table()  # 箇条の間の空行では箇条を切らない（次が地の文なら切れる）
            continue
        if PLACEHOLDER_IMG_LINE.fullmatch(s):
            flush_all()
            DROPPED_PLACEHOLDERS.append(s)
            continue
        if re.fullmatch(r"-{3,}|\*{3,}", s):
            flush_all()
            blocks.append(("hr", '<hr class="media-hr">'))
            continue
        m = re.match(r"(#{2,4})\s+(.*)", s)
        if m:
            flush_all()
            blocks.append((f"h{len(m.group(1))}", inline(m.group(2))))
            continue
        if s.startswith("|"):
            flush_para(); flush_list(); flush_quote()
            table.append(s)
            continue
        flush_table()
        if s.startswith(">"):
            flush_para(); flush_list()
            q = re.sub(r"^\[![\w-]+\][+-]?\s*", "", s.lstrip(">").strip())  # Obsidian の囲み [!note] の印を外す
            if q:
                quote.append(q)
            continue
        mo = re.match(r"(\d+)[.)]\s+(.*)", s)
        mu = re.match(r"[-*+]\s+(.*)", s)
        if mo or mu:
            flush_para(); flush_quote()
            tag = "ol" if mo else "ul"
            item_start = int(mo.group(1)) if mo else 1
            item_text = mo.group(2) if mo else mu.group(1)
            expanded = raw.expandtabs(4)
            indent = len(expanded) - len(expanded.lstrip(" "))
            if indent >= 2 and lst and lst[2]:
                parent = lst[2][-1]
                if parent["subs"] and parent["subs"][-1][0] == tag:
                    parent["subs"][-1][2].append(item_text)
                else:
                    parent["subs"].append((tag, item_start, [item_text]))
                continue
            if lst and lst[0] != tag:
                flush_list()
            if not lst:
                lst = (tag, item_start, [])
            lst[2].append({"text": item_text, "subs": []})
            continue
        flush_list(); flush_quote()
        para.append(s)
    if code is not None:
        blocks.append(("code", '<pre class="media-code"><code>' + esc("\n".join(code)) + "</code></pre>"))
    flush_all()

    # 最初の画像は表紙にして本文から外す。画像の直後の「*一文*」はキャプションにする
    cover = None
    out_blocks, k = [], 0
    while k < len(blocks):
        kind, h = blocks[k]
        if kind == "img":
            rel, alt = h
            cap = None
            if k + 1 < len(blocks) and blocks[k + 1][0] == "p" and re.fullmatch(r"<em>[^<]*</em>", blocks[k + 1][1]):
                cap = blocks[k + 1][1][4:-5]
                k += 1
            if cover is None:
                cover = rel
                if cap:  # 表紙は背景になり説明文を付けられないので、本文の段落として残す
                    out_blocks.append(("p", f"<em>{cap}</em>"))
            else:
                fc = f"<figcaption>{cap}</figcaption>" if cap else ""
                tall = " is-tall" if rel in getattr(images, "tall", ()) else ""
                out_blocks.append(("fig", f'<figure class="media-figure{tall}"><img src="{rel}" alt="{esc(alt) or (cap or "")}" loading="lazy" decoding="async">{fc}</figure>'))
            k += 1
            continue
        out_blocks.append((kind, h))
        k += 1

    # 最初の ## より前の段落＝リード（2段落まで）
    lead, rest, seen_h2 = [], [], False
    for kind, h in out_blocks:
        if kind == "h2":
            seen_h2 = True
        if not seen_h2 and kind == "p" and len(lead) < 2 and not rest:
            lead.append(h)
        else:
            rest.append((kind, h))

    out, open_sec = [], False
    for kind, h in rest:
        if kind == "h2":
            if open_sec:
                out.append("</div>")
            out.append(f'<div class="media-section">\n<h2>{h}</h2>')
            open_sec = True
            continue
        if not open_sec:
            out.append('<div class="media-section">')
            open_sec = True
        if kind in ("h3", "h4"):
            out.append(f"<h3>{h}</h3>")
        elif kind == "p":
            out.append(f"<p>{h}</p>")
        else:
            out.append(h)
    if open_sec:
        out.append("</div>")

    plain = re.sub(r"<[^>]+>", "", " ".join(h if isinstance(h, str) else "" for _, h in blocks))
    return "<br><br>\n".join(lead), "\n".join(out), cover, len(re.sub(r"\s", "", html.unescape(plain)))


def next_number():
    nums = [int(m.group(1)) for p in ROOT.glob("media-*.html") if (m := re.match(r"media-(\d+)\.html", p.name))]
    return max(nums or [0]) + 1


def source_id(src_name):
    """原稿のファイル名は公開ページに出さず、短い印（ハッシュ）だけ残す。"""
    return hashlib.sha256(src_name.encode("utf-8")).hexdigest()[:12]


def already_built(src_name):
    tag = f"<!-- media-source: {source_id(src_name)} -->"
    for p in ROOT.glob("media-*.html"):
        if tag in p.read_text(encoding="utf-8"):
            return p.name
    return None


def page_html(tpl, d):
    head, rest = tpl.split("<main>", 1)
    _, tail = rest.split("</main>", 1)
    head = re.sub(r"<!--.*?-->\s*", "", head, count=1, flags=re.S)  # テンプレの使い方コメントを除く
    head = head.replace("<!DOCTYPE html>", f"<!DOCTYPE html>\n<!-- media-source: {source_id(d['source'])} -->", 1)
    og_img = d.get("og_image") or resolve_og_image(d.get("cover"), d.get("site_url", DEFAULT_SITE_URL))
    head = head.replace("<title>★記事タイトル★ | Media | Rivet</title>",
                        f"<title>{esc(d['title'])} | Media | Rivet</title>\n"
                        f"    <meta name=\"description\" content=\"{esc(d['excerpt'])}\">\n"
                        f"    <meta property=\"og:title\" content=\"{esc(d['title'])}\">\n"
                        f"    <meta property=\"og:description\" content=\"{esc(d['excerpt'])}\">\n"
                        f"    <meta property=\"og:type\" content=\"article\">"
                        + (f"\n    <meta property=\"og:image\" content=\"{esc(og_img)}\">" if og_img else ""))
    hero_style = (f' style="background-image: url(\'{d["cover"]}\'); background-size: cover; background-position: center;"'
                  if d["cover"] else "")
    grad = ("linear-gradient(to bottom, rgba(0,0,0,0.25) 0%, rgba(0,0,0,0.55) 100%)" if d["cover"]
            else "linear-gradient(135deg, #a7f3d0, #065f46)")
    tags = "".join(f"<span>{esc(t)}</span>" for t in d["tags"][:5])
    lead = f'                        <p class="media-lead">{d["lead"]}</p>' if d["lead"] else ""
    tag_card = (f'<div class="media-sidebar-card"><h4>Tags</h4><div class="media-tags-list">{tags}</div></div>'
                if tags else "")
    main = f"""<main>
        <section class="media-hero"{hero_style}>
            <div class="media-hero-gradient" style="background: {grad};"></div>
            <div class="container media-hero-inner">
                <nav class="media-breadcrumb">
                    <a href="index.html">HOME</a><span>/</span>
                    <a href="index.html#media">MEDIA</a><span>/</span>
                    {esc(d['tag'])}
                </nav>
                <span class="media-hero-tag">{esc(d['tag'])}</span>
                <h1{' class="is-phrased"' if d.get('title_break') else ''}>{title_html(d['title'], d.get('title_break', ''))}</h1>
                <div class="media-hero-meta">
                    <span>{d['date_dot']}</span>
                    <span class="dot">|</span>
                    <span>読了時間：約{d['minutes']}分</span>
                    <span class="dot">|</span>
                    <span>Rivet編集部</span>
                </div>
            </div>
        </section>

        <section class="media-body">
            <div class="container">
                <div class="media-layout">
                    <div class="media-content media-auto">
{lead}
{d['body']}
                        <a href="index.html#media" class="media-back">← Media 一覧に戻る</a>
                    </div>

                    <aside class="media-sidebar">
                        <div class="media-sidebar-card">
                            <h4>Author</h4>
                            <div class="media-author">
                                <div class="media-author-avatar">R</div>
                                <div>
                                    <div class="media-author-name">Rivet編集部</div>
                                    <div class="media-author-role">AI活用・Web制作の実践情報を発信</div>
                                </div>
                            </div>
                        </div>
                        {tag_card}
                        <div class="media-cta-card">
                            {cta_html(d.get('tel', ''))}
                        </div>
                    </aside>
                </div>
            </div>
        </section>
    </main>"""
    return head + main + tail


def card_html(d, fname):
    img = (f"background-image: url('{d['cover']}'); background-size: cover; background-position: center;"
           if d["cover"] else "background: linear-gradient(135deg, #a7f3d0, #065f46);")
    return f"""                    <a class="blog-card" href="{fname}">
                        <div class="blog-image">
                            <div class="blog-img-placeholder" style="{img}"></div>
                            <div class="blog-overlay"></div>
                        </div>
                        <div class="blog-content">
                            <div class="blog-meta">
                                <span class="blog-date">{d['date_dot']}</span>
                                <span class="blog-tag">{esc(d['tag'])}</span>
                            </div>
                            <h3 class="blog-title">{esc(d['title'])}</h3>
                            <p class="blog-excerpt">{esc(d['excerpt'])}</p>
                            <span class="blog-link">Read More →</span>
                        </div>
                    </a>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--tag")
    ap.add_argument("--date")
    ap.add_argument("--image-dir", action="append", default=[])
    ap.add_argument("--site-url", default=DEFAULT_SITE_URL, help="og:image 絶対URLの基準サイトURL")
    ap.add_argument("--tel", default="", help="記事横の相談ボタンを電話にする（例 0562-00-0000）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="同じ原稿から作った記事が既にあっても作る")
    a = ap.parse_args()

    src = Path(a.src).expanduser()
    if src.is_dir():
        mds = sorted(src.glob("*.md"))
        if len(mds) != 1:
            sys.exit(f"フォルダ内の .md が {len(mds)} 本です。1本にしてください: {src}")
        md = mds[0]
    else:
        md = src
    title, tags, body, meta = parse(md.read_text(encoding="utf-8"))
    if not title:
        sys.exit("「# タイトル」の行がありません。原稿の最初（設定欄・tags 行の後）に題を書いてください。")
    if meta.get("draft", "").strip("'\" ").lower() == "true" or DRAFT_STATUS.search(meta.get("status", "")):
        sys.exit(f"設定欄が下書きです（draft: {meta.get('draft', '-')} / status: {meta.get('status', '-')}）。載せるなら外してください。")
    dup = already_built(md.name)
    if dup and not a.force:
        sys.exit(f"この原稿（{md.name}）からは {dup} を作成済みです。作り直すなら {dup} を直すか --force。")

    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", md.name) or re.match(r"(\d{4})-(\d{2})-(\d{2})", meta.get("date", "") or meta.get("created", ""))
    date = a.date or (f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else datetime.date.today().isoformat())
    num = next_number()
    fname = f"media-{num:03d}.html"
    rel_dir = f"images/media/{num:03d}"
    imgs = Images([md.parent] + [Path(p).expanduser() for p in a.image_dir] + VAULT_IMG_DIRS,
                  ROOT / rel_dir, rel_dir, a.dry_run)
    lead, body_html, cover, chars = render(body, imgs)
    plain_lead = html.unescape(re.sub(r"<[^>]+>", "", lead).replace("\n", ""))
    if not plain_lead:  # リード文が無い原稿は、本文の最初の段落（無ければ最初の引用）を紹介文にする
        no_quote = re.sub(r"<blockquote.*?</blockquote>|<figure.*?</figure>", "", body_html, flags=re.S)
        paras = re.findall(r"<p>(.*?)</p>", no_quote, re.S) or re.findall(r"<p>(.*?)</p>", body_html, re.S)
        plain_lead = html.unescape(re.sub(r"<[^>]+>", "", "".join(paras[:4])).replace("\n", ""))
    excerpt = (plain_lead[:70] + "…") if len(plain_lead) > 70 else plain_lead
    d = dict(title=title, tags=tags, tag=a.tag or (tags[0] if tags else "AI活用"), date_dot=date.replace("-", "."),
             minutes=max(1, round(chars / 500)), lead=lead, body=body_html, cover=cover,
             og_image=resolve_og_image(cover, a.site_url), site_url=a.site_url,
             excerpt=excerpt, source=md.name, title_break=meta.get("title_break", ""), tel=a.tel)

    print(f"記事番号: {fname} / 題: {title} / 日付: {d['date_dot']} / タグ: {d['tag']} / 約{d['minutes']}分 / {chars}字")
    print(f"画像: {len(imgs.done)}枚 → {rel_dir}/  表紙: {cover or 'なし'}")
    for rel, s in imgs.sources.items():
        print(f"  {rel} ← {s}")
    for x in DROPPED:
        print(f"ℹ 社内メモとして載せなかった引用: {x}")
    for x in DROPPED_PLACEHOLDERS:
        print(f"⚠ 未差し替え画像メモを除外（本番前に要確認）: {x}")
    if imgs.ambiguous:
        sys.exit("⚠ 同じ名前の画像が複数あり、どれを使うか決められません。原稿と同じフォルダに画像を置くか --image-dir で場所を指定してください:\n  " + "\n  ".join(imgs.ambiguous))
    if imgs.missing:
        print("⚠ 見つからない画像: " + ", ".join(imgs.missing))
    if a.dry_run:
        print("（--dry-run のため書き込みなし）")
        return

    tpl = (ROOT / "media-template.html").read_text(encoding="utf-8")
    (ROOT / fname).write_text(page_html(tpl, d), encoding="utf-8")
    idx_path = ROOT / "index.html"
    idx = idx_path.read_text(encoding="utf-8")
    if CARD_MARK not in idx:
        idx = idx.replace('<div class="blog-track">', '<div class="blog-track">\n                    ' + CARD_MARK, 1)
    idx = idx.replace(CARD_MARK, CARD_MARK + "\n" + card_html(d, fname), 1)
    idx_path.write_text(idx, encoding="utf-8")
    print(f"書き出し: {fname}・index.html の Media 先頭にカード追加")


if __name__ == "__main__":
    main()
