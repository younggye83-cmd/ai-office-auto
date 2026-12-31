#!/usr/bin/env python3
"""queue/posts.json 의 공개 게시물을 메타 Instagram Graph API로 발행하는 뼈대 스크립트.

- Python 3 표준 라이브러리만 사용합니다. (urllib.request, urllib.parse, json, os, argparse)
- 필요한 환경변수
    IG_USER_ID       Instagram 비즈니스 계정의 사용자 ID
    IG_ACCESS_TOKEN  Instagram Graph API 장기 액세스 토큰 (instagram_content_publish 등)
  * 미설정 시 에러로 멈추지 않고 안전하게 "건너뜀" 메시지를 출력하고 종료코드 0 으로 끝납니다.
- 동작
  * queue/posts.json 에서 아직 Instagram에 발행하지 않은(ig_post_id 없음) 공개(ready/published) 글 1건을 고릅니다.
    (published 우선, 최신 날짜 우선, --id 로 특정 글 지정 가능)
  * 이미지가 1장 → 단일 이미지 포스트: POST /{ig_user_id}/media → POST /{ig_user_id}/media_publish
  * 이미지가 2장 이상 → 캐러셀 포스트: 각 이미지 is_carousel_item=true 컨테이너 생성
    → media_type=CAROUSEL 컨테이너 생성 → media_publish
  * 공개 이미지 URL 은 {SITE_URL}/{img['src']} 로 조합합니다. (절대 URL 이미지는 그대로 사용)
  * 캡션: 핵심 훅 + 포인트 요약 + 표준 CTA("👉 오늘 소개한 제품 최저가 보기·전체 비교표는 프로필 링크에서 확인하세요! (#dayN)") + 관련 해시태그
    + affiliate_links 에 실제 링크가 있을 때만 제휴 대가성 문구.
  * 성공 시 posts.json 에 ig_post_id / ig_published_at / ig_media_type 을 기록해 중복 발행을 막습니다.
- --dry-run: 실제 API 호출과 posts.json 수정 없이 대상·이미지 URL·캡션·전송 payload 미리보기만 출력합니다.
- 토큰은 화면·로그·파일에 출력하지 않습니다.

사용 예)
    python3 scripts/publish_instagram.py --dry-run
    python3 scripts/publish_instagram.py --dry-run --id 2026-12-26-01
    IG_USER_ID=... IG_ACCESS_TOKEN=... python3 scripts/publish_instagram.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_API_BASE = "https://graph.facebook.com/v21.0"
SITE_URL = "https://younggye83-cmd.github.io/ai-office-auto"
CAPTION_LIMIT = 2200
CALL_TO_ACTION = "👉 오늘 소개한 제품 최저가 보기·전체 비교표는 프로필 링크에서 확인하세요!"
# 링크 허브(links.html) #day-N 앵커로 바로 안내하기 위해 일차(day)를 해시로 붙인다. (생 URL 0 유지)
CALL_TO_ACTION_DAY_TEMPLATE = CALL_TO_ACTION + " (#day{day})"
AFFILIATE_NOTICE = "※ 이 게시물은 제휴 활동의 일환으로 일정액의 수수료를 제공받을 수 있습니다."
KST = timezone(timedelta(hours=9), "KST")
PUBLIC_STATUSES = ("published", "ready")
DEFAULT_POLL_ATTEMPTS = 20
DEFAULT_POLL_INTERVAL = 3

HASHTAG_STOPWORDS = {
    "vs", "VS", "대비", "비교", "정리", "선택", "선택은", "고를까", "뭘", "우리", "집에", "맞는",
    "용도별로", "한파철", "추천", "후기", "가이드", "완전", "차이", "무엇", "어떤", "할까",
    "위한", "제품", "사용", "구매", "전에", "확인", "하세요", "때는", "이럴", "노트",
}

_ABS_URL_RE = re.compile(r"^https?://")
_REL_SRC_RE = re.compile(r"^(?!//)[A-Za-z0-9._~\-/]+$")
_HASHTAG_BAD_RE = re.compile(r"[^0-9A-Za-z가-힣]")


class ApiError(Exception):
    """Instagram Graph API가 오류 응답을 돌려준 경우."""


class NetworkError(Exception):
    """요청 자체가 실패했거나 응답을 받지 못한 경우."""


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
    return data, posts


def save_queue_atomic(path: Path, data: object) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def sanitize(message: str, token: str) -> str:
    """오류 메시지에 토큰이 섞여 나오지 않도록 가린다."""
    if token:
        message = str(message).replace(token, "***")
    return message


def api_post(url: str, fields: dict[str, str], timeout: int = 60) -> dict:
    """application/x-www-form-urlencoded POST 요청 후 JSON 응답을 돌려준다."""
    body = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "ai-office-auto/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise ApiError(f"HTTP {exc.code}: {raw[:500]}") from None
    except urllib.error.URLError as exc:
        raise NetworkError(str(exc.reason)) from None
    except TimeoutError:
        raise NetworkError("요청 시간 초과") from None

    try:
        payload = json.loads(raw)
    except ValueError:
        raise ApiError(f"JSON 응답이 아닙니다: {raw[:300]}") from None
    if isinstance(payload, dict) and payload.get("error"):
        raise ApiError(json.dumps(payload["error"], ensure_ascii=False)[:500])
    if not isinstance(payload, dict):
        raise ApiError(f"예상치 못한 응답 형식: {raw[:300]}")
    return payload


def api_get(url: str, params: dict[str, str], timeout: int = 30) -> dict:
    full_url = url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        full_url,
        method="GET",
        headers={"Accept": "application/json", "User-Agent": "ai-office-auto/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise ApiError(f"HTTP {exc.code}: {raw[:500]}") from None
    except urllib.error.URLError as exc:
        raise NetworkError(str(exc.reason)) from None
    except TimeoutError:
        raise NetworkError("요청 시간 초과") from None
    try:
        payload = json.loads(raw)
    except ValueError:
        raise ApiError(f"JSON 응답이 아닙니다: {raw[:300]}") from None
    if isinstance(payload, dict) and payload.get("error"):
        raise ApiError(json.dumps(payload["error"], ensure_ascii=False)[:500])
    if not isinstance(payload, dict):
        raise ApiError(f"예상치 못한 응답 형식: {raw[:300]}")
    return payload


def extract_image_srcs(post: dict) -> list[str]:
    """posts.json 의 images 값에서 안전한 src 목록을 꺼낸다."""
    images = post.get("images")
    if not isinstance(images, list):
        return []
    srcs: list[str] = []
    for raw in images:
        if isinstance(raw, str):
            raw = {"src": raw}
        if not isinstance(raw, dict):
            continue
        src = str(raw.get("src") or "").strip()
        if not src:
            continue
        if not (_ABS_URL_RE.match(src) or _REL_SRC_RE.match(src)):
            continue
        if src.startswith("/"):
            continue
        srcs.append(re.sub(r"^\./", "", src))
    return srcs


def public_image_url(src: str, base_url: str) -> str:
    if _ABS_URL_RE.match(src):
        return src
    return base_url.rstrip("/") + "/" + re.sub(r"^\./", "", src).lstrip("/")


def has_affiliate_links(post: dict) -> bool:
    links = post.get("affiliate_links")
    if not isinstance(links, list):
        return False
    return any(
        isinstance(link, dict) and re.match(r"^https?://", str(link.get("url") or "").strip())
        for link in links
    )


def extract_price_date(post: dict) -> str:
    products = post.get("products")
    if not isinstance(products, list):
        return ""
    for product in products:
        if not isinstance(product, dict):
            continue
        match = re.search(r"(\d{4}-\d{2}-\d{2})", str(product.get("price_note") or ""))
        if match:
            return match.group(1)
    return ""


def build_hashtags(post: dict) -> list[str]:
    tags: list[str] = []

    def add(value: object) -> bool:
        cleaned = _HASHTAG_BAD_RE.sub("", str(value or ""))
        if len(cleaned) < 2:
            return False
        tag = "#" + cleaned
        if tag in tags:
            return False
        tags.append(tag)
        return True

    add(post.get("category"))
    extra = post.get("hashtags")
    if isinstance(extra, list):
        for item in extra:
            add(item)
    words = re.findall(r"[가-힣A-Za-z0-9]{2,}", f"{post.get('topic') or ''} {post.get('title') or ''}")
    added = 0
    for word in words:
        if word in HASHTAG_STOPWORDS or word.lower() in HASHTAG_STOPWORDS:
            continue
        if add(word):
            added += 1
        if added >= 4:
            break
    for base in ("생활정보", "살림템", "가전추천", "리빙팁"):
        if len(tags) >= 8:
            break
        add(base)
    return tags[:8]


def build_call_to_action(post: dict) -> str:
    """표준 CTA 문구 — 글 일차(day)가 있으면 #dayN 해시를 함께 붙인다(생 URL 0)."""
    try:
        day = int(post.get("day") or 0)
    except (TypeError, ValueError):
        day = 0
    if day > 0:
        return CALL_TO_ACTION_DAY_TEMPLATE.format(day=day)
    return CALL_TO_ACTION


