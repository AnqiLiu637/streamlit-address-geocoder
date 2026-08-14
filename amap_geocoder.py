"""高德 Web 服务地理编码的最小客户端与响应解析。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable

import requests


AMAP_GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"
KEY_PLACEHOLDERS = {"", "YOUR_AMAP_WEB_SERVICE_KEY", "请填写你的高德KEY"}


class GeocodingError(RuntimeError):
    """可安全展示给网页用户的地理编码异常。"""

    def __init__(self, message: str, code: str = "GEOCODING_ERROR") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class GeocodeCandidate:
    index: int
    longitude: float
    latitude: float
    level: str
    standardized_address: str
    country: str
    province: str
    city: str
    district: str
    township: str
    street: str
    number: str
    adcode: str
    citycode: str
    raw: dict[str, Any]

    def as_row(self) -> dict[str, Any]:
        return {
            "候选": self.index,
            "标准化地址": self.standardized_address,
            "经度_GCJ02": self.longitude,
            "纬度_GCJ02": self.latitude,
            "匹配级别": self.level,
            "省": self.province,
            "市": self.city,
            "区县": self.district,
            "乡镇街道": self.township,
            "道路": self.street,
            "门牌": self.number,
            "adcode": self.adcode,
            "citycode": self.citycode,
        }


@dataclass(frozen=True)
class GeocodeResult:
    query_address: str
    query_city: str
    candidates: tuple[GeocodeCandidate, ...]
    raw_response: dict[str, Any]


def clean_address(value: object) -> str:
    """只做保守清洗：去首尾空白并合并连续空白。"""
    if value is None:
        return ""
    text = str(value).replace("\u3000", " ").strip()
    return re.sub(r"\s+", " ", text)


def _as_text(value: Any) -> str:
    if value is None or isinstance(value, (list, tuple, dict)):
        return ""
    return str(value).strip()


def _standardized_address(raw: dict[str, Any]) -> str:
    formatted = _as_text(raw.get("formatted_address"))
    if formatted:
        return formatted

    parts = [
        _as_text(raw.get("country")),
        _as_text(raw.get("province")),
        _as_text(raw.get("city")),
        _as_text(raw.get("district")),
        _as_text(raw.get("township")),
        _as_text(raw.get("street")),
        _as_text(raw.get("number")),
    ]
    result: list[str] = []
    for part in parts:
        if part and part not in result:
            result.append(part)
    return "".join(result)


def _parse_location(value: Any) -> tuple[float, float]:
    text = _as_text(value)
    pieces = [piece.strip() for piece in text.split(",")]
    if len(pieces) != 2:
        raise ValueError("location 不是“经度,纬度”格式")
    longitude, latitude = float(pieces[0]), float(pieces[1])
    if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
        raise ValueError("location 超出经纬度范围")
    return longitude, latitude


def parse_candidate(raw: dict[str, Any], index: int) -> GeocodeCandidate:
    longitude, latitude = _parse_location(raw.get("location"))
    return GeocodeCandidate(
        index=index,
        longitude=longitude,
        latitude=latitude,
        level=_as_text(raw.get("level")) or "未知",
        standardized_address=_standardized_address(raw),
        country=_as_text(raw.get("country")),
        province=_as_text(raw.get("province")),
        city=_as_text(raw.get("city")),
        district=_as_text(raw.get("district")),
        township=_as_text(raw.get("township")),
        street=_as_text(raw.get("street")),
        number=_as_text(raw.get("number")),
        adcode=_as_text(raw.get("adcode")),
        citycode=_as_text(raw.get("citycode")),
        raw=raw,
    )


def is_coarse_level(level: str) -> bool:
    return level in {"国家", "省", "市", "区县", "开发区", "乡镇", "道路", "热点商圈", "未知", ""}


def geocode_address(
    address: object,
    api_key: str,
    city: object = "",
    *,
    request_get: Callable[..., Any] = requests.get,
    timeout: int = 15,
) -> GeocodeResult:
    cleaned_address = clean_address(address)
    cleaned_city = clean_address(city)
    if not cleaned_address:
        raise GeocodingError("地址不能为空。", "EMPTY_ADDRESS")

    key = (api_key or "").strip()
    if key in KEY_PLACEHOLDERS:
        raise GeocodingError(
            "尚未配置高德 Web 服务 API Key。请在 Streamlit Secrets 中填写 AMAP_API_KEY。",
            "MISSING_KEY",
        )

    params = {
        "key": key,
        "address": cleaned_address,
        "output": "JSON",
    }
    if cleaned_city:
        params["city"] = cleaned_city

    try:
        response = request_get(AMAP_GEOCODE_URL, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise GeocodingError("高德接口请求超时，请稍后重试。", "TIMEOUT") from exc
    except requests.RequestException as exc:
        raise GeocodingError("无法连接高德接口，请检查网络后重试。", "NETWORK_ERROR") from exc
    except ValueError as exc:
        raise GeocodingError("高德接口返回的不是有效 JSON。", "INVALID_JSON") from exc

    if not isinstance(payload, dict):
        raise GeocodingError("高德接口返回格式异常。", "INVALID_RESPONSE")
    if str(payload.get("status", "")) != "1":
        info = _as_text(payload.get("info")) or "未知错误"
        infocode = _as_text(payload.get("infocode"))
        suffix = f"（{infocode}）" if infocode else ""
        raise GeocodingError(f"高德接口请求失败：{info}{suffix}", "AMAP_ERROR")

    raw_geocodes = payload.get("geocodes", [])
    if not isinstance(raw_geocodes, list):
        raise GeocodingError("高德接口的 geocodes 字段格式异常。", "INVALID_RESPONSE")

    candidates: list[GeocodeCandidate] = []
    invalid_count = 0
    for index, raw in enumerate(raw_geocodes, start=1):
        if not isinstance(raw, dict):
            invalid_count += 1
            continue
        try:
            candidates.append(parse_candidate(raw, index))
        except (TypeError, ValueError):
            invalid_count += 1

    if raw_geocodes and not candidates:
        raise GeocodingError(
            f"接口返回了 {len(raw_geocodes)} 个候选，但坐标字段均无法解析。",
            "INVALID_LOCATION",
        )

    if invalid_count:
        payload = dict(payload)
        payload["_local_warning"] = f"有 {invalid_count} 个候选因 location 格式异常未纳入结果表。"

    return GeocodeResult(
        query_address=cleaned_address,
        query_city=cleaned_city,
        candidates=tuple(candidates),
        raw_response=payload,
    )
