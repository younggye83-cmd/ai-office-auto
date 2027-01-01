#!/usr/bin/env python3
"""queue/posts.json 을 읽어 다중 페이지 정적 블로그(docs/)를 만든다. (GitHub Pages /docs 배포용)

- Python 3 표준 라이브러리만 사용합니다.
- 공개 노출 대상: status 가 "published" 또는 "ready" 인 글만.
  * "draft" 글은 블로그에 절대 노출하지 않습니다. (공개 저장소이므로 초안 내용이 새지 않도록)
  * 공개 글이 하나도 없으면 안내 화면만 표시합니다.
- 생성 페이지
    docs/index.html            홈 (카드형 글 목록)
    docs/posts/{post_id}.html  개별 글 페이지 (published/ready 만)
    docs/about.html            소개 & 편집 기준
    docs/privacy.html          개인정보처리방침
    docs/contact.html          문의 안내 (GitHub Issues 공개 채널)
    docs/links.html            링크트리형 모바일 버튼 허브 (인스타·Threads 프로필 링크용)
    docs/assets/style.css      공통 CSS
    docs/assets/links.css      links.html 전용 CSS
    docs/sitemap.xml, docs/robots.txt
- SEO: canonical, Open Graph, Twitter Card, JSON-LD(Blog + BlogPosting),
  Google Search Console 소유권 확인 메타태그(google-site-verification)를 모든 페이지 <head>에 유지합니다.
- 방문 통계: GA4_MEASUREMENT_ID 가 채워져 있으면 모든 페이지 <head>에 표준 GA4 gtag.js 스니펫을 출력합니다.
- 네이버 서치어드바이저: NAVER_SITE_VERIFICATION 이 채워져 있으면 <meta name="naver-site-verification"> 를
  모든 페이지 <head>에 출력합니다 (빈 값이면 출력하지 않음).
- 대가성 문구: affiliate_links 에 실제 http(s) 링크가 있을 때만 제휴 수수료 고지를 표시하고,
  비어 있으면 "제휴 링크·광고 미포함 순수 비교·정보 글"로 표시합니다.
- 출력은 입력만으로 결정됩니다(생성 시각 등을 넣지 않음) → 내용 변화가 없으면 파일도 바뀌지 않습니다.
- 2027-01-01 14일차부터의 '가독성·비주얼 개편' 마크다운 확장:
    파이프 비교표 `| 항목 | A | B |` + `| --- | ---: |` → `.table-scroll > .comparison-table`
    `::summary 제목` … `::end` → `.summary-box` / `::callout 제목` … `::end` → `.caution-box`
    `::check 제목` … `::end` → `.checklist-card` / `::chart images/파일.png | 캡션` → `.chart-figure`
  (표·그림 파일은 scripts/make_visuals.py 로 0원 로컬 생성한다.)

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
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_OUT_DIR = ROOT / "docs"

DEFAULT_SITE_TITLE = "생활·살림·가전 노트"
DEFAULT_SITE_TAGLINE = "계절·실용템을 공개 가격과 리뷰 기준으로 정리합니다."
DEFAULT_DISCLOSURE = "이 포스팅은 제휴 마케팅 활동의 일환으로 일정액의 수수료를 제공받을 수 있습니다."
NO_AFFILIATE_NOTE = "제휴 링크·광고 미포함 순수 비교·정보 글"
SITE_URL = "https://younggye83-cmd.github.io/ai-office-auto"
# Google Search Console 소유권 확인용 메타태그 값 (HTML 태그 방식).
# 매일 블로그를 다시 생성해도 모든 페이지 <head>에 유지되도록 빌드 스크립트에서 항상 출력합니다.
GOOGLE_SITE_VERIFICATION = "gd5mU3GZbGhqGdeD4if7q2jb5bX5pINtUyEcLpRC_MA"
# 네이버 서치어드바이저 소유권 확인용 메타태그 값 (naver-site-verification).
# 빈 값이면 태그를 출력하지 않고, 값만 채우면 모든 페이지 <head>에 자동 출력됩니다.
NAVER_SITE_VERIFICATION = "6cbc71081b8b811e8776a8a156f99382c04fa528"
# Google Analytics 4 측정 ID (공개 HTML <head>에 들어가는 일반 측정 ID — 비밀키 아님).
# 빈 값이면 gtag.js 스니펫을 출력하지 않습니다.
GA4_MEASUREMENT_ID = "G-KVVTZCHQWK"
# 브랜드 아이콘 (docs/images/ 에 저장된 192px 원본 → 32px 파비콘도 같이 사용)
BRAND_ICON_PATH = "images/brand-icon.png"
FAVICON_PATH = "images/favicon-32.png"
AI_IMAGE_NOTE = "※ 이해를 돕기 위한 AI 생성 연출 이미지"
PUBLIC_STATUSES = ("published", "ready")
STATUS_LABELS = {"published": "발행됨", "ready": "공개 예정"}
PRIVACY_EFFECTIVE_DATE = "2026-12-26"
CONTACT_URL = "https://github.com/younggye83-cmd/ai-office-auto/issues"
ADS_POLICY_URL = "https://policies.google.com/technologies/ads"
GOOGLE_PRIVACY_URL = "https://policies.google.com/privacy"
GA_OPT_OUT_URL = "https://tools.google.com/dlpage/gaoptout"
ADS_SETTINGS_URL = "https://adssettings.google.com"
GITHUB_PRIVACY_URL = "https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement"
# ── 링크트리형 모바일 허브(links.html) 설정 ──────────────────────────────
LINKS_PROFILE_NAME = "살림노트7"
LINKS_PROFILE_SUB = "생활·살림·가전 실사용 기준 비교 · 계절 실용템"
LINKS_DESCRIPTION = (
    "살림노트7의 생활·살림·가전 비교 글 바로가기 모음입니다. "
    "글마다 제휴 상품 바로가기 버튼과 전체 비교표(블로그 글) 링크를 한 화면에 모았습니다."
)
# 공정위(공정거래위원회) 추천·보증 심사지침에 맞춘 대가성 문구 — 링크 허브 상단·하단에 2줄로 표시
LINKS_DISCLOSURE = (
    "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.\n"
    "이 게시물에는 오늘의집 큐레이터 제휴 링크가 포함되어 있어, 링크를 통해 구매하시면 일정 수수료를 받을 수 있습니다."
)
INSTAGRAM_URL = "https://www.instagram.com/salrimnote7/"
THREADS_URL = "https://www.threads.com/@salrimnote7"
PINTEREST_URL = "https://www.pinterest.com/salrimnote7/"
SNS_PROFILE_URL = INSTAGRAM_URL
# ── 퍼널(링크 유입) 운영 상수 ────────────────────────────────────────────────
# 링크 허브: 최신 featured 포함 최신 10편은 항상 펼치고, 나머지 이전 글은 <details>로 접는다.
LINKS_LATEST_VISIBLE = 10
# 글 수가 이 값 이상이 되면 링크 허브가 카테고리 3탭(최신 / 난방·가전 / 살림)으로 자동 전환된다.
LINKS_TABS_THRESHOLD = 30
LINKS_TAB_DEFS = (("all", "최신"), ("heating", "난방·가전"), ("living", "살림"))
LINKS_HEATING_KEYWORDS = (
    "난방", "히터", "온풍", "전기요", "전기매트", "난로", "가습", "제습", "건조",
    "선풍", "에어컨", "커튼", "단열", "뽁뽁이", "결로", "동파", "핫팩", "손난로", "보일러",
)
# 제휴 파트너(URL 호스트로 판별 — 제휴 URL 문자열은 절대 변형하지 않는다)
PARTNER_LABELS = {"coupang": "쿠팡", "ohou": "오늘의집"}
CTA_BUTTON_LABEL = "최저가 및 상세 스펙 확인하기"
MID_CTA_HEADING_HINTS = ("한눈에", "비교", "가격대")

CSS = """
:root {
  color-scheme: light dark;
  --bg: #f5f6f8;
  --card: #ffffff;
  --text: #1c1f23;
  --muted: #5f6975;
  --line: #e3e6ea;
  --accent: #2563eb;
  --accent-soft: #eef4ff;
  --notice: #f7f8fa;
  --warn-soft: #fff7e0;
  --warn-line: #f1c97a;
  --warn-text: #8a5a00;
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
    --warn-soft: #33290f;
    --warn-line: #7a5c17;
    --warn-text: #f5c96b;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; scroll-behavior: smooth; }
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
a { color: var(--accent); }
.wrap { max-width: 760px; margin: 0 auto; padding: 0 18px; }
.sr-only {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
}
.site-header { padding: 26px 0 10px; }
.site-brand { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
.brand-icon { width: 28px; height: 28px; border-radius: 50%; object-fit: cover; flex: none; display: block; background: var(--notice); }
.site-title { margin: 0; font-size: 1.38rem; line-height: 1.3; letter-spacing: -0.01em; font-weight: 800; }
.site-title a { color: var(--text); text-decoration: none; }
.tagline { margin: 0; color: var(--muted); font-size: 0.9rem; }
.site-nav { display: flex; flex-wrap: wrap; gap: 2px 16px; margin-top: 12px; padding-bottom: 6px; font-size: 0.92rem; border-bottom: 1px solid var(--line); }
.site-nav a { color: var(--muted); text-decoration: none; padding: 3px 0; border-bottom: 2px solid transparent; }
.site-nav a:hover { color: var(--accent); }
.site-nav a[aria-current="page"] { color: var(--accent); font-weight: 700; border-bottom-color: var(--accent); }
main { padding: 18px 0 10px; }
.home-heading { margin: 0 0 12px; font-size: 1.05rem; letter-spacing: -0.01em; }
.card-list { display: grid; gap: 18px; }
.card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.card-thumb { display: block; aspect-ratio: 16 / 9; overflow: hidden; background: var(--notice); }
.card-thumb img { display: block; width: 100%; height: 100%; object-fit: cover; }
.card-inner { padding: 16px 18px 18px; }
.card-meta, .article-meta {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  font-size: 0.82rem; color: var(--muted);
}
.badge {
  display: inline-block; padding: 1px 8px; border-radius: 999px;
  background: var(--accent-soft); color: var(--accent);
  font-weight: 700; font-size: 0.76rem;
}
.badge.ready { background: var(--notice); color: var(--muted); }
.card-title { margin: 8px 0 8px; font-size: 1.16rem; line-height: 1.42; letter-spacing: -0.01em; }
.card-title a { color: var(--text); text-decoration: none; }
.card-title a:hover { color: var(--accent); }
.card-summary {
  margin: 0 0 12px; color: var(--muted); font-size: 0.93rem; line-height: 1.65;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.more-link { display: inline-block; font-weight: 700; font-size: 0.92rem; text-decoration: none; }
.more-link::after { content: " →"; }
.empty {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 34px 22px; text-align: center;
}
.empty h2 { margin: 0 0 8px; font-size: 1.1rem; }
.empty p { margin: 0; color: var(--muted); font-size: 0.94rem; }
.breadcrumb { margin: 0 0 12px; font-size: 0.84rem; color: var(--muted); }
.breadcrumb a { color: var(--muted); text-decoration: none; }
.breadcrumb a:hover { color: var(--accent); }
.article {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 24px 22px 22px;
}
.article-title { margin: 8px 0 16px; font-size: 1.58rem; line-height: 1.38; letter-spacing: -0.02em; }
.post-hero, .post-figure { margin: 0; }
.post-hero { margin: 0 0 18px; }
.post-hero img, .post-figure img {
  display: block; width: 100%; height: auto; max-width: 100%;
  border-radius: 12px; background: var(--notice); object-fit: cover;
}
.post-gallery { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 20px 0 6px; }
.post-gallery.single { grid-template-columns: 1fr; max-width: 560px; }
.post-hero figcaption, .post-figure figcaption {
  margin: 6px 0 0; color: var(--muted); font-size: 0.8rem; line-height: 1.5; text-align: center;
}
.post-body h2 { margin: 28px 0 8px; font-size: 1.14rem; line-height: 1.45; letter-spacing: -0.01em; }
.post-body h3, .post-body h4 { margin: 20px 0 6px; font-size: 1.02rem; }
.post-body p { margin: 10px 0; }
.post-body ul, .post-body ol { margin: 8px 0 12px; padding-left: 1.35em; }
.post-body li { margin: 4px 0; }
.post-body blockquote {
  margin: 14px 0; padding: 10px 14px;
  border-left: 3px solid var(--accent); border-radius: 0 8px 8px 0;
  background: var(--notice); font-size: 0.94rem;
}
.post-body blockquote p { margin: 0; }
.post-body code { padding: 1px 5px; border-radius: 5px; background: var(--notice); font-size: 0.92em; }
.links { margin-top: 20px; padding-top: 14px; border-top: 1px dashed var(--line); }
.links h3 { margin: 0 0 6px; font-size: 0.95rem; }
.links ul { margin: 0; padding-left: 1.2em; }
.links li { margin: 4px 0; }
.links a { font-weight: 600; }
/* ── 본문 가독성·시각 자료 (2027-01-01 14일차~ 3AI 합의 개편) ───────────── */
.post-body p { margin: 12px 0; }
.post-body ul, .post-body ol { margin: 10px 0 14px; }
.post-body li { margin: 6px 0; }
.post-body h2 {
  margin: 34px 0 10px; padding-left: 10px; font-size: 1.16rem; line-height: 1.4;
  letter-spacing: -0.01em; border-left: 4px solid var(--accent);
}
.post-body h3 { margin: 22px 0 6px; font-size: 1.03rem; color: var(--text); }
.post-body h2 + p, .post-body h3 + p { margin-top: 4px; }
.post-body blockquote { margin: 16px 0; padding: 11px 14px; }
.post-body .post-figure { margin: 18px 0 20px; }
/* 핵심 요약 콜아웃: ::summary 제목 … ::end */
.summary-box {
  margin: 18px 0; padding: 14px 16px; border-radius: 12px;
  background: var(--accent-soft); border: 1px solid var(--accent);
  font-size: 0.96rem; line-height: 1.65;
}
.summary-box .summary-title { margin: 0 0 6px; font-weight: 800; color: var(--accent); font-size: 0.94rem; }
.summary-box p { margin: 6px 0; }
.summary-box ul { margin: 6px 0 0; padding-left: 1.15em; }
.summary-box li { margin: 4px 0; }
/* 주의·안전 박스: ::callout 제목 … ::end */
.caution-box {
  margin: 18px 0; padding: 13px 15px; border-radius: 12px;
  background: var(--warn-soft); border: 1px solid var(--warn-line);
  font-size: 0.95rem; line-height: 1.62;
}
.caution-box .caution-title { margin: 0 0 6px; font-weight: 800; font-size: 0.94rem; color: var(--warn-text); }
.caution-box p { margin: 6px 0; }
.caution-box ul { margin: 6px 0 0; padding-left: 1.15em; }
.caution-box li { margin: 4px 0; }
/* 체크리스트 카드: ::check 제목 … ::end */
.checklist-card {
  margin: 18px 0; padding: 13px 15px; border-radius: 12px;
  background: var(--card); border: 1px solid var(--line);
  font-size: 0.95rem; line-height: 1.6;
}
.checklist-card .checklist-title { margin: 0 0 6px; font-weight: 800; font-size: 0.94rem; }
.checklist-card ul { list-style: none; margin: 4px 0 0; padding: 0; }
.checklist-card li { position: relative; margin: 6px 0; padding-left: 1.55em; }
.checklist-card li::before {
  content: "✔"; position: absolute; left: 0; top: 0; color: var(--accent); font-weight: 700;
}
/* 그래프·도표 그림: ::chart 이미지경로 | 캡션 */
.chart-figure { margin: 18px 0; }
.chart-figure img {
  display: block; width: 100%; height: auto; max-width: 100%;
  border-radius: 10px; border: 1px solid var(--line); background: var(--card);
}
.chart-figure figcaption {
  margin: 7px 0 0; color: var(--muted); font-size: 0.78rem; line-height: 1.5; text-align: center;
}
/* 전치형 비교표(| … | 마크다운 표) — 모바일 가로 스크롤 + 첫 열 고정 */
.table-scroll {
  margin: 16px 0 6px; overflow-x: auto; -webkit-overflow-scrolling: touch;
  border: 1px solid var(--line); border-radius: 12px; background: var(--card);
}
.table-scroll:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.comparison-table {
  width: 100%; min-width: 480px; border-collapse: separate; border-spacing: 0;
  font-size: 0.79rem; line-height: 1.42; word-break: keep-all;
}
.comparison-table th, .comparison-table td {
  padding: 8px 8px; border-bottom: 1px solid var(--line); vertical-align: middle;
  border-right: 1px solid var(--line); text-align: center;
}
.comparison-table thead th {
  background: var(--notice); font-weight: 700; text-align: center; color: var(--text);
}
.comparison-table thead th:first-child { text-align: left; position: sticky; left: 0; z-index: 3; box-shadow: 1px 0 0 var(--line); }
.comparison-table thead th:not(:first-child) { min-width: 100px; }
.comparison-table tbody th[scope="row"], .comparison-table tbody td:first-child {
  position: sticky; left: 0; z-index: 2; background: var(--card);
  width: 80px; min-width: 80px; max-width: 96px; text-align: left; font-weight: 700;
  box-shadow: 1px 0 0 var(--line);
}
.comparison-table tbody tr:last-child th, .comparison-table tbody tr:last-child td { border-bottom: 0; }
.comparison-table th:last-child, .comparison-table td:last-child { border-right: 0; }
.comparison-table .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.comparison-table .center { text-align: center; }
.table-hint { display: none; margin: 0 0 16px; color: var(--muted); font-size: 0.74rem; text-align: right; }
@media (max-width: 600px) {
  .table-hint { display: block; }
  .post-body p { margin: 11px 0; }
  .post-body h2 { margin: 30px 0 8px; font-size: 1.12rem; }
  .summary-box, .caution-box, .checklist-card { padding: 12px 13px; font-size: 0.94rem; }
  .comparison-table { font-size: 0.78rem; }
  .comparison-table th, .comparison-table td { padding: 7px 7px; }
}
/* 글 페이지 버튼형 제휴 CTA (본문 50% 지점 + 최하단) */
.link-btn {
  display: flex; flex-direction: column; justify-content: center; gap: 2px;
  min-height: 56px; padding: 12px 16px; border-radius: 12px;
  background: var(--accent); color: #ffffff; text-align: center;
  font-weight: 700; font-size: 0.98rem; line-height: 1.4; text-decoration: none;
}
.link-btn .link-btn-name { display: block; }
.link-btn .link-btn-sub { display: block; font-weight: 500; font-size: 0.8rem; opacity: 0.92; }
.link-btn:hover { filter: brightness(1.06); }
.post-cta {
  margin: 20px 0 10px; padding: 10px; border: 2px solid var(--accent);
  border-radius: 14px; background: var(--card); scroll-margin-top: 12px;
}
.post-cta + .post-cta { margin-top: 10px; }
.post-cta-btn { min-height: 60px; }
.post-cta .link-btn-name { font-size: 0.88rem; font-weight: 600; line-height: 1.4; }
.post-cta .post-cta-action { display: block; font-size: 1.04rem; font-weight: 800; letter-spacing: -0.01em; }
.post-hub-link {
  margin: 16px 0 0; padding: 13px 14px; border-radius: 12px;
  background: var(--notice); border: 1px solid var(--line); text-align: center;
}
.post-hub-link p { margin: 0 0 8px; font-size: 0.9rem; color: var(--muted); line-height: 1.5; }
.post-hub-btn {
  display: inline-block; min-height: 44px; padding: 10px 16px; border-radius: 10px;
  border: 1px solid var(--accent); color: var(--accent);
  font-weight: 800; font-size: 0.92rem; text-decoration: none; line-height: 1.5;
}
.post-hub-btn:hover { background: var(--accent-soft); }
.partner-badge {
  display: inline-block; padding: 1px 6px; border-radius: 999px;
  border: 1px solid var(--line); background: var(--notice); color: var(--muted);
  font-weight: 700; font-size: 0.75rem; line-height: 1.4; white-space: nowrap;
}
.disclosure {
  margin: 0 0 18px; padding: 10px 12px; border-radius: 8px;
  background: var(--notice); color: var(--muted);
  font-size: 0.82rem; line-height: 1.55;
}
.disclosure.affiliate-disclosure {
  border: 1px solid var(--accent); border-left: 4px solid var(--accent);
  background: var(--accent-soft); color: var(--text); font-weight: 600;
}
.related { margin-top: 26px; }
.related h2 { margin: 0 0 10px; font-size: 1.08rem; }
.related-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.related-item {
  background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 12px 14px;
}
.related-item a.related-link { color: var(--text); font-weight: 700; text-decoration: none; display: block; line-height: 1.45; }
.related-item a.related-link:hover { color: var(--accent); }
.related-meta { margin-top: 4px; font-size: 0.8rem; color: var(--muted); }
.related-item p { margin: 5px 0 0; font-size: 0.88rem; color: var(--muted); line-height: 1.6; }
.page-card {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 26px 22px 24px;
}
.page-card h1 { margin: 0 0 14px; font-size: 1.5rem; line-height: 1.35; letter-spacing: -0.02em; }
.page-card h2 { margin: 26px 0 8px; font-size: 1.12rem; line-height: 1.45; }
.page-card p { margin: 10px 0; }
.page-card ul, .page-card ol { margin: 8px 0 12px; padding-left: 1.35em; }
.page-card li { margin: 5px 0; }
.page-card .lead { color: var(--muted); }
.page-card .meta-note { margin-top: 22px; padding-top: 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 0.84rem; }
.page-card .contact-box {
  margin: 16px 0; padding: 16px 16px; border-radius: 12px;
  background: var(--notice); border: 1px solid var(--line);
}
.page-card .contact-box p { margin: 6px 0; }
.page-card .button {
  display: inline-block; margin-top: 6px; padding: 9px 14px; border-radius: 10px;
  background: var(--accent); color: #ffffff; font-weight: 700; text-decoration: none;
}
.site-footer { margin-top: 14px; padding: 18px 0 40px; color: var(--muted); font-size: 0.82rem; border-top: 1px solid var(--line); }
.site-footer p { margin: 5px 0; }
.site-footer .footer-count { font-weight: 700; color: var(--text); }
.footer-links { margin-top: 8px; }
.footer-links a { color: var(--muted); text-decoration: none; margin-right: 12px; }
.footer-links a:hover { color: var(--accent); }
@media (max-width: 560px) {
  .site-header { padding: 20px 0 8px; }
  .site-title { font-size: 1.24rem; }
  .article { padding: 18px 16px 16px; border-radius: 14px; }
  .article-title { font-size: 1.32rem; }
  .post-gallery { grid-template-columns: 1fr; }
  .page-card { padding: 20px 16px 18px; border-radius: 14px; }
  .card-inner { padding: 14px 14px 16px; }
}
""".strip()

# 마크다운 링크: http(s) 절대 URL 과 상대 경로(./, ../, /, posts/..., 파일명.html?src=..., #해시)를 모두 인식한다.
# (2027-01-01 수정) 예전에는 https?:// 만 인식해 상대 경로 링크가 원문 `[텍스트](경로)` 그대로 노출됐다.
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^\s)]+)\)")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
# 상대 경로 href 허용 문자(프로토콜 상대 // 는 제외). 허용 밖 문자나 http(s) 가 아닌 스킴은 링크로 만들지 않는다.
_REL_HREF_RE = re.compile(r"^(?!//)[A-Za-z0-9._~\-/%?#=&;+@]+$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_UL_RE = re.compile(r"^[-*]\s+(.*)$")
_OL_RE = re.compile(r"^\d+[.)]\s+(.*)$")
# 2027-01-01 개편: 파이프 비교표와 ::지시문 블록
_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$")
_DIRECTIVE_RE = re.compile(r"^::(summary|callout|check|chart)(?:\s+(.*))?$")
_NUM_CELL_RE = re.compile(r"^[0-9][0-9,.~%\s]*(?:원|만|개|건|종|회|시간|분|cm|mm|m|W|kW|dB|℃|clo|배|%)?$")
LAYOUT_V2_START_DATE = "2027-01-01"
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


def _render_link(m: re.Match) -> str:
    """_LINK_RE 매치 → <a>. http(s) 절대 링크는 기존 그대로(새 창·sponsored), 상대 경로는 내부 링크 <a href>."""
    label, url = m.group(1), m.group(2)
    if _ABS_URL_RE.match(url):
        return f'<a href="{url}" target="_blank" rel="noopener noreferrer sponsored">{label}</a>'
    # javascript:·data: 등 위험 스킴, 허용 밖 문자(따옴표·꺾쇠·역슬래시 등)는 링크로 만들지 않고 원문 그대로 둔다
    if _SCHEME_RE.match(url) or not _REL_HREF_RE.match(url):
        return m.group(0)
    return f'<a href="{url}">{label}</a>'


def render_inline(text: str) -> str:
    """한 줄 안의 마크다운(링크·굵게·코드)을 안전한 HTML로 바꾼다."""
    out = html.escape(text, quote=True)
    out = _LINK_RE.sub(_render_link, out)
    out = _BOLD_RE.sub(r"<strong>\1</strong>", out)
    out = _CODE_RE.sub(r"<code>\1</code>", out)
    return out


def _split_table_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def _render_inline_block(lines: list[str]) -> str:
    """요약·주의·체크리스트 박스 안 내용: '- '는 ul, 나머지는 문단."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append("<p>" + "<br>\n".join(render_inline(x) for x in para) + "</p>")
            para = []

    def flush_list() -> None:
        nonlocal items
        if items:
            out.append("<ul>" + "".join(f"<li>{render_inline(x)}</li>" for x in items) + "</ul>")
            items = []

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_para()
            flush_list()
            continue
        bullet = _UL_RE.match(line) or _OL_RE.match(line)
        if bullet:
            flush_para()
            items.append(bullet.group(1))
            continue
        flush_list()
        para.append(line)
    flush_para()
    flush_list()
    return "\n".join(out)


def _render_table(table_lines: list[str]) -> str:
    """파이프 표 → 전치형 비교표 HTML(가로 스크롤 + 첫 열 고정, 숫자 우측 정렬)."""
    header = _split_table_row(table_lines[0])
    align_cells = _split_table_row(table_lines[1]) if len(table_lines) > 1 else []
    aligns: list[str] = []
    for cell in align_cells:
        c = cell.strip()
        if c.startswith(":") and c.endswith(":"):
            aligns.append("center")
        elif c.endswith(":"):
            aligns.append("num")
        else:
            aligns.append("")

    def cell_class(idx: int, cell_text: str) -> str:
        if idx < len(aligns) and aligns[idx] == "num":
            return ' class="num"'
        if idx < len(aligns) and aligns[idx] == "center":
            return ' class="center"'
        plain = re.sub(r"[*`]", "", cell_text).strip()
        if idx > 0 and any(ch.isdigit() for ch in plain) and _NUM_CELL_RE.match(plain):
            return ' class="num"'
        return ""

    ncol = max(len(header), 1)
    out = [
        '<div class="table-scroll" role="region" aria-label="비교표 (좌우로 밀어서 보기)" tabindex="0">',
        '<table class="comparison-table">',
        "<thead><tr>",
    ]
    for idx, cell in enumerate(header):
        out.append(f'<th scope="col"{cell_class(idx, cell)}>{render_inline(cell)}</th>')
    out.append("</tr></thead>")
    out.append("<tbody>")
    for row_line in table_lines[2:]:
        cells = _split_table_row(row_line)
        if not any(c.strip() for c in cells):
            continue
        cells = (cells + [""] * ncol)[:ncol]
        out.append("<tr>")
        out.append(f'<th scope="row">{render_inline(cells[0])}</th>')
        for idx in range(1, ncol):
            out.append(f"<td{cell_class(idx, cells[idx])}>{render_inline(cells[idx])}</td>")
        out.append("</tr>")
    out.append("</tbody></table></div>")
    if ncol >= 4:
        out.append('<p class="table-hint">👉 표가 화면보다 넓어요. 좌우로 밀어서 나란히 비교해 보세요.</p>')
    return "\n".join(out)


def _render_directive_block(kind: str, title: str, block_lines: list[str]) -> str:
    inner = _render_inline_block(block_lines)
    if kind == "summary":
        heading = title or "💡 한 줄 요약"
        box_open = '<aside class="summary-box" aria-label="핵심 요약">'
        box_close = "</aside>"
        title_cls = "summary-title"
    elif kind == "callout":
        heading = title or "⚠️ 꼭 확인하세요"
        box_open = '<aside class="caution-box" role="note">'
        box_close = "</aside>"
        title_cls = "caution-title"
    else:
        heading = title or "✅ 체크리스트"
        box_open = '<div class="checklist-card">'
        box_close = "</div>"
        title_cls = "checklist-title"
    parts = [box_open, f'  <p class="{title_cls}">{render_inline(heading)}</p>']
    if inner:
        parts.append(inner)
    parts.append(box_close)
    return "\n".join(parts)


def render_chart_figure(src: str, caption: str, *, out_dir: Path | None = None, src_prefix: str = "../") -> str:
    """::chart 지시문 → <figure class="chart-figure"> (본문 그래프·도표·플로우차트)."""
    src = src.strip()
    if not src or not (_ABS_URL_RE.match(src) or _REL_SRC_RE.match(src)):
        return ""
    rel = re.sub(r"^\./", "", src)
    dims = None
    if out_dir is not None and not _ABS_URL_RE.match(rel):
        dims = read_image_size(out_dir / rel)
    href = rel if _ABS_URL_RE.match(rel) else src_prefix + rel
    alt = caption or "본문 그래프"
    attrs = [f'src="{html.escape(href, quote=True)}"', f'alt="{html.escape(alt, quote=True)}"']
    if dims:
        w, h = dims
        attrs += [f'width="{w}"', f'height="{h}"', f'style="aspect-ratio: {w} / {h}"']
    attrs += ['loading="lazy"', 'decoding="async"']
    parts = ['<figure class="chart-figure">', "  <img " + " ".join(attrs) + ">"]
    if caption:
        parts.append(f"  <figcaption>{html.escape(caption)}</figcaption>")
    parts.append("</figure>")
    return "\n".join(parts)


def render_markdown(markdown: str, *, out_dir: Path | None = None, src_prefix: str = "../") -> str:
    """작은 마크다운 변환기.

    지원: 제목(##~####), 목록(-, 1.), 인용(>), 문단, 인라인 링크/굵게/코드.
    2027-01-01 14일차~ 개편 확장:
      - 파이프 비교표 `| 항목 | A | B |` + 구분선 `| --- | ---: |` → .comparison-table
      - `::summary 제목` … `::end` → 핵심 요약 콜아웃 .summary-box
      - `::callout 제목` … `::end` → 주의·안전 박스 .caution-box
      - `::check 제목` … `::end`   → 체크리스트 카드 .checklist-card
      - `::chart images/파일.png | 캡션` → 그래프·도표 그림 .chart-figure
    """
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

    def flush_all() -> None:
        flush_para()
        flush_list()
        flush_quote()

    i = 0
    total = len(lines)
    while i < total:
        line = lines[i].strip()
        if not line:
            flush_all()
            i += 1
            continue

        # 1) 파이프 비교표: 헤더 줄 바로 다음이 구분선(| --- | ---: |)일 때만 표로 변환한다.
        if line.startswith("|") and i + 1 < total and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            flush_all()
            table_lines = [line, lines[i + 1].strip()]
            i += 2
            while i < total and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            out.append(_render_table(table_lines))
            continue

        # 2) 확장 블록: ::summary / ::callout / ::check … ::end, ::chart src | caption
        if line == "::end":  # 닫는 줄이 홀로 남은 경우(예: ::chart 뒤 실수)에는 글자로 노출하지 않는다
            flush_all()
            i += 1
            continue
        directive = _DIRECTIVE_RE.match(line)
        if directive:
            kind = directive.group(1)
            arg = (directive.group(2) or "").strip()
            flush_all()
            if kind == "chart":
                src, _, caption = arg.partition("|")
                chart_html = render_chart_figure(src.strip(), caption.strip(), out_dir=out_dir, src_prefix=src_prefix)
                if chart_html:
                    out.append(chart_html)
                i += 1
                continue
            block_lines: list[str] = []
            i += 1
            while i < total and lines[i].strip() != "::end":
                block_lines.append(lines[i])
                i += 1
            i += 1  # '::end' 소비 (닫는 줄이 없으면 끝까지)
            out.append(_render_directive_block(kind, arg, block_lines))
            continue

        if line.startswith(">"):
            flush_para()
            flush_list()
            quote.append(line[1:].strip())
            i += 1
            continue
        flush_quote()

        heading = _HEADING_RE.match(line)
        if heading:
            flush_para()
            flush_list()
            level = min(max(len(heading.group(1)), 2), 4)
            out.append(f"<h{level}>{render_inline(heading.group(2))}</h{level}>")
            i += 1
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
            i += 1
            continue

        if list_tag:
            flush_list()
        para.append(line)
        i += 1

    flush_all()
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
    # SVG(인라인 생성 그래프·플로우차트)는 viewBox·width/height 속성에서 크기를 읽는다.
    if path.suffix.lower() == ".svg":
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:4000]
            vb = re.search(r'viewBox="\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)\s*"', text)
            if vb:
                return int(float(vb.group(1))), int(float(vb.group(2)))
            wm = re.search(r'<svg[^>]*\bwidth="([\d.]+)', text)
            hm = re.search(r'<svg[^>]*\bheight="([\d.]+)', text)
            if wm and hm:
                return int(float(wm.group(1))), int(float(hm.group(1)))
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


def render_image_tag(img: dict, eager: bool = False, src_prefix: str = "") -> str:
    src = img["src"]
    if src_prefix and not _ABS_URL_RE.match(src):
        src = src_prefix + src
    attrs = [
        f'src="{html.escape(src, quote=True)}"',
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


def render_figure(img: dict, eager: bool = False, figure_class: str = "post-figure", src_prefix: str = "") -> str:
    caption = img["caption"]
    if "AI 생성" not in caption:
        caption = (caption + " · " if caption else "") + AI_IMAGE_NOTE
    return (
        f'<figure class="{figure_class}">\n'
        f"  {render_image_tag(img, eager=eager, src_prefix=src_prefix)}\n"
        f"  <figcaption>{html.escape(caption)}</figcaption>\n"
        "</figure>"
    )


def render_images(images: list[dict], eager_first: bool = False, src_prefix: str = "") -> tuple[str, str]:
    """(히어로 HTML, 나머지 그리드 HTML)을 돌려준다. 이미지가 없으면 빈 문자열."""
    if not images:
        return "", ""
    hero = render_figure(images[0], eager=eager_first, figure_class="post-hero", src_prefix=src_prefix)
    rest = images[1:]
    if not rest:
        return hero, ""
    figures = "\n".join(render_figure(img, src_prefix=src_prefix) for img in rest)
    grid_class = "post-gallery single" if len(rest) == 1 else "post-gallery"
    gallery = f'<div class="{grid_class}">\n{figures}\n</div>'
    return hero, gallery


def render_card_image(img: dict, eager: bool) -> str:
    """홈 카드 썸네일 (고정 16:9 틀 안에서 잘라 보여 줌 → CLS 방지)."""
    return render_image_tag(img, eager=eager)


def plain_excerpt(markdown: str, limit: int = 155) -> str:
    """마크다운 본문에서 메타 설명·구조화 데이터용 첫 문단 발췌를 만든다."""
    lines: list[str] = []
    for raw in (markdown or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith(">") or line.startswith("#") or line.startswith("|") or line.startswith("::"):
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


def post_title(post: dict) -> str:
    return str(post.get("title") or post.get("topic") or "제목 없음").strip() or "제목 없음"


def post_date_iso(post: dict) -> str:
    """글의 공개/작성 기준 ISO 날짜(YYYY-MM-DD). 없으면 빈 문자열."""
    status = str(post.get("status") or "")
    raw = ""
    if status == "published" and post.get("published_at"):
        raw = str(post.get("published_at") or "")
    if not raw:
        raw = str(post.get("date") or post.get("published_at") or "")
    match = _DATE_RE.match(raw.strip())
    if not match:
        return ""
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def post_display_date(post: dict) -> str:
    status = str(post.get("status") or "")
    date_value = post.get("published_at") if status == "published" else post.get("date")
    if not date_value:
        date_value = post.get("date") or post.get("published_at") or ""
    return str(date_value)


def post_meta_description(post: dict, limit: int = 155) -> str:
    explicit = str(post.get("meta_description") or "").strip()
    if explicit:
        return explicit
    return plain_excerpt(str(post.get("blog_markdown") or ""), limit=limit) or post_title(post)


def card_excerpt(post: dict, limit: int = 120) -> str:
    explicit = str(post.get("summary") or "").strip()
    if explicit:
        return explicit
    return plain_excerpt(str(post.get("blog_markdown") or ""), limit=limit) or post_title(post)


def valid_affiliate_links(post: dict) -> list[dict]:
    """실제 http(s) 주소가 들어 있는 제휴 링크만 돌려준다 (빈 자리 표시자는 제외)."""
    links = post.get("affiliate_links")
    if not isinstance(links, list):
        return []
    rows: list[dict] = []
    for link in links:
        if not isinstance(link, dict):
            continue
        url = str(link.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            continue
        label = str(link.get("label") or url).strip() or url
        rows.append({"label": label, "url": url})
    return rows


def has_affiliate_links(post: dict) -> bool:
    return bool(valid_affiliate_links(post))


def partner_for_url(url: str) -> str:
    """제휴 URL의 호스트로 파트너를 판별한다(URL 문자열은 건드리지 않는다)."""
    host = ""
    try:
        host = (urllib.parse.urlparse(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        host = ""
    if host == "link.coupang.com" or host.endswith(".coupang.com"):
        return "coupang"
    if host == "ozip.me" or host.endswith(".ozip.me"):
        return "ohou"
    return ""


def post_partners(post: dict) -> list[str]:
    partners: list[str] = []
    for link in valid_affiliate_links(post):
        partner = partner_for_url(link["url"])
        if partner and partner not in partners:
            partners.append(partner)
    return partners


def partner_badge_html(partner: str) -> str:
    label = PARTNER_LABELS.get(partner, "")
    if not label:
        return ""
    return f'<span class="partner-badge partner-badge-{html.escape(partner, quote=True)}">[{html.escape(label)}]</span>'


def links_anchor_id(post: dict) -> str:
    """링크 허브 카드 앵커: #day-N (일차가 없으면 글 ID)."""
    try:
        day = int(post.get("day") or 0)
    except (TypeError, ValueError):
        day = 0
    return f"day-{day}" if day else safe_anchor(post.get("id") or "")


def links_category_for(post: dict) -> str:
    """30편 이상 탭 전환용 카테고리(heating | living). 글의 links_category가 있으면 우선한다."""
    explicit = str(post.get("links_category") or "").strip().lower()
    if explicit in ("heating", "living"):
        return explicit
    text = " ".join(str(post.get(key) or "") for key in ("title", "topic"))
    return "heating" if any(word in text for word in LINKS_HEATING_KEYWORDS) else "living"


def render_post_cta(post: dict, surface: str) -> str:
    """글 페이지 버튼형 제휴 CTA (surface: post_mid | post_bottom).

    대가성 고지 문구는 버튼 안에 넣지 않는다(글 h1 아래 지정 고지 1회가 원문 그대로 유지).
    href 는 queue/posts.json 의 affiliate_links[0].url 문자열을 한 글자도 바꾸지 않고 그대로 쓴다.
    """
    links = valid_affiliate_links(post)
    if not links:
        return ""
    post_id = safe_anchor(post.get("id") or "")
    cls = "post-cta post-cta-mid" if surface == "post_mid" else "post-cta post-cta-bottom"
    lines = [f'<section class="{cls}" aria-label="제휴 상품 최저가 확인">']
    for link in links:
        partner = partner_for_url(link["url"]) or "coupang"
        name, sub = split_affiliate_label(link["label"])
        see = f"{PARTNER_LABELS.get(partner, '판매처')}에서 보기"
        sub_line = sub if sub.startswith(see) else (see + (f" · {sub}" if sub else ""))
        lines += [
            f'  <a class="link-btn post-cta-btn" href="{html.escape(link["url"], quote=True)}" target="_blank" '
            f'rel="sponsored nofollow noopener noreferrer" data-partner="{html.escape(partner, quote=True)}" '
            f'data-post-id="{html.escape(post_id, quote=True)}" data-surface="{html.escape(surface, quote=True)}">',
            f'    <span class="link-btn-name">{html.escape(name)}</span>',
            f'    <span class="post-cta-action">{html.escape(CTA_BUTTON_LABEL)}</span>',
            f'    <span class="link-btn-sub">{html.escape(sub_line)}</span>',
            "  </a>",
        ]
    lines.append("</section>")
    return "\n".join(lines)


def _strip_tags(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment)).strip()


def insert_post_mid_cta(body_html: str, cta_html: str) -> str:
    """본문 HTML의 핵심 비교표 절('한눈에/비교/가격대' h2) 직후에 중간 CTA를 끼운다.

    해당 절이 없으면 h2 경계 중 본문 50%에 가장 가까운 곳에 넣는다.
    도입부 앞과 마지막 절 뒤(하단 CTA 자리)에는 넣지 않는다.
    """
    if not cta_html or not body_html:
        return body_html
    parts = re.split(r"(?=<h2>)", body_html)
    if len(parts) < 2:
        return body_html + "\n" + cta_html
    lengths = [len(_strip_tags(part)) for part in parts]
    total = max(sum(lengths), 1)
    cum = 0
    candidates: list[tuple[int, float, bool]] = []
    for index, part in enumerate(parts):
        cum += lengths[index]
        if index == 0 or index == len(parts) - 1:
            continue
        match = re.match(r"<h2>(.*?)</h2>", part, re.S)
        heading = _strip_tags(match.group(1)) if match else ""
        is_compare = any(hint in heading for hint in MID_CTA_HEADING_HINTS) and not any(
            skip in heading for skip in ("함께 보면", "다른 ", "관련")
        )
        candidates.append((index, cum / total, is_compare))
    if not candidates:
        return body_html + "\n" + cta_html
    compare_candidates = [c for c in candidates if c[2]]
    if compare_candidates:
        # 핵심 비교표 절보다 앞에는 넣지 않고, 그 뒤 경계 중 본문 50%에 가장 가까운 곳에 넣는다.
        first_compare = min(c[0] for c in compare_candidates)
        pool = [c for c in candidates if c[0] >= first_compare]
    else:
        pool = candidates
    chosen_index = min(pool, key=lambda c: abs(c[1] - 0.5))[0]
    merged = parts[: chosen_index + 1] + [cta_html] + parts[chosen_index + 1 :]
    return "\n".join(merged)


def render_post_hub_link() -> str:
    """글 하단 → 추천템 모아보기(links.html). ?src= 는 추적 스크립트가 붙인다."""
    return "\n".join(
        [
            '<section class="post-hub-link" aria-label="추천템 모아보기">',
            "  <p>💡 다른 추천템과 전체 비교표가 궁금하다면?</p>",
            '  <a class="post-hub-btn" href="../links.html" data-src-link>추천템 모아보기</a>',
            "</section>",
        ]
    )


def render_disclosure(post: dict) -> str:
    """대가성 문구 분리: 제휴 링크가 있을 때만 제휴 수수료 고지, 없으면 순수 비교·정보 글로 표시."""
    if has_affiliate_links(post):
        text = str(post.get("disclosure") or "").strip() or DEFAULT_DISCLOSURE
        return f'<p class="disclosure affiliate-disclosure">{html.escape(text)}</p>'
    return f'<p class="disclosure">{html.escape(NO_AFFILIATE_NOTE)}</p>'


def seo_escape(value: str) -> str:
    return html.escape(str(value), quote=True)


def render_json_ld_script(json_ld: dict) -> str:
    # JSON-LD: 본문에 </script> 가 들어가도 깨지지 않게 '<' 를 이스케이프한다.
    ld_json = json.dumps(json_ld, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    return '<script type="application/ld+json">\n' + ld_json + "\n</script>"


def render_ga4_snippet(measurement_id: str | None = None) -> str:
    """GA4 표준 gtag.js 스니펫. 측정 ID 형식(G-XXXXXXXXXX)이 아니면 빈 문자열."""
    ga_id = str(GA4_MEASUREMENT_ID if measurement_id is None else measurement_id).strip()
    if not re.fullmatch(r"G-[A-Za-z0-9]{4,20}", ga_id):
        return ""
    ga_js = f"https://www.googletagmanager.com/gtag/js?id={ga_id}"
    return "\n".join(
        [
            '<!-- Google tag (gtag.js) — Google Analytics 4 방문 통계 -->',
            f'<script async src="{ga_js}"></script>',
            "<script>",
            "  window.dataLayer = window.dataLayer || [];",
            "  function gtag(){dataLayer.push(arguments);}",
            "  gtag('js', new Date());",
            f"  gtag('config', '{ga_id}');",
            "</script>",
        ]
    )


def build_head_meta(
    *,
    title_tag: str,
    description: str,
    canonical: str,
    og_type: str,
    og_title: str,
    og_description: str,
    og_image: str,
    json_ld: dict,
    site_name: str,
) -> str:
    lines = [
        f"<title>{html.escape(title_tag)}</title>",
        f'<meta name="description" content="{seo_escape(description)}">',
        f'<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">',
    ]
    if NAVER_SITE_VERIFICATION.strip():
        lines.append(f'<meta name="naver-site-verification" content="{seo_escape(NAVER_SITE_VERIFICATION.strip())}">')
    lines += [
        f'<link rel="canonical" href="{seo_escape(canonical)}">',
        f'<meta property="og:type" content="{seo_escape(og_type)}">',
        f'<meta property="og:site_name" content="{seo_escape(site_name)}">',
        '<meta property="og:locale" content="ko_KR">',
        f'<meta property="og:title" content="{seo_escape(og_title)}">',
        f'<meta property="og:description" content="{seo_escape(og_description)}">',
        f'<meta property="og:url" content="{seo_escape(canonical)}">',
    ]
    if og_image:
        lines.append(f'<meta property="og:image" content="{seo_escape(og_image)}">')
        lines.append(f'<meta property="og:image:alt" content="{seo_escape(og_title)} 대표 이미지">')
    card = "summary_large_image" if og_image else "summary"
    lines += [
        f'<meta name="twitter:card" content="{card}">',
        f'<meta name="twitter:title" content="{seo_escape(og_title)}">',
        f'<meta name="twitter:description" content="{seo_escape(og_description)}">',
    ]
    if og_image:
        lines.append(f'<meta name="twitter:image" content="{seo_escape(og_image)}">')
    ga4_snippet = render_ga4_snippet()
    if ga4_snippet:
        lines.append(ga4_snippet)
    lines.append(render_json_ld_script(json_ld))
    return "\n".join(lines)


LINKS_CSS = """
/* links.html 전용 — 모바일 우선 링크 허브 (바깥 style.css 변수·폰트를 그대로 사용) */
.links-main { max-width: 520px; margin: 0 auto; padding: 2px 12px 32px; }
.links-profile { display: flex; align-items: center; gap: 8px; margin: 0 0 4px; text-align: left; }
.links-avatar {
  width: 36px; height: 36px; border-radius: 50%; object-fit: cover;
  display: block; margin: 0; flex: none; background: var(--notice);
}
.links-profile-text { min-width: 0; }
.links-name { margin: 0; font-size: 1.02rem; line-height: 1.2; font-weight: 800; letter-spacing: -0.01em; }
.links-sub { margin: 1px 0 0; color: var(--muted); font-size: 0.75rem; line-height: 1.3; }
/* 대가성 지정 문구 2줄 — 원문 그대로, 12px(0.75rem) 하한 */
.links-disclosure {
  margin: 0 0 6px; padding: 4px 8px; border-radius: 10px;
  background: var(--notice); color: var(--text);
  font-size: 0.75rem; line-height: 1.35; text-align: left;
}
.links-featured {
  background: var(--card); border: 2px solid var(--accent); border-radius: 16px;
  padding: 6px 8px 2px; margin: 0 0 8px; scroll-margin-top: 10px;
}
.link-btn-featured {
  min-height: 56px; padding: 8px 12px; font-size: 0.95rem; line-height: 1.35;
  box-shadow: 0 3px 12px rgba(37, 99, 235, 0.2);
}
.link-btn-featured .link-btn-sub { font-size: 0.75rem; }
.links-featured-title { margin: 5px 2px 0; font-size: 0.95rem; line-height: 1.35; letter-spacing: -0.01em; }
.links-featured-title a { color: var(--text); text-decoration: none; }
.links-featured-title a:hover { color: var(--accent); }
.links-featured-meta {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
  margin: 3px 2px 0; font-size: 0.75rem; color: var(--muted);
}
.links-featured .link-sub { margin-top: 0; padding: 4px 8px; min-height: 34px; font-size: 0.82rem; line-height: 1.4; }
.links-list { display: grid; gap: 12px; }
.link-card {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 12px 12px 10px; scroll-margin-top: 10px;
}
.link-card[hidden], .links-featured[hidden] { display: none; }
.link-card-meta {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
  font-size: 0.75rem; color: var(--muted);
}
.link-badge {
  display: inline-block; padding: 1px 8px; border-radius: 999px;
  background: var(--accent-soft); color: var(--accent);
  font-weight: 700; font-size: 0.75rem;
}
.partner-badge {
  display: inline-block; padding: 1px 6px; border-radius: 999px;
  border: 1px solid var(--line); background: var(--notice); color: var(--text);
  font-weight: 700; font-size: 0.75rem; line-height: 1.4; white-space: nowrap;
}
.partner-badge-coupang { border-color: #e07a52; color: #b4491f; }
.partner-badge-ohou { border-color: #2fa3a3; color: #0f6f6f; }
@media (prefers-color-scheme: dark) {
  .partner-badge-coupang { border-color: #ff9a6b; color: #ffb894; }
  .partner-badge-ohou { border-color: #5fd0d0; color: #8fe3e3; }
}
.link-card-title { margin: 6px 0 8px; font-size: 1rem; line-height: 1.42; letter-spacing: -0.01em; }
.link-btn {
  display: flex; flex-direction: column; justify-content: center; gap: 2px;
  min-height: 56px; padding: 12px 16px; border-radius: 12px;
  background: var(--accent); color: #ffffff; text-align: center;
  font-weight: 700; font-size: 0.98rem; line-height: 1.4; text-decoration: none;
}
.link-btn + .link-btn { margin-top: 8px; }
.link-btn-name { display: block; }
.link-btn-sub { display: block; font-weight: 500; font-size: 0.8rem; opacity: 0.92; }
.link-btn:hover { filter: brightness(1.06); }
.link-sub {
  display: block; margin-top: 6px; padding: 7px 8px; min-height: 40px;
  text-align: center; font-size: 0.86rem; font-weight: 700;
  color: var(--muted); text-decoration: none; border-radius: 10px;
  line-height: 1.5;
}
.link-sub:hover { color: var(--accent); background: var(--notice); }
/* 이전 글 접기 (<details>) */
.links-more { margin: 14px 0 0; }
.links-more summary {
  display: block; padding: 12px 14px; min-height: 44px; cursor: pointer;
  list-style: none; text-align: center;
  border: 1px dashed var(--accent); border-radius: 12px;
  background: var(--accent-soft); color: var(--accent);
  font-weight: 800; font-size: 0.9rem; line-height: 1.5;
}
.links-more summary::-webkit-details-marker { display: none; }
.links-more summary::after { content: " ▾"; }
.links-more[open] summary::after { content: " ▴"; }
.links-more .links-list { margin-top: 12px; }
/* #day-N 해시로 진입했을 때 잠시 강조 */
.hash-highlight { animation: linksHashPulse 2.4s ease-out 1; }
@keyframes linksHashPulse {
  0%, 55% { box-shadow: 0 0 0 3px var(--accent); background: var(--accent-soft); }
  100% { box-shadow: 0 0 0 0 rgba(0, 0, 0, 0); }
}
/* 30편 이상일 때만 렌더되는 카테고리 3탭 */
.links-tabs { display: flex; gap: 6px; margin: 0 0 12px; }
.links-tab {
  flex: 1 1 0; min-height: 44px; padding: 8px 6px; border-radius: 10px;
  border: 1px solid var(--line); background: var(--card); color: var(--muted);
  font: inherit; font-size: 0.85rem; font-weight: 700; cursor: pointer;
}
.links-tab[aria-selected="true"] { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.links-footer { margin: 18px 0 0; display: grid; gap: 10px; }
.links-social { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.links-social a {
  display: block; padding: 10px 4px; border-radius: 12px;
  border: 1px solid var(--line); background: var(--card);
  color: var(--text); text-decoration: none;
  text-align: center; font-weight: 700; font-size: 0.82rem; line-height: 1.4;
}
.links-social a:hover { color: var(--accent); border-color: var(--accent); }
.links-social .links-social-handle { display: block; font-weight: 500; font-size: 0.7rem; color: var(--muted); }
.links-legal {
  margin: 18px 0 0; color: var(--muted);
  font-size: 0.75rem; line-height: 1.6; text-align: center;
}
.links-legal a { color: var(--muted); }
@media (max-width: 360px) {
  .links-social { grid-template-columns: 1fr; }
}
""".strip()


def render_nav(prefix: str, current: str) -> str:
    items = [
        ("home", f"{prefix}index.html", "홈"),
        ("links", f"{prefix}links.html", "추천템 모아보기"),
        ("about", f"{prefix}about.html", "소개"),
        ("privacy", f"{prefix}privacy.html", "개인정보처리방침"),
        ("contact", f"{prefix}contact.html", "문의"),
    ]
    anchors = []
    for key, href, label in items:
        attr = ' aria-current="page"' if key == current else ""
        # 내부 링크(links.html)에는 ?src= 채널을 붙일 수 있게 표시해 둔다(추적 스크립트가 처리)
        src_attr = " data-src-link" if key == "links" else ""
        anchors.append(f'<a href="{href}"{attr}{src_attr}>{html.escape(label)}</a>')
    return '<nav class="site-nav" aria-label="사이트 메뉴">' + "".join(anchors) + "</nav>"


def render_footer(post_count: int, prefix: str, site_title: str, year: str) -> str:
    return "\n".join(
        [
            '<footer class="site-footer">',
            '  <div class="wrap">',
            f'    <p class="footer-count">공개 글 {post_count}개</p>',
            "    <p>운영 원칙: 공개된 가격·리뷰·시험 자료를 확인 기준일과 함께 정리하고, 직접 써 보지 않은 제품의 사용 후기는 쓰지 않습니다.</p>",
            "    <p>가격·재고·평점·리뷰 수는 확인 시점에 따라 달라질 수 있습니다. AI 생성 연출 이미지는 캡션에 AI 생성 표시를 붙이며, 제휴 링크가 포함된 글에만 제휴 대가성 문구를 표시합니다.</p>",
            f"    <p>© {html.escape(year)} {html.escape(site_title)}. 글과 이미지의 무단 전재·재배포를 금합니다. 인용한 가격·리뷰·시험 자료의 출처는 각 글에 표시합니다.</p>",
            f'    <nav class="footer-links" aria-label="바닥글 메뉴"><a href="{prefix}about.html">소개</a><a href="{prefix}privacy.html">개인정보처리방침</a><a href="{prefix}contact.html">문의</a></nav>',
            "  </div>",
            "</footer>",
        ]
    )


def render_document(
    *,
    site_title: str,
    tagline: str,
    title_tag: str,
    description: str,
    canonical: str,
    og_type: str,
    og_title: str,
    og_description: str,
    og_image: str,
    json_ld: dict,
    nav_prefix: str,
    current_nav: str,
    brand_tag: str,
    css_href: str,
    body_html: str,
    post_count: int,
    footer_year: str,
    extra_body_end: str = "",
) -> str:
    head_meta = build_head_meta(
        title_tag=title_tag,
        description=description,
        canonical=canonical,
        og_type=og_type,
        og_title=og_title,
        og_description=og_description,
        og_image=og_image,
        json_ld=json_ld,
        site_name=site_title,
    )
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="ko">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            head_meta,
            f'<link rel="icon" type="image/png" href="{nav_prefix}{FAVICON_PATH}">',
            f'<link rel="apple-touch-icon" href="{nav_prefix}{BRAND_ICON_PATH}">',
            f'<link rel="stylesheet" href="{css_href}">',
            "</head>",
            "<body>",
            '<header class="site-header">',
            '  <div class="wrap">',
            '    <div class="site-brand">',
            f'      <img class="brand-icon" src="{nav_prefix}{BRAND_ICON_PATH}" alt="" width="28" height="28">',
            f'      <{brand_tag} class="site-title"><a href="{nav_prefix}index.html">{html.escape(site_title)}</a></{brand_tag}>',
            f'      <p class="tagline">{html.escape(tagline)}</p>' if tagline else "",
            "    </div>",
            "    " + render_nav(nav_prefix, current_nav),
            "  </div>",
            "</header>",
            "<main>",
            '  <div class="wrap">',
            body_html,
            "  </div>",
            "</main>",
            render_footer(post_count, nav_prefix, site_title, footer_year),
            extra_body_end,
            "</body>",
            "</html>",
            "",
        ]
    )


def build_home_json_ld(
    site_title: str,
    description: str,
    base_url: str,
    visible: list[dict],
    out_dir: Path | None,
) -> dict:
    """Blog + 공개 글별 BlogPosting(개별 페이지 URL 기준) 구조화 데이터."""
    base = base_url.rstrip("/")
    home_url = base + "/"
    blog_id = home_url + "#blog"
    publisher = {"@type": "Organization", "name": site_title, "url": home_url}
    postings: list[dict] = []
    post_refs: list[dict] = []
    for post in visible:
        post_id = safe_anchor(post.get("id") or "")
        url = f"{base}/posts/{post_id}.html"
        headline = post_title(post)
        description_text = post_meta_description(post)
        date_iso = post_date_iso(post)
        images = normalize_images(post.get("images"), out_dir)
        image_urls = [absolute_url(img["src"], base) for img in images]
        posting: dict = {
            "@type": "BlogPosting",
            "@id": url,
            "headline": headline,
            "description": description_text,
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
        post_refs.append({"@type": "BlogPosting", "@id": url, "url": url, "headline": headline})
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Blog",
                "@id": blog_id,
                "name": site_title,
                "description": description,
                "url": home_url,
                "inLanguage": "ko",
                "publisher": publisher,
                "blogPost": post_refs,
            },
            *postings,
        ],
    }


def build_post_json_ld(
    post: dict,
    site_title: str,
    base_url: str,
    out_dir: Path | None,
) -> dict:
    """개별 글 페이지용 BlogPosting 구조화 데이터 (절대 URL)."""
    base = base_url.rstrip("/")
    home_url = base + "/"
    post_id = safe_anchor(post.get("id") or "")
    url = f"{base}/posts/{post_id}.html"
    title = post_title(post)
    description = post_meta_description(post)
    date_iso = post_date_iso(post)
    images = normalize_images(post.get("images"), out_dir)
    image_urls = [absolute_url(img["src"], base) for img in images]
    org = {"@type": "Organization", "name": site_title, "url": home_url}
    data: dict = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "@id": url,
        "url": url,
        "headline": title,
        "description": description,
        "inLanguage": "ko",
        "author": org,
        "publisher": org,
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "isPartOf": {
            "@type": "Blog",
            "@id": home_url + "#blog",
            "name": site_title,
            "url": home_url,
        },
    }
    if date_iso:
        data["datePublished"] = date_iso
        data["dateModified"] = date_iso
    if image_urls:
        data["image"] = image_urls
    return data


def render_home_cards(visible: list[dict], out_dir: Path | None, has_posts: bool) -> str:
    if not visible:
        return (
            '<section class="empty">\n'
            "  <h2>아직 공개된 글이 없어요</h2>\n"
            "  <p>첫 글이 준비되면 이곳에 표시됩니다.</p>\n"
            "</section>"
        )
    cards: list[str] = []
    for index, post in enumerate(visible):
        post_id = safe_anchor(post.get("id") or "")
        href = f"posts/{post_id}.html"
        title = post_title(post)
        status = str(post.get("status") or "")
        badge_label = STATUS_LABELS.get(status, status)
        badge_class = "badge ready" if status == "ready" else "badge"
        date_value = post_display_date(post)
        category = str(post.get("category") or "").strip()
        meta_parts = [f'<span class="{badge_class}">{html.escape(badge_label)}</span>']
        if date_value:
            meta_parts.append(
                f'<time datetime="{html.escape(date_value, quote=True)}">{format_date(date_value)}</time>'
            )
        if category:
            meta_parts.append(f"<span>{html.escape(category)}</span>")

        images = normalize_images(post.get("images"), out_dir)
        thumb_html = ""
        if images:
            # 첫 카드(가장 위 공개 글)의 썸네일만 eager, 나머지는 lazy
            eager = index == 0
            thumb_html = (
                f'  <a class="card-thumb" href="{href}" tabindex="-1" aria-hidden="true">\n'
                f"    {render_card_image(images[0], eager=eager)}\n"
                "  </a>"
            )
        card = "\n".join(
            [
                '<article class="card">',
                thumb_html,
                '  <div class="card-inner">',
                f'    <div class="card-meta">{"".join(meta_parts)}</div>',
                f'    <h2 class="card-title"><a href="{href}">{html.escape(title)}</a></h2>',
                f'    <p class="card-summary">{html.escape(card_excerpt(post))}</p>',
                f'    <a class="more-link" href="{href}" aria-label="{html.escape(title)} 자세히 보기">자세히 보기</a>',
                "  </div>",
                "</article>",
            ]
        )
        cards.append(card)
    return (
        '<h2 class="home-heading">최신 글</h2>\n'
        '<div class="card-list">\n' + "\n".join(cards) + "\n</div>"
    )


def render_related(current_post: dict, visible: list[dict], out_dir: Path | None) -> str:
    current_id = str(current_post.get("id") or "")
    others = [p for p in visible if str(p.get("id") or "") != current_id]
    if not others:
        return ""
    current_category = str(current_post.get("category") or "")
    # 같은 카테고리 글을 앞에 두고, 나머지는 최신 순서 유지
    same = [p for p in others if str(p.get("category") or "") == current_category]
    rest = [p for p in others if p not in same]
    ordered = (same + rest)[:3]
    items: list[str] = []
    for other in ordered:
        other_id = safe_anchor(other.get("id") or "")
        href = f"{other_id}.html"
        title = post_title(other)
        date_value = post_display_date(other)
        category = str(other.get("category") or "").strip()
        meta_bits = []
        if date_value:
            meta_bits.append(f'<time datetime="{html.escape(date_value, quote=True)}">{format_date(date_value)}</time>')
        if category:
            meta_bits.append(html.escape(category))
        meta_html = " · ".join(meta_bits)
        items.append(
            "\n".join(
                [
                    '  <li class="related-item">',
                    f'    <a class="related-link" href="{href}">{html.escape(title)}</a>',
                    f'    <div class="related-meta">{meta_html}</div>' if meta_html else "",
                    f"    <p>{html.escape(card_excerpt(other, limit=90))}</p>",
                    "  </li>",
                ]
            )
        )
    return (
        '<section class="related" aria-label="다른 글 보기">\n'
        "  <h2>다른 글 보기</h2>\n"
        '  <ul class="related-list">\n' + "\n".join(items) + "\n  </ul>\n"
        "</section>"
    )


def post_uses_v2_layout(post: dict) -> bool:
    """2027-01-01 14일차~ '가독성·비주얼 개편' 레이아웃(v2) 여부.

    - 글에 `layout: "v2"` 또는 `layout: "v1"` 을 넣으면 그것을 따른다.
    - 없으면 날짜(date·published_at·id)가 2027-01-01 이상이면 v2 → 서브 AI 이미지를
      맨 아래 갤러리가 아니라 본문 중후반(4번째 H2 앞)으로 옮긴다.
    - 2026-12-31 까지의 1~13일차 글은 항상 기존(v1) 레이아웃 그대로다(기존 글 본문 변경 0).
    """
    raw = str(post.get("layout") or "").strip().lower()
    if raw in ("v1", "v2"):
        return raw == "v2"
    for key in ("date", "published_at", "id"):
        match = _DATE_RE.match(str(post.get(key) or "").strip())
        if match:
            return f"{match.group(1)}-{match.group(2)}-{match.group(3)}" >= LAYOUT_V2_START_DATE
    return False


def inject_sub_image_into_body(body_html: str, sub_figure_html: str) -> str:
    """서브 AI 이미지를 본문 중후반(4번째 <h2> 앞)으로 끼워 넣는다. H2가 적으면 마지막 절 앞/끝."""
    if not sub_figure_html:
        return body_html
    parts = re.split(r"(?=<h2>)", body_html)
    # parts[0]=도입부, parts[1]=1번째 H2 절, parts[2]=2번째 …
    if len(parts) >= 5:
        insert_at = 4  # 4번째 <h2> 앞 (= 3번째 절 뒤)
    elif len(parts) >= 3:
        insert_at = len(parts) - 1  # 마지막 절 앞
    else:
        return body_html + "\n" + sub_figure_html
    return "\n".join(parts[:insert_at] + [sub_figure_html] + parts[insert_at:])


def render_post_page(
    post: dict,
    visible: list[dict],
    out_dir: Path | None,
    *,
    site_title: str,
    tagline: str,
    base_url: str,
    og_image: str,
    post_count: int,
    footer_year: str,
) -> str:
    post_id = safe_anchor(post.get("id") or "")
    status = str(post.get("status") or "")
    title = post_title(post)
    category = str(post.get("category") or "").strip()
    date_value = post_display_date(post)
    badge_label = STATUS_LABELS.get(status, status)
    badge_class = "badge ready" if status == "ready" else "badge"
    description = post_meta_description(post)
    canonical = f"{base_url.rstrip('/')}/posts/{post_id}.html"

    meta_parts = [f'<span class="{badge_class}">{html.escape(badge_label)}</span>']
    if date_value:
        meta_parts.append(
            f'<time datetime="{html.escape(date_value, quote=True)}">{format_date(date_value)}</time>'
        )
    if category:
        meta_parts.append(f"<span>{html.escape(category)}</span>")

    images = normalize_images(post.get("images"), out_dir)
    v2_layout = post_uses_v2_layout(post)
    sub_figure_html = ""
    if v2_layout and len(images) >= 2:
        # v2: 히어로는 상단, 서브 AI 이미지는 본문 중후반으로 이동(인스타 3장 카드뉴스는 같은 파일 재사용)
        hero_html = render_figure(images[0], eager=True, figure_class="post-hero", src_prefix="../")
        sub_figure_html = render_figure(images[1], figure_class="post-figure", src_prefix="../")
        rest = images[2:]
        if rest:
            figures = "\n".join(render_figure(img, src_prefix="../") for img in rest)
            grid_class = "post-gallery single" if len(rest) == 1 else "post-gallery"
            gallery_html = f'<div class="{grid_class}">\n{figures}\n</div>'
        else:
            gallery_html = ""
    else:
        hero_html, gallery_html = render_images(images, eager_first=True, src_prefix="../")
    body_html = render_markdown(str(post.get("blog_markdown") or ""), out_dir=out_dir, src_prefix="../")
    if sub_figure_html:
        body_html = inject_sub_image_into_body(body_html, sub_figure_html)
    # 핵심 비교표 직후(본문 약 50% 지점) 버튼형 제휴 CTA
    body_html = insert_post_mid_cta(body_html, render_post_cta(post, "post_mid"))
    bottom_cta_html = render_post_cta(post, "post_bottom")
    hub_link_html = render_post_hub_link()
    disclosure_html = render_disclosure(post)
    related_html = render_related(post, visible, out_dir)

    article_sections = [
        f'<nav class="breadcrumb" aria-label="위치"><a href="../index.html">홈</a> › <span>글</span></nav>',
        '<article class="article">',
        f'  <div class="article-meta">{"".join(meta_parts)}</div>',
        f'  <h1 class="article-title">{html.escape(title)}</h1>',
        # 대가성 고지는 제목·메타 바로 아래(본문·히어로 이미지보다 위)에 1회만 표시한다.
        f'  {disclosure_html}',
    ]
    if hero_html:
        article_sections.append(hero_html)
    article_sections.append(f'  <div class="post-body">\n{body_html}\n  </div>')
    if gallery_html:
        article_sections.append(gallery_html)
    if bottom_cta_html:
        article_sections.append(bottom_cta_html)
    article_sections.append(hub_link_html)
    article_sections.append("</article>")
    if related_html:
        article_sections.append(related_html)
    body = "\n".join(article_sections)

    page_og_image = absolute_url(images[0]["src"], base_url) if images else og_image
    json_ld = build_post_json_ld(post, site_title, base_url, out_dir)
    return render_document(
        site_title=site_title,
        tagline=tagline,
        title_tag=f"{title} | {site_title}",
        description=description,
        canonical=canonical,
        og_type="article",
        og_title=title,
        og_description=description,
        og_image=page_og_image,
        json_ld=json_ld,
        nav_prefix="../",
        current_nav="home",
        brand_tag="p",
        css_href="../assets/style.css",
        body_html=body,
        post_count=post_count,
        footer_year=footer_year,
        extra_body_end=render_affiliate_tracking_script(),
    )


def render_about_body() -> str:
    return "\n".join(
        [
            '<article class="page-card">',
            "  <h1>소개 · 편집 기준</h1>",
            '  <p class="lead">「생활·살림·가전 노트」는 생활·살림·가전 제품을 고를 때 필요한 공개 정보를 정리하는 정보 블로그입니다.</p>',
            "  <h2>운영 목적</h2>",
            "  <p>계절마다 바뀌는 실용 생활용품(난방·가습기 등)을 중심으로, 공개된 가격·평점·리뷰 지표와 공공기관 시험 자료를 용도별로 비교해 선택 기준을 정리합니다. 특정 판매처나 브랜드의 요청으로 쓴 홍보글이 아니며, 광고·제휴가 포함된 경우에는 해당 글에 분명히 표시합니다.</p>",
            "  <h2>편집 기준</h2>",
            "  <ul>",
            "    <li><strong>확인 기준일 명시</strong>: 글마다 가격·평점·리뷰 수를 확인한 기준일(예: 2026-12-21 공개 관측가)을 표시하고, 확인 시점에 따라 달라질 수 있음을 안내합니다.</li>",
            "    <li><strong>출처 표시</strong>: 소음·전기요금 등 시험 수치는 출처(예: 한국소비자원 시험 결과와 시험일)와 계산 기준을 함께 적습니다.</li>",
            "    <li><strong>사용 후기 원칙</strong>: 직접 써 보지 않은 제품의 사용 후기는 쓰지 않고, 공개된 정보와 리뷰 지표를 정리합니다.</li>",
            "    <li><strong>과장 표현 지양</strong>: 단정적·과장된 표현을 피하고, 누구에게 맞는지와 구매 전에 확인할 점을 함께 안내합니다.</li>",
            "    <li><strong>정정</strong>: 가격·수치 오류나 출처 정정이 필요하면 <a href=\"" + CONTACT_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">문의 채널</a>로 알려 주세요. 확인 뒤 글을 수정합니다.</li>",
            "  </ul>",
            "  <h2>AI 생성 연출 이미지 고지</h2>",
            "  <p>글에 사용된 연출 이미지는 이해를 돕기 위한 <strong>AI 생성 이미지</strong>이며 실제 판매 제품의 사진이 아닙니다. 모든 이미지 캡션에 “AI 생성” 표시를 붙입니다. 실제 제품의 외형·색상·구성은 판매처의 공식 제품 정보를 확인해 주세요.</p>",
            "  <h2>제휴 링크 표시 원칙</h2>",
            "  <ul>",
            "    <li><strong>제휴 링크가 없는 글</strong>: “제휴 링크·광고 미포함 순수 비교·정보 글”로 표시합니다.</li>",
            "    <li><strong>제휴 링크가 있는 글</strong>: 글 본문에 제휴 활동 대가성 문구를 표시하고, 제휴 링크에는 <code>sponsored nofollow</code> 속성을 적용합니다.</li>",
            "    <li>제휴 링크가 있어도 가격·평점·순위 해석은 동일한 편집 기준을 따릅니다.</li>",
            "  </ul>",
            "  <h2>운영 정보</h2>",
            "  <p>이 사이트는 GitHub Pages로 무료 호스팅되며, 회원 가입이나 로그인 기능이 없습니다. 자세한 내용은 <a href=\"privacy.html\">개인정보처리방침</a>을 참고하세요.</p>",
            '  <p class="meta-note">편집 기준 최종 확인일: ' + PRIVACY_EFFECTIVE_DATE + "</p>",
            "</article>",
        ]
    )


def render_privacy_body() -> str:
    return "\n".join(
        [
            '<article class="page-card">',
            "  <h1>개인정보처리방침</h1>",
            '  <p class="lead">시행일: ' + PRIVACY_EFFECTIVE_DATE + "</p>",
            "  <p>「생활·살림·가전 노트」(이하 “사이트”)는 이용자의 개인정보를 소중히 다루며, 아래와 같이 개인정보 처리 방침을 안내합니다.</p>",
            "  <h2>1. 수집하는 개인정보</h2>",
            "  <ul>",
            "    <li>사이트는 <strong>회원 가입·로그인·댓글 기능이 없으며</strong>, 운영자가 이용자에게 이름·전화번호·주소 등을 직접 입력받아 수집하지 않습니다.</li>",
            "    <li>문의는 공개 이슈 게시판(GitHub Issues)을 통해서만 받으며, 이슈에 적은 내용과 GitHub 계정 정보는 GitHub의 정책에 따라 처리됩니다. 이슈에 개인정보(연락처 등)를 적지 마세요.</li>",
            "  </ul>",
            "  <h2>2. 자동으로 수집될 수 있는 정보 (호스팅 접속 로그)</h2>",
            "  <ul>",
            "    <li>사이트는 GitHub Pages로 호스팅됩니다. GitHub는 사이트 접속 시 IP 주소, 브라우저·기기 정보, 요청 일시, 방문한 페이지 등의 접속 로그를 서비스 제공·보안 목적으로 수집·처리할 수 있습니다.</li>",
            "    <li>이 로그는 운영자가 직접 열람하거나 별도로 저장하지 않으며, GitHub의 개인정보처리방침(<a href=\"" + GITHUB_PRIVACY_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">GitHub General Privacy Statement</a>)이 적용됩니다.</li>",
            "  </ul>",
            "  <h2>3. 쿠키 · 방문 통계 · 광고 (향후 Google AdSense 도입 가능성)</h2>",
            "  <ul>",
            "    <li>사이트는 어떤 글이 많이 읽히는지 확인하기 위해 <strong>Google Analytics 4(GA4)</strong> 방문 통계를 수집합니다. GA4는 쿠키를 사용해 방문 페이지·유입 경로·기기·브라우저 정보 등 비식별 통계를 수집하며, 이름·전화번호·이메일처럼 개인을 직접 식별하는 정보는 수집하지 않습니다. Google의 데이터 처리 방식은 <a href=\"" + GOOGLE_PRIVACY_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">Google 개인정보처리방침</a>을 따릅니다.</li>",
            "    <li>이용자는 브라우저 설정에서 쿠키를 차단·삭제해 통계 수집을 거부할 수 있고, <a href=\"" + GA_OPT_OUT_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">Google Analytics 차단 브라우저 부가기능</a>을 설치해 거부할 수도 있습니다.</li>",
            "    <li>사이트 자체는 위 방문 통계 도구 외에 자체 쿠키나 추적 스크립트를 사용하지 않습니다.</li>",
            "    <li>향후 <strong>Google AdSense 등 제3자 광고</strong>를 도입할 수 있습니다. 이 경우 Google을 포함한 제3자 광고 사업자는 쿠키를 사용하여 이용자의 이전 방문 기록에 기반한 맞춤 광고를 게재할 수 있습니다.</li>",
            "    <li>이용자는 <a href=\"" + ADS_SETTINGS_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">Google 광고 설정</a>에서 맞춤 광고를 해제할 수 있으며, Google의 광고 쿠키 사용 방식은 <a href=\"" + ADS_POLICY_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">Google 광고 정책 안내</a>에서 확인할 수 있습니다.</li>",
            "    <li>광고가 도입되면 이 방침을 갱신하여 시행일과 함께 게시합니다.</li>",
            "  </ul>",
            "  <h2>4. 외부 링크</h2>",
            "  <ul>",
            "    <li>글 본문에는 판매처·공공기관·시험기관·GitHub 등 외부 사이트로 연결되는 링크가 포함될 수 있습니다.</li>",
            "    <li>외부 사이트로 이동한 뒤의 개인정보 처리에는 해당 사이트의 개인정보처리방침이 적용되며, 사이트는 이에 대해 책임지지 않습니다.</li>",
            "    <li>제휴 관계가 있는 링크가 포함된 글에는 본문에 대가성 문구를 표시합니다.</li>",
            "  </ul>",
            "  <h2>5. 이용자의 권리 및 문의</h2>",
            "  <p>개인정보 관련 문의, 게시물 정정 요청은 <a href=\"contact.html\">문의 페이지</a> 또는 <a href=\"" + CONTACT_URL + "\" target=\"_blank\" rel=\"noopener noreferrer\">GitHub Issues</a>로 연락해 주세요. 확인 후 지체 없이 답변·조치합니다.</p>",
            "  <h2>6. 방침의 변경</h2>",
            "  <p>이 방침이 변경되면 이 페이지에 변경 내용과 시행일을 게시합니다.</p>",
            '  <p class="meta-note">시행일: ' + PRIVACY_EFFECTIVE_DATE + "</p>",
            "</article>",
        ]
    )


def render_contact_body() -> str:
    return "\n".join(
        [
            '<article class="page-card">',
            "  <h1>문의</h1>",
            '  <p class="lead">글 내용 정정, 출처·저작권 관련 요청, 제휴·협업 문의는 아래 공개 채널로 받습니다.</p>',
            '  <div class="contact-box">',
            "    <p><strong>공개 문의 채널: GitHub Issues</strong></p>",
            "    <p>저장소 이슈 페이지에서 <em>New issue</em>를 눌러 문의 내용을 남겨 주세요. 글 제목이나 주소를 함께 적어 주시면 확인이 빠릅니다.</p>",
            '    <p><a class="button" href="' + CONTACT_URL + '" target="_blank" rel="noopener noreferrer">GitHub Issues 열기</a></p>',
            "  </div>",
            "  <h2>문의 전에 알려 드립니다</h2>",
            "  <ul>",
            "    <li>개인정보 보호와 스팸 방지를 위해 <strong>운영자의 개인 전화번호·개인 이메일은 공개하지 않습니다.</strong> 모든 문의는 위 GitHub Issues 채널로만 받습니다.</li>",
            "    <li>이슈는 공개 게시판이므로 전화번호·이메일·주소 등 <strong>개인정보를 적지 마세요.</strong></li>",
            "    <li>이슈 작성에는 GitHub 계정 로그인이 필요합니다.</li>",
            "    <li>가격·재고·평점은 확인 시점에 따라 달라지므로, 구매 전 판매처 공식 정보를 다시 확인해 주세요. 단순 가격 문의보다는 오류·정정 제보를 환영합니다.</li>",
            "    <li>광고성 문의나 반복 스팸은 답변하지 않을 수 있습니다.</li>",
            "  </ul>",
            "  <h2>미디어 · 인용</h2>",
            "  <p>글과 AI 생성 연출 이미지의 무단 전재·재배포를 금합니다. 인용이 필요한 경우 출처(페이지 주소)와 함께 문의 채널로 알려 주세요. 이미지는 실제 제품 사진이 아닌 연출 이미지임을 함께 표시해 주세요.</p>",
            '  <p class="meta-note">문의 안내 최종 확인일: ' + PRIVACY_EFFECTIVE_DATE + "</p>",
            "</article>",
        ]
    )


def split_affiliate_label(label: str) -> tuple[str, str]:
    """제휴 링크 라벨을 (상품명, 보조설명)으로 나눈다. 예: '상품명 — 쿠팡에서 보기 (가격)'"""
    text = str(label or "").strip()
    for sep in (" — ", " – ", " - "):
        if sep in text:
            head, _, tail = text.partition(sep)
            if head.strip():
                return head.strip(), tail.strip()
    return text, ""


def links_sorted_posts(visible: list[dict]) -> list[dict]:
    """링크 허브 순서: 회차(day) 큰 것부터, 같으면 날짜 최신순."""

    def sort_key(post: dict) -> tuple[int, str]:
        try:
            day = int(post.get("day") or 0)
        except (TypeError, ValueError):
            day = 0
        return (day, post_date_iso(post))

    return sorted(visible, key=sort_key, reverse=True)


def render_links_card(post: dict, *, include_cat: bool = False) -> str:
    """글 한 편 = 카드 한 장. 제휴 링크가 있으면 상품 바로가기 버튼 + 비교표 링크."""
    post_id = safe_anchor(post.get("id") or "")
    title = post_title(post)
    date_value = post_display_date(post)
    category = str(post.get("category") or "").strip()
    anchor = links_anchor_id(post)
    partners = post_partners(post)
    try:
        day = int(post.get("day") or 0)
    except (TypeError, ValueError):
        day = 0

    meta_bits = []
    if day:
        meta_bits.append(f'<span class="link-badge">{day}일차</span>')
    for partner in partners:
        meta_bits.append(partner_badge_html(partner))
    if date_value:
        meta_bits.append(
            f'<time datetime="{html.escape(date_value, quote=True)}">{format_date(date_value)}</time>'
        )
    if category:
        meta_bits.append(f"<span>{html.escape(category)}</span>")

    card_attrs = [
        f'id="{html.escape(anchor, quote=True)}"',
        'class="link-card"',
        f'data-post-id="{html.escape(post_id, quote=True)}"',
        f'data-partner="{html.escape(partners[0] if partners else "", quote=True)}"',
    ]
    if include_cat:
        card_attrs.append(f'data-cat="{links_category_for(post)}"')

    links = valid_affiliate_links(post)
    parts = [
        f'<article {" ".join(card_attrs)}>',
        f'  <div class="link-card-meta">{"".join(meta_bits)}</div>',
        f'  <h2 class="link-card-title">{html.escape(title)}</h2>',
    ]
    if links:
        for link in links:
            partner = partner_for_url(link["url"])
            name, sub = split_affiliate_label(link["label"])
            sub_html = f'<span class="link-btn-sub">{html.escape(sub)}</span>' if sub else ""
            parts.append(
                f'  <a class="link-btn" href="{html.escape(link["url"], quote=True)}" '
                f'target="_blank" rel="sponsored noopener noreferrer" '
                f'data-partner="{html.escape(partner, quote=True)}" '
                f'data-post-id="{html.escape(post_id, quote=True)}" data-surface="links_card">'
                f'<span class="link-btn-name">{html.escape(name)}</span>{sub_html}</a>'
            )
        parts.append(
            f'  <a class="link-sub" href="posts/{post_id}.html" data-src-link>비교표 보기 (글 전문)</a>'
        )
    else:
        parts.append(
            f'  <a class="link-btn" href="posts/{post_id}.html" data-src-link '
            f'aria-label="{html.escape(title)} 전체 비교표 보기">'
            '<span class="link-btn-name">전체 비교표 보기</span></a>'
        )
    parts.append("</article>")
    return "\n".join(parts)


def render_links_disclosure() -> str:
    """links.html 상단·하단 대가성 고지 — 지정 문구 2줄을 원문 그대로 줄바꿈해 출력한다."""
    lines = [html.escape(line) for line in LINKS_DISCLOSURE.split("\n")]
    return '<p class="links-disclosure">' + "<br>\n".join(lines) + "</p>"


def render_links_featured(post: dict, *, include_cat: bool = False) -> str:
    """links.html 최상단 CTA — 최신 상품 큰 버튼 → 글 제목 → 비교표 링크."""
    links = valid_affiliate_links(post)
    if not links:
        return ""
    post_id = safe_anchor(post.get("id") or "")
    title = post_title(post)
    date_value = post_display_date(post)
    anchor = links_anchor_id(post)
    partners = post_partners(post)
    try:
        day = int(post.get("day") or 0)
    except (TypeError, ValueError):
        day = 0
    meta_bits = []
    if day:
        meta_bits.append(f'<span class="link-badge">{day}일차 최신</span>')
    for partner in partners:
        meta_bits.append(partner_badge_html(partner))
    if date_value:
        meta_bits.append(
            f'<time datetime="{html.escape(date_value, quote=True)}">{format_date(date_value)}</time>'
        )
    section_attrs = [
        f'id="{html.escape(anchor, quote=True)}"',
        'class="links-featured"',
        f'data-post-id="{html.escape(post_id, quote=True)}"',
        f'data-partner="{html.escape(partners[0] if partners else "", quote=True)}"',
    ]
    if include_cat:
        section_attrs.append(f'data-cat="{links_category_for(post)}"')
    parts = [f'<section {" ".join(section_attrs)} aria-label="최신 상품 바로가기">']
    # ① 최신 상품 큰 버튼 (첫 화면에서 스크롤 없이 바로 탭)
    name, sub = split_affiliate_label(links[0]["label"])
    sub_html = f'<span class="link-btn-sub">{html.escape(sub)}</span>' if sub else ""
    parts.append(
        f'  <a class="link-btn link-btn-featured" href="{html.escape(links[0]["url"], quote=True)}" '
        f'target="_blank" rel="sponsored noopener noreferrer" '
        f'data-partner="{html.escape(partner_for_url(links[0]["url"]), quote=True)}" '
        f'data-post-id="{html.escape(post_id, quote=True)}" data-surface="links_featured">'
        f'<span class="link-btn-name">{html.escape(name)}</span>{sub_html}</a>'
    )
    # ② 글 제목 · ③ 비교표 링크 — 내부 링크에는 ?src= 채널이 자동으로 붙는다
    parts.append(
        f'  <h2 class="links-featured-title"><a href="posts/{post_id}.html" data-src-link>{html.escape(title)}</a></h2>'
    )
    if meta_bits:
        parts.append(f'  <p class="links-featured-meta">{"".join(meta_bits)}</p>')
    parts.append(
        f'  <a class="link-sub" href="posts/{post_id}.html" data-src-link>전체 비교표 보기 (글 전문)</a>'
    )
    # 한 글에 제휴 링크가 여러 개면 나머지는 일반 버튼으로 아래에 이어 붙인다.
    for link in links[1:]:
        name, sub = split_affiliate_label(link["label"])
        sub_html = f'<span class="link-btn-sub">{html.escape(sub)}</span>' if sub else ""
        parts.append(
            f'  <a class="link-btn" href="{html.escape(link["url"], quote=True)}" '
            f'target="_blank" rel="sponsored noopener noreferrer" '
            f'data-partner="{html.escape(partner_for_url(link["url"]), quote=True)}" '
            f'data-post-id="{html.escape(post_id, quote=True)}" data-surface="links_featured">'
            f'<span class="link-btn-name">{html.escape(name)}</span>{sub_html}</a>'
        )
    parts.append("</section>")
    return "\n".join(parts)


def render_links_tabs() -> str:
    """30편 이상일 때만 렌더되는 카테고리 3탭(최신 / 난방·가전 / 살림)."""
    buttons = []
    for key, label in LINKS_TAB_DEFS:
        selected = "true" if key == "all" else "false"
        buttons.append(
            f'  <button type="button" class="links-tab" role="tab" data-tab="{key}" '
            f'aria-selected="{selected}">{html.escape(label)}</button>'
        )
    return '<div class="links-tabs" role="tablist" aria-label="카테고리">\n' + "\n".join(buttons) + "\n</div>"


def render_links_body(visible: list[dict], *, brand_icon: str) -> str:
    ordered = links_sorted_posts(visible)
    # 글 30편 도달 시 자동 3탭 전환, 그 전까지는 탭 0개(단일 스크롤)
    use_tabs = len(ordered) >= LINKS_TABS_THRESHOLD
    featured = next((post for post in ordered if valid_affiliate_links(post)), None)
    if use_tabs:
        latest_posts = list(ordered)
        older_posts: list[dict] = []
    else:
        latest_posts = list(ordered[:LINKS_LATEST_VISIBLE])
        if featured is not None and featured not in latest_posts:
            latest_posts = [featured] + latest_posts[: max(LINKS_LATEST_VISIBLE - 1, 0)]
        older_posts = ordered[LINKS_LATEST_VISIBLE:]

    visible_cards = "\n".join(
        render_links_card(post, include_cat=use_tabs) for post in latest_posts if post is not featured
    )
    older_cards = "\n".join(
        render_links_card(post, include_cat=use_tabs) for post in older_posts
    )
    if not visible_cards and not older_cards and not featured:
        visible_cards = (
            '<article class="link-card">\n'
            '  <h2 class="link-card-title">아직 공개된 글이 없어요</h2>\n'
            '  <a class="link-btn" href="index.html"><span class="link-btn-name">블로그 홈으로</span></a>\n'
            "</article>"
        )
    parts = [
        '<header class="links-profile">',
        f'  <img class="links-avatar" src="{brand_icon}" alt="" width="36" height="36">',
        '  <div class="links-profile-text">',
        f'    <h1 class="links-name">{html.escape(LINKS_PROFILE_NAME)}</h1>',
        f'    <p class="links-sub">{html.escape(LINKS_PROFILE_SUB)}</p>',
        "  </div>",
        "</header>",
        render_links_disclosure(),
    ]
    if use_tabs:
        parts.append(render_links_tabs())
    if featured:
        parts.append(render_links_featured(featured, include_cat=use_tabs))
    if visible_cards:
        parts += [
            '<section class="links-list" aria-label="글별 바로가기">',
            visible_cards,
            "</section>",
        ]
    if older_cards:
        days_bits = []
        for post in older_posts:
            try:
                day = int(post.get("day") or 0)
            except (TypeError, ValueError):
                day = 0
            if day and f"{day}일차" not in days_bits:
                days_bits.append(f"{day}일차")
        summary = f"이전 글 더보기 ({len(older_posts)}편" + (" · " + "·".join(days_bits) if days_bits else "") + ")"
        parts += [
            '<details class="links-more">',
            f"  <summary>{html.escape(summary)}</summary>",
            '  <section class="links-list" aria-label="이전 글 바로가기">',
            older_cards,
            "  </section>",
            "</details>",
        ]
    parts += [
        '<nav class="links-footer" aria-label="채널 바로가기">',
        '  <a class="link-btn" href="index.html"><span class="link-btn-name">전체 블로그 글 보기</span></a>',
        '  <div class="links-social">',
        f'    <a href="{html.escape(INSTAGRAM_URL, quote=True)}" target="_blank" rel="noopener noreferrer">Instagram<span class="links-social-handle">@salrimnote7</span></a>',
        f'    <a href="{html.escape(THREADS_URL, quote=True)}" target="_blank" rel="noopener noreferrer">Threads<span class="links-social-handle">@salrimnote7</span></a>',
        f'    <a href="{html.escape(PINTEREST_URL, quote=True)}" target="_blank" rel="noopener noreferrer">Pinterest<span class="links-social-handle">@salrimnote7</span></a>',
        "  </div>",
        "</nav>",
        render_links_disclosure(),
        '<p class="links-legal">가격·재고·평점은 확인 시점에 따라 달라질 수 있습니다. 사진은 AI 생성 연출 이미지이며 실제 판매 제품 사진이 아닙니다. 편집 기준은 <a href="about.html">소개</a>에서 확인하세요.</p>',
    ]
    return "\n".join(parts)


def render_affiliate_tracking_script() -> str:
    """링크 허브(links.html) + 글 페이지(posts/*.html) 공용 추적 스크립트.

    - GA4 affiliate_click 4파라미터: partner(coupang|ohou) · post_id · src · surface
      (links_featured | links_card | post_mid | post_bottom), transport_type: 'beacon'
    - ?src= 우선순위: URL ?src= → sessionStorage → document.referrer → direct
    - 내부 링크(a[data-src-link]) href 에 ?src= 채널을 붙여 글 페이지로 넘어가도 채널이 유지된다.
    - links.html: #day-N 해시 진입 시 (접힌 <details> 는 펼친 뒤) 자동 스크롤 + 잠깐 강조.
    - 30편 이상일 때만 렌더되는 카테고리 탭 토글.
    제휴 URL(href)은 절대 변형하지 않는다.
    """
    return r"""<script>
(function () {
  var ALLOWED = ['instagram', 'threads', 'pinterest', 'blog', 'direct'];
  var STORAGE_KEY = 'salrim_src';

  function normalize(value) {
    value = String(value || '').trim().toLowerCase();
    return ALLOWED.indexOf(value) >= 0 ? value : '';
  }

  var src = normalize(new URLSearchParams(window.location.search).get('src'));
  if (src) {
    try { window.sessionStorage.setItem(STORAGE_KEY, src); } catch (e) {}
  } else {
    try { src = normalize(window.sessionStorage.getItem(STORAGE_KEY)); } catch (e) { src = ''; }
  }
  if (!src) {
    var host = '';
    try { host = new URL(document.referrer || '', window.location.href).hostname.toLowerCase(); } catch (e) { host = ''; }
    if (host && host !== window.location.hostname.toLowerCase()) {
      if (host === 'instagram.com' || host.slice(-14) === '.instagram.com') { src = 'instagram'; }
      else if (host === 'threads.com' || host.slice(-12) === '.threads.com' || host === 'threads.net' || host.slice(-12) === '.threads.net') { src = 'threads'; }
      else if (host === 'pinterest.com' || host.slice(-14) === '.pinterest.com' || host.indexOf('pinterest.') >= 0) { src = 'pinterest'; }
    }
  }
  if (!src) { src = 'direct'; }
  try { window.sessionStorage.setItem(STORAGE_KEY, src); } catch (e) {}

  function withSrc(href) {
    if (!src || src === 'direct') { return href; }
    var hashIdx = href.indexOf('#');
    var base = hashIdx >= 0 ? href.slice(0, hashIdx) : href;
    var hash = hashIdx >= 0 ? href.slice(hashIdx) : '';
    if (/([?&])src=/.test(base)) { return href; }
    var sep = base.indexOf('?') >= 0 ? '&' : '?';
    return base + sep + 'src=' + encodeURIComponent(src) + hash;
  }

  var srcLinks = document.querySelectorAll('a[data-src-link]');
  for (var i = 0; i < srcLinks.length; i++) {
    var raw = srcLinks[i].getAttribute('href');
    if (raw && !/^https?:/i.test(raw)) { srcLinks[i].setAttribute('href', withSrc(raw)); }
  }

  function partnerFor(href) {
    try {
      var host = new URL(href, window.location.href).hostname.toLowerCase();
      if (host === 'link.coupang.com' || host.slice(-12) === '.coupang.com') { return 'coupang'; }
      if (host === 'ozip.me' || host.slice(-8) === '.ozip.me') { return 'ohou'; }
    } catch (e) {}
    return '';
  }

  document.addEventListener('click', function (event) {
    var el = event.target;
    if (el && el.closest) { el = el.closest('a[data-surface]'); }
    if (!el || el.tagName !== 'A') { return; }
    var surface = el.getAttribute('data-surface') || '';
    if (!surface) { return; }
    var payload = {
      partner: el.getAttribute('data-partner') || partnerFor(el.getAttribute('href') || ''),
      post_id: el.getAttribute('data-post-id') || '',
      src: src,
      surface: surface
    };
    if (typeof window.gtag === 'function') {
      window.gtag('event', 'affiliate_click', payload, { transport_type: 'beacon' });
    } else if (window.dataLayer && typeof window.dataLayer.push === 'function') {
      payload.event = 'affiliate_click';
      window.dataLayer.push(payload);
    }
  });

  function openHashTarget() {
    var id = '';
    try { id = decodeURIComponent(window.location.hash.replace(/^#/, '')); } catch (e) { id = ''; }
    if (!id) { return; }
    var target = document.getElementById(id);
    if (!target) { return; }
    var details = target.closest ? target.closest('details') : null;
    if (details && !details.open) { details.open = true; }
    target.classList.add('hash-highlight');
    window.setTimeout(function () { target.classList.remove('hash-highlight'); }, 2400);
    if (target.scrollIntoView) { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  }
  window.addEventListener('hashchange', openHashTarget);
  openHashTarget();

  var tabs = document.querySelectorAll('.links-tab');
  function selectTab(name) {
    for (var t = 0; t < tabs.length; t++) {
      tabs[t].setAttribute('aria-selected', tabs[t].getAttribute('data-tab') === name ? 'true' : 'false');
    }
    var items = document.querySelectorAll('[data-cat]');
    for (var k = 0; k < items.length; k++) {
      items[k].hidden = !(name === 'all' || items[k].getAttribute('data-cat') === name);
    }
  }
  for (var j = 0; j < tabs.length; j++) {
    tabs[j].addEventListener('click', function () { selectTab(this.getAttribute('data-tab')); });
  }
})();
</script>"""


def build_links_json_ld(visible: list[dict], site_title: str, base_url: str) -> dict:
    base = base_url.rstrip("/")
    url = f"{base}/links.html"
    items = []
    for index, post in enumerate(links_sorted_posts(visible), start=1):
        post_id = safe_anchor(post.get("id") or "")
        items.append(
            {
                "@type": "ListItem",
                "position": index,
                "name": post_title(post),
                "url": f"{base}/posts/{post_id}.html",
            }
        )
    return {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": url,
        "url": url,
        "name": f"{LINKS_PROFILE_NAME} 비교 글 링크 모음",
        "description": LINKS_DESCRIPTION,
        "inLanguage": "ko",
        "isPartOf": {"@type": "WebSite", "name": site_title, "url": f"{base}/"},
        "mainEntity": {"@type": "ItemList", "itemListElement": items},
    }


def render_links_page(
    visible: list[dict],
    *,
    site_title: str,
    base_url: str,
    og_image: str,
) -> str:
    """docs/links.html — 인스타·Threads 프로필 링크로 쓰는 모바일 버튼 허브."""
    base = base_url.rstrip("/")
    head_meta = build_head_meta(
        title_tag=f"{LINKS_PROFILE_NAME} 비교 글 링크 | {site_title}",
        description=LINKS_DESCRIPTION,
        canonical=f"{base}/links.html",
        og_type="website",
        og_title=f"{LINKS_PROFILE_NAME} 비교 글 링크 모음",
        og_description=LINKS_DESCRIPTION,
        og_image=og_image,
        json_ld=build_links_json_ld(visible, site_title, base),
        site_name=site_title,
    )
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="ko">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            head_meta,
            f'<link rel="icon" type="image/png" href="{FAVICON_PATH}">',
            f'<link rel="apple-touch-icon" href="{BRAND_ICON_PATH}">',
            '<link rel="stylesheet" href="assets/style.css">',
            '<link rel="stylesheet" href="assets/links.css">',
            "</head>",
            "<body>",
            '<main class="links-main">',
            render_links_body(visible, brand_icon=BRAND_ICON_PATH),
            "</main>",
            render_affiliate_tracking_script(),
            "</body>",
            "</html>",
            "",
        ]
    )


