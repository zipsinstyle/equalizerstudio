"""``python -m equalizer 005930`` — 종목 하나의 분석 리포트를 JSON 으로 찍는다.

MCP 없이 로컬에서 바로 돌려보고 싶을 때 쓴다. 수집은 pykrx 가 맡으므로
``uv sync --extra live`` 와 ``KRX_ID`` / ``KRX_PW`` 환경변수가 필요하다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from typing import Any, Callable, Protocol

from equalizer.kospi import build_report

KOSPI_INDEX = "1001"  # KRX 지수 코드: 코스피


class Fetcher(Protocol):
    """수집기 인터페이스. 테스트에서는 가짜 구현을 끼운다."""

    def ohlcv(self, ticker: str, start: str, end: str): ...
    def index_ohlcv(self, code: str, start: str, end: str): ...
    def trading_value(self, ticker: str, start: str, end: str): ...
    def shorting(self, ticker: str, start: str, end: str): ...
    def fundamental(self, ticker: str, start: str, end: str): ...
    def exhaustion(self, ticker: str, start: str, end: str): ...
    def name(self, ticker: str) -> str | None: ...


class PykrxFetcher:
    """pykrx 기반 실수집기. import 는 실제로 쓸 때만 한다."""

    def __init__(self) -> None:
        if not (os.getenv("KRX_ID") and os.getenv("KRX_PW")):
            raise RuntimeError(
                "pykrx 1.2.8+ 는 KRX 로그인이 필요하다. "
                "data.krx.co.kr 계정으로 KRX_ID / KRX_PW 환경변수를 설정할 것."
            )
        from pykrx import stock  # noqa: PLC0415 — 선택적 의존성

        self._stock = stock

    def ohlcv(self, ticker, start, end):
        return self._stock.get_market_ohlcv(start, end, ticker)

    def index_ohlcv(self, code, start, end):
        return self._stock.get_index_ohlcv(start, end, code)

    def trading_value(self, ticker, start, end):
        return self._stock.get_market_trading_value_by_date(start, end, ticker)

    def shorting(self, ticker, start, end):
        return self._stock.get_shorting_status_by_date(start, end, ticker)

    def fundamental(self, ticker, start, end):
        return self._stock.get_market_fundamental_by_date(start, end, ticker)

    def exhaustion(self, ticker, start, end):
        return self._stock.get_exhaustion_rates_of_foreign_investment_by_date(
            start, end, ticker
        )

    def name(self, ticker):
        return self._stock.get_market_ticker_name(ticker)


def _safe(call: Callable[[], Any], failures: dict[str, str], label: str):
    """수집 하나가 실패해도 나머지 리포트는 만든다. 실패는 삼키지 않고 기록한다."""
    try:
        return call()
    except Exception as exc:  # noqa: BLE001 — 어떤 수집 오류든 리포트에 남긴다
        failures[label] = f"{type(exc).__name__}: {exc}"
        return None


def analyze(ticker: str, fetcher: Fetcher, *, months: int = 12, days: int = 20) -> dict[str, Any]:
    end = date.today()
    start = end - timedelta(days=int(months * 30.5))
    s, e = start.strftime("%Y%m%d"), end.strftime("%Y%m%d")

    failures: dict[str, str] = {}
    report = build_report(
        ticker,
        _safe(lambda: fetcher.name(ticker), failures, "종목명"),
        ohlcv=_safe(lambda: fetcher.ohlcv(ticker, s, e), failures, "시세"),
        index_ohlcv=_safe(lambda: fetcher.index_ohlcv(KOSPI_INDEX, s, e), failures, "지수"),
        trading_value=_safe(lambda: fetcher.trading_value(ticker, s, e), failures, "수급"),
        shorting=_safe(lambda: fetcher.shorting(ticker, s, e), failures, "공매도"),
        fundamental=_safe(lambda: fetcher.fundamental(ticker, s, e), failures, "펀더멘털"),
        exhaustion=_safe(lambda: fetcher.exhaustion(ticker, s, e), failures, "외국인"),
        days=days,
    )
    report["period"] = {"from": s, "to": e}
    if failures:
        report["fetch_failures"] = failures
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="equalizer", description="코스피 종목 분석 리포트")
    parser.add_argument("ticker", help="6자리 종목코드 (예: 005930)")
    parser.add_argument("--months", type=int, default=12, help="조회 개월 수 (기본 12)")
    parser.add_argument("--days", type=int, default=20, help="신호 계산 창 (기본 20거래일)")
    args = parser.parse_args(argv)

    try:
        fetcher: Fetcher = PykrxFetcher()
    except (RuntimeError, ImportError) as exc:
        print(f"수집기를 만들 수 없다 — {exc}", file=sys.stderr)
        return 2

    print(json.dumps(analyze(args.ticker, fetcher, months=args.months, days=args.days),
                     ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
