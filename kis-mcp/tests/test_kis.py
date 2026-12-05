"""네트워크 없이 도는 테스트. KIS 응답을 가짜 transport 로 주입한다."""

from __future__ import annotations

import pytest

from conftest import FakeResponse, FakeTransport
from kis_mcp.client import DEMO_BASE, REAL_BASE, KisClient, KisError


def make(**kw) -> tuple[KisClient, FakeTransport]:
    t = FakeTransport(**kw)
    return KisClient("KEY", "SECRET", transport=t), t


# --------------------------------------------------------------------------- #
# 인증 · 토큰 캐시
# --------------------------------------------------------------------------- #

def test_자격증명이_없으면_생성부터_거부한다():
    with pytest.raises(ValueError):
        KisClient("", "SECRET")
    with pytest.raises(ValueError):
        KisClient("KEY", "")


def test_토큰은_한_번만_발급하고_재사용한다():
    """KIS 는 토큰 발급을 분당 1회로 막는다. 캐시가 깨지면 즉시 장애다."""
    c, t = make()
    c.call("investor", {"FID_INPUT_ISCD": "000660"})
    c.call("investor", {"FID_INPUT_ISCD": "005930"})
    assert len(t.token_calls) == 1
    assert len(t.api_calls) == 2


def test_만료가_임박하면_다시_발급한다():
    # TTL 60초 → 5분 여유 규칙에 걸려 매번 새로 받는다.
    c, t = make(token_ttl=60)
    c.call("investor", {"FID_INPUT_ISCD": "000660"})
    c.call("investor", {"FID_INPUT_ISCD": "000660"})
    assert len(t.token_calls) == 2


def test_토큰_응답에_access_token이_없으면_에러():
    c, t = make()
    t.calls.clear()

    def bad(**kw):
        t.calls.append(kw)
        return FakeResponse(200, {"msg1": "권한 없음"})

    c._request = bad
    with pytest.raises(KisError, match="access_token"):
        c.call("investor", {"FID_INPUT_ISCD": "000660"})


def test_인증_헤더가_모두_실린다():
    c, t = make()
    c.call("investor", {"FID_INPUT_ISCD": "000660"})
    h = t.api_calls[0]["headers"]
    assert h["authorization"].startswith("Bearer ")
    assert h["appkey"] == "KEY" and h["appsecret"] == "SECRET"
    assert h["tr_id"] == "FHKST01010900"
    assert h["custtype"] == "P"


# --------------------------------------------------------------------------- #
# 엔드포인트 화이트리스트 — 주문 차단
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "name",
    ["order", "order-cash", "주문", "/uapi/domestic-stock/v1/trading/order-cash", ""],
)
def test_허용목록에_없는_엔드포인트는_거부한다(name):
    """주문 계열이 실수로라도 뚫리면 안 된다."""
    c, _ = make()
    with pytest.raises(KisError, match="허용되지 않은"):
        c.call(name, {})


def test_허용된_세_개만_존재한다():
    from kis_mcp.client import ENDPOINTS

    assert set(ENDPOINTS) == {"investor", "investor_daily", "chart"}
    assert all("order" not in p for p, _ in ENDPOINTS.values())


# --------------------------------------------------------------------------- #
# 응답 처리
# --------------------------------------------------------------------------- #

def test_rt_cd가_0이_아니면_실패로_본다():
    """KIS 는 실패도 HTTP 200 으로 준다. rt_cd 를 안 보면 조용히 틀린다."""
    c, t = make()
    t.api_payload = {"rt_cd": "1", "msg1": "조회할 자료가 없습니다"}
    with pytest.raises(KisError, match="조회할 자료가 없습니다"):
        c.call("investor", {"FID_INPUT_ISCD": "000660"})


def test_HTTP_에러도_에러로_올린다():
    c, t = make()
    t.api_status = 500
    t.api_payload = {"msg": "server error"}
    with pytest.raises(KisError, match="500"):
        c.call("investor", {"FID_INPUT_ISCD": "000660"})


def test_모의도메인_선택():
    c = KisClient("K", "S", base=DEMO_BASE, transport=FakeTransport())
    assert c._base == DEMO_BASE
    assert REAL_BASE != DEMO_BASE
