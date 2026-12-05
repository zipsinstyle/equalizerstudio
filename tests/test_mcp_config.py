"""`.mcp.json` 회귀 방지.

이 저장소에서 실제로 겪은 두 사고를 테스트로 고정한다.

1. `mcp<2` 핀이 빠지면 pykrx-mcp / openkrx-mcp 가 `CONNECTION_CLOSED` 로 죽는다.
   두 서버 모두 `mcp.server.fastmcp` 를 import 하는데 MCP SDK 2.x 에서 개명됐다.
2. 자격증명이 파일에 박히면 그대로 공개 저장소에 올라간다. 환경변수 확장만 허용한다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIGS = (ROOT / ".mcp.json", ROOT / ".mcp.json.example")

#: 이 서버들은 mcp<2 핀 없이는 기동하지 않는다.
NEEDS_PIN = ("pykrx-mcp", "openkrx-mcp")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_설정_파일이_유효한_JSON이다(path: Path):
    assert path.exists(), f"{path.name} 이 없다"
    assert isinstance(load(path), dict)


def test_mcp_json이_예상한_서버를_선언한다():
    servers = load(ROOT / ".mcp.json")["mcpServers"]
    assert {"pykrx", "openkrx", "coingecko"} <= set(servers)


def _entries(config: dict):
    """`mcpServers` 와 참고용 `_alternatives` 양쪽의 서버 정의를 훑는다."""
    for section in ("mcpServers", "_alternatives"):
        for name, entry in (config.get(section) or {}).items():
            if isinstance(entry, dict):
                yield name, entry


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_핀이_필요한_서버는_mcp_2_핀을_갖는다(path: Path):
    """SDK 2.x 에서 죽는 서버가 핀 없이 들어오면 실패시킨다."""
    for name, entry in _entries(load(path)):
        args = entry.get("args") or []
        # 버전 고정(pkg==X.Y.Z) 형태도 같은 서버로 본다.
        target = next((a for a in args if a.split("==")[0] in NEEDS_PIN), None)
        if target is None:
            continue
        joined = " ".join(args)
        assert "mcp<2" in joined, (
            f"{path.name} 의 '{name}' 이 {target} 를 핀 없이 실행한다. "
            "MCP SDK 2.x 에서 CONNECTION_CLOSED 로 죽는다 — args 에 --with 'mcp<2' 를 넣을 것."
        )


#: `${VAR}` 확장이 아닌, 값이 그대로 박힌 자격증명을 찾는다.
CREDENTIAL_KEYS = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PW|ID)$")


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_자격증명이_파일에_박히지_않는다(path: Path):
    for name, entry in _entries(load(path)):
        for key, value in (entry.get("env") or {}).items():
            if not CREDENTIAL_KEYS.search(key):
                continue
            assert isinstance(value, str)
            placeholder = value.startswith("${") or value.startswith("<")
            assert placeholder, (
                f"{path.name} 의 '{name}' 이 {key} 를 리터럴로 담고 있다: {value!r}. "
                "환경변수 확장(${VAR}) 이나 플레이스홀더(<...>)만 허용한다."
            )


def test_원격_서버는_https만_쓴다():
    for path in CONFIGS:
        for name, entry in _entries(load(path)):
            url = entry.get("url")
            if url:
                assert url.startswith("https://"), f"{path.name} 의 '{name}' 이 https 가 아니다: {url}"


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_서드파티_서버는_버전을_고정한다(path: Path):
    """uvx 가 매번 최신을 받아 실행하면 업스트림 릴리스가 곧 우리 코드가 된다."""
    for name, entry in _entries(load(path)):
        args = entry.get("args") or []
        for pkg in NEEDS_PIN:
            hits = [a for a in args if a == pkg or a.startswith(pkg + "=") or a.startswith(pkg + "@")]
            for a in hits:
                assert re.fullmatch(rf"{re.escape(pkg)}==\d+(\.\d+)+", a), (
                    f"{path.name} 의 '{name}' 이 {a} 를 버전 고정 없이 실행한다. "
                    f"'{pkg}==X.Y.Z' 로 고정할 것."
                )
