"""批量地址地理编码、逐行容错与结果汇总。"""

from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from pathlib import Path
import time
from typing import Any, Callable

import pandas as pd

from amap_geocoder import GeocodeResult, GeocodingError, clean_address, geocode_address
from coordinate_transform import OutputCoordinateSystem, convert_from_gcj02


DEFAULT_SAMPLE_ADDRESSES = """序号,名称,地址
1,上海市人民政府,上海市黄浦区人民大道200号
2,广州塔,广东省广州市海珠区阅江西路222号
3,阿里巴巴西溪园区,浙江省杭州市余杭区文一西路969号（B区收发室）
4,武汉大学,湖北省武汉市武昌区珞珈山
5,春熙路商圈,成都市锦江区春熙路
6,南山区政府,深圳市南山区
7,待补充,
8,中山路,中山路
9,老王小卖部,我家楼下那个小卖部
10,西安钟楼,陕西省西安市碑林区钟楼
11,中央大街,黑龙江省哈尔滨市道里区中央大街
12,三里屯,北京朝阳区三里屯
"""


@dataclass(frozen=True)
class BatchSummary:
    total: int
    success: int
    failed: int
    api_calls: int
    level_counts: dict[str, int]


def load_sample_addresses(project_dir: Path) -> bytes:
    candidates = (
        project_dir / "sample_addresses.csv",
        project_dir / "sample_data" / "sample_addresses.csv",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.read_bytes()
    return DEFAULT_SAMPLE_ADDRESSES.encode("utf-8-sig")


def read_csv_bytes(content: bytes) -> tuple[pd.DataFrame, str]:
    last_error: UnicodeDecodeError | None = None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = content.decode(encoding)
            frame = pd.read_csv(StringIO(text), dtype=str, keep_default_na=False)
            return frame, encoding
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError("CSV 编码无法识别，请另存为 UTF-8 或 GB18030 后重试。") from last_error


def detect_address_column(columns: list[str]) -> str:
    preferred = ("地址", "address", "addr", "详细地址", "中文地址")
    normalized = {str(column).strip().lower(): column for column in columns}
    for token in preferred:
        if token.lower() in normalized:
            return normalized[token.lower()]
    for column in columns:
        key = str(column).strip().lower()
        if "地址" in key or "address" in key or "addr" in key:
            return column
    return columns[0] if columns else ""


def dataframe_to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False, lineterminator="\r\n").encode("utf-8-sig")


def _apply_success(
    result: pd.DataFrame,
    row_index: Any,
    geocode_result: GeocodeResult,
    output_system: OutputCoordinateSystem,
) -> None:
    candidate_count = len(geocode_result.candidates)
    first = geocode_result.candidates[0]
    converted = convert_from_gcj02(first.longitude, first.latitude, output_system)
    result.at[row_index, "经度"] = round(converted.lon, 8)
    result.at[row_index, "纬度"] = round(converted.lat, 8)
    result.at[row_index, "匹配级别"] = first.level
    result.at[row_index, "标准地址"] = first.standardized_address
    result.at[row_index, "候选数量"] = candidate_count
    result.at[row_index, "匹配状态"] = "已匹配（多候选）" if candidate_count > 1 else "已匹配"
    result.at[row_index, "失败原因"] = ""


def process_address_dataframe(
    frame: pd.DataFrame,
    address_column: str,
    api_key: str,
    output_system: OutputCoordinateSystem,
    *,
    city: str = "",
    delay_seconds: float = 0.8,
    sleep_fn: Callable[[float], None] = time.sleep,
    geocode_fn: Callable[..., GeocodeResult] = geocode_address,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> tuple[pd.DataFrame, BatchSummary]:
    if address_column not in frame.columns:
        raise ValueError(f"找不到地址列：{address_column}")
    if delay_seconds < 0:
        raise ValueError("请求间隔不能小于 0。")

    result = frame.copy()
    if "地址" not in result.columns:
        result.insert(0, "地址", result[address_column])
    else:
        result["地址"] = result[address_column]

    for column in ("经度", "纬度", "匹配级别", "标准地址", "输出坐标系", "候选数量", "匹配状态", "失败原因"):
        result[column] = ""
    result["输出坐标系"] = output_system.replace("GCJ02", "GCJ-02").replace("BD09", "BD-09")

    cache: dict[tuple[str, str], tuple[str, Any]] = {}
    api_calls = 0
    has_requested = False
    total = len(result)

    for completed, (row_index, row) in enumerate(result.iterrows(), start=1):
        original_value = row[address_column]
        address = clean_address(original_value)
        result.at[row_index, "地址"] = "" if original_value is None else str(original_value)

        if not address:
            result.at[row_index, "匹配状态"] = "未匹配"
            result.at[row_index, "失败原因"] = "空地址"
        else:
            cache_key = (address, clean_address(city))
            cached = cache.get(cache_key)
            if cached is None:
                if has_requested and delay_seconds:
                    sleep_fn(delay_seconds)
                try:
                    geocode_result = geocode_fn(address, api_key, city)
                except GeocodingError as exc:
                    cached = ("error", str(exc))
                except Exception as exc:  # 单行兜底，避免整批中断
                    cached = ("error", f"单行处理异常：{type(exc).__name__}")
                else:
                    cached = ("success", geocode_result)
                cache[cache_key] = cached
                api_calls += 1
                has_requested = True

            state, payload = cached
            if state == "error":
                result.at[row_index, "匹配状态"] = "未匹配"
                result.at[row_index, "失败原因"] = str(payload)
            elif not payload.candidates:
                result.at[row_index, "匹配状态"] = "未匹配"
                result.at[row_index, "失败原因"] = "接口无匹配结果"
            else:
                _apply_success(result, row_index, payload, output_system)

        if progress_callback is not None:
            progress_callback(completed, total, address or "空地址")

    success_mask = result["匹配状态"].str.startswith("已匹配")
    level_counts = (
        result.loc[success_mask, "匹配级别"]
        .replace("", "未知")
        .value_counts(dropna=False)
        .astype(int)
        .to_dict()
    )
    success = int(success_mask.sum())
    return result, BatchSummary(
        total=total,
        success=success,
        failed=total - success,
        api_calls=api_calls,
        level_counts=level_counts,
    )
