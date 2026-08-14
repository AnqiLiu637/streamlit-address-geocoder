# 批量地址匹配（地理编码）工具

一个可在本地或 Streamlit Community Cloud 运行的中文地址批量地理编码工具。上传 CSV 后选择地址列和输出坐标系，应用会逐行调用高德 Web 服务 API，展示进度、统计、结果表和点位地图，并提供 CSV 下载。

## 功能

- CSV 支持 UTF-8、UTF-8 BOM、GB18030
- 自动识别地址列，也可手动选择
- 高德请求之间保留可调间隔，默认 0.8 秒
- 重复地址在同一批次复用结果，减少 API 调用
- 空地址、零结果和单行异常保留原行并标记“未匹配”
- 输出地址、经度、纬度、匹配级别、标准地址、候选数量和失败原因
- 输出坐标系支持 GCJ-02、WGS84、BD-09
- 汇总总数、成功数、失败数、API 请求数和各匹配级别数量
- 表格展示结果，并在小地图中预览成功点
- 下载 UTF-8 BOM CSV，方便 Excel 直接打开中文

高德国内接口原始返回 GCJ-02。地图预览会临时转换为 WGS84；下载文件仍使用页面选择的坐标系。要叠加 GPS 或天地图数据，请选择 WGS84。

## 项目结构

```text
streamlit-address-geocoder/
├─ app.py                         # Streamlit 入口
├─ amap_geocoder.py               # 高德请求与响应解析
├─ batch_processor.py             # CSV 批量处理、间隔与统计
├─ coordinate_transform.py        # GCJ-02 / WGS84 / BD-09 转换
├─ sample_addresses.csv           # 可直接试用的示例
├─ requirements.txt               # 运行依赖
├─ run_local.bat                  # Windows 双击启动
├─ README.md
├─ LICENSE
├─ .gitignore
├─ .streamlit/
│  ├─ config.toml
│  └─ secrets.toml.example        # 只有占位符，可提交
├─ tests/
│  ├─ test_amap_geocoder.py
│  └─ test_batch_processor.py
└─ .github/workflows/test.yml
```

## 配置高德 Key

请申请高德开放平台的 **Web 服务 API 类型 Key**。项目支持两种方式。

### 方式一：页面密码输入框

直接在页面输入 Key。Key 只在当前 Streamlit 会话中使用，不写入项目文件或下载结果。

### 方式二：Streamlit Secrets（推荐）

复制示例文件：

```text
.streamlit/secrets.toml.example
```

重命名为：

```text
.streamlit/secrets.toml
```

然后填写：

```toml
AMAP_API_KEY = "你的真实高德Web服务Key"
```

`.streamlit/secrets.toml` 已加入 `.gitignore`，不会被正常的 `git add .` 提交。

部署到 Streamlit Community Cloud 时，在应用设置的 **Secrets** 中填写相同内容，不要把真实 Key 上传到 GitHub。

## 本地运行

推荐 Python 3.12。

### Windows 快速启动

双击 `run_local.bat`。首次运行会创建 `.venv` 并安装依赖，之后会直接打开应用。

### 命令行运行

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

浏览器默认访问 `http://localhost:8501`。

## CSV 格式

示例：

```csv
序号,名称,地址
1,上海市人民政府,上海市黄浦区人民大道200号
2,广州塔,广东省广州市海珠区阅江西路222号
```

文件可以包含其他业务字段，工具会保留原列并追加匹配结果。

## 安全和隐私

- 源码没有硬编码真实 Key。
- 页面输入 Key 使用密码框，不显示明文。
- Key 不进入 CSV、地图数据或错误日志。
- `.gitignore` 忽略 Secrets、环境文件、业务数据、输出和缓存。
- 地址会发送给高德 API；敏感地址应先脱敏。

## 测试

```bash
python -m unittest discover -s tests -v
```

## 官方文档

- [高德地理编码 API](https://lbs.amap.com/api/webservice/guide/api/georegeo/)
- [高德坐标系说明](https://lbs.amap.com/faq/advisory/others/39838)
- [Streamlit Secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
