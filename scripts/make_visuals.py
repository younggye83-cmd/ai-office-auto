#!/usr/bin/env python3
"""살림노트7 블로그 본문용 시각 자료를 0원 로컬 런으로 만든다 (외부 유료 API·유료 이미지 생성 0회).

종류
  bar   가로 막대그래프 (가격·스펙 비교)        matplotlib → PNG 800px 폭
  line  꺾은선 그래프 (손익분기·누적 비용 비교) matplotlib → PNG 800px 폭
  flow  의사결정 플로우차트                    인라인 SVG (직접 작성, graphviz 불필요)
  table 스펙 비교표 이미지 (정적 표)            인라인 SVG
  check 체크리스트 카드                        인라인 SVG

모든 산출물은 모바일 390px 화면(본문 폭 약 322px)에서 글자가 뭉개지지 않도록
  - 폭을 800px 로 맞추고 글자를 크게(제목 22~30pt, 라벨 17~20pt) 잡는다.
  - 한국어 폰트는 시스템의 Noto Sans CJK KR 을 쓴다(글자 깨짐 0).
  - 캡션·출처는 이미지 안이 아니라 본문 `.chart-figure figcaption` 에 적는다(인수 --note 를 넣으면 이미지 하단에도 작게 표기).

사용 예 (1줄 호출)
  python3 scripts/make_visuals.py bar --out docs/images/2027-01-01-01-price-bar.png \
      --title "4종 가격 비교 (2026-12-31)" \
      --data "빈슨메시프=23900,베베데코=45900,따수미 패브릭=64900,따수미 시그니처=92900" \
      --unit 원 --highlight "따수미 패브릭" --note "2026-12-31 오늘의집 공개 관측가 · 배송비 별도"

  python3 scripts/make_visuals.py line --out docs/images/2027-01-01-01-breakeven.png \
      --title "난방텐트 값 회수 시점 (누적)" --x "1개월,2개월,3개월,6개월" \
      --series "절감액 누적=7000,14000,21000,42000;텐트값 64,900원=64900,64900,64900,64900" \
      --unit 원 --note "한 달 난방비 10만 원 · 밤 8시간 3℃ 낮춤 기준"

  python3 scripts/make_visuals.py flow --out docs/images/2027-01-01-01-flow.svg \
      --title "나에게 맞는 난방텐트는?" \
      --steps "예산 3만 원 이하?|빈슨메시프 23,900원|원터치·가벼움·배송비 별도;아이 방·환기 중요?|베베데코 45,900원|레이스 창·3사이즈;가족 침대 크기?|따수미 패브릭 64,900원|6사이즈·프레임 조립;최대 보온·사이즈 자유?|따수미 시그니처 92,900원|리뷰 1,728건"

  python3 scripts/make_visuals.py table --out docs/images/2027-01-01-01-spec.svg \
      --title "한눈에 보는 스펙" --cols "항목,빈슨,베베데코,따수미 패브릭,따수미 시그니처" \
      --rows "가격|23,900원|45,900원|64,900원|92,900원;구조|원터치|원터치|프레임|프레임;리뷰|1,017|828|808|1,728"

  python3 scripts/make_visuals.py check --out docs/images/2027-01-01-01-check.svg \
      --title "설치 전 체크리스트" --items "매트리스 위 천장 여유 높이 10cm 이상;전열기·가스히터는 텐트 안에서 금지;아침 10분 환기"

표준 팔레트(--palette 0~3): 글마다 같은 색·모양이 반복되지 않게 로테이션한다.
"""
from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

FONT_CANDIDATES = (
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf",
)

# 글마다 로테이션하는 4가지 팔레트 (0: 블루 · 1: 그린 · 2: 오렌지 · 3: 퍼플)
PALETTES = (
    {"accent": "#2563eb", "soft": "#bfdbfe", "muted": "#94a3b8", "line": "#e2e8f0"},
    {"accent": "#059669", "soft": "#a7f3d0", "muted": "#94a3b8", "line": "#e2e8f0"},
    {"accent": "#ea580c", "soft": "#fed7aa", "muted": "#a8a29e", "line": "#eee7e1"},
    {"accent": "#7c3aed", "soft": "#ddd6fe", "muted": "#a1a1aa", "line": "#e7e5f0"},
)
SERIES_COLORS = ("#2563eb", "#f59e0b", "#10b981", "#ef4444", "#7c3aed")

