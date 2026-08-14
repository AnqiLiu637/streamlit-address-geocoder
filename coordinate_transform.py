"""GCJ-02 输出到 WGS84 或 BD-09 的离线坐标转换。"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal


OutputCoordinateSystem = Literal["GCJ02", "WGS84", "BD09"]

PI = math.pi
X_PI = PI * 3000.0 / 180.0
A = 6378245.0
EE = 0.00669342162296594323


@dataclass(frozen=True)
class Coordinate:
    lon: float
    lat: float


def _outside_china(lon: float, lat: float) -> bool:
    return lon < 72.004 or lon > 137.8347 or lat < 0.8293 or lat > 55.8271


def _transform_lat(x: float, y: float) -> float:
    result = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    result += (20 * math.sin(6 * x * PI) + 20 * math.sin(2 * x * PI)) * 2 / 3
    result += (20 * math.sin(y * PI) + 40 * math.sin(y / 3 * PI)) * 2 / 3
    result += (160 * math.sin(y / 12 * PI) + 320 * math.sin(y * PI / 30)) * 2 / 3
    return result


def _transform_lon(x: float, y: float) -> float:
    result = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    result += (20 * math.sin(6 * x * PI) + 20 * math.sin(2 * x * PI)) * 2 / 3
    result += (20 * math.sin(x * PI) + 40 * math.sin(x / 3 * PI)) * 2 / 3
    result += (150 * math.sin(x / 12 * PI) + 300 * math.sin(x / 30 * PI)) * 2 / 3
    return result


def _wgs84_to_gcj02(lon: float, lat: float) -> Coordinate:
    if _outside_china(lon, lat):
        return Coordinate(lon, lat)
    d_lat = _transform_lat(lon - 105, lat - 35)
    d_lon = _transform_lon(lon - 105, lat - 35)
    rad_lat = lat / 180 * PI
    magic = math.sin(rad_lat)
    magic = 1 - EE * magic * magic
    sqrt_magic = math.sqrt(magic)
    d_lat = d_lat * 180 / ((A * (1 - EE) / (magic * sqrt_magic)) * PI)
    d_lon = d_lon * 180 / ((A / sqrt_magic) * math.cos(rad_lat) * PI)
    return Coordinate(lon + d_lon, lat + d_lat)


def gcj02_to_wgs84(lon: float, lat: float) -> Coordinate:
    """用二分迭代反算，精度优于一次近似。"""
    if _outside_china(lon, lat):
        return Coordinate(lon, lat)
    min_lon, max_lon = lon - 0.02, lon + 0.02
    min_lat, max_lat = lat - 0.02, lat + 0.02
    candidate = Coordinate(lon, lat)
    for _ in range(32):
        candidate = Coordinate((min_lon + max_lon) / 2, (min_lat + max_lat) / 2)
        transformed = _wgs84_to_gcj02(candidate.lon, candidate.lat)
        delta_lon = transformed.lon - lon
        delta_lat = transformed.lat - lat
        if abs(delta_lon) < 1e-7 and abs(delta_lat) < 1e-7:
            break
        if delta_lon > 0:
            max_lon = candidate.lon
        else:
            min_lon = candidate.lon
        if delta_lat > 0:
            max_lat = candidate.lat
        else:
            min_lat = candidate.lat
    return candidate


def gcj02_to_bd09(lon: float, lat: float) -> Coordinate:
    z = math.sqrt(lon * lon + lat * lat) + 0.00002 * math.sin(lat * X_PI)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * X_PI)
    return Coordinate(z * math.cos(theta) + 0.0065, z * math.sin(theta) + 0.006)


def bd09_to_gcj02(lon: float, lat: float) -> Coordinate:
    x, y = lon - 0.0065, lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * X_PI)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * X_PI)
    return Coordinate(z * math.cos(theta), z * math.sin(theta))


def convert_from_gcj02(lon: float, lat: float, target: OutputCoordinateSystem) -> Coordinate:
    if target == "GCJ02":
        return Coordinate(lon, lat)
    if target == "WGS84":
        return gcj02_to_wgs84(lon, lat)
    if target == "BD09":
        return gcj02_to_bd09(lon, lat)
    raise ValueError(f"不支持的输出坐标系：{target}")


def convert_to_wgs84(lon: float, lat: float, source: OutputCoordinateSystem) -> Coordinate:
    """把下载结果临时转为 WGS84，供标准网页底图显示。"""
    if source == "WGS84":
        return Coordinate(lon, lat)
    if source == "GCJ02":
        return gcj02_to_wgs84(lon, lat)
    if source == "BD09":
        gcj = bd09_to_gcj02(lon, lat)
        return gcj02_to_wgs84(gcj.lon, gcj.lat)
    raise ValueError(f"不支持的输入坐标系：{source}")
