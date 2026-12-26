#!/usr/bin/env python3
"""queue/posts.json 을 읽어 docs/index.html 정적 웹블로그를 만든다. (GitHub Pages /docs 배포용)

- Python 3 표준 라이브러리만 사용합니다.
- 공개 노출 대상: status 가 "published" 또는 "ready" 인 글만.
  * "draft" 글은 블로그에 절대 노출하지 않습니다. (공개 저장소이므로 초안 내용이 새지 않도록)
  * 공개 글이 하나도 없으면 안내 화면만 표시합니다.
- 모든 글에 제휴 대가성 문구(disclosure)를 항상 표시합니다.
- 글의 선택 필드 "images"(목록)가 있으면 첫 이미지는 대표 히어로 이미지(제목 바로 아래),
  나머지는 반응형 그리드로 렌더합니다. 이미지 캡션에는 AI 생성 연출 이미지 안내 문구를 포함합니다.
- SEO 출력: canonical, Open Graph, Twitter Card, JSON-LD(Blog + BlogPosting),
  docs/robots.txt, docs/sitemap.xml 을 함께 생성합니다. (SITE_URL 기준)
- 출력은 입력만으로 결정됩니다(생성 시각 등을 넣지 않음) → 내용 변화가 없으면 파일도 바뀌지 않습니다.

사용 예)
    python3 scripts/build_blog.py
    python3 scripts/build_blog.py --queue queue/posts.json --out-dir docs
"""

from __future__ import annotations

import argparse
import html
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_OUT_DIR = ROOT / "docs"

DEFAULT_SITE_TITLE = "생활·살림·가전 노트"
DEFAULT_SITE_TAGLINE = "계절·실용템을 공개 가격과 리뷰 기준으로 정리합니다."
DEFAULT_DISCLOSURE = "이 포스팅은 ○○ 파트너스 활동의 일환으로 일정액의 수수료를 제공받습니다."
SITE_URL = "https://younggye83-cmd.github.io/ai-office-auto"
# Google Search Console 소유권 확인용 메타태그 값 (HTML 태그 방식).
# 매일 블로그를 다시 생성해도 <head>에 유지되도록 빌드 스크립트에서 항상 출력합니다.
GOOGLE_SITE_VERIFICATION = "gd5mU3GZbGhqGdeD4if7q2jb5bX5pINtUyEcLpRC_MA"
AI_IMAGE_NOTE = "※ 이해를 돕기 위한 AI 생성 연출 이미지"
PUBLIC_STATUSES = ("published", "ready")
STATUS_LABELS = {"published": "발행됨", "ready": "공개 예정"}

