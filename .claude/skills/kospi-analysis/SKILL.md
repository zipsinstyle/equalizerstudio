---
name: kospi-analysis
description: 코스피·코스닥 종목을 수급·공매도·밸류에이션 밴드·상대강도로 분석한다. 사용자가 국내 상장사를 종목명이나 6자리 코드로 언급하며 분석·전망·평가·"어때"를 물을 때 사용한다. 미국 주식이나 코인에는 쓰지 않는다.
---

# 코스피 종목 분석

원자료 수집은 MCP 서버가, 해석은 `equalizer` 패키지가 맡는다. 이 스킬은 둘을 잇는다.

## 0. 무엇으로 데이터를 가져올지 먼저 정한다

연결된 서버를 확인하고 아래 우선순위로 고른다. **추측하지 말고 실제 도구 목록을 본다.**

| 우선순위 | 서버 | 판별 기준 |
|---|---|---|
| 1 | `openkrx-mcp` | KRX 공식 API. 지수·ETP·채권·파생까지 덮는다 |
| 2 | `pykrx-mcp` | `get_market_ohlcv` 계열 도구가 보이면 이것 |
| 3 | `korea-stock-mcp` | DART 공시·재무제표가 필요할 때 병행 |
| 4 | `korea-stock-analyzer` | 원격 호스팅. 위가 다 없을 때만 |

**하나도 없으면 여기서 멈추고 사용자에게 알린다.** 없는 데이터를 지어내지 않는다.
`docs/mcp-market-data-research.md` 7절에 연결 절차가 있으니 그쪽을 가리킨다.

## 1. 6개 원자료를 모은다

기본 조회 기간은 **12개월**, 신호 계산 창은 **20거래일**이다.

| 자료 | 도구 | 쓰이는 곳 | pykrx-mcp 제공? |
|---|---|---|---|
| 일별 시세 | `get_stock_ohlcv` | 상대강도 | ✅ |
| 투자자별 거래대금 | `get_market_trading_value_by_date` | 수급 | ✅ |
| 펀더멘털 | `get_market_fundamental_by_date` | PER·PBR 밴드 | ✅ |
| 코스피 지수 | `get_index_ohlcv` (코드 `1001`) | 상대강도 | ❌ openkrx 필요 |
| 공매도 현황 | `get_shorting_status_by_date` | 공매도 압력 | ❌ openkrx 필요 |
| 외국인 보유 | `get_exhaustion_rates_of_foreign_investment` | 한도소진률 | ❌ openkrx 필요 |

**pykrx-mcp 1.29.1 은 도구를 8개만 노출한다**(저장소 README 는 23개라고 하지만 실제로는 다르다 —
직접 `tools/list` 로 확인했다). 공매도·지수·외국인 세 가지는 없으므로, 이 서버만 붙어 있으면
6개 지표 중 **3개(수급·PER·PBR)만 나온다.** 나머지 3개는 `openkrx-mcp` 를 함께 붙여야 한다.

일부가 없거나 실패해도 **나머지로 진행한다.** 빠진 항목은 리포트에 사유와 함께 남긴다.
커버리지가 절반 이하라는 사실을 요약 첫 줄에 먼저 밝힌다.

## 2. 계산은 직접 하지 않는다

수치 계산을 머릿속으로 하면 틀린다. 받은 JSON 을 그대로 넘긴다.

```python
from equalizer import build_report
from equalizer.io import frame_from_records

report = build_report(
    "005930", "삼성전자",
    ohlcv=frame_from_records(ohlcv_json),
    index_ohlcv=frame_from_records(index_json),
    trading_value=frame_from_records(flow_json),
    shorting=frame_from_records(short_json),
    fundamental=frame_from_records(fund_json),
    exhaustion=frame_from_records(foreign_json),
)
```

MCP 없이 로컬에서 바로 돌려도 된다 (`KRX_ID`/`KRX_PW` 필요):

```bash
uv run --extra live python -m equalizer 005930
```

## 3. 이렇게 답한다

1. **한 줄 요약** — 이번 창에서 가장 두드러진 관측 하나. 없으면 "특이 신호 없음".
2. **신호 표** — 지표 / 값 / 한 줄 해석. `available=false` 는 값 자리에 `—` 를 쓰고 사유를 적는다.
3. **리스크 플래그** — `risk_flags` 가 돌려준 것만. 없으면 "플래그 없음"이라고 쓴다.
4. **커버리지** — `확보/전체`. 절반 이하면 그 사실을 요약 첫 줄에 먼저 밝힌다.

### 지켜야 할 것

- **매수·매도·목표주가·비중을 말하지 않는다.** 관측된 사실만 서술한다.
- **결측을 채우지 않는다.** 못 본 지표는 "안 봤다"고 쓴다. "특이사항 없다"와 다르다.
- **수급 스코어의 부호를 뒤집지 않는다.** 양수 = 외국인·기관 순매수 우위다.
- **PER 을 다른 종목과 비교하지 않는다.** 이 지표는 자기 과거 밴드 안의 위치일 뿐이다.
- 데이터 기준일을 항상 밝힌다. KRX 공공 API 계열은 **전일 종가 기준**이다.
- 마지막에 `report["disclaimer"]` 를 그대로 붙인다.

## 4. 서버가 안 뜰 때

`pykrx` 서버가 `CONNECTION_CLOSED` 로 죽으면 대개 둘 중 하나다.

1. **MCP SDK 2.x 충돌** — `pykrx-mcp` 는 `mcp.server.fastmcp` 를 import 하는데 SDK 2.x 에서
   `mcp.server.mcpserver` 로 개명됐다. `.mcp.json` 의 `args` 에 `--with mcp<2` 가 있는지 본다.
2. **KRX 로그인 미설정** — `KRX_ID` / `KRX_PW` 가 없으면 경고를 찍고 뜨긴 하지만 조회가 빈 결과를 준다.

egress 정책이 `data.krx.co.kr` 을 막는 환경(Claude Code 원격 세션 등)에서는 위를 다 고쳐도
데이터가 오지 않는다. 그때는 claude.ai 커스텀 커넥터를 쓴다 — `docs/mcp-market-data-research.md` 7절.

## 5. 인자 이름

`pykrx-mcp` 의 인자 이름은 **pykrx 라이브러리와 다르다.** 라이브러리는 `fromdate`/`todate` 를
쓰지만 MCP 서버는 `start_date`/`end_date` 를 받는다. 라이브러리 문서를 보고 그대로 넣으면
`Field required` 검증 오류가 난다.

```json
{"ticker": "005930", "start_date": "20260825", "end_date": "20260901"}
```

날짜는 `YYYYMMDD` 문자열이다.

`"No data found for ticker ..."` 가 오면 종목코드가 틀린 게 아니라 **서버가 KRX 에 닿지 못한 것**일
수 있다. 위 4절의 두 원인(로그인 미설정 / egress 차단)을 먼저 의심한다.

## 6. 자주 틀리는 지점

- **지수 코드는 `1001`(코스피), `2001`(코스닥)** 이다. 종목코드 자리에 넣지 않는다.
- 종목코드는 **6자리 문자열**이다. `005930` 을 정수로 다루면 앞의 0 이 날아간다.
- 적자 기업은 PER 이 `0` 으로 들어온다. `valuation_band` 가 걸러내지만, 결과가
  "표본 부족"으로 나오면 적자 구간이 길었다는 뜻이므로 그렇게 설명한다.
- 상대강도가 양수라도 종목 수익률 자체는 음수일 수 있다. 둘을 같이 보여준다.