def build_caption(post: dict) -> str:
    """트렌디한 짧은 캡션: 핵심 훅 + 포인트 요약 + 프로필 링크 안내 + 해시태그 (+ 제휴 고지)."""
    title = str(post.get("title") or post.get("topic") or "").strip()
    lines: list[str] = [title, ""]

    points: list[str] = []
    products = post.get("products")
    if isinstance(products, list):
        for product in products[:3]:
            if not isinstance(product, dict):
                continue
            name = str(product.get("name") or "").strip()
            if not name:
                continue
            point = f"• {name}"
            price = product.get("observed_price_krw")
            if isinstance(price, (int, float)) and price > 0:
                point += f" — 관측가 {int(price):,}원"
            rating = product.get("rating")
            if isinstance(rating, (int, float)) and rating > 0:
                point += f" (평점 {rating:g})"
            points.append(point)
    if not points:
        for raw in str(post.get("blog_markdown") or "").splitlines():
            match = re.match(r"^\s*[-*]\s+(.+)", raw)
            if not match:
                continue
            text = re.sub(r"\*\*|`", "", match.group(1)).strip()
            if text:
                points.append(f"• {text[:80]}")
            if len(points) >= 3:
                break
    if points:
        lines.append("핵심 포인트")
        lines.extend(points)
        lines.append("")

    price_date = extract_price_date(post)
    if price_date:
        lines.append(f"가격·평점은 {price_date} 공개 관측가 기준이에요. 구매 전 다시 확인하세요.")
    lines.append(build_call_to_action(post))
    tags = build_hashtags(post)
    if tags:
        lines.append(" ".join(tags))
    if has_affiliate_links(post):
        lines.append(AFFILIATE_NOTICE)

    caption = "\n".join(lines).strip()
    caption = re.sub(r"\n{3,}", "\n\n", caption)
    if len(caption) > CAPTION_LIMIT:
        caption = caption[: CAPTION_LIMIT - 1].rstrip() + "…"
    return caption