CSS = """
:root {
  color-scheme: light dark;
  --bg: #f5f6f8;
  --card: #ffffff;
  --text: #1c1f23;
  --muted: #66707c;
  --line: #e3e6ea;
  --accent: #2563eb;
  --accent-soft: #eef4ff;
  --notice: #f7f8fa;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #121417;
    --card: #1a1d22;
    --text: #e9ebee;
    --muted: #9aa3ad;
    --line: #2a2f36;
    --accent: #7aa7ff;
    --accent-soft: #1f2a3d;
    --notice: #1f2328;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Noto Sans KR",
    "Malgun Gothic", "Segoe UI", Roboto, sans-serif;
  font-size: 16px;
  line-height: 1.75;
  word-break: keep-all;
  overflow-wrap: anywhere;
}
.wrap { max-width: 720px; margin: 0 auto; padding: 0 16px; }
.site-header { padding: 40px 0 22px; }
.site-title { margin: 0; font-size: 1.6rem; line-height: 1.3; letter-spacing: -0.01em; }
.tagline { margin: 6px 0 0; color: var(--muted); font-size: 0.95rem; }
main { padding-bottom: 8px; }
.post {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 22px 20px 18px;
  margin: 0 0 20px;
}
.post-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 0.82rem; color: var(--muted); }
.badge {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  font-size: 0.78rem;
}
.badge.ready { background: var(--notice); color: var(--muted); }
.post-title { margin: 2px 0 14px; font-size: 1.28rem; line-height: 1.4; letter-spacing: -0.01em; }
.post-hero { margin: 0 0 18px; }
.post-gallery { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 18px 0 6px; }
.post-gallery.single { grid-template-columns: 1fr; }
.post-figure { margin: 0; }
.post-hero img, .post-figure img {
  display: block;
  width: 100%;
  height: auto;
  max-width: 100%;
  border-radius: 12px;
  background: var(--notice);
  object-fit: cover;
}
.post-gallery.single img { max-height: 560px; }
.post-hero figcaption, .post-figure figcaption {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 0.8rem;
  line-height: 1.5;
  text-align: center;
}
.post-body h2 { margin: 26px 0 8px; font-size: 1.12rem; line-height: 1.45; }
.post-body h3, .post-body h4 { margin: 20px 0 6px; font-size: 1rem; }
.post-body p { margin: 10px 0; }
.post-body ul, .post-body ol { margin: 8px 0 12px; padding-left: 1.35em; }
.post-body li { margin: 4px 0; }
.post-body blockquote {
  margin: 14px 0;
  padding: 10px 14px;
  border-left: 3px solid var(--accent);
  border-radius: 0 8px 8px 0;
  background: var(--notice);
  color: var(--text);
  font-size: 0.94rem;
}
.post-body blockquote p { margin: 0; }
.post-body code { padding: 1px 5px; border-radius: 5px; background: var(--notice); font-size: 0.92em; }
.post-body a { color: var(--accent); }
.links { margin-top: 18px; padding-top: 14px; border-top: 1px dashed var(--line); }
.links h3 { margin: 0 0 6px; font-size: 0.95rem; }
.links ul { margin: 0; padding-left: 1.2em; }
.links li { margin: 4px 0; }
.links a { color: var(--accent); font-weight: 600; }
.disclosure {
  margin: 16px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--notice);
  color: var(--muted);
  font-size: 0.82rem;
  line-height: 1.55;
}
.empty {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 34px 22px;
  text-align: center;
  margin: 0 0 20px;
}
.empty h2 { margin: 0 0 8px; font-size: 1.1rem; }
.empty p { margin: 0; color: var(--muted); font-size: 0.94rem; }
.site-footer { padding: 12px 0 40px; color: var(--muted); font-size: 0.82rem; }
.site-footer p { margin: 4px 0; }
@media (max-width: 480px) {
  .site-header { padding: 28px 0 16px; }
  .site-title { font-size: 1.4rem; }
  .post { padding: 18px 16px 14px; border-radius: 12px; }
  .post-title { font-size: 1.16rem; }
  .post-gallery { grid-template-columns: 1fr; }
}
""".strip()

_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_UL_RE = re.compile(r"^[-*]\s+(.*)$")
_OL_RE = re.compile(r"^\d+[.)]\s+(.*)$")
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")
_ABS_URL_RE = re.compile(r"^https?://")
_REL_SRC_RE = re.compile(r"^(?!//)[A-Za-z0-9._~\-/]+$")


def load_queue(path: Path) -> tuple[object, list[dict]]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"[오류] 대기열 파일이 없습니다: {path}", file=sys.stderr)
        sys.exit(1)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"[오류] {path} 가 올바른 JSON이 아닙니다: {exc}", file=sys.stderr)
        sys.exit(1)

    if isinstance(data, list):
        posts = data
    elif isinstance(data, dict) and isinstance(data.get("posts"), list):
        posts = data["posts"]
    else:
        print(
            f"[오류] {path} 형식이 올바르지 않습니다. {{ \"posts\": [ ... ] }} 또는 목록이어야 합니다.",
            file=sys.stderr,
        )
        sys.exit(1)

    posts = [post for post in posts if isinstance(post, dict)]
    return data, posts


def render_inline(text: str) -> str:
    """한 줄 안의 마크다운(링크·굵게·코드)을 안전한 HTML로 바꾼다."""
    out = html.escape(text, quote=True)
    out = _LINK_RE.sub(
        lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener noreferrer sponsored">{m.group(1)}</a>',
        out,
    )
    out = _BOLD_RE.sub(r"<strong>\1</strong>", out)
    out = _CODE_RE.sub(r"<code>\1</code>", out)
    return out


