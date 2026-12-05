"""MCP 출력 파싱과 CLI 조립 경로. 네트워크를 타지 않는다."""

from __future__ import annotations

import pandas as pd
import pytest

from equalizer.cli import analyze
from equalizer.io import frame_from_columns, frame_from_records


# --------------------------------------------------------------------------- #
# io — MCP 출력 파싱
# --------------------------------------------------------------------------- #

def test_레코드_배열을_날짜인덱스_프레임으로():
    df = frame_from_records(
        [{"날짜": "2026-09-01", "종가": "70,000"}, {"날짜": "2026-09-02", "종가": "71,500"}]
    )
    assert list(df.columns) == ["종가"]
    assert isinstance(df.index, pd.DatetimeIndex)
    assert float(df["종가"].iloc[-1]) == 71500.0


def test_영문_date_키도_인식한다():
    df = frame_from_records([{"date": "2026-09-01", "close": 100}])
    assert isinstance(df.index, pd.DatetimeIndex)
    assert "date" not in df.columns


def test_KRX_basDd_형식도_인식한다():
    df = frame_from_records([{"basDd": "20260901", "TDD_CLSPRC": "70,000"}])
    assert isinstance(df.index, pd.DatetimeIndex)
    assert float(df["TDD_CLSPRC"].iloc[0]) == 70000.0


def test_날짜컬럼이_없으면_원본을_유지한다():
    df = frame_from_records([{"종목명": "삼성전자", "종가": 70000}])
    assert not isinstance(df.index, pd.DatetimeIndex)
    assert "종목명" in df.columns


def test_문자열_컬럼은_숫자로_강제하지_않는다():
    df = frame_from_records([{"날짜": "2026-09-01", "종목명": "삼성전자", "종가": "70,000"}])
    assert df["종목명"].iloc[0] == "삼성전자"
    assert float(df["종가"].iloc[0]) == 70000.0


def test_빈_입력은_빈_프레임():
    assert frame_from_records([]).empty
    assert frame_from_columns({}).empty


def test_컬럼맵_형태도_받는다():
    df = frame_from_columns({"날짜": ["2026-09-01", "2026-09-02"], "종가": [100, 110]})
    assert isinstance(df.index, pd.DatetimeIndex)
    assert len(df) == 2


def test_파싱한_프레임이_분석함수에_그대로_들어간다():
    """io 와 kospi 사이에 형 변환이 더 필요 없어야 한다."""
    from equalizer import flow_score

    df = frame_from_records(
        [
            {"날짜": f"2026-08-{d:02d}", "기관합계": "5,000,000,000",
             "외국인합계": "3,000,000,000", "개인": "-8,000,000,000"}
            for d in range(3, 8)
        ]
    )
    sig = flow_score(df)
    assert sig.available
    assert sig.value == pytest.approx(0.5)


# --------------------------------------------------------------------------- #
# cli — 수집 실패를 삼키지 않는지
# --------------------------------------------------------------------------- #

class FakeFetcher:
    """수급만 주고 나머지는 터지는 수집기."""

    def __init__(self, blow_up: bool = True):
        self.blow_up = blow_up

    def _boom(self, *_):
        if self.blow_up:
            raise ConnectionError("CONNECT tunnel failed, response 403")
        return pd.DataFrame()

    def ohlcv(self, *a): return self._boom(*a)
    def index_ohlcv(self, *a): return self._boom(*a)
    def shorting(self, *a): return self._boom(*a)
    def fundamental(self, *a): return self._boom(*a)
    def exhaustion(self, *a): return self._boom(*a)
    def name(self, ticker): return "삼성전자"

    def trading_value(self, ticker, start, end):
        idx = pd.bdate_range("2026-08-03", periods=20)
        return pd.DataFrame(
            {"기관합계": [5e8] * 20, "외국인합계": [3e8] * 20, "개인": [-8e8] * 20}, index=idx
        )


def test_analyze_는_일부_수집이_실패해도_리포트를_만든다():
    report = analyze("005930", FakeFetcher())
    assert report["ticker"] == "005930"
    assert report["name"] == "삼성전자"
    assert report["coverage"]["확보"] == 1  # 수급만 성공


def test_analyze_는_실패를_기록하지_삼키지_않는다():
    report = analyze("005930", FakeFetcher())
    assert "fetch_failures" in report
    assert "시세" in report["fetch_failures"]
    assert "403" in report["fetch_failures"]["시세"]


def test_analyze_는_조회기간을_명시한다():
    report = analyze("005930", FakeFetcher(), months=6)
    assert len(report["period"]["from"]) == 8
    assert report["period"]["from"] < report["period"]["to"]


def test_analyze_결과는_JSON_직렬화된다():
    import json

    json.dumps(analyze("005930", FakeFetcher()), ensure_ascii=False, default=str)
