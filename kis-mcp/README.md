# kis-mcp — 종목별 수급 MCP 서버

한국투자증권(KIS) OpenAPI 를 MCP 로 감싼 **조회 전용** 서버다.
claude.ai 커스텀 커넥터로 붙여 종목별 투자자 수급과 월봉 10일선을 가져온다.

## 왜 원격 배포인가

Claude Code 원격 세션은 egress 정책이 화이트리스트라 **로컬 MCP 서버가 KIS 에 닿지 못한다**
(`openapi.koreainvestment.com` 403). 커넥터는 Anthropic MCP 프록시를 경유하므로 이 제약을
받지 않는다. 그래서 공개 HTTPS 로 띄우고 커넥터로 붙이는 구조가 유일한 경로다.

## 도구

| 도구 | 내용 | KIS tr_id |
|---|---|---|
| `get_investor_flow` | 종목별 투자자 순매수 (개인·외국인·기관) | `FHKST01010900` |
| `get_investor_flow_daily` | 종목별 투자자매매동향 (일별) | `FHPTJ04160001` |
| `get_monthly_candles` | 월봉 + **10개월 이동평균·이격·10MA 위/아래 판정** | `FHKST03010100` |
| `health` | 자격증명 설정 여부 확인 (KIS 호출 안 함) | — |

`get_monthly_candles` 가 유니버스 필터를 직접 해결한다. 진행 중인 이번 달은 평균에서 빼고
완결 10개월로만 계산하며, 표본이 모자라면 값을 만들지 않고 사유를 돌려준다.

## 안전 설계

- **주문 엔드포인트가 없다.** `client.py` 의 `ENDPOINTS` 화이트리스트에 조회 3개만 있고,
  목록 밖 호출은 거부한다. 테스트가 이를 강제한다. 공개 URL 뒤에서 주문 권한을 들고 있으면
  URL 유출이 곧 계좌 사고다 — **주문 도구를 추가하지 말 것.**
- **능력 URL.** `MCP_PATH_TOKEN` 을 경로에 끼워 `/<토큰>/mcp` 로 연다.
  없으면 `/mcp` 로 열리며 경고를 찍는다. 배포 시 반드시 설정한다.
- **자격증명은 환경변수로만.** 저장소에 키가 들어가지 않는다.
- **토큰 캐시.** KIS 는 접근토큰 발급을 분당 1회로 제한한다. 캐시가 깨지면 즉시 장애가 나므로
  테스트로 고정했다.

---

## 배포 (Railway 기준)

### 1. Railway 프로젝트 생성

1. https://railway.app 접속 → **`New Project`**
2. **`Deploy from GitHub repo`** 선택
3. **`zipsinstyle/equalizerstudio`** 선택

### 2. 루트 디렉터리 지정 ⚠️ 빠뜨리기 쉬움

1. 생성된 서비스 클릭 → **`Settings`** 탭
2. **`Root Directory`** 를 **`kis-mcp`** 로 입력
3. 저장

이걸 안 하면 저장소 루트의 `equalizer` 패키지를 빌드하려다 실패한다.

### 3. 경로 토큰 만들기

로컬 터미널에서:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

출력값을 복사한다. **이 값이 URL 의 일부가 되므로 아무에게도 공유하지 않는다.**

### 4. 환경변수 설정

**`Variables`** 탭에서 넷을 추가한다.

| 변수 | 값 |
|---|---|
| `KIS_APP_KEY` | KIS Developers 에서 발급받은 App Key |
| `KIS_APP_SECRET` | 같은 곳의 App Secret |
| `MCP_PATH_TOKEN` | 3번에서 만든 값 |
| `KIS_ENV` | `real` (모의투자로 먼저 시험하려면 `demo`) |

> App Key 는 https://apiportal.koreainvestment.com 에서 발급한다.
> 실전과 모의는 키가 별도다. **처음에는 `demo` 로 붙여 동작을 확인하고 `real` 로 바꾸는 것을 권한다.**

### 5. 도메인 생성

1. **`Settings`** → **`Networking`** → **`Generate Domain`**
2. `https://<서비스명>.up.railway.app` 형태의 주소가 나온다

### 6. Serverless 끄기 ⚠️

**`Settings`** → **`Serverless`**(App Sleeping) 를 **비활성**으로 둔다.
잠들어 있으면 콜드 스타트 중에 커넥터 연결이 실패한다.

### 7. 배포 확인

```bash
curl -sS -X POST https://<서비스명>.up.railway.app/<토큰>/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}'
```

`"serverInfo":{"name":"kis-flow"...}` 가 나오면 성공이다.
토큰 없는 `/mcp` 는 404 여야 한다 — 404 가 아니면 `MCP_PATH_TOKEN` 이 안 걸린 것이다.

### 8. claude.ai 커넥터로 붙이기

1. https://claude.ai/settings/connectors
2. 우측 상단 **`추가`** → **`커스텀 커넥터 추가`**
3. URL 에 **`https://<서비스명>.up.railway.app/<토큰>/mcp`** 붙여넣기
4. **`추가`**
5. 대화창 왼쪽 아래 **`+`** → **`커넥터`** → 방금 추가한 것 **토글 켜기**

---

## 로컬 개발

```bash
uv sync --extra dev
uv run pytest                    # 31 passed — 네트워크 없이 돈다

MCP_PATH_TOKEN=dev KIS_APP_KEY=... KIS_APP_SECRET=... PORT=8931 uv run kis-mcp
```

## 알려진 제약

- **당일 수급은 장 종료 후에 채워진다.** 장중 호출은 전일치가 나올 수 있다.
- KIS 기간별시세는 한 번에 **최대 100건**이다. `get_monthly_candles` 가 12~100개월로 묶는다.
- KIS 는 실패도 HTTP 200 으로 주고 `rt_cd` 에 결과를 싣는다. 클라이언트가 이를 검사한다.
- `mcp` 는 **1.x 에 고정**했다. 2.x 에서 `FastMCP` 가 `MCPServer` 로 개명돼 import 가 깨진다.
