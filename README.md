# ai-office-auto — 생활·살림·가전 콘텐츠 자동 파이프라인

무자본 AI 사무실용 저장소입니다. `queue/posts.json` 한 곳에 글을 준비해 두면 매일 아침 정해진 시간에

1. **AI 크로스체크 + 로컬 품질 검수** (`ai_crosscheck.py` → `queue/quality_log.json`)
2. **애드센스·SEO 최적화 다중 페이지 정적 블로그 빌드** (`build_blog.py` → `docs/`, GitHub Pages)
3. **Threads 자동 발행** (`publish_threads.py`, 선택)
4. **Instagram 자동 발행** (`publish_instagram.py`, 단일/캐러셀, 선택)
5. 바뀐 내용(`docs/`, `queue/`) **자동 커밋·푸시**

까지 이어서 처리합니다.

서버비 0원: GitHub Actions(무료 실행기) + GitHub Pages(무료 호스팅) + 각 서비스 공식 API.
모든 스크립트는 **Python 3 표준 라이브러리만** 사용합니다(외부 패키지 설치 불필요).

---

## 아키텍처

```
queue/posts.json  (draft → ready → published)
        │
        ▼
[1] scripts/ai_crosscheck.py ──► 로컬 규칙 검수(항상 실행)
        │                        └─ (선택) Gemini 텍스트 검수 → (선택) Groq 제2/백업 크로스체크 → (선택) OpenRouter(:free) 3차 백업, xAI Grok 제2 검수
        ▼
  queue/quality_log.json  (글별 점수·항목별 통과 여부·개선 제안·외부 검수 결과)
        │
        ▼
[2] scripts/build_blog.py ──► docs/ (GitHub Pages 배포)
        │            ├─ index.html                 홈(카드형 글 목록)
        │            ├─ posts/{post_id}.html       개별 글 (published/ready만, draft는 절대 비공개)
        │            ├─ about.html / privacy.html / contact.html   애드센스 필수 신뢰 페이지
        │            ├─ assets/style.css           공통 반응형 CSS
        │            ├─ sitemap.xml / robots.txt   자동 생성
        │            └─ images/                   글 이미지 (posts 페이지에선 ../images/... 상대 경로)
        │
        ├─► [3] scripts/publish_threads.py   (THREADS_* secrets 있을 때만)  ready 1건 → Threads TEXT 발행
        │
        ├─► [4] scripts/publish_instagram.py (IG_* secrets 있을 때만) 공개 글 1건 → 이미지 1장 단일 / 2장 이상 캐러셀
        │
        ▼
[5] scripts/build_blog.py 재실행 → [6] docs/·queue/ 커밋 & 푸시
```

### 폴더 구조

```
ai-office-auto/
├── queue/
│   ├── posts.json          # 발행 대기열 마스터 (draft → ready → published)
│   ├── quality_log.json    # AI 크로스체크·품질 검수 로그 (자동 생성)
│   └── revenue.csv         # 채널별 수익 기록 장부 (헤더만 있는 빈 템플릿)
├── scripts/
│   ├── ai_crosscheck.py    # 로컬 규칙 + (선택) Gemini/Groq/OpenRouter/Grok 텍스트 크로스체크
│   ├── build_blog.py       # 다중 페이지 블로그 + sitemap/robots/JSON-LD/OG 생성
│   ├── publish_threads.py  # Threads 공식 API 자동 발행
│   └── publish_instagram.py# Instagram Graph API 발행 (단일/캐러셀)
├── docs/                   # GitHub Pages로 배포되는 사이트 (자동 생성 — 직접 수정 X)
├── workflows_template/
│   └── auto-upload.yml     # GitHub Actions 워크플로 템플릿 (아래 ①에서 복사해 붙여넣기)
└── README.md
```

### 스크립트 설명

