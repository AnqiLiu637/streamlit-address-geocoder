"""批量中文地址匹配（地理编码）Streamlit 应用。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from batch_processor import (
    BatchSummary,
    dataframe_to_csv_bytes,
    detect_address_column,
    load_sample_addresses,
    process_address_dataframe,
    read_csv_bytes,
)
from coordinate_transform import OutputCoordinateSystem, convert_to_wgs84


APP_DIR = Path(__file__).resolve().parent
SAMPLE_ADDRESSES = load_sample_addresses(APP_DIR)
OUTPUT_SYSTEM_LABELS: dict[OutputCoordinateSystem, str] = {
    "GCJ02": "GCJ-02",
    "WGS84": "WGS84",
    "BD09": "BD-09",
}

st.set_page_config(
    page_title="批量地址匹配工具",
    page_icon="📍",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    html, body, [class*="css"], [data-testid="stAppViewContainer"] {
      font-family:"Source Han Sans SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif;
    }
    [data-testid="stAppViewContainer"] { background:#f4f1e9; color:#17324d; }
    [data-testid="stHeader"] { background:transparent; }
    .block-container { max-width:1120px; padding-top:2rem; padding-bottom:3rem; }
    .hero {
      padding:30px 36px; border-radius:22px; margin-bottom:20px; color:#fffdf7;
      background:linear-gradient(135deg,#17324d 0%,#24506c 100%);
      box-shadow:0 12px 30px rgba(23,50,77,.14);
    }
    .hero-kicker { color:#80cbc1; font-weight:700; font-size:13px; letter-spacing:.12em; }
    .hero h1 { margin:8px 0 10px; font-size:clamp(30px,5vw,48px); }
    .hero p { color:rgba(255,255,255,.8); font-size:16px; max-width:780px; margin:0; }
    .notice { background:#e7f1ef; border:1px solid #b9d9d4; padding:13px 16px; border-radius:12px; }
    div[data-testid="stMetric"] { background:#fffdf7; border:1px solid #d9ddd7; padding:14px; border-radius:14px; }
    div[data-testid="stMetricValue"] { color:#0f766e; }
    .footer { color:#607181; font-size:13px; border-top:1px solid #d9ddd7; margin-top:28px; padding-top:18px; }
    @media (max-width:760px) {
      .block-container { padding:1rem; }
      .hero { padding:24px 20px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def load_secret_key() -> str:
    try:
        return str(st.secrets.get("AMAP_API_KEY", "")).strip()
    except Exception:
        return ""


def map_points_from_results(
    result: pd.DataFrame,
    source_system: OutputCoordinateSystem,
) -> pd.DataFrame:
    points: list[dict[str, object]] = []
    matched = result[result["匹配状态"].astype(str).str.startswith("已匹配")]
    for _, row in matched.iterrows():
        try:
            longitude = float(row["经度"])
            latitude = float(row["纬度"])
            wgs84 = convert_to_wgs84(longitude, latitude, source_system)
        except (TypeError, ValueError):
            continue
        points.append(
            {
                "map_lon": wgs84.lon,
                "map_lat": wgs84.lat,
                "地址": row.get("地址", ""),
                "匹配级别": row.get("匹配级别", ""),
            }
        )
    return pd.DataFrame(points)


st.markdown(
    """
    <section class="hero">
      <div class="hero-kicker">AMAP BATCH GEOCODING</div>
      <h1>批量地址匹配工具</h1>
      <p>上传 CSV，选择地址列和输出坐标系，逐条获取经纬度；失败行原样保留，处理完成后可查看统计、地图并下载结果。</p>
    </section>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="notice"><b>数据说明：</b>高德国内接口原始返回 GCJ-02。地图展示时会临时换算为 WGS84，下载文件仍使用你选择的坐标系。</div>',
    unsafe_allow_html=True,
)

configured_key = load_secret_key()
st.subheader("1. 配置 API Key")
if configured_key:
    st.success("已从 Streamlit Secrets 读取 AMAP_API_KEY；页面不会显示或下载该 Key。")
    entered_key = ""
