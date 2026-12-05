"""서버 도구 로직. KIS 를 호출하지 않는다."""

from __future__ import annotations

import pytest

import kis_mcp.server as srv
from kis_mcp.client import KisClient
from conftest import FakeTransport


@pytest.fixture(autouse=True)
def _reset():
    srv._client = None
    yield
    srv._client = None


def inject(payload, status: int = 200):
    t = FakeTransport()
    t.api_payload = payload
    t.api_status = status
    srv._client = KisClient("K", "S", transport=t)
    return t


def month_rows(closes):
    """(YYYYMMDD, 종가) 목록을 KIS 월봉 응답 모양으로."""
    return [
        {"stck_bsop_date": d, "stck_clpr": str(c), "stck_oprc": str(c),
         "stck_hgpr": str(c), "stck_lwpr": str(c), "acml_vol": "1000"}
        for d, c in closes
    ]


# --------------------------------------------------------------------------- #
# 수급
# --------------------------------------------------------------------------- #

def test_수급_정상_파싱():
    inject({"rt_cd": "0", "output": [{
        "stck_bsop_date": "20260902",
        "prsn_ntby_qty": "1,234", "frgn_ntby_qty": "-5,678", "orgn_ntby_qty": "-900",
        "prsn_ntby_tr_pbmn": "1000", "frgn_ntby_tr_pbmn": "-2000",
        "orgn_ntby_tr_pbmn": "-500",
    }]})
    r = srv.get_investor_flow("000660")
    row = r["rows"][0]
    assert row["개인_순매수_수량"] == 1234
    assert row["외국인_순매수_수량"] == -5678
    assert row["기관_순매수_수량"] == -900
    assert "_원본" not in row


def test_필드명이_바뀌면_삼키지_않고_원본을_남긴다():
    """KIS 가 필드명을 바꿔도 조용히 0 을 만들어내지 않아야 한다."""
    inject({"rt_cd": "0", "output": [{"stck_bsop_date": "20260902", "새이름": "999"}]})
    row = srv.get_investor_flow("000660")["rows"][0]
    assert row["_미확인_필드"]
    assert row["_원본"]["새이름"] == "999"


def test_수급_실패는_error로_돌려주고_예외를_던지지_않는다():
    inject({"rt_cd": "1", "msg1": "조회할 자료가 없습니다"})
    r = srv.get_investor_flow("999999")
    assert r["data"] is None
    assert "조회할 자료가 없습니다" in r["error"]


def test_일별수급_기준일_기본값은_오늘():
    t = inject({"rt_cd": "0", "output2": []})
    srv.get_investor_flow_daily("000660")
    assert len(t.api_calls[0]["params"]["FID_INPUT_DATE_1"]) == 8


# --------------------------------------------------------------------------- #
# 월봉 10MA — 유니버스 필터의 핵심
# --------------------------------------------------------------------------- #

def test_10MA_계산과_이격():
    closes = [(f"2025{m:02d}01", 100) for m in range(1, 11)]   # 완결 10개월 = 100
    closes.append(("20251101", 130))                            # 진행 중인 달
    inject({"rt_cd": "0", "output2": month_rows(closes)})
    r = srv.get_monthly_candles("000660")
    assert r["ma10"] == 100.0
    assert r["현재가"] == 130
    assert r["이격_퍼센트"] == 30.0
    assert r["10MA_위"] is True


def test_진행중인_달은_평균에서_뺀다():
    """이번 달 종가를 평균에 넣으면 자기 자신과 비교하게 된다."""
    closes = [(f"2025{m:02d}01", 100) for m in range(1, 11)] + [("20251101", 1000)]
    inject({"rt_cd": "0", "output2": month_rows(closes)})
    assert srv.get_monthly_candles("000660")["ma10"] == 100.0


def test_10MA_아래도_판정한다():
    closes = [(f"2025{m:02d}01", 100) for m in range(1, 11)] + [("20251101", 80)]
    inject({"rt_cd": "0", "output2": month_rows(closes)})
    r = srv.get_monthly_candles("000660")
    assert r["10MA_위"] is False
    assert r["이격_퍼센트"] == -20.0


