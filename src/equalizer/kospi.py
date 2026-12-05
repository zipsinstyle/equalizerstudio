"""코스피 종목 분석 지표.

설계 원칙 세 가지를 코드로 강제한다.

1. **결측은 결측으로 남긴다.** 데이터가 없거나 표본이 모자라면 기본값을 채우지 않고
   ``Signal.available = False`` 와 사유를 돌려준다. 0 이나 평균으로 메우면 이후 리포트가
   조용히 거짓말을 한다.
2. **근거를 항상 동봉한다.** 모든 신호는 ``basis`` 에 계산 기간·표본 수·사용 컬럼을 담는다.
   리포트를 읽는 쪽이 숫자만 보고 판단하지 않도록 한다.
3. **권고하지 않는다.** 각 신호는 관측된 사실만 서술하고 매수·매도·비중을 말하지 않는다.

입력 DataFrame 은 pykrx 출력 형태를 그대로 받는다(인덱스=날짜, 컬럼=한글). MCP 서버가
어느 것이든 같은 원자료를 주므로 이 계층은 데이터 출처와 무관하게 동작한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

__all__ = [
    "Signal",
    "build_report",
    "flow_score",
    "foreign_room",
    "relative_strength",
    "risk_flags",
    "short_pressure",
    "valuation_band",
]


@dataclass(frozen=True)
class Signal:
    """단일 지표 하나의 관측 결과."""

    name: str
    value: float | None
    unit: str
    verdict: str
    basis: dict[str, Any] = field(default_factory=dict)
    available: bool = True
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "verdict": self.verdict,
            "basis": self.basis,
            "available": self.available,
            "reason": self.reason,
        }


def _missing(name: str, unit: str, reason: str) -> Signal:
    return Signal(
        name=name,
        value=None,
        unit=unit,
        verdict="판단 불가",
        available=False,
        reason=reason,
    )


def _check(df: pd.DataFrame | None, columns: tuple[str, ...], min_rows: int) -> str | None:
    """입력이 계산에 쓸 만한지 본다. 문제가 있으면 사유 문자열, 없으면 None."""
    if df is None or len(df) == 0:
        return "입력 데이터가 비어 있음"
    missing = [c for c in columns if c not in df.columns]
    if missing:
        return f"필요한 컬럼 없음: {', '.join(missing)}"
    if len(df) < min_rows:
        return f"표본 부족: {len(df)}행 (최소 {min_rows}행 필요)"
    return None


def _tail(df: pd.DataFrame, days: int) -> pd.DataFrame:
    return df.sort_index().tail(days)


# --------------------------------------------------------------------------- #
# 1. 투자자 수급
# --------------------------------------------------------------------------- #

FLOW_COLUMNS = ("기관합계", "외국인합계", "개인")


def flow_score(trading_value: pd.DataFrame, days: int = 20) -> Signal:
    """외국인·기관 순매수 쏠림도.

    코스피에서 가장 고유한 신호다. 미국 데이터에는 투자자 주체별 순매수가 없다.
    외국인+기관 순매수 합을 같은 기간 3주체 순매수 절대값 합으로 나눠 -1~+1 로 정규화한다.
    +1 에 가까울수록 기관성 자금이 일방적으로 사들였다는 뜻이고, -1 이면 그 반대다.

    개인 순매수는 정규화 분모에만 쓴다. 3주체 합은 항상 0 에 가까우므로
    개인을 분자에 넣으면 신호가 상쇄돼 사라진다.
    """
    name = "투자자 수급"
    reason = _check(trading_value, FLOW_COLUMNS, min_rows=1)
    if reason:
        return _missing(name, "score", reason)

    window = _tail(trading_value, days)
    inst = float(window["기관합계"].sum())
    frgn = float(window["외국인합계"].sum())
    indiv = float(window["개인"].sum())

    scale = abs(inst) + abs(frgn) + abs(indiv)
    if scale == 0:
        return _missing(name, "score", f"최근 {len(window)}일 순매수가 전 주체 0")

    score = (inst + frgn) / scale
    smart = inst + frgn

    if score >= 0.30:
        verdict = f"외국인·기관이 {len(window)}일간 순매수 우위 (합계 {smart / 1e8:,.0f}억)"
    elif score <= -0.30:
        verdict = f"외국인·기관이 {len(window)}일간 순매도 우위 (합계 {smart / 1e8:,.0f}억)"
    else:
        verdict = f"뚜렷한 쏠림 없음 (합계 {smart / 1e8:,.0f}억)"

    return Signal(
        name=name,
        value=round(score, 4),
        unit="score(-1~1)",
        verdict=verdict,
        basis={
            "기간_일": len(window),
            "요청_일": days,
            "기관합계_원": inst,
            "외국인합계_원": frgn,
            "개인_원": indiv,
            "시작일": str(window.index[0]),
            "종료일": str(window.index[-1]),
        },
    )


# --------------------------------------------------------------------------- #
# 2. 공매도 압력
# --------------------------------------------------------------------------- #

SHORT_COLUMNS = ("공매도", "잔고")


def short_pressure(shorting: pd.DataFrame, days: int = 20) -> Signal:
    """공매도 잔고 증감률.

    최근 ``days`` 평균 잔고를 직전 같은 길이 구간의 평균과 비교한다.
    잔고는 되사야 할 물량이므로 절대 수준보다 방향이 읽을 거리가 많다.
    """
    name = "공매도 압력"
    reason = _check(shorting, SHORT_COLUMNS, min_rows=2)
    if reason:
        return _missing(name, "%", reason)

    ordered = shorting.sort_index()
    if len(ordered) < days * 2:
        # 두 구간을 나눌 수 없으면 가진 만큼 반으로 쪼갠다. 기간은 basis 에 남긴다.
        half = len(ordered) // 2
        prev, curr = ordered.iloc[:half], ordered.iloc[half:]
    else:
        prev, curr = ordered.iloc[-days * 2 : -days], ordered.iloc[-days:]

    prev_avg = float(prev["잔고"].mean())
    curr_avg = float(curr["잔고"].mean())

    if prev_avg == 0:
        return _missing(name, "%", "직전 구간 공매도 잔고가 0이라 증감률을 낼 수 없음")

    change = (curr_avg - prev_avg) / prev_avg * 100

    if change >= 20:
        verdict = f"공매도 잔고 {change:+.1f}% — 뚜렷하게 늘어남"
    elif change <= -20:
        verdict = f"공매도 잔고 {change:+.1f}% — 뚜렷하게 줄어듦"
    else:
        verdict = f"공매도 잔고 {change:+.1f}% — 큰 변화 없음"

    return Signal(
        name=name,
        value=round(change, 2),
        unit="%",
        verdict=verdict,
        basis={
            "직전구간_평균잔고": prev_avg,
            "최근구간_평균잔고": curr_avg,
            "구간길이_일": len(curr),
            "요청_일": days,
        },
    )


# --------------------------------------------------------------------------- #
# 3. 밸류에이션 밴드
# --------------------------------------------------------------------------- #

def valuation_band(fundamental: pd.DataFrame, metric: str = "PER") -> Signal:
    """현재 PER/PBR 이 자기 과거 분포의 어느 분위인지.

    절대 수치로 싸다/비싸다를 말하지 않는다. 같은 종목의 과거 밴드 안에서 어디에
    서 있는지만 본다. 업종·성장률이 다른 종목끼리 PER 을 비교하는 실수를 피하기 위해서다.

    적자 기업은 pykrx 가 PER 을 0 으로 돌려주므로 양수만 남겨 계산한다.
    """
    name = f"{metric} 밴드 위치"
    reason = _check(fundamental, (metric,), min_rows=2)
    if reason:
        return _missing(name, "percentile", reason)

    series = pd.to_numeric(fundamental[metric], errors="coerce")
    series = series[series > 0].dropna()

    if len(series) < 2:
        return _missing(
            name,
            "percentile",
            f"유효한 {metric} 표본 부족: {len(series)}개 (적자 구간은 0으로 들어와 제외됨)",
        )

    current = float(series.iloc[-1])
    history = series.iloc[:-1]
    pct = float((history < current).mean())

    if pct >= 0.8:
        verdict = f"{metric} {current:.2f} — 과거 {len(history)}개 관측치의 상위 {(1 - pct) * 100:.0f}% 구간"
    elif pct <= 0.2:
        verdict = f"{metric} {current:.2f} — 과거 {len(history)}개 관측치의 하위 {pct * 100:.0f}% 구간"
    else:
        verdict = f"{metric} {current:.2f} — 과거 밴드 중간 구간 ({pct * 100:.0f}분위)"

    return Signal(
        name=name,
        value=round(pct, 4),
        unit="percentile(0~1)",
        verdict=verdict,
        basis={
            "현재값": current,
            "표본수": len(history),
            "최저": float(history.min()),
            "중앙": float(history.median()),
            "최고": float(history.max()),
        },
    )


# --------------------------------------------------------------------------- #
# 4. 지수 대비 상대강도
# --------------------------------------------------------------------------- #

def relative_strength(
    stock_ohlcv: pd.DataFrame,
    index_ohlcv: pd.DataFrame,
    days: int = 60,
) -> Signal:
    """같은 기간 코스피 지수 대비 초과수익.

    지수가 20% 오른 장에서 종목이 10% 올랐다면 그건 상승이 아니라 부진이다.
    두 계열의 겹치는 날짜만 써서 휴장일 차이로 기간이 어긋나는 것을 막는다.
    """
    name = "지수 대비 상대강도"
    for label, df in (("종목", stock_ohlcv), ("지수", index_ohlcv)):
        reason = _check(df, ("종가",), min_rows=2)
        if reason:
            return _missing(name, "%p", f"{label} 데이터 — {reason}")

    common = stock_ohlcv.index.intersection(index_ohlcv.index)
    if len(common) < 2:
        return _missing(name, "%p", f"종목·지수 공통 거래일 부족: {len(common)}일")

    common = sorted(common)[-days:]
    stock = pd.to_numeric(stock_ohlcv.loc[common, "종가"], errors="coerce").dropna()
    index = pd.to_numeric(index_ohlcv.loc[common, "종가"], errors="coerce").dropna()

    if len(stock) < 2 or len(index) < 2:
        return _missing(name, "%p", "종가를 숫자로 변환한 뒤 표본 부족")
    if stock.iloc[0] == 0 or index.iloc[0] == 0:
        return _missing(name, "%p", "기준일 종가가 0")

    stock_ret = (stock.iloc[-1] / stock.iloc[0] - 1) * 100
    index_ret = (index.iloc[-1] / index.iloc[0] - 1) * 100
    excess = stock_ret - index_ret

    verdict = (
        f"{len(stock)}거래일 종목 {stock_ret:+.1f}% vs 지수 {index_ret:+.1f}% "
        f"→ 초과 {excess:+.1f}%p"
    )

    return Signal(
        name=name,
        value=round(float(excess), 2),
        unit="%p",
        verdict=verdict,
        basis={
            "종목수익률_%": round(float(stock_ret), 2),
            "지수수익률_%": round(float(index_ret), 2),
            "공통거래일": len(stock),
            "요청_일": days,
            "시작일": str(stock.index[0]),
            "종료일": str(stock.index[-1]),
        },
    )


# --------------------------------------------------------------------------- #
# 5. 외국인 한도소진률
# --------------------------------------------------------------------------- #

def foreign_room(exhaustion: pd.DataFrame, days: int = 20) -> Signal:
    """외국인 한도소진률의 최근 변화.

    지분율과 달리 한도 대비 소진률은 더 살 수 있는 여지가 얼마나 남았는지를 같이 보여준다.
    """
    name = "외국인 한도소진률"
    reason = _check(exhaustion, ("한도소진률",), min_rows=2)
    if reason:
        return _missing(name, "%p", reason)

    series = pd.to_numeric(exhaustion.sort_index()["한도소진률"], errors="coerce").dropna()
    if len(series) < 2:
        return _missing(name, "%p", f"유효 표본 부족: {len(series)}개")

    window = series.tail(days)
    change = float(window.iloc[-1] - window.iloc[0])
    current = float(window.iloc[-1])

    if change >= 1.0:
        verdict = f"소진률 {current:.2f}% ({change:+.2f}%p) — 외국인 보유 확대"
    elif change <= -1.0:
        verdict = f"소진률 {current:.2f}% ({change:+.2f}%p) — 외국인 보유 축소"
    else:
        verdict = f"소진률 {current:.2f}% ({change:+.2f}%p) — 보합"

    return Signal(
        name=name,
        value=round(change, 2),
        unit="%p",
        verdict=verdict,
        basis={
            "현재_소진률_%": current,
            "구간시작_소진률_%": float(window.iloc[0]),
            "구간길이_일": len(window),
            "요청_일": days,
        },
    )


# --------------------------------------------------------------------------- #
# 6. 리스크 플래그 & 리포트 조립
# --------------------------------------------------------------------------- #

def risk_flags(signals: list[Signal]) -> list[str]:
    """관측된 신호 중 주의해서 볼 것만 골라 문장으로 세운다.

    점수를 합산하지 않는다. 성격이 다른 지표를 더하면 근거가 사라지고 숫자만 남는다.
    """
    flags: list[str] = []
    by_name = {s.name: s for s in signals if s.available and s.value is not None}

    flow = by_name.get("투자자 수급")
    if flow is not None and flow.value <= -0.30:
        flags.append(f"외국인·기관 순매도 우위 (수급 스코어 {flow.value:+.2f})")

    short = by_name.get("공매도 압력")
    if short is not None and short.value >= 20:
        flags.append(f"공매도 잔고 급증 ({short.value:+.1f}%)")

    per = by_name.get("PER 밴드 위치")
    if per is not None and per.value >= 0.8:
        flags.append(f"PER이 과거 밴드 상단 ({per.value * 100:.0f}분위)")

    rs = by_name.get("지수 대비 상대강도")
    if rs is not None and rs.value <= -10:
        flags.append(f"지수 대비 부진 ({rs.value:+.1f}%p)")

    frgn = by_name.get("외국인 한도소진률")
    if frgn is not None and frgn.value <= -1.0:
        flags.append(f"외국인 보유 축소 ({frgn.value:+.2f}%p)")

    return flags


def build_report(
    ticker: str,
    name: str | None = None,
    *,
    ohlcv: pd.DataFrame | None = None,
    index_ohlcv: pd.DataFrame | None = None,
    trading_value: pd.DataFrame | None = None,
    shorting: pd.DataFrame | None = None,
    fundamental: pd.DataFrame | None = None,
    exhaustion: pd.DataFrame | None = None,
    days: int = 20,
) -> dict[str, Any]:
    """가진 자료만으로 리포트를 조립한다.

    빠진 입력은 건너뛰지 않고 ``available=False`` 신호로 남긴다. 리포트를 읽는 쪽이
    "그 지표는 안 봤다"와 "봤는데 특이사항 없다"를 구분할 수 있어야 한다.
    """
    signals = [
        flow_score(trading_value, days=days)
        if trading_value is not None
        else _missing("투자자 수급", "score", "투자자별 거래대금 데이터 미제공"),
        short_pressure(shorting, days=days)
        if shorting is not None
        else _missing("공매도 압력", "%", "공매도 데이터 미제공"),
        valuation_band(fundamental, metric="PER")
        if fundamental is not None
        else _missing("PER 밴드 위치", "percentile", "펀더멘털 데이터 미제공"),
        valuation_band(fundamental, metric="PBR")
        if fundamental is not None
        else _missing("PBR 밴드 위치", "percentile", "펀더멘털 데이터 미제공"),
        relative_strength(ohlcv, index_ohlcv, days=max(days, 60))
        if ohlcv is not None and index_ohlcv is not None
        else _missing("지수 대비 상대강도", "%p", "종목 또는 지수 시세 미제공"),
        foreign_room(exhaustion, days=days)
        if exhaustion is not None
        else _missing("외국인 한도소진률", "%p", "외국인 보유 데이터 미제공"),
    ]

    covered = [s for s in signals if s.available]

    return {
        "ticker": ticker,
        "name": name,
        "signals": [s.as_dict() for s in signals],
        "risk_flags": risk_flags(signals),
        "coverage": {
            "확보": len(covered),
            "전체": len(signals),
            "누락": [
                {"지표": s.name, "사유": s.reason} for s in signals if not s.available
            ],
        },
        "disclaimer": (
            "공시·시세 데이터의 산술 가공 결과이며 투자 자문이 아니다. "
            "매수·매도·비중 판단을 제공하지 않는다."
        ),
    }