else:
    entered_key = st.text_input(
        "高德 Web 服务 API Key",
        value="",
        type="password",
        placeholder="仅保存在当前浏览器会话中，不写入项目文件",
        help="也可以在 .streamlit/secrets.toml 中配置 AMAP_API_KEY。",
    )
    st.caption("输入框内容仅用于服务端请求，不会写入下载结果。公开部署时建议使用 Streamlit Secrets。")

api_key = configured_key or entered_key.strip()

st.subheader("2. 上传 CSV")
upload_column, sample_column = st.columns([3, 1])
with upload_column:
    uploaded_csv = st.file_uploader(
        "上传包含地址列的 CSV",
        type=["csv"],
        help="支持 UTF-8、UTF-8 BOM 和 GB18030 编码。上传数据仅在应用内存中处理。",
    )
with sample_column:
    use_sample = st.checkbox("使用示例文件", value=False)
    st.download_button(
        "下载 sample_addresses.csv",
        SAMPLE_ADDRESSES,
        file_name="sample_addresses.csv",
        mime="text/csv",
        width="stretch",
    )

csv_content: bytes | None = None
csv_name = ""
if use_sample:
    csv_content = SAMPLE_ADDRESSES
    csv_name = "sample_addresses.csv"
elif uploaded_csv is not None:
    csv_content = uploaded_csv.getvalue()
    csv_name = uploaded_csv.name

if csv_content is None:
    st.info("请上传 CSV，或勾选“使用示例文件”。")
