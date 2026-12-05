# 코스피 · 나스닥 · 코인 데이터 MCP 조사

> 조사일: 2026-09-01
> 목적: KOSPI(국내주식), NASDAQ(미국주식), 암호화폐 시세/기초데이터를 MCP로 연결하기 위한 후보 정리 및 조합 추천

---

## 1. 결론 요약

**세 시장을 한 방에 커버하는 단일 MCP는 사실상 없다.** 국내 주식이 병목이다.
- 글로벌 상용 데이터 벤더(FMP, Alpha Vantage, Polygon, Twelve Data)는 미국·코인은 강하지만 **KRX 데이터는 상위 유료 플랜에서만** 열리거나 커버리지가 얕다.
- 국내 주식은 **KRX/DART 공공 API 기반 국산 MCP**를 별도로 붙이는 게 정석이다.

따라서 권장 구성은 **"국내 1 + 해외 1 + 코인 1"의 3-서버 조합**이다.

### 추천 조합 (용도별)

| 용도 | 코스피 | 나스닥 | 코인 |
|---|---|---|---|
| **A. 빠른 프로토타입** (권장) | `pykrx-mcp` (**KRX 사이트 계정** 필요) | `yahoo-finance-mcp` (키 불필요) | CoinGecko 공식 원격 MCP (키 불필요) |
| **B. 안정성/상용 지향** | `openkrx-mcp` (KRX Open API 키) + `korea-stock-mcp` (DART) | Alpha Vantage 공식 원격 MCP 또는 Polygon | CoinGecko Pro + Binance 공식 MCP |
| **C. 실매매까지** | 한국투자증권 공식 MCP (OAuth) | 한국투자증권 해외주식 / Alpaca | Binance 공식 MCP (서브계정 권한 분리) |

> 조합 A는 발급 절차가 있는 API 키가 필요 없다(pykrx는 KRX 웹사이트 무료 회원가입 계정만 있으면 된다). 프로토타입은 A로 시작하고, 데이터 신뢰성·SLA가 필요해지는 시점에 B로 갈아타는 경로를 권한다.

---

## 2. 이 세션에서 직접 검증한 내용

현재 워크스페이스에 **FMP 커넥터가 이미 연결**돼 있어 실제 호출로 커버리지를 확인했다.

| 호출 | 결과 |
|---|---|
| `indexes/index-quote-short ^IXIC` (나스닥 지수) | ✅ 정상 — `price: 26047.19` |
| `crypto/cryptocurrency-quote-short BTCUSD` | ✅ 정상 — `price: 76949.52` |
| `chart/historical-price-eod-light AAPL` | ✅ 정상 (미국 개별주) |
| `search/search-symbol 005930` | ✅ 심볼 존재 — `005930.KS / Korea Exchange / KRW` |
| `chart/historical-price-eod-light 005930.KS` | ❌ **ACCESS DENIED** — 상위 플랜 필요 |
| `quote/batch-quote-short` (한국 심볼) | ❌ **ACCESS DENIED** — Premium 이상 필요 |

**시사점**: FMP는 심볼 DB에 KRX 종목을 갖고 있지만, 현재 플랜에서는 **미국 시장 + 지수 + 코인만** 실사용 가능하다. 코스피를 FMP로 덮으려면 유료 승급이 필요하고, 그럴 바엔 KRX/DART 직결 MCP가 데이터 품질(수급·공매도·공시)에서 앞선다.

### 2.2 이 원격 세션의 egress 정책 (중요)

로컬 MCP 서버를 이 세션에 직접 붙이려고 시도한 결과, **조직 egress 정책이 모든 시장 데이터 호스트를 차단**한다.

| 호스트 | 결과 |
|---|---|
| `data.krx.co.kr`, `openapi.krx.co.kr`, `opendart.fss.or.kr` | ❌ 403 |
| `query1.finance.yahoo.com` (yfinance) | ❌ 403 |
| `api.coingecko.com`, `mcp.api.coingecko.com` | ❌ 403 |
| `api.upbit.com`, `api.binance.com` | ❌ 403 |
| `pypi.org`, `registry.npmjs.org` | ✅ 200 (패키지 설치만 허용) |

실제 라이브러리로 재확인:
- `yfinance` → `ConnectionError: CONNECT tunnel failed, response 403`
- `pykrx` → KRX 로그인 실패 + 빈 DataFrame