FONT_PATH: str | None = None


def _setup_font() -> str:
    global FONT_PATH
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            fm.fontManager.addfont(candidate)
            family = fm.FontProperties(fname=candidate).get_name()
            plt.rcParams["font.family"] = family
            plt.rcParams["axes.unicode_minus"] = False
            FONT_PATH = candidate
            return family
    raise SystemExit("한국어 폰트(Noto Sans CJK KR)를 찾지 못했습니다. 글자 깨짐 방지를 위해 중단합니다.")


def _faux_bold(color: str) -> list:
    return [pe.withStroke(linewidth=0.8, foreground=color)]


def _parse_number(text: str) -> float:
    return float(str(text).replace(",", "").replace("원", "").replace("%", "").strip())


def _fmt_value(value: float, unit: str) -> str:
    if abs(value - round(value)) < 1e-6:
        body = f"{int(round(value)):,}"
    else:
        body = f"{value:,.1f}"
    if unit == "%":
        return body + "%"
    if unit in ("원", "만원"):
        return (body + unit) if unit == "원" else (body + "만원")
    return (body + " " + unit).strip()


def _footer(fig, note: str, color: str = "#64748b", y: float = 0.035) -> None:
    if note:
        fig.text(0.04, y, note, fontsize=13.5, color=color, ha="left", va="bottom")


def make_bar(args) -> None:
    _setup_font()
    palette = PALETTES[args.palette % len(PALETTES)]
    accent = args.accent or palette["accent"]
    items = []
    for chunk in args.data.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise SystemExit(f"--data 형식은 '라벨=값' 입니다: {chunk!r}")
        label, value = chunk.rsplit("=", 1)
        items.append((label.strip(), _parse_number(value)))
    if not items:
        raise SystemExit("--data 가 비어 있습니다.")
    labels = [i[0] for i in items][::-1]
    values = [i[1] for i in items][::-1]
    colors = []
    for lab, _ in items[::-1]:
        if args.highlight and lab == args.highlight:
            colors.append(accent)
        elif lab == (items[int(args.top)][0] if args.top is not None else None):
            colors.append(accent)
        else:
            colors.append(palette["soft"])
    if args.highlight is None and args.top is None:
        colors = [accent if v == max(values) else palette["soft"] for v in values]

    n = len(items)
    height = max(3.0, 1.15 + 0.62 * n + (0.35 if args.note else 0))
    max_label = max(len(lab) for lab in labels)
    label_fontsize = 17.5 if max_label <= 9 else (15.5 if max_label <= 11 else 13.5)
    left_margin = min(0.46, 0.03 + (max_label * (label_fontsize * 1.45) + 16) / 800)
    fig, ax = plt.subplots(figsize=(8, height), dpi=100)
    fig.subplots_adjust(left=left_margin, right=0.97, top=0.86 if args.title else 0.96, bottom=0.20 if args.note else 0.10)
    bars = ax.barh(labels, values, color=colors, height=0.58, edgecolor="none")
    vmax = max(values) if values else 1
    for rect, raw in zip(bars, values):
        ax.text(
            rect.get_width() + vmax * 0.02, rect.get_y() + rect.get_height() / 2,
            _fmt_value(raw, args.unit), va="center", ha="left",
            fontsize=18, color="#0f172a", path_effects=_faux_bold("#0f172a"),
        )
    ax.set_xlim(0, vmax * 1.30)
    ax.set_xticks([])
    ax.tick_params(axis="y", length=0, labelsize=label_fontsize, pad=8)
    for label in ax.get_yticklabels():
        label.set_color("#0f172a")
    for spine in ax.spines.values():
        spine.set_visible(False)
    if args.title:
        fig.text(0.04, 0.955, args.title, fontsize=21.5, color="#0f172a", ha="left", va="top",
                 path_effects=_faux_bold("#0f172a"))
    _footer(fig, args.note, y=0.012)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100, facecolor="white")
    plt.close(fig)
    print(f"[make_visuals] bar → {out} ({out.stat().st_size:,} bytes)")


