#!/usr/bin/env python3
"""queue/posts.json 의 첫 번째 "ready" 항목을 Threads 공식 Graph API로 발행한다.

- Python 3 표준 라이브러리만 사용합니다.
- 필요한 환경변수
    THREADS_USER_ID       Threads 사용자 ID (숫자)
    THREADS_ACCESS_TOKEN  Threads 장기 액세스 토큰 (threads_basic, threads_content_publish 권한)
- 토큰이 없으면 queue/posts.json 을 수정하지 않고 안내 후 종료합니다. (종료코드 2)
- --dry-run 을 주면 실제 API 호출과 파일 수정 없이 대상 항목과 전송 본문만 출력합니다.

사용 예)
    python3 scripts/publish_threads.py --dry-run
    python3 scripts/publish_threads.py --dry-run --id 2026-12-26-01
    THREADS_USER_ID=... THREADS_ACCESS_TOKEN=... python3 scripts/publish_threads.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = ROOT / "queue" / "posts.json"
DEFAULT_API_BASE = "https://graph.threads.net/v1.0"
THREADS_TEXT_LIMIT = 500  # Threads 텍스트 글 최대 500자 (이모지는 UTF-8 바이트 수로 계산)
# 컨테이너 생성 후 발행까지 잠깐 기다립니다. (Meta 문서: 발행 전 잠시 대기 권장)
DEFAULT_PUBLISH_WAIT_SECONDS = 5
KST = timezone(timedelta(hours=9), "KST")


class ApiError(Exception):
    """Threads API가 오류 응답을 돌려준 경우."""


class NetworkError(Exception):
    """요청 자체가 실패했거나 응답을 받지 못한 경우."""


def load_queue(path: Path) -> tuple[object, list[dict]]:
    """posts.json 을 읽어 (원본 구조, 게시물 리스트)를 돌려준다."""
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
    """queue/posts.json 을 임시 파일에 쓴 뒤 원자적으로 교체한다."""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def threads_text_length(text: str) -> int:
    """Threads 500자 제한 기준 길이. 이모지(주로 U+10000 이상)는 UTF-8 바이트 수로 센다."""
    total = 0
    for ch in text:
        if ord(ch) >= 0x10000:
            total += len(ch.encode("utf-8"))
        else:
            total += 1
    return total


def sanitize(message: str, token: str) -> str:
    """오류 메시지에 토큰이 섞여 나오지 않도록 가린다."""
    if token:
        message = message.replace(token, "***")
    return message


def post_form(url: str, fields: dict[str, str], timeout: int = 30) -> dict:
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


def status_summary(posts: list[dict]) -> str:
    counts: dict[str, int] = {}
    for post in posts:
        status = str(post.get("status", "unknown"))
        counts[status] = counts.get(status, 0) + 1
    if not counts:
        return "대기열이 비어 있습니다."
    return ", ".join(f"{k}: {v}건" for k, v in counts.items())


def find_target(posts: list[dict], post_id: str | None) -> dict | None:
    if post_id:
        for post in posts:
            if str(post.get("id")) == post_id:
                return post
        return None
    for post in posts:
        if post.get("status") == "ready":
            return post
    return None


def print_dry_run(
    target: dict,
    text: str,
    length: int,
    api_base: str,
    user_id: str,
) -> None:
    post_id = target.get("id", "(id 없음)")
    status = target.get("status", "(status 없음)")
    print("[dry-run] 실제 Threads API 호출과 queue/posts.json 수정은 하지 않습니다.")
    print(f"대상 항목: {post_id} (status={status})")
    print(f"주제: {target.get('topic', '')}")
    print(f"글자 수: {length} / {THREADS_TEXT_LIMIT}")
    print()
    print("--- 전송할 Threads 본문 시작 ---")
    print(text)
    print("--- 전송할 Threads 본문 끝 ---")
    print()
    print(f"1단계: POST {api_base}/{user_id}/threads  (media_type=TEXT)")
    print(f"2단계: POST {api_base}/{user_id}/threads_publish  (creation_id=생성된 컨테이너 ID)")

    links = target.get("affiliate_links") or []
    empty_links = [str(link.get("label", "")) for link in links if isinstance(link, dict) and not str(link.get("url", "")).strip()]
    if empty_links:
        print(f"참고: 비어 있는 제휴 링크 자리 {len(empty_links)}개 — {', '.join(empty_links)}")
    if status == "draft":
        print("참고: 이 항목은 아직 draft 입니다. 발행하려면 queue/posts.json 에서 status 를 \"ready\" 로 바꾸세요.")


def missing_env_message(missing: list[str]) -> str:
    lines = [
        "[오류] Threads 환경변수가 없어 발행을 건너뜁니다. queue/posts.json 은 수정하지 않았습니다.",
        f"  - 없는 값: {', '.join(missing)}",
        "  - GitHub Actions: 저장소 → Settings → Secrets and variables → Actions 에서",
        "    THREADS_USER_ID, THREADS_ACCESS_TOKEN 두 개의 Repository secret 을 등록하세요.",
        "  - 로컬 확인: python3 scripts/publish_threads.py --dry-run",
        "  - 자세한 설정 방법은 README.md 를 참고하세요.",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="queue/posts.json 의 첫 번째 ready 항목을 Threads 공식 API로 발행합니다."
    )
    parser.add_argument("--dry-run", action="store_true", help="실제 API 호출 없이 대상 항목과 전송 본문만 출력")
    parser.add_argument("--id", dest="post_id", default=None, help="특정 게시물 id 를 대상으로 지정 (미리보기용)")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="posts.json 경로 (기본: queue/posts.json)")
    parser.add_argument(
        "--api-base",
        default=os.environ.get("THREADS_API_BASE", DEFAULT_API_BASE),
        help=f"Threads Graph API 기본 주소 (기본: {DEFAULT_API_BASE})",
    )
    args = parser.parse_args()

    queue_path = Path(args.queue)
    data, posts = load_queue(queue_path)
    api_base = args.api_base.rstrip("/")

    target = find_target(posts, args.post_id)

    if target is None:
        if args.post_id:
            print(f"[오류] id='{args.post_id}' 인 게시물을 queue/posts.json 에서 찾지 못했습니다.", file=sys.stderr)
            return 1
        print("발행 대기(ready) 항목이 없습니다. queue/posts.json 의 내용은 바꾸지 않았습니다.")
        print(f"현재 대기열 상태: {status_summary(posts)}")
        return 0

    text = str(target.get("threads_text") or "").strip()
    if not text:
        print(
            f"[오류] 대상 항목 '{target.get('id', '?')}' 의 threads_text 가 비어 있습니다. queue/posts.json 은 수정하지 않았습니다.",
            file=sys.stderr,
        )
        return 1

    length = threads_text_length(text)
    if length > THREADS_TEXT_LIMIT:
        print(
            f"[오류] threads_text 가 Threads 제한({THREADS_TEXT_LIMIT}자)을 넘습니다: 현재 {length}자. "
            f"'{target.get('id', '?')}' 의 글을 줄인 뒤 다시 실행하세요. queue/posts.json 은 수정하지 않았습니다.",
            file=sys.stderr,
        )
        return 1

    user_id = os.environ.get("THREADS_USER_ID", "").strip()
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()

    if args.dry_run:
        print_dry_run(target, text, length, api_base, user_id or "{THREADS_USER_ID}")
        return 0

    missing = []
    if not user_id:
        missing.append("THREADS_USER_ID")
    if not token:
        missing.append("THREADS_ACCESS_TOKEN")
    if missing:
        print(missing_env_message(missing), file=sys.stderr)
        return 2

    if target.get("status") != "ready":
        print(
            f"[중단] status 가 'ready' 인 항목만 발행할 수 있습니다. "
            f"대상 '{target.get('id', '?')}' 의 현재 status 는 '{target.get('status')}' 입니다. "
            "queue/posts.json 은 수정하지 않았습니다.",
            file=sys.stderr,
        )
        return 1

    # 1단계: 텍스트 컨테이너 생성
    try:
        container = post_form(
            f"{api_base}/{user_id}/threads",
            {"media_type": "TEXT", "text": text, "access_token": token},
        )
    except ApiError as exc:
        print(f"[오류] Threads 컨테이너 생성 실패: {sanitize(str(exc), token)}", file=sys.stderr)
        print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1
    except NetworkError as exc:
        print(f"[오류] Threads 컨테이너 생성 중 네트워크 오류: {sanitize(str(exc), token)}", file=sys.stderr)
        print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    creation_id = str(container.get("id") or "").strip()
    if not creation_id:
        print(f"[오류] 컨테이너 ID를 받지 못했습니다: {container}", file=sys.stderr)
        print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    try:
        wait_seconds = max(0, int(os.environ.get("THREADS_PUBLISH_WAIT_SECONDS", DEFAULT_PUBLISH_WAIT_SECONDS)))
    except ValueError:
        wait_seconds = DEFAULT_PUBLISH_WAIT_SECONDS
    if wait_seconds:
        time.sleep(wait_seconds)

    # 2단계: 발행
    try:
        published = post_form(
            f"{api_base}/{user_id}/threads_publish",
            {"creation_id": creation_id, "access_token": token},
        )
    except ApiError as exc:
        print(f"[오류] Threads 발행 실패: {sanitize(str(exc), token)}", file=sys.stderr)
        print(
            "컨테이너는 만들어졌지만 발행되지 않았을 수 있습니다. queue/posts.json 은 수정하지 않았습니다. "
            "Threads 앱에서 게시 여부를 확인한 뒤 다시 실행하세요.",
            file=sys.stderr,
        )
        return 1
    except NetworkError as exc:
        print(f"[오류] Threads 발행 중 네트워크 오류: {sanitize(str(exc), token)}", file=sys.stderr)
        print(
            "발행 요청의 응답을 받지 못해 실제 게시 여부를 알 수 없습니다. "
            "중복 게시를 막기 위해 queue/posts.json 은 수정하지 않았습니다. "
            "Threads 앱에서 먼저 게시 여부를 확인하세요.",
            file=sys.stderr,
        )
        return 1

    post_id = str(published.get("id") or "").strip()
    if not post_id:
        print(f"[오류] 발행된 게시물 ID를 받지 못했습니다: {published}", file=sys.stderr)
        print("queue/posts.json 은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    # 성공: posts.json 갱신
    published_at = datetime.now(KST).isoformat(timespec="seconds")
    target["status"] = "published"
    target["published_at"] = published_at
    target["threads_post_id"] = post_id
    if isinstance(data, dict) and "updated_at" in data:
        data["updated_at"] = datetime.now(KST).date().isoformat()
    save_queue_atomic(queue_path, data)

    print(f"[성공] Threads 발행 완료: post id={post_id}")
    print(f"        대상: {target.get('id', '?')} / status → published / published_at={published_at}")
    print("        queue/posts.json 을 갱신했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