def test_완결월봉이_모자라면_계산하지_않고_사유를_남긴다():
    closes = [(f"2025{m:02d}01", 100) for m in range(1, 6)]
    inject({"rt_cd": "0", "output2": month_rows(closes)})
    r = srv.get_monthly_candles("000660")
    assert r["ma10"] is None
    assert "부족" in r["ma10_사유"]


def test_종가가_없는_봉은_건너뛴다():
    rows = month_rows([("20250101", 100)]) + [{"stck_bsop_date": "20250201", "stck_clpr": ""}]
    inject({"rt_cd": "0", "output2": rows})
    assert len(srv.get_monthly_candles("000660")["candles"]) == 1


def test_월봉_요청_파라미터가_올바르다():
    t = inject({"rt_cd": "0", "output2": []})
    srv.get_monthly_candles("000660", months=24)
    p = t.api_calls[0]["params"]
    assert p["FID_PERIOD_DIV_CODE"] == "M"
    assert p["FID_INPUT_ISCD"] == "000660"
    assert p["FID_COND_MRKT_DIV_CODE"] == "J"
    assert t.api_calls[0]["headers"]["tr_id"] == "FHKST03010100"


@pytest.mark.parametrize("req,clamped", [(1, 12), (5, 12), (24, 24), (100, 100), (500, 100)])
def test_조회_개월수는_12에서_100으로_묶인다(req, clamped):
    """KIS 는 한 번에 100건까지만 준다. 그 위로 요청하면 조용히 잘리므로 미리 묶는다."""
    from datetime import date, datetime

    t = inject({"rt_cd": "0", "output2": []})
    srv.get_monthly_candles("000660", months=req)
    p = t.api_calls[0]["params"]
    d1 = datetime.strptime(p["FID_INPUT_DATE_1"], "%Y%m%d").date()
    d2 = datetime.strptime(p["FID_INPUT_DATE_2"], "%Y%m%d").date()
    assert d2 == date.today()
    # 서버는 months * 31.5 일을 거슬러 올라간다.
    assert (d2 - d1).days == int(clamped * 31.5)


# --------------------------------------------------------------------------- #
# health
# --------------------------------------------------------------------------- #

def test_health는_조회전용임을_명시한다():
    h = srv.health()
    assert h["ok"] and h["read_only"] is True
    assert not any("order" in t for t in h["tools"])


def test_health는_자격증명_값을_노출하지_않는다(monkeypatch):
    monkeypatch.setenv("KIS_APP_KEY", "SECRET_KEY_VALUE")
    monkeypatch.setenv("KIS_APP_SECRET", "SECRET_SECRET_VALUE")
    assert "SECRET_KEY_VALUE" not in str(srv.health())


def test_main_refuses_without_path_token(monkeypatch):
    """토큰 없이 공개 /mcp 로 뜨면 안 된다."""
    import pytest

    from kis_mcp import server

    monkeypatch.delenv("MCP_PATH_TOKEN", raising=False)
    monkeypatch.setattr(server.mcp, "run", lambda **kw: pytest.fail("기동하면 안 된다"))
    with pytest.raises(SystemExit):
        server.main()


def test_main_uses_token_path(monkeypatch):
    from kis_mcp import server

    called = {}
    monkeypatch.setenv("MCP_PATH_TOKEN", "/abc123/")
    monkeypatch.setattr(server.mcp, "run", lambda **kw: called.update(kw))
    server.main()
    assert server.mcp.settings.streamable_http_path == "/abc123/mcp"
    assert called == {"transport": "streamable-http"}


def test_today_kst_uses_korean_date(monkeypatch):
    """UTC 23:30 은 한국으로 다음 날 08:30 이다."""
    from datetime import datetime as real_dt, timezone

    from kis_mcp import server

    class FakeDT(real_dt):
        @classmethod
        def now(cls, tz=None):
            return real_dt(2026, 12, 4, 23, 30, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(server, "datetime", FakeDT)
    assert server.today_kst().isoformat() == "2026-12-05"