**결론**: 이 원격 컨테이너에서는 `claude mcp add`로 로컬 MCP 서버를 띄워도 **모든 데이터 호출이 실패한다.** 패키지 설치만 되고 데이터는 못 가져온다.
이 환경에서 실제로 동작하는 경로는 **claude.ai 커넥터(원격 MCP)** 뿐이다 — Anthropic MCP 프록시를 경유하므로 컨테이너 egress 정책의 영향을 받지 않는다. FMP가 이 세션에서 동작하는 이유가 정확히 이것이다.

> 로컬 개발 머신에는 이 제약이 없으므로 아래 설치 명령은 그대로 유효하다.

### 2.3 pykrx-mcp 실기동 결과 (직접 확인)

`.mcp.json` 으로 실제 세션에 등록해 기동시킨 결과 두 가지가 더 드러났다.

**① MCP SDK 2.x 에서 서버가 죽는다.**

```
ModuleNotFoundError: No module named 'mcp.server.fastmcp'
  This is mcp 2.x, where FastMCP was renamed to MCPServer
```

`uvx pykrx-mcp` 는 최신 `mcp` 를 끌어오므로 그대로 두면 `CONNECTION_CLOSED` 로 끝난다.
**`mcp<2` 핀이 필수**다.

```bash
claude mcp add pykrx -e KRX_ID=<ID> -e KRX_PW=<PW> -- uvx --with 'mcp<2' pykrx-mcp==0.1.3
```

핀을 걸면 initialize 핸드셰이크가 정상 통과한다(서버 버전 1.29.1 확인).

**② 도구가 8개다. README 의 23개가 아니다.**

`tools/list` 로 직접 받은 목록:

```
get_stock_ohlcv                get_market_ticker_list
get_market_ticker_name         get_market_fundamental_by_date
get_market_cap_by_date         get_market_trading_value_by_date
get_etf_ohlcv_by_date          get_etf_ticker_list
```

**공매도 · 지수 OHLCV · 외국인 한도소진률이 없다.** README 에 있는 `get_shorting_status_by_date`,
`get_index_ohlcv`, `get_exhaustion_rates_of_foreign_investment` 는 실제 서버에 노출되지 않는다.
pykrx **라이브러리**에는 있지만 **MCP 서버**가 감싸지 않았다.

**③ 인자 이름이 라이브러리와 다르다.**

pykrx 라이브러리는 `fromdate`/`todate` 를 쓰지만 MCP 서버는 `start_date`/`end_date` 를 받는다.
라이브러리 문서대로 넣으면 `Field required` 검증 오류가 난다.

**④ 이 세션에서는 결국 데이터가 오지 않는다.**

핀을 걸어 서버를 띄우고 올바른 인자로 호출해도 응답은 이렇다.

```json
{"error": "No data found for ticker 005930 in the specified date range"}
```

서버는 정상이다. `data.krx.co.kr` 이 egress 정책에 막혀 있어서다(§2.2). 체인의 어느 고리가
끊겼는지 명확해졌다 — **등록 ✅ → 기동 ✅ → 도구 ✅ → 데이터 ❌**.

→ 결론: **pykrx-mcp 단독으로는 수급·PER·PBR 까지만 가능하다.**

### 2.4 openkrx-mcp 실기동 결과 (직접 확인)

같은 방식으로 띄워 확인했다.

**① 같은 SDK 2.x 문제로 죽는다.** openkrx-mcp 도 `mcp.server.fastmcp` 를 import 한다.
`--with 'mcp<2'` 핀이 똑같이 필요하다. 핀을 걸면 정상 기동한다(OpenKRX 1.29.1).

**② 도구는 31개 맞다. 그런데 모양이 다르다.**

모든 도구가 **`basDd`(기준일자, YYYYMMDD) 하나만** 받는다. 종목별 시계열이 아니라
**그 날짜의 전종목 스냅샷**이다. 1년치가 필요하면 250번 호출해야 한다.

```
get_krx_index_daily        get_kospi_index_daily      get_kosdaq_index_daily
get_kospi_stock_daily      get_kosdaq_stock_daily     get_konex_stock_daily
get_kospi_stock_base_info  get_etf_daily              get_etn_daily / get_elw_daily
get_kts_bond_daily         get_futures_daily          get_options_daily
get_oil_market_daily       get_gold_market_daily      get_emissions_market_daily  ... (총 31)
```

**③ 공매도 · 투자자 수급 · 외국인 한도소진률 도구가 없다.**

