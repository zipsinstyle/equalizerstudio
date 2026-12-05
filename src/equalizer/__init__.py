"""코스피 종목 분석 지표.

MCP 서버(pykrx-mcp / openkrx-mcp / korea-stock-mcp)가 가져온 KRX 원자료를
해석 가능한 신호로 환산한다. 이 패키지는 네트워크를 타지 않는 순수 계산만 담당하므로
데이터 출처가 무엇이든 동일하게 동작하고, 오프라인에서 그대로 테스트된다.
"""

from equalizer.kospi import (
    Signal,
    build_report,
    flow_score,
    foreign_room,
    relative_strength,
    risk_flags,
    short_pressure,
    valuation_band,
)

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