def select_target(posts: list[dict], post_id: str | None) -> dict | None:
    """--id 가 있으면 해당 글, 없으면 아직 IG에 발행하지 않은 공개 글 1건."""
    if post_id:
        for post in posts:
            if str(post.get("id")) == post_id:
                return post
        return None
    candidates = [
        post
        for post in posts
        if post.get("status") in PUBLIC_STATUSES
        and not post.get("ig_post_id")
        and extract_image_srcs(post)
    ]
    if not candidates:
        return None
    for status in ("published", "ready"):
        group = [post for post in candidates if post.get("status") == status]
        if not group:
            continue
        group.sort(
            key=lambda p: str(p.get("published_at") or p.get("date") or ""),
            reverse=True,
        )
        return group[0]
    return None


def build_plan(post: dict, base_url: str, ig_user_id: str, api_base: str) -> dict:
    image_urls = [public_image_url(src, base_url) for src in extract_image_srcs(post)]
    caption = build_caption(post)
    mode = "single" if len(image_urls) == 1 else "carousel"
    media_url = f"{api_base}/{ig_user_id}/media"
    publish_url = f"{api_base}/{ig_user_id}/media_publish"
    steps: list[dict] = []
    if mode == "single":
        steps.append(
            {
                "label": "단일 이미지 컨테이너 생성",
                "endpoint": f"POST {media_url}",
                "payload": {"image_url": image_urls[0], "caption": caption},
            }
        )
    else:
        for index, image_url in enumerate(image_urls, start=1):
            steps.append(
                {
                    "label": f"캐러셀 아이템 {index}/{len(image_urls)} 컨테이너 생성",
                    "endpoint": f"POST {media_url}",
                    "payload": {"image_url": image_url, "is_carousel_item": "true"},
                }
            )
        steps.append(
            {
                "label": "캐러셀 컨테이너 생성",
                "endpoint": f"POST {media_url}",
                "payload": {
                    "media_type": "CAROUSEL",
                    "children": ",".join(f"<image_container_id_{i}>" for i in range(1, len(image_urls) + 1)),
                    "caption": caption,
                },
            }
        )
    steps.append(
        {
            "label": "발행",
            "endpoint": f"POST {publish_url}",
            "payload": {"creation_id": "<container_id>"},
        }
    )
    return {
        "post_id": str(post.get("id") or ""),
        "status": str(post.get("status") or ""),
        "mode": mode,
        "image_urls": image_urls,
        "caption": caption,
        "steps": steps,
    }


