# ai-office-auto — 생활·살림·가전 제휴 콘텐츠 자동 업로드

무자본 AI 사무실용 저장소입니다. 매일 아침 정해진 시간에

1. `queue/posts.json` 의 `ready` 항목을 **Threads 공식 API**로 자동 발행하고,
2. 발행된 글을 **정적 웹블로그**(`docs/index.html`, GitHub Pages)로 다시 만들고,
3. 바뀐 내용(`docs/`, `queue/`)을 **자동으로 커밋·푸시**합니다.

서버비 0원: GitHub Actions(무료 실행기) + GitHub Pages(무료 호스팅) + Threads 공식 API.

---

## 폴더 구조

```
ai-office-auto/
├── queue/
│   ├── posts.json          # 발행 대기열 마스터 파일 (draft → ready → published)
│   └── revenue.csv         # 채널별 수익 기록 장부 (헤더만 있는 빈 템플릿)
├── scripts/
│   ├── publish_threads.py  # Threads 공식 API 자동 발행 (표준 라이브러리만 사용)
│   └── build_blog.py       # queue/posts.json → docs/index.html 정적 블로그 생성
├── docs/
│   ├── index.html          # GitHub Pages로 배포되는 블로그 페이지 (자동 생성 — 직접 수정 X)
│   └── .nojekyll           # GitHub Pages의 Jekyll 처리 비활성화용 빈 파일
├── workflows_template/
│   └── auto-upload.yml     # GitHub Actions 워크플로 템플릿 (아래 ①에서 복사해 붙여넣기)
└── README.md
```

### 파일 설명

| 파일 | 설명 |
| --- | --- |
| `queue/posts.json` | 발행 대기열 마스터. 글 1건마다 `threads_text`(500자 이내), `blog_markdown`, `affiliate_links`(제휴 링크 자리), `disclosure`(대가성 문구), 상태(`draft`/`ready`/`published`)를 가집니다. |
| `queue/revenue.csv` | 수익 장부. 헤더 `date,channel,program,item,clicks,orders,commission_krw,memo` 만 있는 빈 템플릿입니다. |
| `scripts/publish_threads.py` | `posts.json` 의 첫 번째 `ready` 항목을 Threads Graph API(`POST /{user_id}/threads` → `POST /{user_id}/threads_publish`)로 발행하고 `status`·`published_at`·`threads_post_id`를 기록합니다. `--dry-run` 지원. |
| `scripts/build_blog.py` | `posts.json` 을 읽어 `docs/index.html` 을 만듭니다. `published`·`ready` 글만 공개하고, `draft` 는 절대 노출하지 않습니다. 제휴 대가성 문구를 항상 표시합니다. |
| `workflows_template/auto-upload.yml` | GitHub Actions 워크플로 템플릿. 매일 09:30(KST) + 수동 실행(`workflow_dispatch`). |

### 게시 상태 3단계

| `status` | 의미 | 블로그 노출 | Threads 발행 |
| --- | --- | --- | --- |
| `draft` | 초안. 링크·문구 다듬는 중 | 안 됨 (숨김) | 안 됨 |
| `ready` | 발행 준비 완료 | 공개됨 (공개 예정) | 다음 실행 때 **맨 앞 1건** 자동 발행 |
| `published` | 발행 완료 | 공개됨 | 완료 (`published_at`, `threads_post_id` 자동 기록) |

- 자동 실행은 하루 1건 페이스입니다. `ready` 항목 중 **가장 앞(위)에 있는 1건**만 발행합니다.
- `draft` 는 공개 저장소의 블로그에도 나오지 않으니, 공개해도 되는 시점에만 `ready` 로 바꾸세요.

### 현재 대기열 (1일차 샘플)

- `2026-12-26-01` · `status: "draft"` · **한파 대비 미니 온풍기 vs 탄소매트 비교**
  - 참고 상품(2026-12-21 공개 관측가 기준 — 구매 전 실제 가격을 다시 확인하세요)
    - 시프이컴 PTC 미니 온풍기 CIF-FH04W — 관측가 17,000원, 평점 4.5, 리뷰 1,751
    - 한일의료기 탄소열선 전기요 HL-D205(25) — 관측가 28,900원, 평점 4.5, 리뷰 9,999+
  - `affiliate_links[].url` 은 비어 있습니다. 본인이 직접 발급받은 제휴 링크를 넣어 주세요.

---

## 딱 1번만 하면 되는 설정 3단계

### ① 워크플로 올리기 — `workflows_template/auto-upload.yml` → `.github/workflows/auto-upload.yml`

1. GitHub 웹에서 이 저장소 → **Add file → Create new file**
2. 파일 이름 칸에 `.github/workflows/auto-upload.yml` 입력
3. [`workflows_template/auto-upload.yml`](workflows_template/auto-upload.yml) 내용 전체를 복사해 붙여넣기
4. **Commit changes… → Commit changes**

> Pickle의 GitHub 연결 권한에는 workflows 파일 쓰기 권한이 없어서, 이 파일만은 웹에서 딱 1번 붙여넣어 주셔야 합니다.

### ② Secrets 등록 — `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN`