이름에 `short` / `investor` / `trading` / `foreign` 이 들어간 도구가 하나도 없다.
KRX Open API 자체가 **일별매매정보**만 제공하기 때문이다. pykrx 가 이 데이터를 주는 것은
공식 API 가 아니라 KRX 웹페이지를 스크래핑하기 때문이다.

### 2.5 두 서버를 합쳤을 때의 실제 커버리지

| 지표 | pykrx-mcp | openkrx-mcp | 결론 |
|---|---|---|---|
| 투자자 수급 | ✅ | ❌ | pykrx |
| PER·PBR 밴드 | ✅ | ❌ | pykrx |
| 종목 시세 | ✅ | ✅ | pykrx (한 번에 구간 조회) |
| 코스피 지수 | ❌ | ✅ | openkrx (**2회 호출로 충분** — 상대강도는 구간 양 끝 종가만 쓴다) |
| 공매도 압력 | ❌ | ❌ | **불가** |
| 외국인 한도소진률 | ❌ | ❌ | **불가** |

**공매도와 외국인 한도소진률은 두 서버 어디로도 낼 수 없다.** 이 둘이 꼭 필요하면
증권사 API(한국투자·키움) 또는 KRX 정보데이터시스템 별도 계약을 봐야 한다.
openkrx 를 추가해서 얻는 것은 정확히 하나 — **지수 시세, 즉 상대강도 계산**이다.

### 2.6 pykrx 로그인 정정



**pykrx 1.2.8부터 KRX 로그인이 필요하다.** README의 "API 키 불필요" 설명은 현재 버전과 맞지 않는다.

```
KRX 로그인 실패: KRX_ID 또는 KRX_PW 환경 변수가 설정되지 않았습니다.
```

발급 절차가 있는 API 키는 아니고 `data.krx.co.kr` **웹사이트 무료 회원가입 계정**이면 되지만, 환경변수 `KRX_ID` / `KRX_PW` 설정이 반드시 필요하다.

---

## 3. 코스피 / 국내주식 MCP

### 3.1 pykrx-mcp — 무료, KRX 계정 필요 ⭐ 프로토타입 1순위
- 저장소: https://github.com/sharebook-kr/pykrx-mcp
- `pykrx` 라이브러리 기반. **KOSPI / KOSDAQ / KONEX** 전체 커버, 라이선스 MIT
- ⚠️ **`mcp<2` 핀 필수** (SDK 2.x 에서 import 실패로 서버가 죽는다 — §2.3)
- ⚠️ **실제 노출 도구는 8개**다. 아래 23개 목록은 pykrx 라이브러리 기준이며 MCP 서버는 일부만 감싼다 (§2.3)
- ⚠️ **`KRX_ID` / `KRX_PW` 환경변수 필요** (pykrx 1.2.8 기준, 직접 검증). data.krx.co.kr 무료 회원가입 계정이면 되고 별도 API 키 발급 절차는 없다. README의 "키 불필요" 설명은 구버전 기준
- 도구 23개:
  - 가격: `get_stock_ohlcv`, `get_market_ohlcv_by_date`, `get_market_price_change`
  - 지표: `get_market_fundamental_by_date` (PER/PBR/EPS/DIV/BPS/DPS), `get_market_cap_by_date`
  - **투자자 수급**: `get_market_trading_value_by_investor`, `get_market_net_purchases_of_equities`
  - **공매도**: `get_shorting_status_by_date`, `get_shorting_balance_top50`, `get_shorting_volume_top50`
  - 지수: `get_index_ohlcv`, `get_index_portfolio_deposit_file` (지수 구성종목), `get_index_fundamental`
  - 외국인: `get_exhaustion_rates_of_foreign_investment` (보유량·한도소진률)
  - ETF: `get_etf_ticker_list`, `get_etf_ohlcv_by_date`
- 설치: `claude mcp add pykrx -e KRX_ID=<ID> -e KRX_PW=<PW> -- uvx --with 'mcp<2' pykrx-mcp==0.1.3`
- ⚠️ 한계: 비공식 스크래핑 성격이라 KRX 페이지 구조 변경 시 깨질 수 있음. 실시간 아님(일별). 대량 호출 시 IP 차단 위험.

