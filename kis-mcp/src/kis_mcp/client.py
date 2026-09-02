"""한국투자증권(KIS) OpenAPI 클라이언트.

노출 범위를 **조회 전용**으로 못박는다. 주문·정정·취소 엔드포인트는 이 파일에
존재하지 않으며, 추가해서도 안 된다. 공개 URL 뒤에서 도는 서버가 주문 권한을
들고 있으면 URL 유출이 곧 계좌 사고가 된다.

엔드포인트와 tr_id 는 공식 저장소(koreainvestment/open-trading-api)의
examples_llm 소스에서 확인한 값이다.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

import httpx

__all__ = ["KisClient", "KisError", "REAL_BASE", "DEMO_BASE"]

REAL_BASE = "https://openapi.koreainvestment.com:9443"
DEMO_BASE = "https://openapivts.koreainvestment.com:29443"

#: 조회 전용 엔드포인트. (경로, tr_id)
ENDPOINTS = {
    # 주식현재가 투자자 — 개인·외국인·기관. 당일치는 장 종료 후 제공된다.
    "investor": ("/uapi/domestic-stock/v1/quotations/inquire-investor", "FHKST01010900"),
    # 종목별 투자자매매동향(일별)
    "investor_daily": (
        "/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily",
        "FHPTJ04160001",
    ),
    # 기간별시세 (일/주/월/년)
    "chart": (
        "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
        "FHKST03010100",
    ),
}


class KisError(RuntimeError):
    """KIS API 가 거부했거나 응답을 해석할 수 없을 때."""


@dataclass
class _Token:
    value: str
    expires_at: float

    @property
    def alive(self) -> bool:
        # 만료 5분 전에 미리 버린다. 경계에서 401 을 맞는 것보다 낫다.
        return time.monotonic() < self.expires_at - 300


class KisClient:
    """토큰 캐시를 갖는 얇은 REST 클라이언트.

    KIS 는 접근토큰 발급을 분당 1회로 제한한다. 캐시가 없으면 두 번째 호출부터
    바로 막히므로, 토큰 재사용은 선택이 아니라 필수다.
    """

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        *,
        base: str = REAL_BASE,
        transport: Callable[..., httpx.Response] | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not app_key or not app_secret:
            raise ValueError("app_key 와 app_secret 이 필요하다")
        self._key = app_key
        self._secret = app_secret
        self._base = base.rstrip("/")
        self._timeout = timeout
        self._request = transport or self._default_transport
        self._token: _Token | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls, **kw: Any) -> "KisClient":
        env = os.environ
        demo = env.get("KIS_ENV", "real").lower() == "demo"
        return cls(
            env.get("KIS_APP_KEY", ""),
            env.get("KIS_APP_SECRET", ""),
            base=DEMO_BASE if demo else REAL_BASE,
            **kw,
        )

    # ------------------------------------------------------------------ #

    def _default_transport(self, **kw: Any) -> httpx.Response:
        with httpx.Client(timeout=self._timeout) as c:
            return c.request(**kw)

    def _access_token(self) -> str:
        with self._lock:
            if self._token and self._token.alive:
                return self._token.value

            res = self._request(
                method="POST",
                url=f"{self._base}/oauth2/tokenP",
                headers={"content-type": "application/json"},
                json={
                    "grant_type": "client_credentials",
                    "appkey": self._key,
                    "appsecret": self._secret,
                },
            )
            if res.status_code != 200:
                raise KisError(f"토큰 발급 실패 ({res.status_code}): {res.text[:200]}")

            body = res.json()
            token = body.get("access_token")
            if not token:
                raise KisError(f"응답에 access_token 이 없다: {str(body)[:200]}")

            # expires_in 이 없으면 24시간으로 본다(KIS 기본값).
            ttl = float(body.get("expires_in") or 86400)
            self._token = _Token(token, time.monotonic() + ttl)
            return token

    def call(self, endpoint: str, params: Mapping[str, str]) -> dict[str, Any]:
        """조회 엔드포인트 하나를 호출한다. ``ENDPOINTS`` 에 없는 이름은 거부한다."""
        if endpoint not in ENDPOINTS:
            raise KisError(f"허용되지 않은 엔드포인트: {endpoint}")

        path, tr_id = ENDPOINTS[endpoint]
        res = self._request(
            method="GET",
            url=f"{self._base}{path}",
            headers={
                "content-type": "application/json",
                "authorization": f"Bearer {self._access_token()}",
                "appkey": self._key,
                "appsecret": self._secret,
                "tr_id": tr_id,
                "custtype": "P",
            },
            params=dict(params),
        )
        if res.status_code != 200:
            raise KisError(f"{endpoint} 실패 ({res.status_code}): {res.text[:300]}")

        body = res.json()
        # KIS 는 HTTP 200 에 rt_cd 로 성패를 싣는다. 0 이 아니면 실패다.
        if str(body.get("rt_cd", "0")) != "0":
            raise KisError(
                f"{endpoint} 거부: rt_cd={body.get('rt_cd')} "
                f"msg={body.get('msg1') or body.get('msg_cd')}"
            )
        return body