def render_markdown(markdown: str) -> str:
    """아주 작은 마크다운 변환기: 제목(##), 목록(-, 1.), 인용(>), 문단, 인라인 서식만 지원."""
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    list_tag: str | None = None
    list_items: list[str] = []
    quote: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append("<p>" + "<br>\n".join(render_inline(line) for line in para) + "</p>")
            para = []

    def flush_list() -> None:
        nonlocal list_tag, list_items
        if list_tag and list_items:
            items = "".join(f"<li>{item}</li>" for item in list_items)
            out.append(f"<{list_tag}>{items}</{list_tag}>")
        list_tag = None
        list_items = []

    def flush_quote() -> None:
        nonlocal quote
        if quote:
            out.append("<blockquote><p>" + "<br>\n".join(render_inline(line) for line in quote) + "</p></blockquote>")
            quote = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_para()
            flush_list()
            flush_quote()
            continue

        if line.startswith(">"):
            flush_para()
            flush_list()
            quote.append(line[1:].strip())
            continue
        flush_quote()

        heading = _HEADING_RE.match(line)
        if heading:
            flush_para()
            flush_list()
            level = min(max(len(heading.group(1)), 2), 4)
            out.append(f"<h{level}>{render_inline(heading.group(2))}</h{level}>")
            continue

        ul_match = _UL_RE.match(line)
        ol_match = None if ul_match else _OL_RE.match(line)
        if ul_match or ol_match:
            flush_para()
            tag = "ul" if ul_match else "ol"
            if list_tag != tag:
                flush_list()
                list_tag = tag
            list_items.append(render_inline((ul_match or ol_match).group(1)))
            continue

        if list_tag:
            flush_list()
        para.append(line)

    flush_para()
    flush_list()
    flush_quote()
    return "\n".join(out)


def format_date(value: object) -> str:
    text = str(value or "").strip()
    match = _DATE_RE.match(text)
    if not match:
        return html.escape(text)
    year, month, day = match.groups()
    return f"{int(year)}년 {int(month)}월 {int(day)}일"


def safe_anchor(value: object) -> str:
    slug = _SAFE_ID_RE.sub("-", str(value or "post")).strip("-")
    return slug or "post"


def absolute_url(src: str, base_url: str = SITE_URL) -> str:
    """사이트 내 상대 경로를 절대 URL로 바꾼다 (이미 http(s)면 그대로)."""
    if _ABS_URL_RE.match(src):
        return src
    return base_url.rstrip("/") + "/" + re.sub(r"^\./", "", src).lstrip("/")


def read_image_size(path: Path) -> tuple[int, int] | None:
    """로컬 이미지 파일에서 (width, height)를 읽는다. 레이아웃 흔들림(CLS) 방지용."""
    try:
        with path.open("rb") as fp:
            head = fp.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
                return struct.unpack(">II", head[16:24])
            if head[:6] in (b"GIF87a", b"GIF89a"):
                return struct.unpack("<HH", head[6:10])
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) >= 30:
                chunk = head[12:16]
                if chunk == b"VP8X":
                    w = 1 + int.from_bytes(head[24:27], "little")
                    h = 1 + int.from_bytes(head[27:30], "little")
                    return w, h
                if chunk == b"VP8 ":
                    return struct.unpack("<HH", head[26:30])
                if chunk == b"VP8L" and len(head) >= 25:
                    b0, b1, b2, b3 = head[21:25]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return w, h
            if head[:2] == b"\xff\xd8":
                fp.seek(2)
                while True:
                    byte = fp.read(1)
                    if not byte:
                        return None
                    if byte != b"\xff":
                        continue
                    marker = fp.read(1)
                    while marker == b"\xff":
                        marker = fp.read(1)
                    if not marker:
                        return None
                    m = marker[0]
                    if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                        continue
                    if m == 0xD9:
                        return None
                    seg_len_raw = fp.read(2)
                    if len(seg_len_raw) < 2:
                        return None
                    seg_len = struct.unpack(">H", seg_len_raw)[0]
                    if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        data = fp.read(5)
                        if len(data) < 5:
                            return None
                        h, w = struct.unpack(">HH", data[1:5])
                        return w, h
                    fp.seek(seg_len - 2, 1)
    except OSError:
        return None
    return None


def normalize_images(images: object, out_dir: Path | None) -> list[dict]:
    """posts.json 의 images 값을 안전한 그림 목록으로 정리한다."""
    if not isinstance(images, list):
        return []
    items: list[dict] = []
    for raw in images:
        if isinstance(raw, str):
            raw = {"src": raw}
        if not isinstance(raw, dict):
            continue
        src = str(raw.get("src") or "").strip()
        if not src:
            continue
        if not (_ABS_URL_RE.match(src) or _REL_SRC_RE.match(src)):
            continue  # http(s)나 상대 경로만 허용 (javascript: 등 차단)
        if src.startswith("/"):
            continue  # GitHub Pages 프로젝트 경로와 어긋나는 루트 경로는 쓰지 않는다
        src = re.sub(r"^\./", "", src)
        dims = None
        if out_dir is not None and not _ABS_URL_RE.match(src):
            dims = read_image_size(out_dir / src)
        items.append(
            {
                "src": src,
                "alt": str(raw.get("alt") or "").strip(),
                "caption": str(raw.get("caption") or "").strip(),
                "dims": dims,
            }
        )
    return items