def print_dry_run(post: dict, plan: dict) -> None:
    print("[dry-run] 실제 Instagram Graph API 호출과 queue/posts.json 수정은 하지 않습니다.")
    print(f"대상 항목: {plan['post_id']} (status={plan['status']})")
    if plan["mode"] == "single":
        form_label = "단일 이미지 포스트"
    else:
        form_label = f"캐러셀 포스트 ({len(plan['image_urls'])}장)"
    print(f"발행 형태: {form_label}")
    print("이미지 URL:")
    for index, url in enumerate(plan["image_urls"], start=1):
        print(f"  {index}. {url}")
    print(f"캡션 ({len(plan['caption'])} / {CAPTION_LIMIT}자):")
    print("--- 캡션 시작 ---")
    print(plan["caption"])
    print("--- 캡션 끝 ---")
    print("전송 단계 (access_token 은 실제 실행 시에만 폼 데이터에 추가):")
    for step in plan["steps"]:
        print(f"  · {step['label']}: {step['endpoint']}")
        payload = json.dumps(step["payload"], ensure_ascii=False, indent=2)
        for line in payload.splitlines():
            print("      " + line)
    if not has_affiliate_links(post):
        print("참고: affiliate_links 에 실제 링크가 없어 제휴 대가성 문구는 캡션에 넣지 않습니다.")
    if post.get("ig_post_id"):
        print(f"참고: 이 항목은 이미 Instagram에 발행됨 (ig_post_id={post.get('ig_post_id')}).")


def missing_env_message(missing: list[str]) -> str:
    return "\n".join(
        [
            "[건너뜀] Instagram 환경변수가 없어 발행을 건너뜁니다. queue/posts.json 은 수정하지 않았습니다.",
            f"  - 없는 값: {', '.join(missing)}",
            "  - GitHub Actions: 저장소 → Settings → Secrets and variables → Actions 에서",
            "    IG_USER_ID, IG_ACCESS_TOKEN 두 개의 Repository secret 을 등록하세요.",
            "  - 로컬 확인: python3 scripts/publish_instagram.py --dry-run",
            "  - 자세한 설정 방법은 README.md 를 참고하세요.",
        ]
    )