def render_links_redirect_page(channel: str) -> str:
    """Pinterest 프로필 웹사이트는 쿼리스트링(?src=)을 제거한다.

    그래서 경로 기반 진입점(links-pinterest.html)을 만들어 두고, 곧바로
    links.html?src=pinterest 로 넘긴다. (검색엔진에는 noindex)
    """
    target = f"links.html?src={channel}"
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="ko">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="robots" content="noindex, nofollow">',
            f'<meta http-equiv="refresh" content="0; url={target}">',
            f'<link rel="canonical" href="{SITE_URL}/links.html?src={channel}">',
            f"<title>살림노트7 비교 글 링크 | {DEFAULT_SITE_TITLE}</title>",
            f'<script>window.location.replace("{target}");</script>',
            "</head>",
            "<body>",
            f'<p><a href="{target}">전체 비교표 보기</a></p>',
            "</body>",
            "</html>",
            "",
        ]
    )


def render_static_page_json_ld(page_title: str, description: str, url: str, site_title: str, home_url: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "@id": url,
        "url": url,
        "name": page_title,
        "description": description,
        "inLanguage": "ko",
        "isPartOf": {"@type": "WebSite", "name": site_title, "url": home_url},
    }


def render_robots(base_url: str = SITE_URL) -> str:
    base = base_url.rstrip("/")
    return f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"