| 파일 | 설명 |
| --- | --- |
| `queue/posts.json` | 글 1건마다 `threads_text`(500자 이내), `blog_markdown`, `images`(대표 히어로 + 그리드), `products`, `affiliate_links`, `disclosure`, 상태(`draft`/`ready`/`published`)를 가집니다. |
| `scripts/ai_crosscheck.py` | 공개 글을 검수해 `queue/quality_log.json` 에 기록합니다. 외부 API 키가 없거나 `--dry-run` 이어도 **로컬 규칙 검수**(제목·메타 설명·본문 길이, 주제 중복 유사도, 이미지 `alt`·AI 생성 고지, 제휴 링크 ↔ 대가성 문구 일치, Threads 글자 수, 가격 확인 기준일)가 항상 실행됩니다. `GEMINI_API_KEY` 가 있으면 Gemini REST API로 **텍스트/SEO/팩트 검수만** 수행하고(이미지 생성 API는 사용하지 않음), `GROQ_API_KEY` 가 있으면 Groq 무료 API(OpenAI 호환)로 **Gemini가 정상이면 제2 크로스체크**, **Gemini가 429 일일 한도 초과·오류·미설정이면 자동 백업 크로스체크**를 실행합니다. `OPENROUTER_API_KEY` 가 있으면 **3중 무료 크로스체크 체인(`Gemini 3.8 Flash` → `Groq` → `OpenRouter :free`)**의 **3차 백업**으로, Gemini·Groq가 모두 429·타임아웃·오류·미설정일 때 자동 전환해 OpenRouter 무료 모델(`openrouter/free`, 또는 `:free` 모델만 허용 — 유료 모델 호출 금지)로 크로스체크합니다. `XAI_API_KEY` 가 있으면 xAI Grok으로 제2 검수를 합니다. 검수 결과는 발행을 막지 않습니다(종료코드 0). |
| `scripts/build_blog.py` | `posts.json` → `docs/` 다중 페이지 블로그. `published`·`ready` 글만 공개하고 `draft` 는 절대 노출하지 않습니다. 모든 페이지에 canonical·OG·Twitter Card·JSON-LD·`google-site-verification` 메타태그·GA4 `gtag.js` 스니펫을 넣고, `sitemap.xml`·`robots.txt` 를 자동 생성합니다. `NAVER_SITE_VERIFICATION` 상수는 빈 값이면 출력하지 않고 값만 채우면 모든 페이지 `<head>`에 네이버 인증 메타태그가 자동 출력됩니다. 제휴 링크가 있을 때만 제휴 수수료 고지를, 비어 있으면 “제휴 링크·광고 미포함 순수 비교·정보 글”을 표시합니다. |
| `scripts/publish_threads.py` | `ready` 항목 중 맨 앞 1건을 Threads Graph API(`POST /{user_id}/threads` → `threads_publish`)로 발행하고 `status`·`published_at`·`threads_post_id`를 기록합니다. |
| `scripts/publish_instagram.py` | 공개 글 1건을 Instagram Graph API로 발행합니다. 이미지 1장은 단일 포스트, 2장 이상은 캐러셀(`is_carousel_item=true` → `media_type=CAROUSEL` → `media_publish`). 캡션에는 훅·포인트 요약·프로필 링크 안내·해시태그가 들어가고, 제휴 링크가 있을 때만 대가성 문구를 붙입니다. 성공 시 `ig_post_id`·`ig_published_at`·`ig_media_type`을 기록해 중복 발행을 막습니다. |
| `workflows_template/auto-upload.yml` | GitHub Actions 워크플로 템플릿. 매일 09:30(KST) + 수동 실행(`workflow_dispatch`). |

### 생성 페이지

| 페이지 | 내용 |
| --- | --- |
| `docs/index.html` | 상단 메뉴(`홈`·`소개`·`개인정보처리방침`·`문의`), 카드형 글 목록(썸네일 lazy, 첫 카드만 eager, 날짜·제목·2줄 요약·자세히 보기), 푸터(운영 원칙·저작권/출처 고지·공개 글 N개) |
| `docs/posts/{post_id}.html` | 개별 글: 고유 title·description·canonical, `og:type=article`, `twitter:card=summary_large_image`, JSON-LD `BlogPosting`, 히어로 이미지 eager + 그리드 lazy, CLS 방지(width/height + aspect-ratio), AI 생성 연출 고지, 대가성 문구, 하단 “다른 글 보기” |
| `docs/about.html` | 소개 & 편집 기준(공개 가격·리뷰 확인 기준일, AI 연출 이미지 고지, 제휴 링크 표시 원칙) |
| `docs/privacy.html` | 개인정보처리방침(회원 가입 없음·직접 수집 없음, GitHub Pages 접속 로그, Google Analytics 4 방문 통계(쿠키·비식별·개인식별정보 없음), 향후 Google AdSense/제3자 쿠키 광고, 외부 링크, 시행일 2026-12-26) |
| `docs/contact.html` | 문의 안내 — 개인 전화번호·개인 이메일을 노출하지 않고 **GitHub Issues**(`https://github.com/younggye83-cmd/ai-office-auto/issues`) 공개 채널로만 안내 |
| `docs/sitemap.xml` · `docs/robots.txt` | 홈·모든 개별 글·about/privacy/contact + `<lastmod>` 자동 생성 |