def wait_for_container(api_base: str, container_id: str, token: str, attempts: int, interval: int) -> str:
    """이미지/캐러셀 컨테이너가 FINISHED 상태가 될 때까지 상태를 확인한다."""
    last_status = ""
    for attempt in range(max(1, attempts)):
        response = api_get(
            f"{api_base}/{container_id}",
            {"fields": "status_code", "access_token": token},
        )
        last_status = str(response.get("status_code") or "")
        if last_status == "FINISHED":
            return last_status
        if last_status in ("ERROR", "EXPIRED"):
            raise ApiError(f"컨테이너 {container_id} 상태가 {last_status} 입니다")
        if attempt < attempts - 1:
            time.sleep(max(0, interval))
    raise ApiError(f"컨테이너 {container_id} 준비 시간 초과 (마지막 상태: {last_status or '알 수 없음'})")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="queue/posts.json 의 공개 게시물을 Instagram Graph API로 발행합니다 (단일/캐러셀)."
    )
    parser.add_argument("--dry-run", action="store_true", help="실제 API 호출과 posts.json 수정 없이 payload·캡션 미리보기")
    parser.add_argument("--id", dest="post_id", default=None, help="특정 게시물 id 를 대상으로 지정")
    parser.add_argument("--force", action="store_true", help="--id 로 지정한 이미 발행된 글도 다시 발행 시도")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument(
        "--api-base",
        default=os.environ.get("IG_API_BASE", DEFAULT_API_BASE),
        help=f"Instagram Graph API 기본 주소 (기본: {DEFAULT_API_BASE})",
    )
    args = parser.parse_args()

    queue_path = Path(args.queue)
    data, posts = load_queue(queue_path)
    api_base = args.api_base.rstrip("/")
    base_url = os.environ.get("SITE_URL", "").strip() or SITE_URL

    target = select_target(posts, args.post_id)
    if target is None:
        if args.post_id:
            print(f"[오류] id='{args.post_id}' 인 게시물을 queue/posts.json 에서 찾지 못했습니다.", file=sys.stderr)
            return 1
        print("[건너뜀] Instagram에 발행할 새 공개 게시물이 없습니다. (공개 글 없음 또는 모두 발행됨)")
        print("queue/posts.json 의 내용은 바꾸지 않았습니다.")
        return 0

    image_urls = [public_image_url(src, base_url) for src in extract_image_srcs(target)]
    if not image_urls:
        print(f"[건너뜀] 대상 '{target.get('id', '?')}' 에 공개 이미지가 없어 Instagram 발행을 건너뜁니다.")
        print("queue/posts.json 의 내용은 바꾸지 않았습니다.")
        return 0

    user_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()

    if args.dry_run:
        plan = build_plan(target, base_url, user_id or "{IG_USER_ID}", api_base)
        print_dry_run(target, plan)
        return 0

    missing = []
    if not user_id:
        missing.append("IG_USER_ID")
    if not token:
        missing.append("IG_ACCESS_TOKEN")
    if missing:
        print(missing_env_message(missing))
        return 0

    if target.get("ig_post_id") and not args.force:
        print(f"[건너뜀] '{target.get('id', '?')}' 는 이미 Instagram에 발행되었습니다 (ig_post_id={target.get('ig_post_id')}).")
        return 0

    plan = build_plan(target, base_url, user_id, api_base)
    media_url = f"{api_base}/{user_id}/media"
    publish_url = f"{api_base}/{user_id}/media_publish"

    try:
        poll_attempts = max(1, int(os.environ.get("IG_POLL_ATTEMPTS", DEFAULT_POLL_ATTEMPTS)))
    except ValueError:
        poll_attempts = DEFAULT_POLL_ATTEMPTS
    try:
        poll_interval = max(0, int(os.environ.get("IG_POLL_INTERVAL", DEFAULT_POLL_INTERVAL)))
    except ValueError:
        poll_interval = DEFAULT_POLL_INTERVAL

    created_ids: list[str] = []
    try:
        if plan["mode"] == "single":
            container = api_post(media_url, {"image_url": image_urls[0], "caption": plan["caption"], "access_token": token})
            container_id = str(container.get("id") or "").strip()
            if not container_id:
                raise ApiError(f"컨테이너 ID를 받지 못했습니다: {container}")
            created_ids.append(container_id)
            wait_for_container(api_base, container_id, token, poll_attempts, poll_interval)
        else:
            child_ids: list[str] = []
            for image_url in image_urls:
                item = api_post(
                    media_url,
                    {"image_url": image_url, "is_carousel_item": "true", "access_token": token},
                )
                item_id = str(item.get("id") or "").strip()
                if not item_id:
                    raise ApiError(f"캐러셀 아이템 컨테이너 ID를 받지 못했습니다: {item}")
                child_ids.append(item_id)
                created_ids.append(item_id)
            for item_id in child_ids:
                wait_for_container(api_base, item_id, token, poll_attempts, poll_interval)
            carousel = api_post(
                media_url,
                {
                    "media_type": "CAROUSEL",
                    "children": ",".join(child_ids),
                    "caption": plan["caption"],
                    "access_token": token,
                },
            )
            container_id = str(carousel.get("id") or "").strip()
            if not container_id:
                raise ApiError(f"캐러셀 컨테이너 ID를 받지 못했습니다: {carousel}")
            created_ids.append(container_id)
            wait_for_container(api_base, container_id, token, poll_attempts, poll_interval)

        published = api_post(publish_url, {"creation_id": container_id, "access_token": token})
    except ApiError as exc:
        print(f"[오류] Instagram 발행 실패: {sanitize(str(exc), token)}", file=sys.stderr)
        if created_ids:
            print(
                f"컨테이너가 생성됐지만 발행되지 않았을 수 있습니다: {', '.join(created_ids)}. "
                "Instagram 앱에서 게시 여부를 확인한 뒤 다시 실행하세요. queue/posts.json 은 수정하지 않았습니다.",
                file=sys.stderr,
            )
        else:
            print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1
    except NetworkError as exc:
        print(f"[오류] Instagram 요청 중 네트워크 오류: {sanitize(str(exc), token)}", file=sys.stderr)
        if created_ids:
            print(
                f"생성된 컨테이너: {', '.join(created_ids)}. 응답을 받지 못해 실제 게시 여부를 알 수 없습니다. "
                "중복 게시를 막기 위해 queue/posts.json 은 수정하지 않았습니다. Instagram 앱에서 먼저 확인하세요.",
                file=sys.stderr,
            )
        else:
            print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    media_id = str(published.get("id") or "").strip()
    if not media_id:
        print(f"[오류] 발행된 미디어 ID를 받지 못했습니다: {published}", file=sys.stderr)
        print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    published_at = datetime.now(KST).isoformat(timespec="seconds")
    target["ig_post_id"] = media_id
    target["ig_published_at"] = published_at
    target["ig_media_type"] = plan["mode"]
    target["ig_image_count"] = len(image_urls)
    if isinstance(data, dict) and "updated_at" in data:
        data["updated_at"] = datetime.now(KST).date().isoformat()
    save_queue_atomic(queue_path, data)

    print(f"[성공] Instagram 발행 완료: media id={media_id} ({'단일' if plan['mode'] == 'single' else f'캐러셀 {len(image_urls)}장'})")
    print(f"        대상: {target.get('id', '?')} / ig_published_at={published_at}")
    print("        queue/posts.json 을 갱신했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