def render_image_tag(img: dict, eager: bool = False) -> str:
    attrs = [
        f'src="{html.escape(img["src"], quote=True)}"',
        f'alt="{html.escape(img["alt"], quote=True)}"',
    ]
    dims = img.get("dims")
    if dims:
        w, h = dims
        attrs += [
            f'width="{w}"',
            f'height="{h}"',
            f'style="aspect-ratio: {w} / {h}"',
        ]
    if eager:
        attrs += ['loading="eager"', 'fetchpriority="high"']
    else:
        attrs.append('loading="lazy"')
    attrs.append('decoding="async"')
    return "<img " + " ".join(attrs) + ">"


def render_figure(img: dict, eager: bool = False, figure_class: str = "post-figure") -> str:
    caption = img["caption"]
    if "AI 생성" not in caption:
        caption = (caption + " · " if caption else "") + AI_IMAGE_NOTE
    return (
        f'<figure class="{figure_class}">\n'
        f"  {render_image_tag(img, eager=eager)}\n"
        f"  <figcaption>{html.escape(caption)}</figcaption>\n"
        "</figure>"
    )


def render_images(images: list[dict], eager_first: bool = False) -> tuple[str, str]:
    """(히어로 HTML, 나머지 그리드 HTML)을 돌려준다. 이미지가 없으면 빈 문자열."""
    if not images:
        return "", ""
    hero = render_figure(images[0], eager=eager_first, figure_class="post-hero")
    rest = images[1:]
    if not rest:
        return hero, ""
    figures = "\n".join(render_figure(img) for img in rest)
    grid_class = "post-gallery single" if len(rest) == 1 else "post-gallery"
    gallery = f'<div class="{grid_class}">\n{figures}\n</div>'
    return hero, gallery


def plain_excerpt(markdown: str, limit: int = 155) -> str:
    """마크다운 본문에서 메타 설명·구조화 데이터용 첫 문단 발췌를 만든다."""
    lines: list[str] = []
    for raw in (markdown or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith(">") or line.startswith("#"):
            if lines:
                break
            continue
        line = re.sub(r"^[-*]\s+", "", line)
        line = re.sub(r"^\d+[.)]\s+", "", line)
        line = _LINK_RE.sub(r"\1", line)
        line = line.replace("**", "").replace("`", "")
        lines.append(line)
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def render_links(links: object) -> str:
    if not isinstance(links, list):
        return ""
    rows: list[str] = []
    for link in links:
        if not isinstance(link, dict):
            continue
        url = str(link.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            continue  # 빈 자리 표시자("") 나 잘못된 주소는 공개 페이지에 내보내지 않는다
        label = str(link.get("label") or url).strip() or url
        rows.append(
            f'<li><a href="{html.escape(url, quote=True)}" target="_blank" '
            f'rel="sponsored nofollow noopener noreferrer">{html.escape(label)}</a></li>'
        )
    if not rows:
        return ""
    return (
        '<section class="links" aria-label="제휴 링크">\n'
        "  <h3>제휴 링크</h3>\n"
        "  <ul>\n    " + "\n    ".join(rows) + "\n  </ul>\n"
        "</section>"
    )


def render_post(post: dict, out_dir: Path | None = None, eager_image: bool = False) -> str:
    status = str(post.get("status") or "")
    post_id = str(post.get("id") or "")
    anchor = safe_anchor(post_id)
    title = str(post.get("title") or post.get("topic") or "제목 없음")
    category = str(post.get("category") or "").strip()
    date_value = post.get("published_at") if status == "published" else post.get("date")
    if not date_value:
        date_value = post.get("date") or ""
    badge_label = STATUS_LABELS.get(status, status)
    badge_class = "badge ready" if status == "ready" else "badge"
    disclosure = str(post.get("disclosure") or "").strip() or DEFAULT_DISCLOSURE

    meta_parts = [f'<span class="{badge_class}">{html.escape(badge_label)}</span>']
    if date_value:
        meta_parts.append(f'<time datetime="{html.escape(str(date_value), quote=True)}">{format_date(date_value)}</time>')
    if category:
        meta_parts.append(f"<span>{html.escape(category)}</span>")

    body_html = render_markdown(str(post.get("blog_markdown") or ""))
    links_html = render_links(post.get("affiliate_links"))
    hero_html, gallery_html = render_images(normalize_images(post.get("images"), out_dir), eager_first=eager_image)

    sections = [
        f'<article class="post" id="post-{anchor}">',
        f'  <div class="post-meta">{"".join(meta_parts)}</div>',
        f'  <h2 class="post-title">{html.escape(title)}</h2>',
    ]
    if hero_html:
        sections.append(hero_html)
    sections.append(f'  <div class="post-body">\n{body_html}\n  </div>')
    if gallery_html:
        sections.append(gallery_html)
    if links_html:
        sections.append(links_html)
    sections.append(f'  <p class="disclosure">{html.escape(disclosure)}</p>')
    sections.append("</article>")
    return "\n".join(sections)


def build_json_ld(
    title: str,
    description: str,
    base_url: str,
    visible: list[dict],
    out_dir: Path | None,
) -> dict:
    """Blog + 공개 글별 BlogPosting 구조화 데이터(schema.org JSON-LD)."""
    blog_url = base_url.rstrip("/") + "/"
    blog_id = blog_url + "#blog"
    publisher = {"@type": "Organization", "name": title, "url": blog_url}
    postings: list[dict] = []
    post_refs: list[dict] = []
    for post in visible:
        post_id = str(post.get("id") or "")
        anchor = safe_anchor(post_id)
        url = f"{blog_url}#post-{anchor}"
        headline = str(post.get("title") or post.get("topic") or "제목 없음")
        date_value = str(post.get("published_at") or post.get("date") or "").strip()
        date_iso = date_value[:10] if _DATE_RE.match(date_value) else date_value
        images = normalize_images(post.get("images"), out_dir)
        image_urls = [absolute_url(img["src"], base_url) for img in images]
        posting: dict = {
            "@type": "BlogPosting",
            "@id": url,
            "headline": headline,
            "description": plain_excerpt(str(post.get("blog_markdown") or "")) or headline,
            "inLanguage": "ko",
            "mainEntityOfPage": {"@type": "WebPage", "@id": url},
            "url": url,
            "author": publisher,
            "publisher": publisher,
            "isPartOf": {"@id": blog_id},
        }
        if date_iso:
            posting["datePublished"] = date_iso
            posting["dateModified"] = date_iso
        if image_urls:
            posting["image"] = image_urls
        postings.append(posting)
        post_refs.append({"@type": "BlogPosting", "@id": url})
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Blog",
                "@id": blog_id,
                "name": title,
                "description": description,
                "url": blog_url,
                "inLanguage": "ko",
                "publisher": publisher,
                "blogPost": post_refs,
            },
            *postings,
        ],
    }