def render_sitemap(entries: list[dict]) -> str:
    """entries: [{"loc":..., "lastmod":..., "changefreq":..., "priority":...}, ...]"""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for entry in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{seo_escape(entry['loc'])}</loc>")
        if entry.get("lastmod"):
            lines.append(f"    <lastmod>{seo_escape(entry['lastmod'][:10])}</lastmod>")
        if entry.get("changefreq"):
            lines.append(f"    <changefreq>{seo_escape(entry['changefreq'])}</changefreq>")
        if entry.get("priority"):
            lines.append(f"    <priority>{seo_escape(entry['priority'])}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    lines.append("")
    return "\n".join(lines)


def build(queue_path: Path, out_dir: Path, base_url: str = SITE_URL) -> dict:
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

    base = base_url.rstrip("/")
    home_url = base + "/"

    # 사이트 대표 이미지: 목록에서 가장 먼저 보이는 이미지 (최신 공개 글의 첫 이미지)
    og_image = ""
    for post in visible:
        post_images = normalize_images(post.get("images"), out_dir)
        if post_images:
            og_image = absolute_url(post_images[0]["src"], base)
            break

    # 날짜: 공개 글 날짜 + 정적 페이지 기준일 중 가장 늦은 날짜
    date_values = [post_date_iso(post) for post in visible if post_date_iso(post)]
    date_values.append(PRIVACY_EFFECTIVE_DATE)
    site_lastmod = max(date_values)
    footer_year = site_lastmod[:4]

    out_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "style.css").write_text(CSS + "\n", encoding="utf-8")

    # ── 홈 ──────────────────────────────────────────────────────────────
    home_description = tagline or title
    home_cards = render_home_cards(visible, out_dir, has_posts=bool(visible))
    home_json_ld = build_home_json_ld(title, home_description, base, visible, out_dir)
    home_page = render_document(
        site_title=title,
        tagline=tagline,
        title_tag=title,
        description=home_description,
        canonical=home_url,
        og_type="website",
        og_title=title,
        og_description=home_description,
        og_image=og_image,
        json_ld=home_json_ld,
        nav_prefix="",
        current_nav="home",
        brand_tag="h1",
        css_href="assets/style.css",
        body_html=home_cards,
        post_count=len(visible),
        footer_year=footer_year,
    )
    (out_dir / "index.html").write_text(home_page, encoding="utf-8")

    # ── 개별 글 페이지 (posts/{id}.html) ─────────────────────────────────
    posts_dir = out_dir / "posts"
    posts_dir.mkdir(parents=True, exist_ok=True)
    keep_names: set[str] = set()
    for post in visible:
        post_id = safe_anchor(post.get("id") or "")
        filename = f"{post_id}.html"
        keep_names.add(filename)
        page = render_post_page(
            post,
            visible,
            out_dir,
            site_title=title,
            tagline=tagline,
            base_url=base,
            og_image=og_image,
            post_count=len(visible),
            footer_year=footer_year,
        )
        (posts_dir / filename).write_text(page, encoding="utf-8")
    # 공개 대상에서 빠진 글(draft 전환·삭제)의 이전 페이지는 남기지 않는다
    removed_stale = 0
    for existing in sorted(posts_dir.glob("*.html")):
        if existing.name not in keep_names:
            existing.unlink()
            removed_stale += 1

    # ── 정적 신뢰 페이지 3종 ────────────────────────────────────────────
    static_pages = [
        (
            "about.html",
            "소개",
            "소개",
            "생활·살림·가전 제품을 공개 가격·리뷰·시험 자료 기준으로 정리하는 편집 기준과 AI 연출 이미지·제휴 링크 표시 원칙을 안내합니다.",
            render_about_body(),
            "about",
        ),
        (
            "privacy.html",
            "개인정보처리방침",
            "개인정보처리방침",
            "회원 가입·직접 개인정보 수집 없음, GitHub Pages 접속 로그, Google Analytics 4 방문 통계(쿠키·비식별), 향후 Google AdSense·제3자 쿠키 광고, 외부 링크에 대한 안내입니다.",
            render_privacy_body(),
            "privacy",
        ),
        (
            "contact.html",
            "문의",
            "문의",
            "글 정정·출처·저작권·제휴 문의는 GitHub Issues 공개 채널로 받습니다. 개인 전화번호·개인 이메일은 공개하지 않습니다.",
            render_contact_body(),
            "contact",
        ),
    ]
    for filename, nav_key, page_h1, desc, body, current_nav in static_pages:
        page_url = f"{base}/{filename}"
        page_title_tag = f"{page_h1} | {title}"
        json_ld = render_static_page_json_ld(page_h1, desc, page_url, title, home_url)
        page = render_document(
            site_title=title,
            tagline=tagline,
            title_tag=page_title_tag,
            description=desc,
            canonical=page_url,
            og_type="website",
            og_title=page_title_tag,
            og_description=desc,
            og_image=og_image,
            json_ld=json_ld,
            nav_prefix="",
            current_nav=current_nav,
            brand_tag="p",
            css_href="assets/style.css",
            body_html=body,
            post_count=len(visible),
            footer_year=footer_year,
        )
        (out_dir / filename).write_text(page, encoding="utf-8")

    nojekyll = out_dir / ".nojekyll"
    if not nojekyll.exists():
        nojekyll.write_text("", encoding="utf-8")

    # ── 링크트리형 모바일 버튼 허브 (links.html) ────────────────────────
    (assets_dir / "links.css").write_text(LINKS_CSS + "\n", encoding="utf-8")
    links_page = render_links_page(visible, site_title=title, base_url=base, og_image=og_image)
    (out_dir / "links.html").write_text(links_page, encoding="utf-8")
    # Pinterest 프로필 웹사이트는 쿼리스트링(?src=)을 제거하므로 경로 기반 리다이렉트 페이지를 함께 생성한다.
    (out_dir / "links-pinterest.html").write_text(render_links_redirect_page("pinterest"), encoding="utf-8")

    # ── robots.txt / sitemap.xml ─────────────────────────────────────────
    (out_dir / "robots.txt").write_text(render_robots(base), encoding="utf-8")

    sitemap_entries: list[dict] = [
        {"loc": home_url, "lastmod": site_lastmod, "changefreq": "daily", "priority": "1.0"},
        {"loc": f"{base}/links.html", "lastmod": site_lastmod, "changefreq": "daily", "priority": "0.9"},
    ]
    for post in visible:
        post_id = safe_anchor(post.get("id") or "")
        sitemap_entries.append(
            {
                "loc": f"{base}/posts/{post_id}.html",
                "lastmod": post_date_iso(post) or site_lastmod,
                "changefreq": "weekly",
                "priority": "0.8",
            }
        )
    for filename in ("about.html", "privacy.html", "contact.html"):
        sitemap_entries.append(
            {
                "loc": f"{base}/{filename}",
                "lastmod": PRIVACY_EFFECTIVE_DATE,
                "changefreq": "monthly",
                "priority": "0.3",
            }
        )
    (out_dir / "sitemap.xml").write_text(render_sitemap(sitemap_entries), encoding="utf-8")

    return {
        "published": len(published),
        "ready": len(ready),
        "hidden": len(hidden),
        "visible": len(visible),
        "removed_stale": removed_stale,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="queue/posts.json → docs/ 다중 페이지 정적 블로그 생성")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="출력 폴더 (기본: docs)")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    stats = build(Path(args.queue), out_dir)
    print(f"[SEO] 사이트맵·robots·JSON-LD·canonical/OG 포함 ({SITE_URL}) 생성")
    print(
        f"[완료] {out_dir} 생성: 홈 + 개별 글 {stats['visible']}개 + 소개/개인정보처리방침/문의 + 링크 허브(links.html) "
        f"(발행됨 {stats['published']}개, 공개 예정 {stats['ready']}개, 숨김(draft 등) {stats['hidden']}개)"
    )
    if stats["removed_stale"]:
        print(f"       공개 대상에서 빠진 이전 글 페이지 {stats['removed_stale']}개를 정리했습니다.")
    if stats["visible"] == 0:
        print("       공개할 글이 없어 안내 화면만 생성했습니다. (draft 내용은 노출되지 않습니다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
