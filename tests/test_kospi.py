"""외부 API 없이 도는 테스트. 합성 DataFrame 으로 경계 조건까지 고정한다."""

from __future__ import annotations

import pandas as pd
import pytest

from equalizer import (
    build_report,
    flow_score,
    foreign_room,
    relative_strength,
    risk_flags,
    short_pressure,
    valuation_band,
)


def dates(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range("2026-06-01", periods=n)


# --------------------------------------------------------------------------- #
# 투자자 수급
# --------------------------------------------------------------------------- #

def test_flow_score_기관성_매수_우위면_양수():
    idx = dates(20)
    df = pd.DataFrame(
        {"기관합계": [50e8] * 20, "외국인합계": [30e8] * 20, "개인": [-80e8] * 20},
        index=idx,
    )
    sig = flow_score(df)
    assert sig.available
    assert sig.value == pytest.approx(0.5)
    assert "순매수 우위" in sig.verdict
    assert sig.basis["기간_일"] == 20


def test_flow_score_기관성_매도_우위면_음수():
    idx = dates(20)
    df = pd.DataFrame(
        {"기관합계": [-50e8] * 20, "외국인합계": [-30e8] * 20, "개인": [80e8] * 20},
        index=idx,
    )
    sig = flow_score(df)
    assert sig.value == pytest.approx(-0.5)
    assert "순매도 우위" in sig.verdict


def test_flow_score_전주체_0이면_결측():
    idx = dates(5)
    df = pd.DataFrame({"기관합계": [0] * 5, "외국인합계": [0] * 5, "개인": [0] * 5}, index=idx)
    sig = flow_score(df)
    assert not sig.available
    assert "순매수가 전 주체 0" in sig.reason


def test_flow_score_컬럼_누락이면_사유를_밝힌다():
    df = pd.DataFrame({"기관합계": [1.0]}, index=dates(1))
    sig = flow_score(df)
    assert not sig.available
    assert "외국인합계" in sig.reason


def test_flow_score_빈_입력():
    sig = flow_score(pd.DataFrame())
    assert not sig.available
    assert sig.value is None


def test_flow_score_요청기간보다_짧아도_가진만큼_쓰고_기록한다():
    idx = dates(5)
    df = pd.DataFrame(
        {"기관합계": [10e8] * 5, "외국인합계": [10e8] * 5, "개인": [-20e8] * 5}, index=idx
    )
    sig = flow_score(df, days=20)
    assert sig.available
    assert sig.basis["기간_일"] == 5
    assert sig.basis["요청_일"] == 20


# --------------------------------------------------------------------------- #
# 공매도
# --------------------------------------------------------------------------- #

def test_short_pressure_잔고_증가():
    idx = dates(40)
    df = pd.DataFrame({"공매도": [1] * 40, "잔고": [100] * 20 + [150] * 20}, index=idx)
    sig = short_pressure(df, days=20)
    assert sig.value == pytest.approx(50.0)
    assert "늘어남" in sig.verdict


def test_short_pressure_잔고_감소():
    idx = dates(40)
    df = pd.DataFrame({"공매도": [1] * 40, "잔고": [200] * 20 + [100] * 20}, index=idx)
    sig = short_pressure(df, days=20)
    assert sig.value == pytest.approx(-50.0)
    assert "줄어듦" in sig.verdict


def test_short_pressure_직전구간_0이면_결측():
    idx = dates(40)
    df = pd.DataFrame({"공매도": [1] * 40, "잔고": [0] * 20 + [150] * 20}, index=idx)
    sig = short_pressure(df, days=20)
    assert not sig.available
    assert "0이라" in sig.reason


def test_short_pressure_표본이_짧으면_반으로_쪼갠다():
    idx = dates(10)
    df = pd.DataFrame({"공매도": [1] * 10, "잔고": [100] * 5 + [120] * 5}, index=idx)
    sig = short_pressure(df, days=20)
    assert sig.available
    assert sig.value == pytest.approx(20.0)
    assert sig.basis["구간길이_일"] == 5


# --------------------------------------------------------------------------- #
# 밸류에이션 밴드
# --------------------------------------------------------------------------- #

def test_valuation_band_상단():
    df = pd.DataFrame({"PER": [10, 11, 12, 13, 30]}, index=dates(5))
    sig = valuation_band(df, "PER")
    assert sig.value == pytest.approx(1.0)
    assert "상위" in sig.verdict


def test_valuation_band_하단():
    df = pd.DataFrame({"PER": [20, 21, 22, 23, 5]}, index=dates(5))
    sig = valuation_band(df, "PER")
    assert sig.value == pytest.approx(0.0)
    assert "하위" in sig.verdict


def test_valuation_band_적자구간_0은_표본에서_빠진다():
    # pykrx 는 적자 기업 PER 을 0 으로 준다. 0 을 그대로 쓰면 밴드가 무너진다.
    df = pd.DataFrame({"PER": [0, 0, 0, 10, 12]}, index=dates(5))
    sig = valuation_band(df, "PER")
    assert sig.available
    assert sig.basis["표본수"] == 1
    assert sig.basis["최저"] == pytest.approx(10.0)


def test_valuation_band_유효표본이_모자라면_결측():
    df = pd.DataFrame({"PER": [0, 0, 0, 0, 15]}, index=dates(5))
    sig = valuation_band(df, "PER")
    assert not sig.available
    assert "적자 구간" in sig.reason


def test_valuation_band_PBR도_같은_경로():
    df = pd.DataFrame({"PBR": [1.0, 1.1, 1.2, 2.5]}, index=dates(4))
    sig = valuation_band(df, "PBR")
    assert sig.name == "PBR 밴드 위치"
    assert sig.value == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# 상대강도
# --------------------------------------------------------------------------- #

def test_relative_strength_초과수익():
    idx = dates(10)
    stock = pd.DataFrame({"종가": [100 + i * 2 for i in range(10)]}, index=idx)
    index_df = pd.DataFrame({"종가": [100 + i for i in range(10)]}, index=idx)
    sig = relative_strength(stock, index_df)
    assert sig.available
    assert sig.value == pytest.approx(9.0)
    assert sig.basis["공통거래일"] == 10


def test_relative_strength_지수가_더_오르면_음수():
    idx = dates(10)
    stock = pd.DataFrame({"종가": [100 + i for i in range(10)]}, index=idx)
    index_df = pd.DataFrame({"종가": [100 + i * 3 for i in range(10)]}, index=idx)
    sig = relative_strength(stock, index_df)
    assert sig.value < 0


def test_relative_strength_겹치는_거래일이_없으면_결측():
    stock = pd.DataFrame({"종가": [100, 110]}, index=pd.bdate_range("2026-06-01", periods=2))
    index_df = pd.DataFrame({"종가": [100, 105]}, index=pd.bdate_range("2026-09-01", periods=2))
    sig = relative_strength(stock, index_df)
    assert not sig.available
    assert "공통 거래일 부족" in sig.reason


def test_relative_strength_휴장일_차이는_교집합으로_흡수된다():
    stock = pd.DataFrame({"종가": [100, 105, 110]}, index=dates(3))
    index_df = pd.DataFrame({"종가": [100, 102, 104, 106]}, index=dates(4))
    sig = relative_strength(stock, index_df)
    assert sig.available
    assert sig.basis["공통거래일"] == 3


def test_relative_strength_기준일_종가가_0이면_결측():
    idx = dates(3)
    stock = pd.DataFrame({"종가": [0, 105, 110]}, index=idx)
    index_df = pd.DataFrame({"종가": [100, 102, 104]}, index=idx)
    sig = relative_strength(stock, index_df)
    assert not sig.available


# --------------------------------------------------------------------------- #
# 외국인 한도소진률
# --------------------------------------------------------------------------- #

def test_foreign_room_확대():
    df = pd.DataFrame({"한도소진률": [50.0, 51.0, 53.0]}, index=dates(3))
    sig = foreign_room(df)
    assert sig.value == pytest.approx(3.0)
    assert "확대" in sig.verdict


def test_foreign_room_축소():
    df = pd.DataFrame({"한도소진률": [53.0, 51.0, 50.0]}, index=dates(3))
    sig = foreign_room(df)
    assert sig.value == pytest.approx(-3.0)
    assert "축소" in sig.verdict


def test_foreign_room_보합():
    df = pd.DataFrame({"한도소진률": [50.0, 50.2, 50.3]}, index=dates(3))
    sig = foreign_room(df)
    assert "보합" in sig.verdict


# --------------------------------------------------------------------------- #
# 리스크 플래그 · 리포트
# --------------------------------------------------------------------------- #

def test_risk_flags_결측신호는_플래그를_만들지_않는다():
    from equalizer.kospi import _missing

    assert risk_flags([_missing("투자자 수급", "score", "데이터 없음")]) == []


def test_risk_flags_악재_신호를_모은다():
    idx = dates(40)
    flow = flow_score(
        pd.DataFrame(
            {"기관합계": [-50e8] * 40, "외국인합계": [-30e8] * 40, "개인": [80e8] * 40},
            index=idx,
        )
    )
    short = short_pressure(
        pd.DataFrame({"공매도": [1] * 40, "잔고": [100] * 20 + [200] * 20}, index=idx),
        days=20,
    )
    flags = risk_flags([flow, short])
    assert len(flags) == 2
    assert any("순매도 우위" in f for f in flags)
    assert any("공매도 잔고 급증" in f for f in flags)


def test_build_report_입력이_없어도_구조를_유지하고_누락을_밝힌다():
    report = build_report("005930", "삼성전자")
    assert report["ticker"] == "005930"
    assert report["coverage"]["확보"] == 0
    assert report["coverage"]["전체"] == 6
    assert len(report["coverage"]["누락"]) == 6
    assert all(item["사유"] for item in report["coverage"]["누락"])
    assert "투자 자문이 아니다" in report["disclaimer"]


def test_build_report_부분_입력이면_확보와_누락이_같이_남는다():
    idx = dates(20)
    report = build_report(
        "005930",
        "삼성전자",
        trading_value=pd.DataFrame(
            {"기관합계": [10e8] * 20, "외국인합계": [10e8] * 20, "개인": [-20e8] * 20},
            index=idx,
        ),
        fundamental=pd.DataFrame({"PER": range(10, 30), "PBR": [1.0] * 20}, index=idx),
    )
    assert report["coverage"]["확보"] == 3  # 수급 + PER + PBR
    누락지표 = {item["지표"] for item in report["coverage"]["누락"]}
    assert "공매도 압력" in 누락지표
    assert "지수 대비 상대강도" in 누락지표


def test_signal_as_dict_는_직렬화_가능한_형태():
    import json

    sig = flow_score(
        pd.DataFrame(
            {"기관합계": [1e8], "외국인합계": [1e8], "개인": [-2e8]}, index=dates(1)
        )
    )
    json.dumps(sig.as_dict(), ensure_ascii=False)  # 예외가 나지 않아야 한다