else:
    try:
        source_frame, source_encoding = read_csv_bytes(csv_content)
    except Exception as exc:
        st.error(f"CSV 读取失败：{exc}")
    else:
        if source_frame.empty:
            st.warning("文件只有表头或没有数据行。")
        else:
            columns = list(source_frame.columns)
            detected_address = detect_address_column(columns)
            st.caption(
                f"已读取 {csv_name} · {len(source_frame):,} 行 · {len(columns)} 列 · 编码 {source_encoding}"
            )

            st.subheader("3. 选择处理参数")
            setting_one, setting_two, setting_three = st.columns([1.4, 1.2, 1])
            with setting_one:
                selected_address_column = st.selectbox(
                    "地址列",
                    columns,
                    index=columns.index(detected_address),
                )
            with setting_two:
                output_system: OutputCoordinateSystem = st.selectbox(
                    "输出坐标系",
                    ["GCJ02", "WGS84", "BD09"],
                    format_func=lambda value: OUTPUT_SYSTEM_LABELS[value],
                )
            with setting_three:
                delay_seconds = st.number_input(
                    "请求间隔（秒）",
                    min_value=0.2,
                    max_value=5.0,
                    value=0.8,
                    step=0.1,
                    help="默认每次实际 API 请求至少间隔 0.8 秒；仍需遵守你的高德账号调用额度。",
                )

            batch_city = st.text_input(
                "统一限定城市（可选）",
                value="",
                placeholder="地址都在同一城市时可填写，例如：上海市",
                help="如果文件跨城市，请留空，并让每条地址自身包含省市区信息。",
            )

            if output_system == "WGS84":
                st.info("要叠 GPS／天地图数据就选 WGS84。高德原始返回仍是 GCJ-02，本工具会离线转换后再输出。")
            elif output_system == "BD09":
                st.info("选择 BD-09 适合叠加百度地图；高德原始 GCJ-02 会在本地转换为 BD-09。")
            else:
                st.info("选择 GCJ-02 可直接叠加高德地图及高德来源的数据。")

            non_empty_count = int(source_frame[selected_address_column].astype(str).str.strip().ne("").sum())
            estimated_seconds = max(0, non_empty_count - 1) * float(delay_seconds)
            st.caption(
                f"预计最多请求 {non_empty_count:,} 次；仅请求间隔约 {estimated_seconds:.1f} 秒。重复地址会复用本批结果。"
            )
            st.dataframe(source_frame.head(20), width="stretch", hide_index=True)

            batch_signature = (
                hashlib.sha256(csv_content).hexdigest(),
                selected_address_column,
                output_system,
                batch_city.strip(),
            )

            st.subheader("4. 开始匹配")
            run_batch = st.button(
                "开始匹配",
                type="primary",
                width="stretch",
                disabled=not bool(api_key),
            )
            if not api_key:
                st.caption("填写 API Key 后按钮会启用。")

            if run_batch:
                progress_bar = st.progress(0, text="准备开始……")

                def update_progress(completed: int, total: int, current_address: str) -> None:
                    progress_bar.progress(
                        completed / total if total else 1.0,
                        text=f"正在处理 {completed}/{total}：{current_address[:28]}",
                    )

                batch_result, batch_summary = process_address_dataframe(
                    source_frame,
                    selected_address_column,
                    api_key,
                    output_system,
                    city=batch_city,
                    delay_seconds=float(delay_seconds),
                    progress_callback=update_progress,
                )
                progress_bar.progress(1.0, text="批量处理完成")
                st.session_state.batch_result = batch_result
                st.session_state.batch_summary = batch_summary
                st.session_state.batch_signature = batch_signature
                st.session_state.batch_download_name = f"geocoded_{Path(csv_name).stem}_{output_system}.csv"

            if (
                "batch_result" in st.session_state
                and "batch_summary" in st.session_state
                and st.session_state.get("batch_signature") == batch_signature
            ):
                batch_result: pd.DataFrame = st.session_state.batch_result
                batch_summary: BatchSummary = st.session_state.batch_summary

                st.subheader("5. 处理报告")
                total_metric, success_metric, failed_metric, calls_metric = st.columns(4)
                total_metric.metric("总数", f"{batch_summary.total:,}")
                success_metric.metric("成功数", f"{batch_summary.success:,}")
                failed_metric.metric("未匹配", f"{batch_summary.failed:,}")
                calls_metric.metric("API 请求数", f"{batch_summary.api_calls:,}")

                if batch_summary.level_counts:
                    level_frame = pd.DataFrame(
                        [
                            {"匹配级别": level, "数量": count}
                            for level, count in batch_summary.level_counts.items()
                        ]
                    )
                    st.markdown("**各匹配级别数量**")
                    st.dataframe(level_frame, width="stretch", hide_index=True)

                st.markdown("**全部结果**")
                st.dataframe(batch_result, width="stretch", hide_index=True)

                map_frame = map_points_from_results(batch_result, output_system)
                st.markdown(f"**结果地图（成功点 {len(map_frame):,} 个）**")
                if map_frame.empty:
                    st.caption("没有可绘制的成功点。")
                else:
                    st.map(
                        map_frame,
                        latitude="map_lat",
                        longitude="map_lon",
                        color="#0F766E",
                        size=45,
                        height=420,
                    )
                    st.caption("地图内部使用 WGS84 显示，仅用于预览；不会改变下载文件中的坐标系。")

                failed_frame = batch_result[batch_result["匹配状态"] == "未匹配"]
                st.markdown(f"**失败清单（{len(failed_frame):,}）**")
                if failed_frame.empty:
                    st.success("本批次没有未匹配地址。")
                else:
                    failure_columns = [
                        column
                        for column in ("序号", "名称", "地址", "失败原因")
                        if column in failed_frame.columns
                    ]
                    st.dataframe(failed_frame[failure_columns], width="stretch", hide_index=True)

                st.download_button(
                    "下载结果 CSV",
                    dataframe_to_csv_bytes(batch_result),
                    file_name=st.session_state.batch_download_name,
                    mime="text/csv",
                    type="primary",
                    width="stretch",
                )

with st.expander("结果判读与隐私说明"):
    st.markdown(
        """
        - “门牌号、门址、单元号”等细粒度结果通常比“道路、区县、城市”更可靠。
        - `level` 表示匹配粒度，不是百分制置信度。
        - “已匹配（多候选）”输出候选 1，同时保留候选数量，需人工核对。
        - 地址会从 Streamlit 服务器发送到高德接口；敏感地址应先脱敏。
        - 上传文件和输入框 Key 均不由本项目写入磁盘。
        """
    )

st.markdown(
    """
    <div class="footer">
      数据服务：高德开放平台 Web 服务地理编码 API。原始坐标系：GCJ-02。<br>
      API Key 仅从 Streamlit Secrets 或密码输入框读取，源码中不包含真实 Key。
    </div>
    """,
    unsafe_allow_html=True,
)