def render_seo_head(title: str, description: str, base_url: str, og_image: str, json_ld: dict) -> str:
    page_url = base_url.rstrip("/") + "/"
    esc = lambda value: html.escape(value, quote=True)  # noqa: E731
    lines = [
        f'<link rel="canonical" href="{esc(page_url)}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="' + esc(title) + '">',
        '<meta property="og:locale" content="ko_KR">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:url" content="{esc(page_url)}">',
    ]
    if og_image:
        lines.append(f'<meta property="og:image" content="{esc(og_image)}">')
        lines.append('<meta property="og:image:alt" content="' + esc(title) + ' 대표 이미지">')
    lines += [
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(description)}">',
    ]
    if og_image:
        lines.append(f'<meta name="twitter:image" content="{esc(og_image)}">')
    # JSON-LD: 본문에 </script> 가 들어가도 깨지지 않게 '<' 를 이스케이프한다.
    ld_json = json.dumps(json_ld, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    lines.append('<script type="application/ld+json">\n' + ld_json + "\n</script>")
    return "\n".join(lines)


def render_robots(base_url: str = SITE_URL) -> str:
    base = base_url.rstrip("/")
    return f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"


def render_sitemap(base_url: str, lastmod: str) -> str:
    loc = html.escape(base_url.rstrip("/") + "/", quote=True)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        "  <url>",
        f"    <loc>{loc}</loc>",
    ]
    if lastmod:
        lines.append(f"    <lastmod>{html.escape(lastmod[:10], quote=True)}</lastmod>")
    lines += ["    <changefreq>daily</changefreq>", "    <priority>1.0</priority>", "  </url>", "</urlset>", ""]
    return "\n".join(lines)