def make_line(args) -> None:
    _setup_font()
    palette = PALETTES[args.palette % len(PALETTES)]
    x_labels = [x.strip() for x in args.x.split(",") if x.strip()]
    series = []
    for part in args.series.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        ys = [_parse_number(v) for v in values.split(",") if v.strip()]
        if len(ys) != len(x_labels):
            raise SystemExit(f"--series 값 개수({len(ys)})가 --x 개수({len(x_labels)})와 다릅니다: {name!r}")
        series.append((name.strip(), ys))
    if not series:
        raise SystemExit("--series 가 비어 있습니다.")

    height = 4.5 + (0.35 if args.note else 0)
    fig, ax = plt.subplots(figsize=(8, height), dpi=100)
    fig.subplots_adjust(left=0.12, right=0.96, top=0.84 if args.title else 0.94, bottom=0.24 if args.note else 0.14)
    xs = list(range(len(x_labels)))
    for idx, (name, ys) in enumerate(series):
        color = SERIES_COLORS[idx % len(SERIES_COLORS)] if not args.monochrome else palette["accent"]
        ax.plot(xs, ys, marker="o", markersize=8, linewidth=3, color=color, label=name, solid_capstyle="round")
        ax.annotate(_fmt_value(ys[-1], args.unit), (xs[-1], ys[-1]), textcoords="offset points",
                    xytext=(8, 2 if idx == 0 else -16), fontsize=14.5, color=color,
                    path_effects=_faux_bold(color), ha="left")
    ax.set_xticks(xs)
    ax.set_xticklabels(x_labels, fontsize=15.5, color="#0f172a")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.tick_params(axis="y", labelsize=13.5, colors="#64748b")
    ax.tick_params(axis="x", length=0, pad=8)
    ax.grid(axis="y", color=palette["line"], linewidth=1)
    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color("#94a3b8")
    if len(series) > 1:
        ax.legend(fontsize=13.5, frameon=False, loc="upper left")
    ax.set_xlim(-0.25, len(x_labels) - 1 + 0.75)
    if args.title:
        fig.text(0.04, 0.955, args.title, fontsize=21.5, color="#0f172a", ha="left", va="top",
                 path_effects=_faux_bold("#0f172a"))
    _footer(fig, args.note, y=0.015)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100, facecolor="white")
    plt.close(fig)
    print(f"[make_visuals] line → {out} ({out.stat().st_size:,} bytes)")


# ── SVG 헬퍼 ────────────────────────────────────────────────────────────────
SVG_FONT = "'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic',sans-serif"
SVG_W = 800


def _esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def _wrap(text: str, limit: int) -> list[str]:
    """한글 기준 글자 수로 대충 줄바꿈한다 (단어 경계 우선)."""
    text = str(text).strip()
    if len(text) <= limit:
        return [text]
    lines, current = [], ""
    for word in text.split(" "):
        while len(word) > limit:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:limit])
            word = word[limit:]
        candidate = (current + " " + word).strip()
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _write_svg(out_path: str, width: int, height: int, body: list[str], title: str = "") -> None:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{_esc(title)}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<style>text{{font-family:{SVG_FONT};}}</style>',
        *body,
        "</svg>",
    ]
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"[make_visuals] svg → {out} ({out.stat().st_size:,} bytes)")


def make_flow(args) -> None:
    palette = PALETTES[args.palette % len(PALETTES)]
    accent = args.accent or palette["accent"]
    steps = []
    for chunk in args.steps.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        bits = [b.strip() for b in chunk.split("|")]
        while len(bits) < 3:
            bits.append("")
        steps.append(bits[:3])
    if not steps:
        raise SystemExit("--steps 가 비어 있습니다. 형식: '질문|권장|이유;질문|권장|이유'")
    box_h = 98
    gap = 34
    top = 96 if args.title else 28
    height = top + len(steps) * box_h + (len(steps) - 1) * gap + (56 if args.note else 26)
    body = []
    if args.title:
        body.append(f'<text x="40" y="54" font-size="29" font-weight="700" fill="#0f172a">{_esc(args.title)}</text>')
    y = top
    for idx, (question, pick, why) in enumerate(steps):
        q_lines = _wrap(question, 30)[:2]
        p_lines = _wrap(pick, 26)[:1]
        box = [
            f'<rect x="34" y="{y}" width="{SVG_W - 68}" height="{box_h}" rx="16" fill="#f8fafc" stroke="{palette["line"]}" stroke-width="2"/>',
            f'<circle cx="66" cy="{y + box_h / 2}" r="20" fill="{accent}"/>',
            f'<text x="66" y="{y + box_h / 2 + 8}" font-size="23" font-weight="700" fill="#ffffff" text-anchor="middle">{idx + 1}</text>',
            f'<text x="100" y="{y + 30}" font-size="21" fill="#475569">{_esc(q_lines[0])}</text>',
        ]
        if len(q_lines) > 1:
            box.append(f'<text x="100" y="{y + 53}" font-size="21" fill="#475569">{_esc(q_lines[1])}</text>')
            py = y + 80
        else:
            py = y + 66
        box.append(f'<text x="100" y="{py}" font-size="26" font-weight="700" fill="{accent}">→ {_esc(p_lines[0])}</text>')
        if why:
            body.extend(box)
            body.append(f'<text x="100" y="{py + 22}" font-size="17" fill="#64748b">{_esc(_wrap(why, 38)[0])}</text>')
        else:
            body.extend(box)
        if idx < len(steps) - 1:
            cx = SVG_W / 2
            ay = y + box_h
            body.append(f'<line x1="{cx}" y1="{ay + 3}" x2="{cx}" y2="{ay + gap - 8}" stroke="{palette["muted"]}" stroke-width="3"/>')
            body.append(f'<polygon points="{cx - 9},{ay + gap - 12} {cx + 9},{ay + gap - 12} {cx},{ay + gap - 1}" fill="{palette["muted"]}"/>')
        y += box_h + gap
    if args.note:
        body.append(f'<text x="40" y="{height - 20}" font-size="17" fill="#64748b">{_esc(_wrap(args.note, 56)[0])}</text>')
    _write_svg(args.out, SVG_W, int(height), body, args.title)