### 게시 상태 3단계

| `status` | 의미 | 블로그 노출 | Threads 발행 | Instagram 발행 |
| --- | --- | --- | --- | --- |
| `draft` | 초안. 링크·문구 다듬는 중 | 안 됨 (숨김) | 안 됨 | 안 됨 |
| `ready` | 발행 준비 완료 | 공개됨 (개별 페이지 생성) | 다음 실행 때 **맨 앞 1건** | 발행 대상 (published 우선) |
| `published` | 발행 완료 | 공개됨 | 완료 | 아직 `ig_post_id` 없으면 다음 1건 발행 |

- 자동 실행은 하루 1건 페이스입니다. Threads 는 `ready` 항목 중 **가장 앞(위)에 있는 1건**만 발행합니다.
- Instagram 은 아직 `ig_post_id` 가 없는 공개 글 중 **published 우선·최신 날짜 우선**으로 1건을 발행합니다.
- `draft` 는 공개 저장소의 블로그·사이트맵에도 나오지 않으니, 공개해도 되는 시점에만 `ready` 로 바꾸세요.

---

## Secrets 목록 (모두 선택 — 없으면 해당 단계만 건너뜀)

GitHub 저장소 → **Settings → Secrets and variables → Actions → New repository secret** 에 등록합니다.
Secrets 는 저장소 파일에 저장되지 않고 Actions 실행 때만 주입됩니다. **절대 파일이나 채팅에 적지 마세요.**

| 이름 | 구분 | 용도 |
| --- | --- | --- |
| `GEMINI_API_KEY` | 선택 | Google Gemini REST API 키. **텍스트/SEO/팩트 크로스체크 전용**(이미지 생성/Imagen 미사용). 없으면 로컬 규칙 검수만 실행 |
| `GROQ_API_KEY` | 선택 | Groq 무료 API 키. Gemini가 설정돼 있으면 제2 텍스트 크로스체크, Gemini가 429 일일 한도 초과·오류·미설정이면 자동 백업 크로스체크 |
| `OPENROUTER_API_KEY` | 선택 | OpenRouter 무료 모델(`:free`) 3차 백업 크로스체크 키. Gemini·Groq가 모두 실패·미설정일 때 자동 전환 (`openrouter/free`만 사용 — 유료 모델 호출 금지) |
| `XAI_API_KEY` | 선택 | xAI Grok API 키. 제2 텍스트 크로스체크 |
| `THREADS_USER_ID` | Threads 사용 시 필수 | Threads 사용자 ID (숫자) |
| `THREADS_ACCESS_TOKEN` | Threads 사용 시 필수 | Threads 장기 액세스 토큰 (`threads_basic`, `threads_content_publish`) |
| `IG_USER_ID` | Instagram 사용 시 필수 | Instagram 비즈니스 계정 사용자 ID |
| `IG_ACCESS_TOKEN` | Instagram 사용 시 필수 | Instagram Graph API 장기 액세스 토큰 (`instagram_content_publish` 등) |

선택 환경변수(Repository **variables** 또는 로컬 실행 시 env, 없으면 기본값 사용):

| 이름 | 기본값 | 설명 |
| --- | --- | --- |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini 모델 이름 |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq 모델 이름 |
| `OPENROUTER_MODEL` | `openrouter/free` | OpenRouter 무료 모델 이름 (`openrouter/free` 또는 `:free` 모델만 허용) |
| `XAI_MODEL` | `grok-3-mini` | Grok 모델 이름 |
| `THREADS_PUBLISH_WAIT_SECONDS` | `5` | Threads 컨테이너 생성 후 발행까지 대기 초 |
| `IG_POLL_ATTEMPTS` / `IG_POLL_INTERVAL` | `20` / `3` | Instagram 컨테이너 상태 확인 횟수·간격(초) |

- 키가 하나도 없어도 워크플로는 정상 동작합니다: 로컬 품질 검수 → 블로그 빌드 → 발행 단계 건너뜀 → 커밋.
- 토큰이 없을 때 `publish_instagram.py` 는 **종료코드 0** 으로 “건너뜀” 메시지만 출력하고 `posts.json` 을 바꾸지 않습니다.
  (`publish_threads.py` 는 토큰 없이 직접 실행하면 종료코드 2 — 워크플로가 secrets 확인 후에만 호출합니다.)
- Threads·Instagram 장기 토큰은 만료가 있으니(보통 약 60일) 만료되면 같은 방법으로 값을 바꿔 주세요.
- API 키는 스크립트가 화면·로그·`quality_log.json` 에 출력하지 않습니다.