### 3.2 openkrx-mcp — KRX 공식 Open API 기반 ⭐ 상용 1순위
- 저장소: https://github.com/RealYoungk/openkrx-mcp
- **KRX 공식 Open API**(openapi.krx.co.kr) 래핑 — 스크래핑이 아니라 공식 계약 데이터
- 도구 31개: 지수 5 / 주식 8 / ETP(ETF·ETN·ELW) 3 / 채권 3 / 파생 6 / 일반상품 3 / ESG 3
- 필요 키: `KRX_API_KEY` (openapi.krx.co.kr 가입 후 무료 발급)
- 설치: `claude mcp add openkrx -e KRX_API_KEY=<KEY> -- uvx --with 'mcp<2' openkrx-mcp==0.1.1`
- SSE 원격 모드·Docker 지원 → 서버 배포에 유리
- ⚠️ 한계: **2010년 이후 일별 데이터**, 매일 08:00 KST 갱신(전일 데이터). 실시간 불가. 호출 한도 10,000건.

### 3.3 korea-stock-mcp (jjlabsio) — DART 공시 + KRX 시세
- 저장소: https://github.com/jjlabsio/korea-stock-mcp
- **DART(전자공시) + KRX 공식 API** 동시 사용. 라이선스 ISC
- 도구 8개: 공시 검색(기업·유형·기간별), 기업 고유번호 조회, **공시 원문 조회(대용량 문서 자동 TOC 생성)**, XBRL 재무제표, 종목 기본정보, 일별 매매정보, 시장구분 조회
- 필요 키: `DART_API_KEY` + `KRX_API_KEY`
- 설치: `npx -y korea-stock-mcp@latest`
- 👍 **공시 본문까지 LLM에 넣을 수 있는 게 차별점.** 3.2와 상호보완적.

### 3.4 korea-stock-analyzer-mcp — 호스팅된 원격 MCP, 키 불필요
- 저장소: https://github.com/Mrbaeksang/korea-stock-analyzer-mcp
- 엔드포인트: `https://korea-stock-analyzer-mcp-production.up.railway.app/mcp`
- **클라이언트 쪽 API 키 불필요** (서버가 DART 키를 보유). 설치 없이 URL만 등록하면 끝
- 도구 5개: `search_company`, `get_quote`, `get_financials`, `get_valuation`(3시나리오 범위), `get_risk_flags`(재무 적신호 6종 + 공시 위험 키워드)
- 설계 철학이 특이함 — 결측은 `null` + 사유로 명시(기본값 주입 없음), 목표주가 대신 가정 명시 범위 제시, 매수/매도 권고 없음
- ⚠️ 한계: **개인이 운영하는 서드파티 호스팅** → SLA 없음, 서버 내려가면 끝. 연간 재무제표만(분기 없음). 시세는 일별 스냅샷. 레이트리밋 IP당 30회/분
- 👉 **평가·데모용으로는 최고, 프로덕션 의존은 비권장.** 필요하면 포크해서 자체 Railway 배포(README에 배포 가이드 있음)