def make_table(args) -> None:
    palette = PALETTES[args.palette % len(PALETTES)]
    accent = args.accent or palette["accent"]
    cols = [c.strip() for c in args.cols.split(",")]
    rows = [[c.strip() for c in r.split("|")] for r in args.rows.split(";") if r.strip()]
    if len(cols) < 2 or not rows:
        raise SystemExit("--cols 와 --rows 가 필요합니다.")
    ncol = len(cols)
    first_w = args.first_col_width
    rest_w = (SVG_W - 70 - first_w) / (ncol - 1)
    col_w = [first_w] + [rest_w] * (ncol - 1)
    row_h = args.row_height
    top = 92 if args.title else 30
    height = top + row_h * (len(rows) + 1) + (50 if args.note else 24)
    body = []
    if args.title:
        body.append(f'<text x="35" y="52" font-size="28" font-weight="700" fill="#0f172a">{_esc(args.title)}</text>')
    body.append(f'<rect x="35" y="{top}" width="{SVG_W - 70}" height="{row_h}" rx="10" fill="#eef2f7"/>')
    x = 35
    for i, name in enumerate(cols):
        anchor = "start" if i == 0 else "middle"
        tx = x + 14 if i == 0 else x + col_w[i] / 2
        body.append(f'<text x="{tx:.1f}" y="{top + row_h / 2 + 7:.1f}" font-size="19" font-weight="700" fill="#1e293b" text-anchor="{anchor}">{_esc(_wrap(name, 9)[0])}</text>')
        x += col_w[i]
    y = top + row_h
    for r_idx, row in enumerate(rows):
        fill = "#ffffff" if r_idx % 2 == 0 else "#f8fafc"
        body.append(f'<rect x="35" y="{y}" width="{SVG_W - 70}" height="{row_h}" fill="{fill}"/>')
        body.append(f'<line x1="35" y1="{y}" x2="{SVG_W - 35}" y2="{y}" stroke="{palette["line"]}" stroke-width="1"/>')
        x = 35
        for c_idx, cell in enumerate(row[:ncol]):
            anchor = "start" if c_idx == 0 else "middle"
            tx = x + 14 if c_idx == 0 else x + col_w[c_idx] / 2
            fill_color = accent if c_idx == 0 else "#0f172a"
            weight = "700" if c_idx == 0 else "500"
            text = _wrap(cell, 11 if c_idx == 0 else 9)[0]
            body.append(f'<text x="{tx:.1f}" y="{y + row_h / 2 + 7:.1f}" font-size="18" font-weight="{weight}" fill="{fill_color}" text-anchor="{anchor}">{_esc(text)}</text>')
            x += col_w[c_idx]
        y += row_h
    body.append(f'<line x1="35" y1="{y}" x2="{SVG_W - 35}" y2="{y}" stroke="{palette["muted"]}" stroke-width="2"/>')
    body.append(f'<line x1="35" y1="{top}" x2="35" y2="{y}" stroke="{palette["muted"]}" stroke-width="2"/>')
    body.append(f'<line x1="{SVG_W - 35}" y1="{top}" x2="{SVG_W - 35}" y2="{y}" stroke="{palette["muted"]}" stroke-width="2"/>')
    if args.note:
        body.append(f'<text x="35" y="{height - 18}" font-size="16" fill="#64748b">{_esc(_wrap(args.note, 58)[0])}</text>')
    _write_svg(args.out, SVG_W, int(height), body, args.title)


