"""MCP 도구 출력과 분석 함수 사이의 다리.

MCP 서버는 JSON(레코드 배열 또는 컬럼 맵)을 돌려주고 분석 함수는 날짜 인덱스를 가진
DataFrame 을 받는다. 그 사이를 여기서 한 번만 맞춘다. 서버마다 날짜 키 이름이
다르므로(``날짜`` / ``date`` / ``basDd`` …) 후보를 훑어 찾는다.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

__all__ = ["DATE_KEYS", "frame_from_records", "frame_from_columns"]

#: 서버별로 다르게 쓰는 날짜 컬럼 이름. 앞에 있는 것이 우선한다.
DATE_KEYS: tuple[str, ...] = ("날짜", "일자", "date", "basDd", "TRD_DD", "trdDd")


def _find_date_key(keys: Iterable[str]) -> str | None:
    lowered = {str(k).lower(): k for k in keys}
    for candidate in DATE_KEYS:
        if candidate in lowered.values():
            return candidate
        if candidate.lower() in lowered:
            return lowered[candidate.lower()]
    return None


def _index_by_date(df: pd.DataFrame, date_key: str | None) -> pd.DataFrame:
    if date_key is None or date_key not in df.columns:
        return df
    index = pd.to_datetime(df[date_key].astype(str), errors="coerce", format="mixed")
    if index.isna().all():
        # 날짜로 못 읽으면 원본을 건드리지 않는다. 잘못 만든 인덱스보다 낫다.
        return df
    out = df.drop(columns=[date_key])
    out.index = index
    return out.sort_index()


def _numeric(df: pd.DataFrame) -> pd.DataFrame:
    """숫자로 읽히는 컬럼만 숫자로 바꾼다. 문자열 컬럼(종목명 등)은 그대로 둔다."""
    for col in df.columns:
        converted = pd.to_numeric(
            df[col].astype(str).str.replace(",", "", regex=False), errors="coerce"
        )
        if converted.notna().any():
            df[col] = converted
    return df


def frame_from_records(records: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    """MCP 도구가 흔히 주는 레코드 배열을 DataFrame 으로.

    >>> df = frame_from_records([
    ...     {"날짜": "2026-09-01", "종가": "70,000"},
    ...     {"날짜": "2026-09-02", "종가": "71,500"},
    ... ])
    >>> list(df.columns), float(df["종가"].iloc[-1])
    (['종가'], 71500.0)
    """
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(list(records))
    df = _index_by_date(df, _find_date_key(df.columns))
    return _numeric(df)


def frame_from_columns(columns: Mapping[str, Sequence[Any]]) -> pd.DataFrame:
    """``{"날짜": [...], "종가": [...]}`` 형태의 컬럼 맵을 DataFrame 으로."""
    if not columns:
        return pd.DataFrame()
    df = pd.DataFrame(dict(columns))
    df = _index_by_date(df, _find_date_key(df.columns))
    return _numeric(df)