### 3.5 증권사 API MCP (실매매 필요 시)
| 서버 | 공식 여부 | 특징 |
|---|---|---|
| [koreainvestment/koreainvestment-mcp](https://github.com/koreainvestment/koreainvestment-mcp) | ✅ **한국투자증권 공식** | KIS Code Assistant(API 문서·샘플코드 자연어 검색) + KIS Trading MCP(실호출). 국내/해외 주식, 선물옵션, 채권, ETF/ELW. OAuth 토큰 인증. **실제 주문·정정취소 지원** |
| [migusdn/KIS_MCP_Server](https://github.com/migusdn/KIS_MCP_Server) | 커뮤니티 | KIS REST API 래핑. 카탈로그 기반 범용 도구 + 자주 쓰는 편의 도구. 국내/해외 시세·계좌·주문 |
| [java-jaydev/kiwoom-mcp](https://github.com/java-jaydev/kiwoom-mcp) | 커뮤니티(비공식) | 키움 REST API 래핑. **현재 조회 전용**, 주문 미지원 |
| mcp-lsopenapi | 커뮤니티 | LS증권 OpenAPI — 국내 시세·차트·지표 |

> 한국투자증권은 **국내(KOSPI/KOSDAQ) + 해외(NASDAQ)를 한 계정으로** 커버한다. 실계좌 연동이 전제라면 코스피+나스닥을 이거 하나로 묶는 선택지도 성립한다. 다만 **주문 권한이 열린 MCP를 LLM에 물리는 건 리스크**이므로 조회 전용 키/모의투자 계좌부터 시작할 것.

### 3.6 참고 목록
- [darjeeling/awesome-mcp-korea](https://github.com/darjeeling/awesome-mcp-korea) — 국내 MCP 큐레이션 (금융 섹션에 위 서버 대부분 수록)

---

## 4. 나스닥 / 미국주식 MCP

### 4.1 yahoo-finance MCP — 무료, 키 불필요 ⭐ 프로토타입 1순위
- [Alex2Yang97/yahoo-finance-mcp](https://github.com/Alex2Yang97/yahoo-finance-mcp) (~340★) — 시세·기업정보·재무제표·옵션·뉴스
- [narumiruna/yfinance-mcp](https://github.com/narumiruna/yfinance-mcp) (~188★)
- **키 불필요, 무료.** 나스닥 개별주(`AAPL`)·지수(`^IXIC`)·**코스피(`005930.KS`, `^KS11`)·코인(`BTC-USD`)까지 한 서버로 조회 가능**
- ⚠️ 한계: **비공식 API.** Yahoo ToS 회색지대이고 예고 없이 막힐 수 있음. 상용 서비스의 단일 의존처로는 부적합. 지연 시세.
- 👉 세 시장을 "일단 하나로" 붙여보고 싶으면 여기서 시작하는 게 제일 빠르다.

### 4.2 Alpha Vantage 공식 MCP ⭐ 상용 1순위
- 원격 엔드포인트: `https://mcp.alphavantage.co/mcp?apikey=YOUR_API_KEY`
- **Claude 커넥터 디렉터리에 공식 등재** → 검색해서 클릭 연결 가능 (설치 불필요)
- 도구 126개 규모: 주식·옵션·펀더멘털·실적·SEC 공시·지수·뉴스감성·환율·원자재·기술지표 전 범위
- 무료 티어 존재(호출 제한 있음), 유료 승급으로 확장
- 커버리지: NYSE/NASDAQ 포함 글로벌 20+ 거래소

### 4.3 Polygon.io (현 Massive) 공식 MCP
- 저장소: https://github.com/polygon-io/mcp_polygon (~346★, MIT)
- 도구 35+: 실시간 체결·호가·집계 바, 마켓 스냅샷, 티커 상세, 뉴스, 배당, 액면분할, 재무
- **미국 실시간 스트리밍이 필요할 때 최선.** 주식·옵션·FX·코인 동시 커버
- 2025-10-30 사명 변경(Massive). 기존 `api.polygon.io` 키·엔드포인트 계속 유효, `api.massive.com` 병행

### 4.4 기타 검토 대상
| 서버 | 상태 | 메모 |
|---|---|---|
| **FMP** | 🟢 이 세션에 이미 연결됨 | 재무제표 심층 분석 강점. 나스닥 지수·코인 OK. **한국 종목은 상위 플랜 필요(검증됨)** |
| **Twelve Data** | 커넥터 디렉터리 등재(미설치) | 주식·FX·코인·ETF + 100여 기술지표를 한 서버에서. 자연어 친화적 |
| **Finnhub** | 커뮤니티 | 무료 60 req/min — 무료 한도가 가장 후함. 뉴스·센티먼트 강점 |
| **Webull** | 커넥터 디렉터리 등재(미설치) | 70+ 도구, 멀티에셋 + 실계좌 트레이딩 |
| **EODHD** | 커뮤니티 | 시세+펀더멘털 단일 호출. 글로벌 거래소 커버 넓음(KRX 포함) |

---

## 5. 코인 MCP

### 5.1 CoinGecko 공식 원격 MCP — 무료, 키 불필요 ⭐ 1순위
- **무료 엔드포인트**: `https://mcp.api.coingecko.com/mcp` — **API 키 불필요**, 공유 레이트리밋
- **Pro 엔드포인트**: `https://mcp.pro-api.coingecko.com/mcp` — CoinGecko API 키 필요, 높은 한도 + 전체 도구
- 도구 76+, 자산 100만+: 실시간 가격·시총, 히스토리컬 차트, DeFi 온체인 풀 데이터, NFT 컬렉션
- 설치: `claude mcp add --transport http coingecko https://mcp.api.coingecko.com/mcp`
- 👉 **거래소 계정 없이 시세/시장 데이터만 필요하면 이게 정답.** 설치 0, 키 0.

### 5.2 Binance 공식 MCP (Binance Agent OS)
- 2026-08-20 출시. Claude / Claude Code / Codex / ChatGPT / VS Code 지원
- **공개 시장 데이터는 인증 불필요** — 티커·호가창·캔들·펀딩레이트 조회 가능
- 인증 시: 읽기 전용 계좌 조회 + 현물/마진/Convert/선물 2종 거래
- 보안 설계: **에이전트를 전용 서브계정에 격리**, 권한 설정·언제든 회수 가능, 외부 출금·메인계정 자산 이전 불가, API 키 로컬 저장 불필요
- 👉 해외 거래소 실거래까지 갈 경우 권한 분리 설계가 가장 잘 돼 있다.

### 5.3 국내 거래소 (업비트/빗썸)
- **공식 MCP 없음.** 커뮤니티 구현만 존재:
  - [solangii/upbit-mcp-server](https://github.com/solangii/upbit-mcp-server) — 시세·호가·체결·캔들, 계좌·주문·입출금, 기술적 분석. `UPBIT_ACCESS_KEY`/`UPBIT_SECRET_KEY` 필요, `uv sync`로 로컬 실행
  - [restful3/upbit-mcp-sse](https://github.com/restful3/upbit-mcp-sse) — 위와 유사 + **SSE 원격 전송 지원** (서버 배포용)
  - 빗썸 전용 MCP는 검색되지 않음 → CCXT 경유가 현실적
- ⚠️ 업비트 API 키는 **출금 권한을 절대 켜지 말 것.** 조회 전용 키로 시작.

### 5.4 CCXT MCP — 거래소 100+ 통합
- 여러 구현 존재: [Nayshins/mcp-server-ccxt](https://github.com/Nayshins/mcp-server-ccxt), [lazy-dinosaur/ccxt-mcp](https://github.com/lazy-dinosaur/ccxt-mcp), [doggybee/mcp-server-ccxt](https://mcpservers.org/servers/doggybee/mcp-server-ccxt), PyPI `mcp-ccxt`
- **CCXT가 업비트·빗썸·바이낸스·바이비트를 모두 지원** → 거래소별 MCP를 따로 붙일 필요 없음
- 👉 **국내 + 해외 거래소를 동시에 봐야 하면(예: 김치 프리미엄 계산) 이게 최선.**

### 5.5 기타
- **Crypto.com** — Claude 커넥터 디렉터리 등재, **authless(키 불필요)**. `get_tickers`, `Get_candlestick`, `get_mark_price`, `get_index_price` 등
- **LunarCrush** — 커넥터 디렉터리 등재. 코인·주식 **소셜 센티먼트** 데이터
- [TensorBlock/awesome-mcp-servers finance--crypto](https://github.com/TensorBlock/awesome-mcp-servers/blob/main/docs/finance--crypto.md) — 종합 목록

---

## 6. 권장 세팅 (조합 A: 발급 대기 없이 즉시 실행)

`.mcp.json.example` 참고. 요약하면:

```bash
# 코스피 — KRX 웹사이트 계정 필요 (API 키 발급 절차는 없음)
claude mcp add pykrx -e KRX_ID=<ID> -e KRX_PW=<PW> -- uvx --with 'mcp<2' pykrx-mcp==0.1.3

# 나스닥 — 키 불필요 (코스피/코인도 보조 커버)
claude mcp add yahoo-finance -- uvx --from git+https://github.com/Alex2Yang97/yahoo-finance-mcp yahoo-finance-mcp

# 코인 — 키 불필요, 원격
claude mcp add --transport http coingecko https://mcp.api.coingecko.com/mcp
```

프로덕션으로 갈 때 교체 경로:
1. `pykrx` → `openkrx-mcp`(KRX 공식 키) + `korea-stock-mcp`(DART 공시)
2. `yahoo-finance` → Alpha Vantage 공식 원격 MCP 또는 Polygon
3. `coingecko` 무료 → CoinGecko Pro (+ 거래 필요 시 Binance 공식 / CCXT)

---

## 7. 코스피를 커스텀 커넥터로 붙이기

egress가 막힌 환경(Claude Code 원격 세션 등)에서 코스피를 붙일 수 있는 유일한 경로다.
커넥터는 **Anthropic 클라우드에서** MCP 서버로 접속하므로 컨테이너 egress 정책을 타지 않는다.

### 7.1 등록 경로

| 플랜 | 경로 |
|---|---|
| Pro / Max | 설정 → Customize → 커넥터 → 우측 상단 **추가** → 맨 아래 **커스텀 커넥터 추가** |
| Team / Enterprise | **소유자만 가능.** 조직 설정 → 커넥터 → **추가** → Custom → **Web** |

URL 붙여넣기 → 저장 → **이 대화에서 커넥터를 켜야** 도구가 로드된다.

**요건**: 공개 HTTPS여야 한다. Anthropic IP 대역에서 접근하므로 localhost·VPN 뒤·사내망 서버는 연결되지 않는다.
Free는 커스텀 커넥터 1개 제한, Pro 이상은 사실상 무제한.

### 7.2 옵션 A — 공개 서버 URL 그대로 등록 (5분)

```
https://korea-stock-analyzer-mcp-production.up.railway.app/mcp
```

인증 불필요(서버가 DART 키를 보유, 공개 데이터만 제공). 도구 5개 —
`search_company` · `get_quote` · `get_financials` · `get_valuation` · `get_risk_flags`.

등록 전 살아있는지 확인:

```bash
curl -sS -X POST https://korea-stock-analyzer-mcp-production.up.railway.app/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1.0"}}}'
```

⚠️ **남의 서버다.** 개인이 Railway에 띄운 서드파티이므로 어떤 종목을 조회했는지가 상대 서버 로그에 남을 수 있고, SLA가 없다. 평가용으로만 쓰고 실사용은 7.3으로 넘어갈 것.

### 7.3 옵션 B — 직접 배포 (실사용 권장)

저장소를 포크해 Railway에 연결하고 환경변수를 채운다.

| 변수 | 값 |
|---|---|
| `DART_API_KEY` | opendart.fss.or.kr 무료 발급 (일 20,000건) |
| `FASTMCP_HTTP_ALLOWED_HOSTS` | `["<서비스>.up.railway.app","healthcheck.railway.app"]` |

**Serverless(App Sleeping)는 비활성**으로 둔다 — 콜드 스타트 중에는 커넥터 연결이 실패한다.
배포된 본인 URL을 7.1 절차로 등록하면 끝.

### 7.4 옵션 C — openkrx를 원격으로 띄우기 (데이터 품질 최상)

`openkrx-mcp`는 SSE 원격 전송을 지원하므로 그대로 서버에 올릴 수 있다.

```bash
KRX_API_KEY=<KEY> uvx --with 'mcp<2' openkrx-mcp==0.1.1 --transport sse --port 8000
```

Railway·Render·Fly 어디든 올리고 공개 HTTPS를 확보하면 커넥터로 붙는다.
**KRX 공식 API 기반**이라 지수·ETP·채권·파생까지 덮어 7.2/7.3보다 데이터 범위가 넓다.
(`korea-stock-mcp`은 npm 1.4.1 · 2026-07 갱신으로 관리는 활발하지만 stdio 전용이라 원격으로 쓰려면 래핑이 필요하다.)

### 7.5 옵션 D — FMP 플랜 업그레이드

추가 작업이 0이다. 이미 연결된 커넥터에서 `005930.KS`가 바로 열린다.
다만 투자자 수급·공매도·DART 공시는 FMP에 없다.

### 7.6 권장 순서

옵션 A로 5분 만에 감을 잡고 → 쓸 만하면 옵션 C(데이터 범위) 또는 옵션 B(설정 간단)로 자체 배포한다.

---

## 8. 도입 시 주의점

| 항목 | 내용 |
|---|---|
| **실시간성** | 국내 공공 API 계열(openkrx, korea-stock-mcp)은 **전일 종가 기준 일별**이다. 실시간 호가가 필요하면 증권사 API(한국투자·키움) 외에는 답이 없다 |
| **주문 권한** | LLM에 매매 권한을 주는 MCP(KIS Trading, Binance, Upbit)는 **조회 전용 키 / 모의투자 / 서브계정**부터 시작. 출금 권한은 어떤 경우에도 부여 금지 |
| **레이트리밋** | pykrx는 과도 호출 시 KRX IP 차단, KRX Open API는 10,000건 한도, CoinGecko 무료는 공유 리밋. 캐싱 레이어를 앞에 두는 게 안전 |
| **API 가 라이브러리와 다르다** | KRX 공식 Open API 는 일별매매정보만 준다. pykrx 가 주는 수급·공매도·외국인은 웹 스크래핑 결과이지 공식 API 가 아니다. "공식 API 로 바꾸면 더 낫다"가 항상 참은 아니다 |
| **서버가 라이브러리와 다르다** | MCP 서버가 감싸는 도구는 원본 라이브러리 기능의 부분집합일 수 있다(pykrx-mcp: 라이브러리 23 → 서버 8). README 를 믿지 말고 `tools/list` 로 직접 확인할 것 |
| **비공식 의존** | pykrx·yfinance는 스크래핑/비공식 API 기반이라 예고 없이 깨질 수 있음. 상용은 공식 API로 이중화 |
| **서드파티 호스팅** | 개인 운영 원격 MCP(§3.4)는 SLA가 없다. 쓸 거면 포크해서 자체 배포 |
| **타임존/휴장일** | KST(KRX) / ET(NASDAQ) / 24시간(코인) — 세 시장을 한 화면에 놓을 때 캘린더·타임존 정규화가 별도 작업으로 필요 |
| **실행 환경 egress** | Claude Code 원격 세션처럼 egress 정책이 걸린 환경에서는 **로컬 MCP 서버가 데이터 호스트에 닿지 못한다**(§2.2 검증). 이런 환경에서는 claude.ai 커넥터(원격 MCP)를 써야 한다 |
| **면책** | 조사한 MCP 대부분은 투자자문이 아님을 명시. 산출물을 사용자에게 노출할 경우 동일한 고지 필요 |

---

## 9. 출처

**국내주식**
- [sharebook-kr/pykrx-mcp](https://github.com/sharebook-kr/pykrx-mcp)
- [RealYoungk/openkrx-mcp](https://github.com/RealYoungk/openkrx-mcp)
- [jjlabsio/korea-stock-mcp](https://github.com/jjlabsio/korea-stock-mcp)
- [Mrbaeksang/korea-stock-analyzer-mcp](https://github.com/Mrbaeksang/korea-stock-analyzer-mcp)
- [koreainvestment/koreainvestment-mcp](https://github.com/koreainvestment/koreainvestment-mcp) · [open-trading-api/MCP](https://github.com/koreainvestment/open-trading-api/blob/main/MCP/README.MD)
- [migusdn/KIS_MCP_Server](https://github.com/migusdn/KIS_MCP_Server) · [java-jaydev/kiwoom-mcp](https://github.com/java-jaydev/kiwoom-mcp)
- [darjeeling/awesome-mcp-korea](https://github.com/darjeeling/awesome-mcp-korea)

**해외주식**
- [alphavantage/alpha_vantage_mcp](https://github.com/alphavantage/alpha_vantage_mcp) · [Alpha Vantage 문서](https://www.alphavantage.co/documentation/)
- [polygon-io/mcp_polygon](https://mcpservers.org/servers/polygon-io/mcp_polygon)
- [Alex2Yang97/yahoo-finance-mcp](https://github.com/Alex2Yang97/yahoo-finance-mcp) · [narumiruna/yfinance-mcp](https://github.com/narumiruna/yfinance-mcp)
- [The 7 Best MCP Servers for Stock Market Data (2026)](https://dev.to/kevin_menesesgonzlez/the-7-best-mcp-servers-for-stock-market-data-2026-389l)
- [7 Best Financial Data MCP Servers (2026)](https://marketxls.com/blog/best-financial-data-mcp-servers-ai-market-data)

**코인**
- [CoinGecko MCP 문서](https://docs.coingecko.com/ai-integration/mcp-server) · [무료 엔드포인트](https://mcp.api.coingecko.com/)
- [Binance Agent OS / MCP 출시](https://www.prnewswire.com/news-releases/binance-introduces-agent-os-to-connect-ai-applications-to-financial-infrastructure-302856306.html) · [crypto.news 보도](https://crypto.news/binance-launches-agent-os-and-mcp-trading-server/)
- [solangii/upbit-mcp-server](https://github.com/solangii/upbit-mcp-server) · [restful3/upbit-mcp-sse](https://github.com/restful3/upbit-mcp-sse)
- [Nayshins/mcp-server-ccxt](https://github.com/Nayshins/mcp-server-ccxt) · [lazy-dinosaur/ccxt-mcp](https://github.com/lazy-dinosaur/ccxt-mcp)
- [TensorBlock/awesome-mcp-servers — finance & crypto](https://github.com/TensorBlock/awesome-mcp-servers/blob/main/docs/finance--crypto.md)