def make_check(args) -> None:
    palette = PALETTES[args.palette % len(PALETTES)]
    accent = args.accent or palette["accent"]
    items = [i.strip() for i in args.items.split(";") if i.strip()]
    if not items:
        raise SystemExit("--items 가 비어 있습니다.")
    line_h = 40
    wrapped = []
    for item in items:
        wrapped.extend(_wrap(item, 30))
    top = 92 if args.title else 30
    height = top + len(wrapped) * line_h + 28 + (44 if args.note else 0)
    body = []
    if args.title:
        body.append(f'<text x="36" y="52" font-size="28" font-weight="700" fill="#0f172a">{_esc(args.title)}</text>')
    body.append(f'<rect x="30" y="{top - 16}" width="{SVG_W - 60}" height="{len(wrapped) * line_h + 36}" rx="16" fill="#f8fafc" stroke="{palette["line"]}" stroke-width="2"/>')
    y = top + 20
    for line in wrapped:
        body.append(f'<rect x="52" y="{y - 20}" width="24" height="24" rx="6" fill="{accent}"/>')
        body.append(f'<path d="M58 {y - 8} l5 6 l9 -11" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
        body.append(f'<text x="90" y="{y}" font-size="20" fill="#0f172a">{_esc(line)}</text>')
        y += line_h
    if args.note:
        body.append(f'<text x="36" y="{height - 16}" font-size="16" fill="#64748b">{_esc(_wrap(args.note, 58)[0])}</text>')
    _write_svg(args.out, SVG_W, int(height), body, args.title)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="살림노트7 본문용 0원 로컬 시각 자료 생성기")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--out", required=True, help="출력 파일 경로 (예: docs/images/2027-01-01-01-price-bar.png)")
        sp.add_argument("--title", default="", help="그림 제목")
        sp.add_argument("--note", default="", help="그림 하단 기준일·출처 메모 (본문 캡션에도 같은 내용을 적는다)")
        sp.add_argument("--palette", type=int, default=0, help="0~3 팔레트 로테이션")
        sp.add_argument("--accent", default="", help="강조 색 직접 지정 (#2563eb)")
        return sp

    bar = common(sub.add_parser("bar", help="가로 막대그래프 PNG"))
    bar.add_argument("--data", required=True, help="'라벨=값,라벨=값' (쉼표로 구분, 값의 쉼표는 무시)")
    bar.add_argument("--unit", default="원")
    bar.add_argument("--highlight", default="", help="강조할 라벨 (없으면 최댓값 강조)")
    bar.add_argument("--top", type=int, default=None, help="인덱스(0부터)로 강조 — --highlight 대신 사용 가능")

    line = common(sub.add_parser("line", help="꺾은선 그래프 PNG"))
    line.add_argument("--x", required=True, help="'1개월,2개월,3개월'")
    line.add_argument("--series", required=True, help="'이름=값,값,값;이름2=값,값,값'")
    line.add_argument("--unit", default="원")
    line.add_argument("--monochrome", action="store_true", help="선 하나만 강조 색으로")

    flow = common(sub.add_parser("flow", help="의사결정 플로우차트 SVG"))
    flow.add_argument("--steps", required=True, help="'질문|권장|이유;질문|권장|이유'")

    table = common(sub.add_parser("table", help="스펙 비교표 SVG"))
    table.add_argument("--cols", required=True, help="'항목,A,B,C'")
    table.add_argument("--rows", required=True, help="'가격|23,900원|45,900원|64,900원;...'")
    table.add_argument("--first-col-width", type=float, default=150)
    table.add_argument("--row-height", type=float, default=46)

    check = common(sub.add_parser("check", help="체크리스트 카드 SVG"))
    check.add_argument("--items", required=True, help="'항목;항목;항목'")
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    {"bar": make_bar, "line": make_line, "flow": make_flow, "table": make_table, "check": make_check}[args.cmd](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