def render_page(title: str, tagline: str, posts_html: str, post_count: int, seo_head: str = "") -> str:
    description = tagline or title
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="ko">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{html.escape(title)}</title>",
            f'<meta name="description" content="{html.escape(description, quote=True)}">',
            f'<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">',
            seo_head,
            f"<style>\n{CSS}\n</style>",
            "</head>",
            "<body>",
            '<div class="wrap">',
            '<header class="site-header">',
            f'  <h1 class="site-title">{html.escape(title)}</h1>',
            f'  <p class="tagline">{html.escape(tagline)}</p>' if tagline else "",
            "</header>",
            "<main>",
            posts_html,
            "</main>",
            '<footer class="site-footer">',
            f"  <p>공개 글 {post_count}개</p>",
            "  <p>가격·재고·평점·리뷰 수는 확인 시점에 따라 달라질 수 있습니다.</p>",
            "  <p>이 블로그의 일부 포스팅은 제휴 활동의 일환으로 일정액의 수수료를 제공받습니다.</p>",
            "</footer>",
            "</div>",
            "</body>",
            "</html>",
            "",
        ]
    )


def build(queue_path: Path, out_dir: Path, base_url: str = SITE_URL) -> tuple[int, int, int]:
    data, posts = load_queue(queue_path)

    site = data.get("site") if isinstance(data, dict) and isinstance(data.get("site"), dict) else {}
    title = str(site.get("title") or DEFAULT_SITE_TITLE).strip() or DEFAULT_SITE_TITLE
    tagline = str(site.get("tagline") or DEFAULT_SITE_TAGLINE).strip()

    published = [post for post in posts if post.get("status") == "published"]
    ready = [post for post in posts if post.get("status") == "ready"]
    hidden = [post for post in posts if post.get("status") not in PUBLIC_STATUSES]

    published.sort(key=lambda p: str(p.get("published_at") or p.get("date") or ""), reverse=True)
    ready.sort(key=lambda p: str(p.get("date") or ""), reverse=True)
    visible = published + ready

    # 대표 이미지(og:image) 후보: 목록에서 가장 먼저 보이는 이미지 (최신 공개 글의 첫 이미지).
    # 이미지가 없는 글은 건너뛰고, 그 이미지만 loading="eager"로 즉시 불러온다.
    first_image_index: int | None = None
    og_image = ""
    for index, post in enumerate(visible):
        post_images = normalize_images(post.get("images"), out_dir)
        if post_images:
            first_image_index = index
            og_image = absolute_url(post_images[0]["src"], base_url)
            break

    if visible:
        posts_html = "\n\n".join(
            render_post(post, out_dir=out_dir, eager_image=(index == first_image_index))
            for index, post in enumerate(visible)
        )
    else:
        posts_html = (
            '<section class="empty">\n'
            "  <h2>아직 공개된 글이 없어요</h2>\n"
            "  <p>첫 글이 준비되면 이곳에 표시됩니다.</p>\n"
            "</section>"
        )

    description = tagline or title

    # Open Graph 대표 이미지: 가장 앞(최신) 공개 글의 첫 번째 이미지 절대 URL
    json_ld = build_json_ld(title, description, base_url, visible, out_dir)
    seo_head = render_seo_head(title, description, base_url, og_image, json_ld)
    page = render_page(title, tagline, posts_html, len(visible), seo_head=seo_head)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    nojekyll = out_dir / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("", encoding="utf-8")

    # 검색엔진용 robots.txt / sitemap.xml (직접 쓰지 않고 빌드가 항상 생성)
    (out_dir / "robots.txt").write_text(render_robots(base_url), encoding="utf-8")
    date_values = [
        str(post.get("published_at") or post.get("date") or "").strip()
        for post in visible
        if str(post.get("published_at") or post.get("date") or "").strip()
    ]
    lastmod = max(date_values)[:10] if date_values else ""
    (out_dir / "sitemap.xml").write_text(render_sitemap(base_url, lastmod), encoding="utf-8")

    return len(published), len(ready), len(hidden)


def main() -> int:
    parser = argparse.ArgumentParser(description="queue/posts.json → docs/index.html 정적 블로그 생성")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="출력 폴더 (기본: docs)")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    n_published, n_ready, n_hidden = build(Path(args.queue), out_dir)
    print(f"[SEO] robots.txt / sitemap.xml / JSON-LD 포함 ({SITE_URL}) 생성")
    print(
        f"[완료] {out_dir / 'index.html'} 생성: "
        f"발행됨 {n_published}개, 공개 예정 {n_ready}개, 숨김(draft 등) {n_hidden}개"
    )
    if n_published + n_ready == 0:
        print("       공개할 글이 없어 안내 화면만 생성했습니다. (draft 내용은 노출되지 않습니다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