---

## 딱 1번만 하면 되는 설정 3단계

### ① 워크플로 올리기 — `workflows_template/auto-upload.yml` → `.github/workflows/auto-upload.yml`

1. GitHub 웹에서 이 저장소 → **Add file → Create new file**
2. 파일 이름 칸에 `.github/workflows/auto-upload.yml` 입력
3. [`workflows_template/auto-upload.yml`](workflows_template/auto-upload.yml) 내용 전체를 복사해 붙여넣기
4. **Commit changes… → Commit changes**

> Pickle의 GitHub 연결 권한에는 workflows 파일 쓰기 권한이 없어서, 이 파일만은 웹에서 딱 1번 붙여넣어 주셔야 합니다.

### ② Secrets 등록 — 위 표의 필요한 값만

최소 구성(블로그만 자동 빌드): Secrets 없이도 동작합니다.
Threads/Instagram/AI 검수를 쓰려면 위 표의 해당 Secret 을 등록하세요.

### ③ GitHub Pages 켜기 — `main` / `/docs`

1. 저장소 → **Settings → Pages**
2. **Build and deployment → Source**: `Deploy from a branch`
3. **Branch**: `main` / 폴더 **`/docs`** → **Save**
4. 1~2분 뒤 주소: **https://younggye83-cmd.github.io/ai-office-auto/**

> `docs/` 는 빌드 스크립트가 전부 다시 만들므로 직접 고치지 마세요. 사이트 문구(소개·개인정보처리방침·문의·푸터)는 `scripts/build_blog.py` 에서 수정합니다.

---

## 매일 쓰는 법 (하루 5~10분)

1. `queue/posts.json` 에서 `status` 가 `"draft"` 인 항목을 엽니다.
2. `affiliate_links` 의 `"url": ""` 빈 칸에 **본인이 직접 발급받은** 제휴 링크를 넣습니다. (저장소에는 가짜·미리 만든 제휴 링크가 없습니다.) 링크가 없으면 빈 배열로 두세요 — “제휴 링크·광고 미포함 순수 비교·정보 글”로 표시됩니다.
3. `affiliate_links` 에 링크를 넣었다면 `disclosure` 에 실제 활동 프로그램 이름(예: `쿠팡 파트너스`)과 제휴 수수료 고지 문구를 넣습니다.
4. `threads_text`(500자 이내)·`blog_markdown`·`images`(alt·캡션에 `AI 생성` 고지)·`products` 가 맞는지 확인하고 다듬습니다. (가격·평점·리뷰는 확인 날짜를 꼭 밝히고, 써 보지 않은 사용 후기는 쓰지 않습니다.)
5. `status` 를 `"draft"` → `"ready"` 로 바꾸고 Commit 합니다.
6. 다음 날 09:30(KST) 자동 실행을 기다리거나, **Actions 탭 → `auto-upload` → Run workflow** 로 바로 실행합니다.
   실행 뒤 **Actions → `auto-upload` → 최신 실행 → Artifacts/로그** 와 `queue/quality_log.json` 에서 점수·제안을 확인하세요.

### 수익 기록 (`queue/revenue.csv`)

헤더만 있는 빈 장부입니다. 수익이 확인되면 한 줄씩 추가하세요.

| 열 | 내용 |
| --- | --- |
| `date` | 기록 날짜 (예: `2026-12-27`) |
| `channel` | 유입 채널 (`threads`, `instagram`, `blog` 등) |
| `program` | 제휴 프로그램 이름 |
| `item` | 상품명 |
| `clicks` | 클릭 수 |
| `orders` | 주문 수 |
| `commission_krw` | 수수료(원) |
| `memo` | 메모 |

---

## 로컬에서 미리 확인하기 (선택)

```bash
python3 -m py_compile scripts/build_blog.py scripts/ai_crosscheck.py scripts/publish_instagram.py scripts/publish_threads.py

python3 scripts/ai_crosscheck.py --dry-run   # 로컬 규칙 검수만 (외부 API 호출 없음) → queue/quality_log.json
python3 scripts/ai_crosscheck.py             # 키가 있으면 Gemini/Groq/OpenRouter/Grok 검수까지 실행
GROQ_API_KEY=... python3 scripts/ai_crosscheck.py   # Groq만으로 크로스체크 (Gemini 없으면 백업 역할)
OPENROUTER_API_KEY=... python3 scripts/ai_crosscheck.py   # OpenRouter 무료 모델만으로 3차 백업 크로스체크
python3 scripts/build_blog.py                # docs/ 다시 생성

python3 scripts/publish_threads.py --dry-run   # ready 1건 Threads 미리보기 (API 호출 없음)
python3 scripts/publish_instagram.py --dry-run # 공개 1건 Instagram 미리보기 (단일/캐러셀·캡션·payload)
python3 scripts/publish_threads.py             # 토큰 없이 실행하면 안내만 출력 (posts.json 수정 없음)
python3 scripts/publish_instagram.py           # 토큰 없이 실행하면 "건너뜀" 출력 후 종료코드 0
```