1. 저장소 → **Settings → Secrets and variables → Actions → New repository secret**
2. `THREADS_USER_ID` — Threads 사용자 ID (숫자)
3. `THREADS_ACCESS_TOKEN` — Threads 장기 액세스 토큰 (`threads_basic`, `threads_content_publish` 권한)
4. (선택) `THREADS_PUBLISH_WAIT_SECONDS` — 컨테이너 생성 후 발행까지 대기 초 (기본 5초)

- Secrets는 저장소 파일에 저장되지 않고 Actions 실행 때만 주입됩니다. **절대 파일이나 채팅에 적지 마세요.**
- Threads 장기 토큰은 만료가 있습니다(보통 약 60일). 만료되면 같은 방법으로 새 토큰으로 값을 바꿔 주세요.

### ③ GitHub Pages 켜기 — `main` / `/docs`

1. 저장소 → **Settings → Pages**
2. **Build and deployment → Source**: `Deploy from a branch`
3. **Branch**: `main` / 폴더 **`/docs`** → **Save**
4. 1~2분 뒤 주소: **https://younggye83-cmd.github.io/ai-office-auto/**

> Pages를 켠 직후에는 공개 글이 아직 없어서 "아직 공개된 글이 없어요" 안내 화면이 보입니다. 첫 글이 `ready` 또는 `published` 가 되면 목록이 나타납니다.

---

## 매일 쓰는 법 (하루 5~10분)

1. `queue/posts.json` 에서 `status` 가 `"draft"` 인 항목을 엽니다.
2. `affiliate_links` 의 `"url": ""` 빈 칸에 **본인이 직접 발급받은** 제휴 링크를 넣습니다. (저장소에는 가짜·미리 만든 제휴 링크가 없습니다.)
3. `disclosure` 의 `○○ 파트너스` 를 실제 활동 프로그램 이름(예: `쿠팡 파트너스`)으로 바꿉니다.
4. `threads_text`(500자 이내)·`blog_markdown`·`products` 가 맞는지 확인하고 다듬습니다. (가격·평점·리뷰는 확인 날짜를 꼭 밝히고, 써 보지 않은 사용 후기는 쓰지 않습니다.)
5. `status` 를 `"draft"` → `"ready"` 로 바꾸고 Commit 합니다.
6. 다음 날 09:30(KST) 자동 실행을 기다리거나, **Actions 탭 → `auto-upload` → Run workflow** 로 바로 실행합니다.

### 수익 기록 (`queue/revenue.csv`)

헤더만 있는 빈 장부입니다. 수익이 확인되면 한 줄씩 추가하세요.

| 열 | 내용 |
| --- | --- |
| `date` | 기록 날짜 (예: `2026-12-27`) |
| `channel` | 유입 채널 (`threads`, `blog` 등) |
| `program` | 제휴 프로그램 이름 |
| `item` | 상품명 |
| `clicks` | 클릭 수 |
| `orders` | 주문 수 |
| `commission_krw` | 수수료(원) |
| `memo` | 메모 |

---

## 로컬에서 미리 확인하기 (선택)

```bash
python3 -m py_compile scripts/publish_threads.py scripts/build_blog.py
python3 scripts/publish_threads.py --dry-run                      # ready 항목 미리보기 (API 호출 없음)
python3 scripts/publish_threads.py --dry-run --id 2026-12-26-01   # 특정 초안 미리보기
python3 scripts/build_blog.py                                     # docs/index.html 다시 생성
```

- 토큰 없이 `python3 scripts/publish_threads.py` 를 실행하면, 발행하지 않고 안내만 출력한 뒤 종료합니다(`posts.json` 수정 없음).
- `ready` 항목이 없으면 "발행 대기(ready) 항목이 없습니다"만 출력하고 정상 종료(0)합니다.

---

## 안전 수칙 · 참고

- **비밀값 금지**: `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN` 같은 값은 이 저장소 파일에 절대 적지 않습니다. GitHub Secrets로만 넣으세요.
- **공개 저장소**: 이 저장소는 Public이며 `docs/` 가 공개됩니다. 개인정보·비밀값·비공개 메모를 넣지 마세요. `draft` 글은 블로그에 노출되지 않습니다.
- **대가성 문구**: 모든 글에 `disclosure` 문구가 블로그에 자동 표시되고, Threads 본문에도 `threads_text` 안에 들어 있습니다. 문구를 지우지 마세요.
- **제휴 링크**: 블로그의 제휴 링크에는 `rel="sponsored nofollow"` 가 자동으로 붙습니다.
- **크론 시각**: GitHub Actions 크론은 UTC 기준이라 실제 시작은 몇 분 늦어질 수 있습니다.
- **실패 시**: Threads API 호출이 실패하면 워크플로가 실패로 표시되고 `queue/posts.json` 은 바뀌지 않습니다. 이때는 Actions 로그를 확인하세요.
  - 발행 요청의 응답을 받지 못한 경우(네트워크 오류), 중복 게시를 막기 위해 `posts.json` 을 수정하지 않습니다. **Threads 앱에서 게시 여부를 먼저 확인**하세요.
- **Threads 텍스트 제한**: 500자(이모지는 UTF-8 바이트 수로 계산). 초과하면 스크립트가 발행 전에 멈춥니다.
