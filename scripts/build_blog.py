#!/usr/bin/env python3
"""queue/posts.json 을 읽어 docs/index.html 정적 웹블로그를 만든다. (GitHub Pages /docs 배포용)

- Python 3 표준 라이브러리만 사용합니다.
- 공개 노출 대상: status 가 "published" 또는 "ready" 인 글만.
  * "draft" 글은 블로그에 절대 노출하지 않습니다. (공개 저장소이므로 초안 내용이 새지 않도록)
  * 공개 글이 하나도 없으면 안내 화면만 표시합니다.
- 모든 글에 제휴 대가성 문구(disclosure)를 항상 표시합니다.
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
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_OUT_DIR = ROOT / "docs"

DEFAULT_SITE_TITLE = "생활·살림·가전 노트"
DEFAULT_SITE_TAGLINE = "계절·실용템을 공개 가격과 리뷰 기준으로 정리합니다."
DEFAULT_DISCLOSURE = "이 포스팅은 ○○ 파트너스 활동의 일환으로 일정액의 수수료를 제공받습니다."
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


def render_post(post: dict) -> str:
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

    sections = [
        f'<article class="post" id="post-{anchor}">',
        f'  <div class="post-meta">{"".join(meta_parts)}</div>',
        f'  <h2 class="post-title">{html.escape(title)}</h2>',
        f'  <div class="post-body">\n{body_html}\n  </div>',
    ]
    if links_html:
        sections.append(links_html)
    sections.append(f'  <p class="disclosure">{html.escape(disclosure)}</p>')
    sections.append("</article>")
    return "\n".join(sections)


def render_page(title: str, tagline: str, posts_html: str, post_count: int) -> str:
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


def build(queue_path: Path, out_dir: Path) -> tuple[int, int, int]:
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

    if visible:
        posts_html = "\n\n".join(render_post(post) for post in visible)
    else:
        posts_html = (
            '<section class="empty">\n'
            "  <h2>아직 공개된 글이 없어요</h2>\n"
            "  <p>첫 글이 준비되면 이곳에 표시됩니다.</p>\n"
            "</section>"
        )

    page = render_page(title, tagline, posts_html, len(visible))

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    nojekyll = out_dir / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("", encoding="utf-8")

    return len(published), len(ready), len(hidden)


def main() -> int:
    parser = argparse.ArgumentParser(description="queue/posts.json → docs/index.html 정적 블로그 생성")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="출력 폴더 (기본: docs)")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    n_published, n_ready, n_hidden = build(Path(args.queue), out_dir)
    print(
        f"[완료] {out_dir / 'index.html'} 생성: "
        f"발행됨 {n_published}개, 공개 예정 {n_ready}개, 숨김(draft 등) {n_hidden}개"
    )
    if n_published + n_ready == 0:
        print("       공개할 글이 없어 안내 화면만 생성했습니다. (draft 내용은 노출되지 않습니다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