- `python3 scripts/publish_threads.py --dry-run --id 2026-12-26-01` 처럼 특정 글을 지정해 미리볼 수 있습니다.
- Instagram 발행 이미지 URL 은 `https://younggye83-cmd.github.io/ai-office-auto/{img.src}` 형식으로 조합되므로, 이미지가 Pages 에 먼저 배포돼 있어야 실제 발행이 성공합니다. (빌드 → Pages 배포까지 보통 1~2분)

---

## 안전 수칙 · 참고

- **비밀값 금지**: `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `XAI_API_KEY`, `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN`, `IG_USER_ID`, `IG_ACCESS_TOKEN` 같은 값은 이 저장소 파일에 절대 적지 않습니다. GitHub Secrets로만 넣으세요. (GA4 측정 ID `G-...`와 `NAVER_SITE_VERIFICATION` 값은 공개 HTML에 들어가는 인증·측정용 식별자로 비밀값이 아니며 `build_blog.py` 상수로 관리합니다.)
- **공개 저장소**: 이 저장소는 Public이며 `docs/` 가 공개됩니다. 개인 전화번호·개인 이메일·비공개 메모를 넣지 마세요. `contact.html` 도 GitHub Issues 공개 채널만 안내합니다. `draft` 글은 블로그에 노출되지 않습니다.
- **대가성 문구 분리**: `affiliate_links` 에 실제 `http(s)` 링크가 있을 때만 제휴 수수료 고지를 표시하고, 비어 있으면 “제휴 링크·광고 미포함 순수 비교·정보 글”로 표시합니다. 제휴 링크에는 `rel="sponsored nofollow"` 가 자동으로 붙습니다.
- **AI 연출 이미지**: 이미지 캡션에 `AI 생성` 문구가 없으면 빌드가 “※ 이해를 돕기 위한 AI 생성 연출 이미지”를 자동으로 붙입니다.
- **Google 소유권 확인**: `google-site-verification` 메타태그는 `build_blog.py` 상수로 관리되며 모든 페이지 `<head>` 에 출력됩니다. 값을 바꾸지 마세요.
- **검색엔진**: `docs/robots.txt` 와 `docs/sitemap.xml` 은 빌드가 항상 다시 생성합니다. 수정은 스크립트에서 하세요.
- **방문 통계·네이버 인증 슬롯**: `build_blog.py` 의 `GA4_MEASUREMENT_ID`(G-…, Google Analytics 4 측정 ID)가 채워져 있으면 모든 페이지 `<head>`에 표준 `gtag.js` 스니펫이 출력됩니다. `NAVER_SITE_VERIFICATION` 은 빈 값이면 태그를 출력하지 않고 값만 채우면 모든 페이지 `<head>`에 `<meta name="naver-site-verification">` 이 자동 출력됩니다. Bing은 구글 서치 콘솔 가져오기로 연동합니다.
- **크론 시각**: GitHub Actions 크론은 UTC 기준이라 실제 시작은 몇 분 늦어질 수 있습니다.
- **실패 시**: Threads/Instagram API 호출이 실패하면 워크플로가 실패로 표시되고 `queue/posts.json` 은 바뀌지 않습니다. 이때는 Actions 로그를 확인하세요.
  - 발행 요청의 응답을 받지 못한 경우(네트워크 오류), 중복 게시를 막기 위해 `posts.json` 을 수정하지 않습니다. **해당 앱에서 게시 여부를 먼저 확인**하세요.
  - AI 검수 API(키 만료·할당량 초과 등)가 실패해도 로컬 검수 결과와 함께 `quality_log.json` 에 오류 상태만 기록하고 워크플로는 계속 진행됩니다.
- **Threads 텍스트 제한**: 500자(이모지는 UTF-8 바이트 수로 계산). 초과하면 스크립트가 발행 전에 멈춥니다.
- **Instagram 캡션 제한**: 2,200자(스크립트가 맞춤). 이미지 1장은 단일 포스트, 2~10장은 캐러셀.
