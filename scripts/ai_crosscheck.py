#!/usr/bin/env python3
"""queue/posts.json 를 로컬 규칙 + (선택) Gemini·Groq·OpenRouter·Grok 텍스트 크로스체크로 검수해 queue/quality_log.json 에 기록한다.

- Python 3 표준 라이브러리만 사용합니다.
- 제미나이(Gemini REST API)는 **텍스트/SEO/팩트 크로스체크 전용**입니다. 이미지 생성(Imagen 등)은 사용하지 않습니다.
- 환경변수 (모두 선택)
    GEMINI_API_KEY   있으면 Google Gemini API로 SEO 제목·메타·과장 문구·중복 체크 피드백을 수집
    GEMINI_MODEL     기본값 gemini-3.8-flash
    GROQ_API_KEY     있으면 Groq 무료 API로 크로스체크 — Gemini가 설정돼 있으면 제2 크로스체크,
                     Gemini가 429 일일 한도 초과·오류·미설정이면 자동 백업 크로스체크
    GROQ_MODEL       기본값 openai/gpt-oss-120b
    OPENROUTER_API_KEY 있으면 OpenRouter 무료 모델(:free)로 3차 백업 크로스체크 —
                     Gemini(1차)·Groq(2차)가 모두 429·타임아웃·오류·미설정으로 실패했을 때만 자동 전환
                     (유료 모델 호출 금지: openrouter/free 또는 ':free' 모델만 허용)
    OPENROUTER_MODEL 기본값 openrouter/free (OpenRouter 공식 무료 자동 라우터)
    XAI_API_KEY      있으면 xAI Grok API로 제2 크로스체크
    XAI_MODEL        기본값 grok-3-mini
- 키가 없거나 --dry-run 이어도 로컬 규칙 기반 검수가 항상 실행됩니다.
    (제목 길이·메타 설명·본문 길이·주제 중복 유사도·이미지 alt/AI 연출 고지·제휴 링크 대비 대가성 문구 일치·Threads 글자 수 등)
- 어떤 API 키도 화면·로그·quality_log.json 에 출력·저장하지 않습니다.
- 검수 결과는 발행을 막지 않습니다(종료코드 0). 점수와 개선 제안만 기록합니다.

사용 예)
    python3 scripts/ai_crosscheck.py --dry-run
    python3 scripts/ai_crosscheck.py
    GEMINI_API_KEY=... python3 scripts/ai_crosscheck.py
    GROQ_API_KEY=... python3 scripts/ai_crosscheck.py
    OPENROUTER_API_KEY=... python3 scripts/ai_crosscheck.py
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_blog as bb  # noqa: E402  (같은 scripts/ 폴더의 상대 경로·발췌 로직 재사용)

ROOT = SCRIPT_DIR.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_LOG_PATH = ROOT / "queue" / "quality_log.json"

GEMINI_MODEL_DEFAULT = "gemini-3.8-flash"
GROQ_MODEL_DEFAULT = "openai/gpt-oss-120b"
OPENROUTER_MODEL_DEFAULT = "openrouter/free"  # OpenRouter 공식 무료 자동 라우터 (다른 무료 모델로만 전환)
XAI_MODEL_DEFAULT = "grok-3-mini"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
XAI_ENDPOINT = "https://api.x.ai/v1/chat/completions"
HTTP_TIMEOUT_SECONDS = 240
HTTP_TIMEOUT_RETRIES = 0  # 시간 초과는 1회 재시도
HTTP_BUSY_RETRIES = 3  # 429·5xx(일시적 과부하)는 백오프로 최대 3회 재시도
BUSY_RETRY_DELAYS = (5, 15, 30)
RETRY_DELAY_SECONDS = 3
RETRYABLE_HTTP_STATUS = {429, 500, 502, 503, 504}
USER_AGENT = "ai-office-auto/1.0"
OPENROUTER_EXTRA_HEADERS = {
    "HTTP-Referer": "https://younggye83-cmd.github.io/ai-office-auto/",
    "X-Title": "SalrimNote7 AI Office",
}

SYSTEM_PROMPT = (
    "당신은 한국어 정보성 블로그의 SEO·팩트체크 검수자입니다. "
    "제목과 메타 설명의 적절성, 과장·오인 표현, 다른 글과의 주제 중복 위험을 점검합니다. "
    "직접 확인할 수 없는 주장을 사실로 단정하지 말고, 가격·리뷰·시험 자료의 확인 기준일이 표시되어 있는지만 판단하세요. "
    "반드시 JSON 객체 하나만 출력하세요. 형식: "
    '{"seo_title": "제안 제목", "meta_description": "제안 메타 설명(150자 내외)", '
    '"exaggeration_risks": ["..."], "duplicate_risk": "low|medium|high", "duplicate_note": "...", '
    '"suggestions": ["..."], "score": 0~100 정수}'
)

SCORE_PENALTY = {"error": 15, "warn": 5}
GRADE_THRESHOLDS = ((90, "A"), (75, "B"), (60, "C"), (0, "D"))


def sanitize(text: str, secrets: list[str]) -> str:
    """오류 메시지 등에 API 키가 섞여 나오지 않도록 가린다."""
    out = str(text)
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return out


def summarize_error(message: str, secrets: list[str]) -> str:
    """오류 메시지를 로그용 짧은 안내로 정리한다 (키는 가린다)."""
    text = sanitize(message, secrets)
    if "per day limit exceeded" in text or "GenerateRequestsPerDay" in text:
        model = re.search(r"model:\s*([\w.\-]+)", text)
        limit = re.search(r"limit:\s*(\d+)", text)
        retry = re.search(r"Please retry in ([0-9]+h[0-9]+m[0-9]+(?:\.[0-9]+)?s|[0-9.]+s)", text)
        bits = ["무료 일일 한도 소진 (HTTP 429)"]
        if model:
            bits.append(f"model {model.group(1)}")
        if limit:
            bits.append(f"{limit.group(1)}회/일")
        if retry:
            bits.append(f"약 {retry.group(1).split('.')[0]} 후 재시도 가능")
        return ", ".join(bits) + " — 로컬 규칙 검수는 정상 기록됨"
    return text[:300]


def make_check(name: str, ok: bool, detail: str, suggestion: str = "", severity: str | None = None) -> dict:
    if severity is None:
        severity = "ok" if ok else "error"
    return {
        "name": name,
        "ok": bool(ok),
        "severity": severity,
        "detail": detail,
        "suggestion": "" if (ok and severity == "ok") else suggestion,
    }


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a or "", b or "").ratio()


def post_signature(post: dict) -> str:
    return re.sub(r"\s+", " ", f"{bb.post_title(post)} {post.get('topic') or ''}").strip().lower()


def local_checks(post: dict, all_public: list[dict]) -> list[dict]:
    """외부 API 없이 실행하는 규칙 기반 품질 검수."""
    checks: list[dict] = []
    title = bb.post_title(post)
    title_len = len(title)

    # 1) 제목 길이
    if 15 <= title_len <= 60:
        if title_len > 48:
            checks.append(
                make_check(
                    "title_length", True, f"제목 {title_len}자 — 검색 결과에서 잘릴 수 있는 경계",
                    "제목을 48자 이내로 줄이면 검색 결과에서 온전히 보입니다.", severity="warn",
                )
            )
        else:
            checks.append(make_check("title_length", True, f"제목 {title_len}자 (권장 15~48자)"))
    else:
        checks.append(
            make_check(
                "title_length", False, f"제목 {title_len}자 — 권장 범위(15~60자)를 벗어남",
                "핵심 키워드와 용도를 담아 20~48자 정도로 다듬으세요.",
            )
        )

    # 2) 메타 설명 길이
    meta_desc = bb.post_meta_description(post)
    meta_len = len(meta_desc)
    if 60 <= meta_len <= 160:
        checks.append(make_check("meta_description", True, f"메타 설명 {meta_len}자"))
    else:
        checks.append(
            make_check(
                "meta_description", False, f"메타 설명 {meta_len}자 — 권장 범위(60~160자)를 벗어남",
                "첫 문단을 80~155자로 정리하거나 meta_description 필드를 지정하세요.",
            )
        )

    # 3) 본문 길이
    markdown = str(post.get("blog_markdown") or "")
    body_len = len(re.sub(r"\s+", " ", markdown).strip())
    if body_len >= 1000:
        checks.append(make_check("body_length", True, f"본문 {body_len}자"))
    elif body_len >= 700:
        checks.append(
            make_check(
                "body_length", True, f"본문 {body_len}자 — 짧은 편(권장 1,000자 이상)",
                "선택 기준·체크할 점·출처를 보강해 1,000자 이상으로 늘리면 좋습니다.", severity="warn",
            )
        )
    else:
        checks.append(
            make_check(
                "body_length", False, f"본문 {body_len}자 — 700자 미만으로 정보량이 부족",
                "비교 기준, 구매 전 체크포인트, 가격 확인 기준일을 보강하세요.",
            )
        )

    # 4) 다른 글과 주제 중복 유사도
    signature = post_signature(post)
    best_ratio = 0.0
    best_other = ""
    for other in all_public:
        if str(other.get("id") or "") == str(post.get("id") or ""):
            continue
        ratio = similarity(signature, post_signature(other))
        if ratio > best_ratio:
            best_ratio = ratio
            best_other = str(other.get("id") or "")
    if best_ratio >= 0.72:
        checks.append(
            make_check(
                "topic_duplicate", False,
                f"다른 글({best_other})과 주제 유사도 {best_ratio:.2f} — 중복 위험 높음",
                "제목·주제를 다른 각도(용도·예산·계절)로 차별화하세요.",
            )
        )
    elif best_ratio >= 0.55:
        checks.append(
            make_check(
                "topic_duplicate", True,
                f"다른 글({best_other})과 주제 유사도 {best_ratio:.2f} — 다소 유사",
                "제목에 차별화 포인트(용도·가격대)를 더 분명히 넣으세요.", severity="warn",
            )
        )
    else:
        checks.append(
            make_check(
                "topic_duplicate", True,
                f"다른 글과 주제 유사도 최대 {best_ratio:.2f}" if best_other else "비교할 다른 공개 글 없음",
            )
        )

    # 5) 이미지 alt / AI 생성 연출 고지
    images = bb.normalize_images(post.get("images"), None)
    if not images:
        checks.append(
            make_check(
                "images_present", False, "이미지가 없음",
                "대표 이미지(연출 이미지)를 1장 이상 넣으면 카드·OG 노출에 유리합니다.",
            )
        )
    else:
        missing_alt = [str(i + 1) for i, img in enumerate(images) if not img["alt"]]
        if missing_alt:
            checks.append(
                make_check(
                    "image_alt", False, f"이미지 {len(images)}장 중 alt 누락: {', '.join(missing_alt)}번",
                    "모든 이미지에 장면을 설명하는 alt 텍스트를 넣으세요.",
                )
            )
        else:
            checks.append(make_check("image_alt", True, f"이미지 {len(images)}장 모두 alt 있음"))
        missing_ai = [str(i + 1) for i, img in enumerate(images) if "AI 생성" not in img["caption"]]
        if missing_ai:
            checks.append(
                make_check(
                    "image_ai_disclosure", False,
                    f"AI 생성 고지 누락 이미지: {', '.join(missing_ai)}번",
                    "캡션에 'AI 생성, 실제 판매 제품 사진 아님' 문구를 넣으세요. (빌드 시 자동 보완되지만 원문에도 명시 권장)",
                )
            )
        else:
            checks.append(make_check("image_ai_disclosure", True, f"이미지 {len(images)}장 모두 캡션에 'AI 생성' 고지"))

    # 6) 제휴 링크 ↔ 대가성 문구 일치 여부
    valid_links = bb.valid_affiliate_links(post)
    raw_links = post.get("affiliate_links") if isinstance(post.get("affiliate_links"), list) else []
    placeholders = len(raw_links) - len(valid_links)
    disclosure_text = str(post.get("disclosure") or "").strip()
    if valid_links:
        has_commission = (
            ("수수료" in disclosure_text or "대가" in disclosure_text)
            and any(k in disclosure_text for k in ("제휴", "쿠팡 파트너스", "오늘의집"))
        )
        if has_commission:
            checks.append(
                make_check("disclosure_match", True, f"제휴 링크 {len(valid_links)}개 + 대가성 문구 있음")
            )
        else:
            checks.append(
                make_check(
                    "disclosure_match", False,
                    f"제휴 링크 {len(valid_links)}개가 있는데 disclosure 에 제휴 수수료 고지가 없음",
                    "disclosure 에 '제휴 활동의 일환으로 일정액의 수수료를 제공받습니다' 문구를 넣으세요.",
                )
            )
    else:
        claims_commission = ("제공받" in disclosure_text) and not any(
            k in disclosure_text for k in ("않", "미포함", "포함되지", "포함하지")
        )
        if claims_commission:
            checks.append(
                make_check(
                    "disclosure_match", False,
                    "제휴 링크는 없는데 disclosure 가 제휴 수수료를 받는다고 표시함",
                    "제휴 링크가 없으면 '제휴 링크·광고 미포함 순수 비교·정보 글'로 표시하세요.",
                )
            )
        else:
            checks.append(
                make_check(
                    "disclosure_match", True,
                    "제휴 링크 없음 → '제휴 링크·광고 미포함 순수 비교·정보 글'로 표시",
                )
            )
    if placeholders > 0:
        checks.append(
            make_check(
                "affiliate_placeholder", True, f"빈 제휴 링크 자리 {placeholders}개 (공개 페이지에는 표시되지 않음)",
                "실제 제휴 링크를 채우거나, 당분간 제휴 링크 없는 정보 글로 유지하세요.", severity="warn",
            )
        )

    # 7) Threads 본문 길이
    threads_text = str(post.get("threads_text") or "").strip()
    if not threads_text:
        checks.append(
            make_check("threads_text", False, "threads_text 가 비어 있음", "Threads 발행용 본문(500자 이내)을 작성하세요.")
        )
    elif len(threads_text) > 500:
        checks.append(
            make_check(
                "threads_text", False, f"threads_text {len(threads_text)}자 — Threads 500자 제한 초과",
                "500자 이내로 줄이세요. (이모지는 UTF-8 바이트로 계산되어 더 짧아질 수 있음)",
            )
        )
    else:
        checks.append(make_check("threads_text", True, f"threads_text {len(threads_text)}자"))

    # 8) 가격·리뷰 확인 기준일 표시
    products = post.get("products") if isinstance(post.get("products"), list) else []
    if products:
        missing_note = [
            str(i + 1) for i, p in enumerate(products)
            if not isinstance(p, dict) or not re.search(r"\d{4}[-.]\d{1,2}[-.]\d{1,2}", str(p.get("price_note") or ""))
        ]
        if missing_note:
            checks.append(
                make_check(
                    "price_basis", False, f"가격 기준일(YYYY-MM-DD) 누락 상품: {', '.join(missing_note)}번",
                    "각 상품 price_note 에 'YYYY-MM-DD 공개 관측가 기준'을 명시하세요.",
                )
            )
        else:
            checks.append(make_check("price_basis", True, f"상품 {len(products)}개 모두 가격 확인 기준일 명시"))
    else:
        checks.append(make_check("price_basis", True, "상품 목록 없음 (해당 없음)"))

    return checks


def score_checks(checks: list[dict]) -> tuple[int, list[str], list[str]]:
    deducted_errors = [c for c in checks if c["severity"] == "error"]
    deducted_warns = [c for c in checks if c["severity"] == "warn"]
    score = 100 - SCORE_PENALTY["error"] * len(deducted_errors) - SCORE_PENALTY["warn"] * len(deducted_warns)
    score = max(0, min(100, score))
    suggestions: list[str] = []
    for c in checks:
        if c["suggestion"] and c["suggestion"] not in suggestions:
            suggestions.append(c["suggestion"])
    return score, suggestions, [c["name"] for c in deducted_errors]


def grade_for(score: int) -> str:
    for threshold, grade in GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "D"


def build_review_prompt(post: dict, all_public: list[dict]) -> str:
    images = bb.normalize_images(post.get("images"), None)
    body = re.sub(r"\s+", " ", str(post.get("blog_markdown") or "")).strip()
    info = {
        "id": post.get("id"),
        "title": bb.post_title(post),
        "topic": post.get("topic"),
        "category": post.get("category"),
        "status": post.get("status"),
        "meta_description": bb.post_meta_description(post),
        "body_excerpt": body[:1800],
        "body_length": len(body),
        "image_alts": [img["alt"] for img in images],
        "image_captions": [img["caption"] for img in images],
        "affiliate_link_count": len(bb.valid_affiliate_links(post)),
        "disclosure": post.get("disclosure") or "",
        "other_post_titles": [bb.post_title(other) for other in all_public if other is not post],
    }
    return (
        "아래 블로그 글을 검수해 SYSTEM 지시의 JSON 형식으로만 답하세요. "
        "한국어로 간결하게, 실제로 고칠 수 있는 제안만 적으세요.\n\n"
        + json.dumps(info, ensure_ascii=False, indent=2)
    )


def parse_json_text(text: str) -> dict:
    """모델 응답에서 JSON 객체를 추출한다 (```json 코드펜스 허용)."""
    cleaned = str(text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("JSON 객체를 찾지 못했습니다")
    data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON 객체가 아닙니다")
    return data


def normalize_external_review(review: dict) -> dict:
    """외부 모델 응답에서 필요한 필드만 추려 크기를 제한한다."""
    def as_str_list(value: object, limit: int = 8) -> list[str]:
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return []
        return [str(v).strip()[:300] for v in value if str(v).strip()][:limit]

    score_value = review.get("score")
    score_int: int | None = None
    if isinstance(score_value, (int, float)):
        score_int = max(0, min(100, int(score_value)))
    elif isinstance(score_value, str) and re.search(r"\d+", score_value):
        score_int = max(0, min(100, int(re.search(r"\d+", score_value).group(0))))
    out = {
        "score": score_int,
        "seo_title": str(review.get("seo_title") or "").strip()[:200],
        "meta_description": str(review.get("meta_description") or "").strip()[:400],
        "exaggeration_risks": as_str_list(review.get("exaggeration_risks")),
        "duplicate_risk": str(review.get("duplicate_risk") or "").strip()[:80],
        "duplicate_note": str(review.get("duplicate_note") or "").strip()[:400],
        "suggestions": as_str_list(review.get("suggestions")),
    }
    return out


def http_post_json(url: str, payload: dict, headers: dict, timeout: int = HTTP_TIMEOUT_SECONDS) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT, **headers},
    )
    raw = ""
    timeout_retries_used = 0
    busy_retries_used = 0
    while True:
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code in RETRYABLE_HTTP_STATUS and busy_retries_used < HTTP_BUSY_RETRIES:
                # 무료 일일 한도(하루 N회) 초과는 일시적 과부하가 아니므로 재시도하지 않는다.
                daily_quota = "per day limit exceeded" in body or "GenerateRequestsPerDay" in body
                if not daily_quota:
                    delay = BUSY_RETRY_DELAYS[min(busy_retries_used, len(BUSY_RETRY_DELAYS) - 1)]
                    retry_after = (exc.headers.get("Retry-After") or "").strip() if exc.headers else ""
                    if retry_after.isdigit():
                        delay = min(max(int(retry_after), delay), 60)
                    busy_retries_used += 1
                    time.sleep(delay)
                    continue
            raise RuntimeError(f"HTTP {exc.code}: {body[:1200]}") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError) and timeout_retries_used < HTTP_TIMEOUT_RETRIES:
                timeout_retries_used += 1
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            raise RuntimeError(f"네트워크 오류: {exc.reason}") from None
        except TimeoutError:
            if timeout_retries_used < HTTP_TIMEOUT_RETRIES:
                timeout_retries_used += 1
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            raise RuntimeError("요청 시간 초과") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise RuntimeError(f"JSON 응답이 아닙니다: {raw[:200]}") from None
    if not isinstance(data, dict):
        raise RuntimeError("예상치 못한 응답 형식")
    return data


def call_gemini(api_key: str, model: str, prompt: str, secrets: list[str]) -> dict:
    """Gemini REST API 텍스트 검수 (generateContent). 이미지 생성 API는 사용하지 않는다."""
    url = GEMINI_ENDPOINT.format(model=urllib.parse.quote(model, safe=".-_"))
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    try:
        response = http_post_json(url, payload, {"x-goog-api-key": api_key})
        candidates = response.get("candidates") or []
        if not candidates:
            raise RuntimeError("candidates 가 비어 있음 (안전 필터 차단 가능)")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(str(part.get("text") or "") for part in parts)
        review = normalize_external_review(parse_json_text(text))
        return {"status": "ok", "model": model, "review": review}
    except Exception as exc:  # noqa: BLE001 - 검수 실패가 발행을 막지 않도록 모두 기록만 한다
        return {"status": "error", "model": model, "note": summarize_error(str(exc), secrets)}


def call_openai_compatible(
    endpoint: str,
    api_key: str,
    model: str,
    prompt: str,
    secrets: list[str],
    extra_headers: dict | None = None,
) -> dict:
    """OpenAI 호환 chat/completions 엔드포인트 호출 (Groq·OpenRouter·xAI 공용)."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    try:
        headers = {"Authorization": f"Bearer {api_key}", **(extra_headers or {})}
        response = http_post_json(endpoint, payload, headers)
        choices = response.get("choices") or []
        if not choices:
            raise RuntimeError("choices 가 비어 있음")
        text = str((choices[0].get("message") or {}).get("content") or "")
        review = normalize_external_review(parse_json_text(text))
        result = {"status": "ok", "model": model, "review": review}
        routed = str(response.get("model") or "").strip()
        if routed and routed != model:
            result["routed_model"] = routed[:120]  # 예: openrouter/free 가 실제로 고른 무료 모델
        return result
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "model": model, "note": summarize_error(str(exc), secrets)}


def call_grok(api_key: str, model: str, prompt: str, secrets: list[str]) -> dict:
    """xAI Grok API 텍스트 검수 (chat/completions)."""
    return call_openai_compatible(XAI_ENDPOINT, api_key, model, prompt, secrets)


def call_groq(api_key: str, model: str, prompt: str, secrets: list[str]) -> dict:
    """Groq 무료 API 텍스트 검수 (OpenAI 호환 chat/completions, Authorization: Bearer).

    Gemini가 설정돼 있으면 제2 크로스체크, Gemini가 429 일일 한도 초과·오류·미설정이면
    자동 백업 크로스체크 역할을 한다 (역할은 호출하는 쪽에서 role 로 기록).
    """
    return call_openai_compatible(GROQ_ENDPOINT, api_key, model, prompt, secrets)


def is_free_openrouter_model(model: str) -> bool:
    """OpenRouter 유료 모델 호출 금지: 무료 자동 라우터(openrouter/free) 또는 ':free' 변형만 허용."""
    name = (model or "").strip().lower()
    return name == "openrouter/free" or name.endswith(":free")


def call_openrouter(api_key: str, model: str, prompt: str, secrets: list[str]) -> dict:
    """OpenRouter 무료 모델(:free) 3차 백업 텍스트 검수 (OpenAI 호환 chat/completions).

    우선순위 체인 Gemini(1차) → Groq(2차) → OpenRouter(3차)에서 앞 단계가
    429·타임아웃·오류·미설정으로 실패했을 때만 호출된다.
    유료 모델 호출을 막기 위해 openrouter/free 또는 ':free' 모델이 아니면 요청하지 않는다.
    """
    if not is_free_openrouter_model(model):
        return {
            "status": "error",
            "model": model,
            "note": "OPENROUTER_MODEL 이 무료 모델(openrouter/free 또는 ':free')이 아니어서 호출하지 않음 — 유료 모델 호출 금지",
        }
    return call_openai_compatible(
        OPENROUTER_ENDPOINT, api_key, model, prompt, secrets, extra_headers=OPENROUTER_EXTRA_HEADERS
    )


def write_log(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="queue/posts.json 품질을 로컬 규칙 + (선택) Gemini·Groq·OpenRouter·Grok 텍스트 크로스체크로 검수합니다."
    )
    parser.add_argument("--dry-run", action="store_true", help="외부 API 호출 없이 로컬 규칙 검수만 실행하고 로그를 기록")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument("--log", default=str(DEFAULT_LOG_PATH), help="품질 로그 경로 (기본: queue/quality_log.json)")
    parser.add_argument("--id", dest="post_id", default=None, help="특정 게시물 id 만 검수 (진단용)")
    args = parser.parse_args()

    queue_path = Path(args.queue)
    log_path = Path(args.log)

    try:
        raw = queue_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except FileNotFoundError:
        print(f"[오류] 대기열 파일이 없습니다: {queue_path}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"[오류] {queue_path} 가 올바른 JSON이 아닙니다: {exc}", file=sys.stderr)
        return 1

    if isinstance(data, list):
        posts = data
        source_updated_at = ""
    elif isinstance(data, dict) and isinstance(data.get("posts"), list):
        posts = data["posts"]
        source_updated_at = str(data.get("updated_at") or "")
    else:
        print(f"[오류] {queue_path} 형식이 올바르지 않습니다.", file=sys.stderr)
        return 1
    posts = [post for post in posts if isinstance(post, dict)]

    site = data.get("site") if isinstance(data, dict) and isinstance(data.get("site"), dict) else {}
    site_title = str(site.get("title") or bb.DEFAULT_SITE_TITLE).strip() or bb.DEFAULT_SITE_TITLE

    public_posts = [post for post in posts if post.get("status") in bb.PUBLIC_STATUSES]
    targets = public_posts
    if args.post_id:
        targets = [post for post in posts if str(post.get("id") or "") == args.post_id]
        if not targets:
            print(f"[오류] id='{args.post_id}' 인 게시물을 찾지 못했습니다.", file=sys.stderr)
            return 1

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    xai_key = os.environ.get("XAI_API_KEY", "").strip()
    gemini_model = os.environ.get("GEMINI_MODEL", "").strip() or GEMINI_MODEL_DEFAULT
    groq_model = os.environ.get("GROQ_MODEL", "").strip() or GROQ_MODEL_DEFAULT
    openrouter_model = os.environ.get("OPENROUTER_MODEL", "").strip() or OPENROUTER_MODEL_DEFAULT
    xai_model = os.environ.get("XAI_MODEL", "").strip() or XAI_MODEL_DEFAULT
    secrets = [gemini_key, groq_key, openrouter_key, xai_key]

    # 제공자 상태는 실행 전체에서 공유 (키 없음 / dry-run / 호출 결과)
    providers: dict[str, dict] = {
        "gemini": {"model": gemini_model, "purpose": "텍스트·SEO·팩트 크로스체크 전용 (이미지 생성 미사용)"},
        "groq": {"model": groq_model, "purpose": "Gemini 백업·제2 텍스트 크로스체크 (Groq 무료 API)"},
        "openrouter": {"model": openrouter_model, "purpose": "3차 백업 텍스트 크로스체크 (OpenRouter 무료 모델 전용, 유료 모델 호출 금지)"},
        "grok": {"model": xai_model, "purpose": "제2 텍스트 크로스체크 (선택)"},
    }
    gemini_available = bool(gemini_key) and not args.dry_run
    groq_available = bool(groq_key) and not args.dry_run
    openrouter_available = bool(openrouter_key) and not args.dry_run
    grok_available = bool(xai_key) and not args.dry_run
    if not gemini_key:
        providers["gemini"]["status"] = "skipped"
        providers["gemini"]["note"] = "GEMINI_API_KEY 미설정 — 로컬 규칙 검수만 실행"
    elif args.dry_run:
        providers["gemini"]["status"] = "skipped"
        providers["gemini"]["note"] = "--dry-run — 외부 API 호출 생략"
    if not groq_key:
        providers["groq"]["status"] = "skipped"
        providers["groq"]["note"] = "GROQ_API_KEY 미설정 — Groq 백업 크로스체크 생략"
    elif args.dry_run:
        providers["groq"]["status"] = "skipped"
        providers["groq"]["note"] = "--dry-run — 외부 API 호출 생략"
    if not openrouter_key:
        providers["openrouter"]["status"] = "skipped"
        providers["openrouter"]["note"] = "OPENROUTER_API_KEY 미설정 — OpenRouter 3차 백업 크로스체크 생략"
    elif args.dry_run:
        providers["openrouter"]["status"] = "skipped"
        providers["openrouter"]["note"] = "--dry-run — 외부 API 호출 생략"
    if not xai_key:
        providers["grok"]["status"] = "skipped"
        providers["grok"]["note"] = "XAI_API_KEY 미설정 — 제2 크로스체크 생략"
    elif args.dry_run:
        providers["grok"]["status"] = "skipped"
        providers["grok"]["note"] = "--dry-run — 외부 API 호출 생략"

    results: list[dict] = []
    gemini_statuses: list[str] = []
    groq_statuses: list[str] = []
    openrouter_statuses: list[str] = []
    grok_statuses: list[str] = []
    gemini_notes: list[str] = []
    groq_notes: list[str] = []
    openrouter_notes: list[str] = []
    grok_notes: list[str] = []
    groq_secondary_count = 0
    groq_backup_count = 0
    openrouter_backup_count = 0

    for post in targets:
        checks = local_checks(post, public_posts)
        score, suggestions, failed_errors = score_checks(checks)
        entry: dict = {
            "id": str(post.get("id") or ""),
            "title": bb.post_title(post),
            "status": str(post.get("status") or ""),
            "score": score,
            "grade": grade_for(score),
            "passed": all(c["ok"] for c in checks if c["severity"] != "warn"),
            "failed_checks": [c["name"] for c in checks if not c["ok"]],
            "checks": checks,
            "suggestions": suggestions,
            "external": {},
        }

        if gemini_available or groq_available or openrouter_available or grok_available:
            prompt = build_review_prompt(post, public_posts)
            gemini_ok = False
            if gemini_available:
                result = call_gemini(gemini_key, gemini_model, prompt, secrets)
                entry["external"]["gemini"] = result
                gemini_statuses.append(result["status"])
                if result.get("note"):
                    gemini_notes.append(result["note"])
                if result["status"] == "ok":
                    gemini_ok = True
                    for s in result["review"].get("suggestions") or []:
                        if s and s not in entry["suggestions"]:
                            entry["suggestions"].append(s)
            groq_ok = False
            if groq_available:
                # Gemini가 설정돼 정상 응답하면 제2 크로스체크, 429 일일 한도·오류·미설정이면 자동 백업 크로스체크
                groq_role = "secondary" if gemini_ok else "backup"
                result = call_groq(groq_key, groq_model, prompt, secrets)
                result["role"] = groq_role
                entry["external"]["groq"] = result
                groq_statuses.append(result["status"])
                if groq_role == "secondary":
                    groq_secondary_count += 1
                else:
                    groq_backup_count += 1
                if result.get("note"):
                    groq_notes.append(result["note"])
                if result["status"] == "ok":
                    groq_ok = True
                    for s in result["review"].get("suggestions") or []:
                        if s and s not in entry["suggestions"]:
                            entry["suggestions"].append(s)
            if openrouter_available and not (gemini_ok or groq_ok):
                # 우선순위 체인 Gemini(1차) → Groq(2차) → OpenRouter 무료 모델(3차 백업)
                # 앞선 단계가 429·타임아웃·오류·미설정이면 자동 전환한다.
                result = call_openrouter(openrouter_key, openrouter_model, prompt, secrets)
                result["role"] = "backup"
                entry["external"]["openrouter"] = result
                openrouter_statuses.append(result["status"])
                openrouter_backup_count += 1
                if result.get("note"):
                    openrouter_notes.append(result["note"])
                if result["status"] == "ok":
                    for s in result["review"].get("suggestions") or []:
                        if s and s not in entry["suggestions"]:
                            entry["suggestions"].append(s)
            if grok_available:
                result = call_grok(xai_key, xai_model, prompt, secrets)
                entry["external"]["grok"] = result
                grok_statuses.append(result["status"])
                if result.get("note"):
                    grok_notes.append(result["note"])
                if result["status"] == "ok":
                    for s in result["review"].get("suggestions") or []:
                        if s and s not in entry["suggestions"]:
                            entry["suggestions"].append(s)
        results.append(entry)

    def provider_summary(key: str, statuses: list[str], notes: list[str]) -> None:
        if "status" in providers[key]:
            return  # skipped 사유가 이미 있음
        if not statuses:
            providers[key]["status"] = "skipped"
            providers[key]["note"] = "검수 대상 없음"
        elif all(s == "ok" for s in statuses):
            providers[key]["status"] = "ok"
            providers[key]["note"] = f"{len(statuses)}개 글 검수 완료"
        elif any(s == "ok" for s in statuses):
            providers[key]["status"] = "partial"
            providers[key]["note"] = f"성공 {statuses.count('ok')} / 오류 {statuses.count('error')}"
        else:
            providers[key]["status"] = "error"
            reason = notes[0] if notes and all(n == notes[0] for n in notes) else ""
            providers[key]["note"] = f"모든 요청 실패 — {reason}" if reason else "모든 요청 실패 — 자세한 내용은 각 글의 external 항목 참고"

    provider_summary("gemini", gemini_statuses, gemini_notes)
    provider_summary("groq", groq_statuses, groq_notes)
    if groq_secondary_count or groq_backup_count:
        role_parts = []
        if groq_secondary_count:
            role_parts.append(f"제2 크로스체크 {groq_secondary_count}건")
        if groq_backup_count:
            role_parts.append(f"Gemini 대체 백업 {groq_backup_count}건")
        providers["groq"]["role"] = ", ".join(role_parts)
    if openrouter_available and not openrouter_statuses:
        providers["openrouter"]["status"] = "skipped"
        providers["openrouter"]["note"] = (
            "앞선 단계(Gemini·Groq) 정상 응답 — 3차 백업 호출 생략" if targets else "검수 대상 없음"
        )
    else:
        provider_summary("openrouter", openrouter_statuses, openrouter_notes)
    if openrouter_backup_count:
        providers["openrouter"]["role"] = f"앞선 단계 실패·미설정으로 3차 백업 {openrouter_backup_count}건"
    provider_summary("grok", grok_statuses, grok_notes)

    checked_ids = {r["id"] for r in results}
    skipped = [str(p.get("id") or "") for p in posts if str(p.get("id") or "") not in checked_ids]
    average = round(sum(r["score"] for r in results) / len(results), 1) if results else 0
    grade_counts: dict[str, int] = {}
    for r in results:
        grade_counts[r["grade"]] = grade_counts.get(r["grade"], 0) + 1

    log_data = {
        "schema_version": 1,
        "source": "queue/posts.json",
        "source_updated_at": source_updated_at,
        "mode": "dry-run" if args.dry_run else "live",
        "summary": {
            "posts_checked": len(results),
            "average_score": average,
            "min_score": min((r["score"] for r in results), default=0),
            "grades": grade_counts,
            "skipped_ids": skipped,
        },
        "providers": providers,
        "posts": results,
    }
    write_log(log_path, log_data)

    print(
        f"[AI 크로스체크] {queue_path} → {log_path} "
        f"(mode={'dry-run' if args.dry_run else 'live'}, gemini={providers['gemini'].get('status')}, "
        f"groq={providers['groq'].get('status')}, openrouter={providers['openrouter'].get('status')}, "
        f"grok={providers['grok'].get('status')})"
    )
    if not results:
        print("  검수할 공개(ready/published) 글이 없습니다.")
    for r in results:
        ok_count = sum(1 for c in r["checks"] if c["ok"])
        print(f"  - {r['id']}: {r['score']}점 ({r['grade']}) / 검수 항목 {ok_count}/{len(r['checks'])} 통과")
        for c in r["checks"]:
            if not c["ok"] or c["severity"] == "warn":
                mark = "실패" if not c["ok"] else "주의"
                print(f"      [{mark}] {c['name']}: {c['detail']}")
        for suggestion in r["suggestions"][:5]:
            print(f"      · 제안: {suggestion}")
        for provider_name, ext in r.get("external", {}).items():
            role = ext.get("role")
            if role == "secondary":
                role_tag = " [제2]"
            elif role == "backup":
                role_tag = " [3차 백업]" if provider_name == "openrouter" else " [백업]"
            else:
                role_tag = ""
            if ext.get("status") == "ok":
                review = ext.get("review") or {}
                print(f"      · {provider_name}{role_tag} 검수: 외부 점수={review.get('score')} 중복위험={review.get('duplicate_risk') or '-'}")
            elif ext.get("status") == "error":
                print(f"      · {provider_name}{role_tag} 오류: {ext.get('note')}")
    if skipped:
        print(f"  건너뜀(draft 등 비공개): {', '.join(skipped)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
