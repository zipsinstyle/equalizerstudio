"""테스트 공용 가짜 transport. 네트워크를 절대 타지 않는다."""

from __future__ import annotations

import json
from typing import Any


class FakeResponse:
    def __init__(self, status: int, payload: Any):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload

    @property
    def text(self):
        return json.dumps(self._payload, ensure_ascii=False)


class FakeTransport:
    """호출을 기록하고 미리 정한 응답을 돌려준다."""

    def __init__(self, token_ttl: int = 86400):
        self.calls: list[dict] = []
        self.token_ttl = token_ttl
        self.api_payload: Any = {"rt_cd": "0", "output": [{"stck_bsop_date": "20260902"}]}
        self.api_status = 200

    def __call__(self, **kw):
        self.calls.append(kw)
        if kw["url"].endswith("/oauth2/tokenP"):
            n = len(self.token_calls)
            return FakeResponse(200, {"access_token": f"tok{n}", "expires_in": self.token_ttl})
        return FakeResponse(self.api_status, self.api_payload)

    @property
    def token_calls(self):
        return [c for c in self.calls if c["url"].endswith("/oauth2/tokenP")]

    @property
    def api_calls(self):
        return [c for c in self.calls if not c["url"].endswith("/oauth2/tokenP")]
