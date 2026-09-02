# equalizerstudio

코스피 종목을 **투자자 수급 · 공매도 · 밸류에이션 밴드 · 지수 대비 상대강도**로 읽는다.
데이터 수집은 MCP 서버가, 해석은 `equalizer` 패키지가 맡는다.

```
MCP 서버 (KRX/DART)  →  equalizer.io  →  equalizer.kospi  →  리포트
   원자료 수집           형 맞춤          순수 계산         신호 + 근거 + 누락
```

계산 계층이 네트워크를 타지 않으므로, 데이터 출처가 pykrx든 KRX 공식 API든 동일하게 동작하고
오프라인에서 그대로 테스트된다.

## 빠른 시작

```bash
uv sync --extra dev
uv run pytest              # 40 passed — 네트워크 없이 돈다
```

MCP 없이 실데이터로 바로 돌려보려면:

```bash
export KRX_ID=... KRX_PW=...          # data.krx.co.kr 무료 계정
uv run --extra live python -m equalizer 005930
```

CI 는 `.github/workflows/ci.yml` 에서 Python 3.10~3.13 매트릭스로 같은 테스트를 돌린다.

## MCP 연결

`.mcp.json` 에 두 서버가 정의돼 있다. Claude Code 로 이 디렉터리를 열면 승인 후 로드된다.

| 서버 | 담당 | 필요한 것 |
|---|---|---|
| `pykrx` | 코스피·코스닥 시세·수급·공매도·펀더멘털 | `KRX_ID` / `KRX_PW` 환경변수 |
| `coingecko` | 코인 시세 | 없음 |

```bash
export KRX_ID=... KRX_PW=...
```

나스닥은 claude.ai 의 **FMP 커넥터**가 이미 덮는다. 대안 서버 목록과 프로덕션 전환 경로는
`.mcp.json.example` 과 `docs/mcp-market-data-research.md` 에 있다.

> **원격 세션 주의** — Claude Code 웹/원격 세션은 egress 정책이 KRX·Yahoo·CoinGecko 를 차단할 수 있다.
> 그런 환경에서는 로컬 MCP 서버가 동작하지 않으므로 claude.ai 커스텀 커넥터를 써야 한다.
> 절차는 `docs/mcp-market-data-research.md` 7절에 있다.

## 분석 실행

`.claude/skills/kospi-analysis/` 스킬이 수집부터 서술까지의 절차를 정의한다.
Claude Code 에서 종목을 물으면 자동으로 걸린다.

```
삼성전자 최근 수급이랑 공매도 어떤지 봐줘
```

## 설계 원칙

1. **결측은 결측으로 남긴다.** 표본이 모자라면 `available=False` 와 사유를 돌려준다.
   0 이나 평균으로 메우면 리포트가 조용히 거짓말을 한다.
2. **근거를 동봉한다.** 모든 신호가 `basis` 에 계산 기간·표본 수·사용 컬럼을 담는다.
3. **권고하지 않는다.** 관측된 사실만 서술하고 매수·매도·목표주가·비중을 말하지 않는다.
4. **점수를 합산하지 않는다.** 성격이 다른 지표를 더하면 근거가 사라지고 숫자만 남는다.

## 지표

| 함수 | 무엇을 보나 | 단위 |
|---|---|---|
| `flow_score` | 외국인+기관 순매수 쏠림도 (개인은 분모에만) | -1 ~ +1 |
| `short_pressure` | 최근 구간 공매도 잔고 평균의 직전 구간 대비 증감 | % |
| `valuation_band` | 현재 PER/PBR 이 자기 과거 분포의 어느 분위인지 | 0 ~ 1 |
| `relative_strength` | 같은 거래일 기준 코스피 지수 대비 초과수익 | %p |
| `foreign_room` | 외국인 한도소진률의 구간 변화 | %p |
| `risk_flags` | 위 신호 중 주의해서 볼 것만 문장으로 | — |

`flow_score` 가 이 도구의 핵심이다. 투자자 주체별 순매수는 미국 데이터에 없는,
KRX 가 공개하는 국내 시장 고유의 신호다.

## 면책

산출물은 공시·시세 데이터의 산술 가공 결과이며 **투자 자문이 아니다.**
매수·매도·비중 판단을 제공하지 않으며, 투자 판단과 책임은 전적으로 이용자에게 있다.
