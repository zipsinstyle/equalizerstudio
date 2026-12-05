"""KIS 종목별 수급 MCP 서버 (원격 배포용).

claude.ai 커스텀 커넥터로 붙이기 위한 HTTP MCP 서버다.
로컬 stdio 서버로는 egress 정책에 막혀 KIS 에 닿지 못하므로 원격 배포가 전제다.

**조회 전용이다.** 주문 도구를 추가하지 말 것 — 공개 URL 뒤에서 주문 권한을
들고 있으면 URL 유출이 계좌 사고로 직결된다.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from kis_mcp.client import KisClient, KisError

MARKET = "J"  # J:KRX

# 한국은 서머타임이 없어 고정 오프셋으로 충분하다. tzdata 없는 이미지에서도 동작한다.
KST = timezone(timedelta(hours=9))


def today_kst() -> date:
    """서버 시계(보통 UTC)가 아니라 한국 날짜. UTC 기준이면 KST 09시 전에 하루 밀린다."""
    return datetime.now(KST).date()

mcp = FastMCP("kis-flow")
_client: KisClient | None = None


def client() -> KisClient:
    global _client
    if _client is None:
        _client = KisClient.from_env()
    return _client


def _num(v: Any) -> float | None:
    """KIS 는 숫자를 문자열로, 결측을 빈 문자열로 준다. 못 읽으면 None."""
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _rows(body: dict[str, Any], *keys: str) -> list[dict[str, Any]]:
    for k in keys:
        v = body.get(k)
        if isinstance(v, list) and v:
            return v
        if isinstance(v, dict) and v:
            return [v]
    return []


# 종목별 투자자 응답의 순매수 필드. 수량과 금액을 모두 담는다.
FLOW_FIELDS = {
    "개인_순매수_수량": "prsn_ntby_qty",
    "외국인_순매수_수량": "frgn_ntby_qty",
    "기관_순매수_수량": "orgn_ntby_qty",
    "개인_순매수_금액": "prsn_ntby_tr_pbmn",
    "외국인_순매수_금액": "frgn_ntby_tr_pbmn",
    "기관_순매수_금액": "orgn_ntby_tr_pbmn",
}


def _normalize_flow(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"일자": row.get("stck_bsop_date")}
    missing = []
    for label, key in FLOW_FIELDS.items():
        if key in row:
            out[label] = _num(row[key])
        else:
            missing.append(key)
    if missing:
        # 필드명이 바뀌었을 수 있다. 삼키지 않고 원본을 함께 돌려준다.
        out["_미확인_필드"] = missing
        out["_원본"] = row
    return out


@mcp.tool()
def get_investor_flow(ticker: str) -> dict[str, Any]:
    """종목별 투자자 매매동향(개인·외국인·기관 순매수).

    당일 데이터는 **장 종료 후**에만 채워진다. 장중 호출은 전일치가 나올 수 있다.

    Args:
        ticker: 6자리 종목코드 (예: "000660")
    """
    try:
        body = client().call(
            "investor",
            {"FID_COND_MRKT_DIV_CODE": MARKET, "FID_INPUT_ISCD": ticker},
        )
    except (KisError, ValueError) as exc:
        return {"ticker": ticker, "error": str(exc), "data": None}

    rows = _rows(body, "output", "output1")
    return {
        "ticker": ticker,
        "rows": [_normalize_flow(r) for r in rows[:30]],
        "note": "순매수 음수 = 순매도. 당일치는 장 종료 후 제공된다.",
        "source": "KIS OpenAPI inquire-investor (FHKST01010900)",
    }


@mcp.tool()
def get_investor_flow_daily(ticker: str, base_date: str = "") -> dict[str, Any]:
    """종목별 투자자매매동향(일별). 기준일부터 과거로 조회한다.

    Args:
        ticker: 6자리 종목코드
        base_date: 기준일 YYYYMMDD. 비우면 오늘(한국 날짜).
    """
    day = base_date or today_kst().strftime("%Y%m%d")
    try:
        body = client().call(
            "investor_daily",
            {
                "FID_COND_MRKT_DIV_CODE": MARKET,
                "FID_INPUT_ISCD": ticker,
                "FID_INPUT_DATE_1": day,
                "FID_ORG_ADJ_PRC": "",
                "FID_ETC_CLS_CODE": "",
            },
        )
    except (KisError, ValueError) as exc:
        return {"ticker": ticker, "base_date": day, "error": str(exc), "data": None}

    rows = _rows(body, "output2", "output1", "output")
    return {
        "ticker": ticker,
        "base_date": day,
        "rows": [_normalize_flow(r) for r in rows[:60]],
        "source": "KIS OpenAPI investor-trade-by-stock-daily (FHPTJ04160001)",
    }


@mcp.tool()
def get_monthly_candles(ticker: str, months: int = 24) -> dict[str, Any]:
    """월봉과 10개월 이동평균. 월봉 10일선 판정에 쓴다.

    Args:
        ticker: 6자리 종목코드
        months: 조회할 개월 수 (기본 24, 최대 100)
    """
    months = max(12, min(int(months), 100))
    end = today_kst()
    start = end - timedelta(days=int(months * 31.5))
    try:
        body = client().call(
            "chart",
            {
                "FID_COND_MRKT_DIV_CODE": MARKET,
                "FID_INPUT_ISCD": ticker,
                "FID_INPUT_DATE_1": start.strftime("%Y%m%d"),
                "FID_INPUT_DATE_2": end.strftime("%Y%m%d"),
                "FID_PERIOD_DIV_CODE": "M",
                "FID_ORG_ADJ_PRC": "0",  # 수정주가
            },
        )
    except (KisError, ValueError) as exc:
        return {"ticker": ticker, "error": str(exc), "data": None}

    raw = _rows(body, "output2", "output")
    candles = []
    for r in raw:
        c = _num(r.get("stck_clpr"))
        if c is None:
            continue
        candles.append(
            {
                "일자": r.get("stck_bsop_date"),
                "시가": _num(r.get("stck_oprc")),
                "고가": _num(r.get("stck_hgpr")),
                "저가": _num(r.get("stck_lwpr")),
                "종가": c,
                "거래량": _num(r.get("acml_vol")),
            }
        )
    candles.sort(key=lambda x: x["일자"] or "")

    result: dict[str, Any] = {
        "ticker": ticker,
        "candles": candles,
        "source": "KIS OpenAPI inquire-daily-itemchartprice M (FHKST03010100)",
    }

    # 진행 중인 이번 달은 평균에서 뺀다. 완결된 10개월이 없으면 계산하지 않는다.
    completed = candles[:-1]
    if len(completed) < 10:
        result["ma10"] = None
        result["ma10_사유"] = f"완결 월봉 부족: {len(completed)}개 (10개 필요)"
        return result

    window = completed[-10:]
    ma10 = sum(c["종가"] for c in window) / 10
    cur = candles[-1]["종가"]
    result["ma10"] = round(ma10, 2)
    result["ma10_구간"] = f"{window[0]['일자']} ~ {window[-1]['일자']}"
    result["현재가"] = cur
    result["이격_퍼센트"] = round((cur / ma10 - 1) * 100, 2)
    result["10MA_위"] = cur > ma10
    return result


@mcp.tool()
def health() -> dict[str, Any]:
    """자격증명 설정 여부와 대상 도메인을 확인한다. KIS 를 호출하지는 않는다."""
    return {
        "ok": True,
        "credentials_set": bool(
            os.getenv("KIS_APP_KEY") and os.getenv("KIS_APP_SECRET")
        ),
        "env": os.getenv("KIS_ENV", "real"),
        "read_only": True,
        "tools": [
            "get_investor_flow",
            "get_investor_flow_daily",
            "get_monthly_candles",
        ],
    }


def main() -> None:
    # 공개 URL 이므로 경로에 토큰을 끼워 능력 URL 로 만든다.
    # 없으면 URL 을 아는 누구나 사용자의 KIS 호출 한도를 소모할 수 있다.
    token = os.getenv("MCP_PATH_TOKEN", "").strip("/")
    if not token:
        # 경고만 하고 뜨면 공개 /mcp 로 열린다. 아예 기동하지 않는다.
        raise SystemExit(
            "MCP_PATH_TOKEN 이 없다. 토큰 없이 띄우면 URL 을 아는 누구나 "
            "호출할 수 있으므로 기동하지 않는다."
        )
    mcp.settings.streamable_http_path = f"/{token}/mcp"
    mcp.settings.host = "0.0.0.0"
    mcp.settings.port = int(os.getenv("PORT", "8000"))
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
