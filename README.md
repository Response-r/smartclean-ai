# SmartClean AI · 多源业务数据清洗与智能洞察工作台

<<<<<<< HEAD
> 面向**海外休闲游戏运营**场景的全栈数据清洗 Demo。
> 一键生成 20 条真实感脏数据 → Pandas 智能清洗 → 规则引擎 AI 业务洞察 → 双栏对比 → 导出干净 CSV。
=======
> 面向**多源业务数据**的清洗与洞察工作台：结构化输入校验 → Pandas 智能清洗 → LLM 业务洞察（可选，失败自动降级本地规则引擎）→ 双栏对比 → 导出干净 CSV。
>
> 项目内置**一组结构化运营日志**（玩家 ID / 国家 / 设备 OS / 等级 / 内购金额 / 在线时长 / 最近登录）作为**默认演示数据与样本数据集**，双击启动即可完整体验；也可以上传自有 `.csv` / `.xlsx`，按 7 个标准字段映射后复用同一套清洗与洞察链路。
>
> 适用于运营日志、玩家行为、订单 / 交易明细等业务表——只要列能映射到 7 个标准字段，即可直接获得缺失填充、去重、异常修正、健康度评分与业务洞察。
>>>>>>> d059483 (feat: add backend validation, LLM insights with rule fallback, and general workbench docs)

**技术栈**：Python · FastAPI · Pandas · OpenPyXL · Uvicorn（LLM 调用使用标准库 `urllib`）/ Vue 3 `<script setup>` · Vite · Tailwind CSS · Axios · Lucide Icons

---

## ✨ 核心亮点

- **双模式数据输入**：一键载入内置 20 条结构化运营日志示例（巴西 / 印尼 / 越南 / 美国等国家，每次随机注入 2~5 条重复行），或拖拽上传真实 `.csv` / `.xlsx`。
- **智能字段映射向导**：上传后自动识别表头；缺字段时弹窗把任意源列映射到 7 个标准字段，支持源数据预览与默认值兜底。
- **Pandas 智能清洗**：缺失值中位数 / Unknown 填充（国家占位为 UNKNOWN）、完全去重、文本标准化、越界异常修正、混合日期统一。
- **结构化清洗 `summary`**：接口同时返回 `metrics` 明细与扁平化 `summary`（含 `step_count`、`warnings` 兜底提示），供前端提示、终端日志与 LLM 摘要复用。
- **双通道 AI 业务洞察**：配置 LLM 时优先调用，服务端只发送**聚合统计摘要**（不含明细行、不含 `player_id`，序列化 ≤ 6000 字符）控制 Token 成本；返回结果经过严格 JSON 结构校验，超时 / 网络 / HTTP 错误 / 非法 JSON / 字段不符 / 任何异常都会**自动降级**为本地规则引擎，接口不会因 LLM 失败而报错。
- **本地规则引擎兜底**：无需外部 API Key、断网可用，始终返回 3 条中文业务诊断与运营建议。
- **后端输入边界防守 + 统一 JSON 错误码**：文件类型白名单、10MB 上限、空文件拦截、表头校验、字段映射冲突、数据集过期等场景统一返回 `{detail, code, hint?}`。
- **SaaS 级看板 UI**：4 个 KPI 卡片、健康度进度条、单元格级红 / 绿角标、终端风格清洗日志流、洞察来源徽标（`LLM INSIGHT` / `RULE ENGINE`）。
- **工程兜底**：Loading 骨架屏、友好错误弹窗、后端离线引导、拖拽遮罩、CSV 导出 BOM 兼容 Excel。
- **国内网络友好**：Python 依赖走清华源，npm 依赖走淘宝源；Vite 代理 + 后端 CORS 双保险，杜绝跨域。

---

## 📁 项目结构

```text
SmartClean_Demo/
├─ backend/                          # FastAPI 后端
│  ├─ venv/                          # 独立虚拟环境（已 gitignore）
│  ├─ app/
│  │  ├─ main.py                     # API 入口 / CORS / 统一错误处理 / 内存缓存 / 上传解析 / 导出
│  │  ├─ mock_data.py                # 20 条结构化运营日志示例数据生成器（随机 2~5 条重复）
│  │  ├─ cleaner.py                  # Pandas 清洗引擎 + 数据体检 + 健康度评分 + 结构化 summary
│  │  └─ insights.py                 # 洞察引擎：LLM 优先 + 规则引擎自动降级 + Prompt 统计摘要
│  ├─ tests/                         # 64 个单元测试（见「测试与验证」）
│  │  ├─ test_api_errors.py          # 统一错误码 / 422 校验 / 上传边界（7 个用例）
│  │  ├─ test_cleaner_robustness.py  # 清洗健壮性 / summary 一致性（10 个用例）
│  │  ├─ test_idempotency.py         # 清洗幂等性 / CSV 导出再导入（3 个用例）
│  │  └─ test_insights_llm.py        # LLM 配置 / JSON 校验 / 降级 / 集成（34 个用例）
│  └─ requirements.txt
├─ frontend/                         # Vue 3 前端
│  ├─ index.html                     # 页面标题 / 描述 / favicon
│  ├─ src/
│  │  ├─ App.vue                     # 状态编排（唯一数据源，含洞察来源元数据）
│  │  ├─ api.js                      # Axios 封装 + 统一错误兜底
│  │  ├─ constants.js                # 字段元数据 / 单元格格式化
│  │  ├─ main.js
│  │  ├─ style.css                   # Tailwind 与全局样式
│  │  └─ components/
│  │     ├─ TopBar.vue               # 顶部操作栏 + 后端状态
│  │     ├─ MetricCards.vue          # 4 个核心指标卡片
│  │     ├─ InsightPanel.vue         # AI 洞察展示 + LLM / 规则引擎来源徽标
│  │     ├─ DataTable.vue            # 原始 / 清洗后复用对比表格
│  │     ├─ ColumnMappingModal.vue   # 字段映射向导（源列 → 7 个标准字段）
│  │     └─ TerminalLog.vue          # 终端风格清洗日志流
│  ├─ vite.config.js                 # /api → 127.0.0.1:8000 代理
│  ├─ tailwind.config.js
│  ├─ postcss.config.js
│  └─ package.json
├─ sample_data/
│  ├─ messy_players.csv              # 标准表头的真实感脏数据样本（可全自动导入）
│  ├─ mapping_demo.csv               # 别名表头，缺 3 个标准字段，需要人工映射
│  ├─ clean_template.csv             # 标准 7 字段表头模板（整理自有数据时可参考）
│  ├─ delete_field_test.csv          # 空行 / 缺字段回归样本
│  └─ delete_table_header_test.csv   # 无表头行回归样本
├─ start_backend.bat                 # 双击启动 FastAPI（首次自动建 venv + 清华源装依赖）
├─ start_frontend.bat                # 双击启动 Vite（首次自动淘宝源装依赖）
├─ .gitignore
├─ LICENSE
└─ README.md
```

---

## 🚀 快速开始

### 方式一：双击一键启动（推荐）

1. 双击根目录的 **`start_backend.bat`**
   - 首次运行会在 `backend/` 内自动创建 `venv`，并使用清华源安装依赖。
   - 看到 `Uvicorn running on http://127.0.0.1:8000` 即启动成功。
2. 双击根目录的 **`start_frontend.bat`**
   - 首次运行会使用淘宝源执行 `npm install`。
   - 看到 `Local: http://127.0.0.1:5173/` 即启动成功。
3. 浏览器打开 **<http://127.0.0.1:5173>**（页面会自动载入内置示例数据）。

> 两个窗口都需要保持运行；关闭窗口即停止服务。

### 方式二：手动启动

**后端（Windows PowerShell）**

```powershell
cd backend
py -m venv venv                                  # 或 python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**前端**

```powershell
cd frontend
npm install --registry=https://registry.npmmirror.com
npm run dev
```

打开 <http://127.0.0.1:5173>。后端接口文档：<http://127.0.0.1:8000/docs>。

### 可选：接入真实 LLM（不配置则使用本地规则引擎）

默认无需任何外部服务。若要启用 LLM 洞察，请在**启动后端前**于同一终端设置以下环境变量（三个必填项齐全才生效）：

```powershell
$env:SMARTCLEAN_LLM_API_KEY  = "<your-api-key>"                 # 仅从环境变量读取，不会写入代码或日志
$env:SMARTCLEAN_LLM_BASE_URL = "https://api.openai.com/v1"      # 任意 OpenAI 兼容地址
$env:SMARTCLEAN_LLM_MODEL    = "<your-model-name>"              # 例如 gpt-4o-mini / deepseek-chat

# 可选参数
$env:SMARTCLEAN_LLM_TIMEOUT_SECONDS = "8"    # 默认 8.0，范围 1~30
$env:SMARTCLEAN_LLM_MAX_TOKENS      = "900"  # 默认 900，范围 200~2000
# $env:SMARTCLEAN_LLM_ENABLED = "0"          # 0/false/off 可强制关闭 LLM
```

- 变量未设置或设置不全时，接口会正常返回规则引擎洞察，`insight_meta.reason = llm_not_configured`；
- 网络超时、HTTP 错误、返回非 JSON、字段不符等任何异常都会自动降级，不影响接口可用性；
- 使用 `start_backend.bat` 启动时，请先在 PowerShell 中设置上述变量，再在同一窗口执行 `.\start_backend.bat`；或把它们配置为系统 / 用户环境变量后重新打开终端。
- README 与仓库中不含任何真实 Key / Token，占位符请自行替换，**不要提交真实密钥**。

### 30 秒演示动线

1. 页面加载后自动载入 **20 条内置运营日志示例**，左侧表格出现红色角标（缺失 / 重复 / 负数金额 / 超长在线时长 / 日期格式混乱）。
2. 点击顶部 **「一键执行 AI 清洗」** → KPI、AI 洞察、右侧绿色修复角标、终端日志同时刷新。
3. 观察洞察面板右上角来源徽标：未配置 LLM 时显示 `RULE ENGINE`，终端日志会出现「AI 洞察」降级说明；配置 LLM 后显示 `LLM INSIGHT` 与模型 / 摘要字符数。
4. 点击 **「导出干净 CSV」** → 下载带 UTF-8 BOM 的结果文件，Excel 打开中文无乱码。
5. 点击 **「上传本地 CSV / Excel」**，选择 `sample_data/messy_players.csv`（标准 7 字段表头的脏数据），验证自动识别并直接导入。
6. 再上传 `sample_data/mapping_demo.csv` → 弹出字段映射向导，把 `market` / `progression` / `active_minutes` 分别映射到国家 / 等级 / 在线时长，确认后完成导入与清洗。

---

## 🏗️ 架构图

```mermaid
flowchart LR
    U[浏览器 / API 调用方] -->|HTTP :5173| V[Vue 3 + Vite + Tailwind]
    V -->|Axios baseURL /api| P[Vite Dev Proxy]
    P -->|http://127.0.0.1:8000| F[FastAPI + CORSMiddleware<br/>统一错误处理]
    V -->|上传文件| I[/api/inspect-upload/]
    I --> AUTO{自动识别 7 字段?}
    AUTO -->|是| D[注册数据集]
    AUTO -->|否| W[字段映射向导]
    W -->|/api/confirm-upload| D
    D --> C[Pandas 清洗引擎]
    C --> Q[洞察引擎<br/>LLM 优先 / 规则兜底]
    C --> M[(内存数据集缓存<br/>最多 30 个数据集)]
    F -->|CSV StreamingResponse| V
    V --> UI[KPI / 洞察 / 双栏表格 / 终端日志]
```

**数据流**

```text
生成示例数据
        ↓
FastAPI 解析 → 数据体检 profile_raw() → 返回原始行 + 单元格级 flags
        ↓
上传文件 → inspect-upload（源列 / 样例 / 自动映射建议）
        ├─ 7 个字段全部识别 → confirm-upload 直接导入
        └─ 存在缺失字段 → 字段映射向导（可预览、可默认值）→ confirm-upload
        ↓
点击清洗 → clean_dataframe()
        ↓
修复统计 + 健康度 + 分步耗时日志 + 修复单元格 flags + 结构化 summary
        ↓
insights.generate_insights() → build_prompt_summary() 聚合统计摘要（≤ 6000 字符）
        ├─ 已配置 LLM 且 JSON 校验通过 → insight_meta.source = llm
        └─ 未配置 / 超时 / 网络 / 非法 JSON / 字段不符 → 降级规则引擎，source = rule
        ↓
3 条中文业务洞察 + insight_meta（source / reason / model / latency_ms / prompt_chars / tokens）
        ↓
Vue App.vue 统一持有状态（含 insight_meta）→ props 下发 6 个子组件
        ↓
导出接口读取内存中的 cleaned_dataframe → CSV
```

---

## 🧩 组件通信设计

`App.vue` 是**唯一数据源（single source of truth）**，所有 API 调用与状态变更都在这里完成（含清洗后的 `insight_meta` 洞察来源元数据）；子组件保持无副作用、可复用。

| 组件 | 输入（props） | 输出（emit） | 职责 |
| --- | --- | --- | --- |
| `TopBar.vue` | `hasData` / `hasCleaned` / `backendStatus` / `loading` | `load-mock` / `upload-file` / `clean` / `export` / `retry` | 操作入口、文件选择、后端连接状态 |
| `MetricCards.vue` | `metrics` / `preview` / `loading` | — | 纯展示 4 个 KPI 与健康度进度条 |
| `InsightPanel.vue` | `insights` / `loading` / `insightMeta` | — | 纯展示 3 条业务洞察；按 `insight_meta.source` 展示 `LLM INSIGHT` / `RULE ENGINE` 来源徽标 |
| `DataTable.vue` | `variant` / `columns` / `rows` / `flags` / `loading` | — | 原始、清洗后双场景复用；flags 映射为单元格角标 |
| `ColumnMappingModal.vue` | `open` / `inspection` / `confirming` | `confirm(mapping)` / `cancel` | 字段映射向导：源列下拉、样例预览、重复映射拦截、默认值提示 |
| `TerminalLog.vue` | `logs` / `running` | — | 日志流、自动滚动、复制日志 |

> `DataTable.vue` 通过 `flags`（后端返回的 `{row, field, type, hint}`）建立 `row:field → flag` 映射；原始模式渲染红色 `!`，清洗模式渲染绿色 `✓`，悬停角标显示修复原因。

---

## 🔌 接口说明

Base URL：`http://127.0.0.1:8000`；前端统一通过 Vite 代理访问 `/api`。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查，前端启动时探测后端是否在线 |
| `POST` | `/api/generate-mock-data` | 生成 20 条结构化运营日志示例脏数据（随机注入 2~5 条重复行）并写入内存缓存 |
| `POST` | `/api/upload` | 兼容旧接口：`multipart/form-data` 上传并自动按别名导入，缺字段直接返回 400 |
| `POST` | `/api/inspect-upload` | 上传预检：返回 `pending_id`、源列、样例、自动映射建议、缺失字段 |
| `POST` | `/api/confirm-upload` | 按人工确认的 `mapping` 导入数据，源列可任意指定，缺失字段可显式使用默认值 |
| `POST` | `/api/clean-data` | 对指定 `dataset_id` 执行 Pandas 清洗 + AI 洞察（LLM 优先，失败自动降级规则引擎） |
| `GET` | `/api/export/{dataset_id}` | 下载清洗后 CSV（UTF-8 BOM，Excel 中文兼容） |
| `GET` | `/docs` | FastAPI 自动生成的 Swagger 文档 |

### 统一错误响应

所有业务错误都由同一组异常处理器输出 JSON：`detail` 始终是字符串（兼容前端错误弹窗），`code` 为稳定错误码，`hint` 为可选的可读补充说明。

```json
{
  "detail": "数据集不存在或已过期，请重新加载数据",
  "code": "DATASET_NOT_FOUND"
}
```

请求参数校验失败（422）时额外返回 `errors` 数组：

```json
{
  "detail": "请求参数校验失败",
  "code": "VALIDATION_ERROR",
  "errors": [
    { "loc": ["body", "dataset_id"], "msg": "Field required", "type": "missing" }
  ]
}
```

| HTTP | `code` | 场景 |
| --- | --- | --- |
| 415 | `UNSUPPORTED_FILE_TYPE` | 上传非 `.csv` / `.xlsx` 文件 |
| 413 | `FILE_TOO_LARGE` | 文件超过 10MB |
| 400 | `EMPTY_FILE` | 上传空文件 |
| 400 | `FILE_PARSE_ERROR` | 文件解析失败 / 无有效数据行 |
| 400 | `MAPPING_INCOMPLETE` | 存在未映射的标准字段 |
| 400 | `DUPLICATE_SOURCE_COLUMN` | 同一源列被重复映射 |
| 400 | `SOURCE_COLUMN_NOT_FOUND` | 映射引用了不存在的源列 |
| 400 | `MAPPING_INVALID` | 其他字段映射非法 |
| 400 | `EMPTY_MAPPING_RESULT` | 映射后无有效数据 |
| 400 | `EMPTY_DATASET` | 数据集为空，无法清洗 |
| 404 | `UPLOAD_SESSION_NOT_FOUND` | 预检会话不存在或已超过 30 分钟 |
| 404 | `DATASET_NOT_FOUND` | 数据集不存在或已过期 |
| 422 | `VALIDATION_ERROR` | 请求体 / 表单参数校验失败（带 `errors`） |
| 422 | `DATA_PROFILE_FAILED` | 原始数据体检失败 |
| 422 | `CLEAN_FAILED` | 清洗过程因数据内容失败（带可读 `hint`） |
| 500 | `CLEAN_FAILED` / `MOCK_GENERATION_FAILED` / `DATASET_CREATE_FAILED` / `PENDING_UPLOAD_FAILED` / `EXPORT_FAILED` | 服务端异常兜底（不返回堆栈与敏感信息） |
| 4xx / 5xx | `HTTP_ERROR` | 框架层 `HTTPException` 兜底 |
| 500 | `INTERNAL_ERROR` | 未捕获异常兜底 |

### 1) 生成示例数据

```http
POST /api/generate-mock-data
```

```json
{
  "dataset_id": "bd92639d4131",
  "source": "mock",
  "filename": null,
  "columns": ["player_id", "country", "device_os", "level_reached", "iap_amount", "session_duration", "last_login"],
  "raw": {
    "rows": [ { "player_id": "PLY-63958", "country": "VN", "device_os": "iOS", "level_reached": 13.0, "iap_amount": -19.9, "session_duration": 70.0, "last_login": "invalid-date" } ],
    "flags": [
      { "row": 0, "field": "iap_amount", "type": "anomaly", "hint": "内购金额为负数（疑似退款符号录入错误）" }
    ],
    "duplicate_rows": [3, 9, 16],
    "total": 20,
    "issue_cells": 50,
    "health": 64.3
  },
  "logs": [ { "step": "演示数据", "message": "已生成 20 条结构化运营日志示例数据（含缺失 / 重复 / 异常值）", "ms": 3.1, "level": "success" } ]
}
```

> 每次调用会随机注入 **2~5 条完全重复行**：原始总数固定为 20，清洗后有效记录为 **15~18 条**。
> 上例展示的是抽到 3 条重复时的一次运行结果；重复位置、修复数量与洞察指标每次都会略有变化。

### 2) 上传真实文件（字段映射流程）

前端上传采用两阶段接口：

```text
POST /api/inspect-upload  (multipart)
        ↓ 返回 pending_id + 源列 + 样例 + 自动映射建议 + 缺失字段
  7 个字段全部自动识别？
     ├─ 是 → POST /api/confirm-upload（直接导入）
     └─ 否 → 前端弹出字段映射向导 → 用户映射后 POST /api/confirm-upload
```

预检示例：

```powershell
curl.exe -X POST -F "file=@sample_data/mapping_demo.csv" http://127.0.0.1:8000/api/inspect-upload
```

返回结构（节选）：

```json
{
  "pending_id": "d3f2a1c9b7e4",
  "filename": "mapping_demo.csv",
  "total_rows": 6,
  "source_columns": [
    { "name": "account_id", "dtype": "object", "sample": ["PLY-7001", "PLY-7002"] }
  ],
  "sample_rows": [
    { "account_id": "PLY-7001", "market": " br", "app_platform": "iOS" }
  ],
  "suggested_mapping": {
    "player_id": "account_id",
    "country": null,
    "device_os": "app_platform",
    "level_reached": null,
    "iap_amount": "purchase_value",
    "session_duration": null,
    "last_login": "last_seen_at"
  },
  "missing_fields": ["country", "level_reached", "session_duration"],
  "auto_mapped_count": 4
}
```

人工补齐映射后确认导入（`__default__` 表示显式使用默认值）：

```json
POST /api/confirm-upload
{
  "pending_id": "d3f2a1c9b7e4",
  "mapping": {
    "player_id": "account_id",
    "country": "market",
    "device_os": "app_platform",
    "level_reached": "progression",
    "iap_amount": "purchase_value",
    "session_duration": "active_minutes",
    "last_login": "last_seen_at"
  }
}
```

- 映射预检会话保留 **30 分钟**，最多缓存 12 个待确认文件；确认成功后立即失效。
- 同一源列不能重复映射到多个标准字段，前端会禁用已被占用的源列。
- 缺失字段必须选择源列或显式使用默认值；使用默认值会在终端日志和页面标签中明确标记，避免“悄悄伪造数据”。
- 直接调用旧 `/api/upload` 仍可用，但表头缺字段时会返回 400，适合脚本自动化。
- 单文件上限 **10MB**；CSV 按 `utf-8-sig → utf-8 → gb18030 → latin-1` 顺序尝试解码，并自动识别逗号 / 分号 / 制表符。

#### 自定义表头适配

上传文件不要求表头与示例数据完全一致，系统会依次执行：

1. 大小写 / 空格 / 下划线 / 驼峰标准化（`Player ID`、`PlayerID`、`player_id` 均可识别）
2. 常见中英文别名映射
3. 关键词模糊兜底（如 `AverageSessionDuration` → `session_duration`、`TotalRevenue` → `iap_amount`）
4. 仍存在缺失字段时，前端弹出 **字段映射向导**：展示源列、类型、前 5 行样例，用户可把任意源列映射到 7 个标准字段
5. 确认后才注册数据集，额外列自动忽略

字段映射向导还支持：

- 同一源列不能重复映射，已占用的源列会自动禁用
- 默认值兜底（`__default__`），用于完全缺少某维度的情况；会明确标记并写入日志
- 取消映射不会导入数据；预检会话 30 分钟后自动过期
- 全部 7 个字段都能自动识别时，**跳过弹窗直接导入**，不打断操作节奏

| 标准字段 | 常见可用表头（节选） |
| --- | --- |
| `player_id` | `player_id` / `playerid` / `user_id` / `uid` / `account_id` / `玩家id` |
| `country` | `country` / `country_code` / `region` / `nation` / `国家` |
| `device_os` | `device_os` / `os` / `platform` / `operating_system` / `device_type` / `操作系统` |
| `level_reached` | `level_reached` / `level` / `player_level` / `current_level` / `等级` |
| `iap_amount` | `iap_amount` / `iap` / `revenue` / `amount` / `total_spent` / `purchase_amount` / `内购金额` |
| `session_duration` | `session_duration` / `session_length` / `play_time` / `online_time` / `在线时长` |
| `last_login` | `last_login` / `login_time` / `last_active` / `last_seen` / `登录时间` |

可直接上传以下示例验证：

- `sample_data/messy_players.csv`：标准 7 字段表头 + 真实感脏数据，**可全自动识别**，直接导入并清洗。
- `sample_data/mapping_demo.csv`：只有 **4/7** 可自动识别，会弹出字段映射向导；可补齐 `market → country`、`progression → level_reached`、`active_minutes → session_duration`。
- `sample_data/clean_template.csv`：标准 7 字段表头模板，可参考它整理自有数据。

> 注意：字段映射向导解决的是**结构问题**，不解决业务语义。如果数据集是商品销量排行、赛事结果等与 7 个字段语义不对应的业务表，即使强行映射 + 默认值能跑通，AI 洞察也会失真；此时建议只用于验证上传 / 清洗 / 导出链路。
> 为了让浏览器渲染流畅，建议自定义文件控制在数千行以内；导出与清洗本身不受 20 条示例数据的限制。

### 3) 执行 AI 清洗

```http
POST /api/clean-data
Content-Type: application/json

{ "dataset_id": "bd92639d4131" }
```

响应关键字段：

```json
{
  "dataset_id": "bd92639d4131",
  "source": "mock",
  "filename": null,
  "total": 17,
  "total_duration_ms": 18.4,
  "rows": [ { "player_id": "PLY-52520", "country": "PH", "device_os": "Android", "level_reached": 12, "iap_amount": 19.9, "session_duration": 67, "last_login": "2024-03-06 00:00" } ],
  "flags": [ { "row": 0, "field": "country", "type": "repaired", "category": "format", "hint": "国家代码已统一为大写并去除空格" } ],
  "metrics": {
    "raw_total": 20,
    "clean_total": 17,
    "duplicate_removed": 3,
    "missing_filled": 6,
    "anomalies_fixed": 7,
    "format_normalized": 11,
    "repaired_count": 27,
    "raw_issue_cells": 50,
    "remaining_issue_cells": 0,
    "raw_health": 64.3,
    "clean_health": 100.0,
    "health_delta": 35.7,
    "duration_ms": 10.1
  },
  "summary": {
    "duration_ms": 10.1,
    "step_count": 7,
    "raw_total": 20,
    "clean_total": 17,
    "duplicate_removed": 3,
    "missing_filled": 6,
    "anomalies_fixed": 7,
    "format_normalized": 11,
    "repaired_count": 27,
    "raw_issue_cells": 50,
    "remaining_issue_cells": 0,
    "raw_health": 64.3,
    "clean_health": 100.0,
    "health_delta": 35.7,
    "warnings": []
  },
  "insights": [
    {
      "id": "quality",
      "level": "critical",
      "title": "数据质量诊断",
      "finding": "本次共处理 27 处数据问题：缺失填充 6 处、异常修正 7 处、格式标准化 11 处……",
      "suggestion": "建议在数据接入层增加字段级校验……",
      "metric": { "label": "累计修复", "value": "27 处" }
    }
  ],
  "insight_meta": {
    "source": "rule",
    "reason": "llm_not_configured",
    "detail": "缺少 SMARTCLEAN_LLM_API_KEY、SMARTCLEAN_LLM_BASE_URL、SMARTCLEAN_LLM_MODEL",
    "model": null,
    "latency_ms": null,
    "prompt_chars": 0,
    "tokens": null
  },
  "logs": [
    { "step": "文本标准化", "message": "扫描玩家 ID / 国家 / 设备字段，修复 13 处空格或大小写问题", "ms": 1.2, "level": "success" },
    { "step": "完成", "message": "清洗完成：20 → 17 条，健康度 64.3 → 100.0，共处理 27 处问题", "ms": 10.1, "level": "success" },
    { "step": "AI 洞察", "message": "未配置 LLM（缺少 SMARTCLEAN_LLM_API_KEY、SMARTCLEAN_LLM_BASE_URL、SMARTCLEAN_LLM_MODEL），使用内置规则引擎生成 3 条洞察", "ms": 0, "level": "info" }
  ]
}
```

启用 LLM 且调用成功时，`insight_meta` 与「AI 洞察」日志会变为：

```json
{
  "insight_meta": {
    "source": "llm",
    "reason": null,
    "detail": null,
    "model": "<your-model-name>",
    "latency_ms": 842.3,
    "prompt_chars": 1180,
    "tokens": { "prompt": 420, "completion": 260, "total": 680 }
  },
  "logs_ai_insight": {
    "step": "AI 洞察",
    "message": "LLM 洞察生成成功（模型 <your-model-name>，摘要 1180 字符，耗时 842 ms）",
    "ms": 842.3,
    "level": "success"
  }
}
```

- `metrics` 为前端 KPI 与进度条使用的明细统计；`summary` 是同一批指标的扁平化副本，额外带 `step_count` 与 `warnings`（清洗兜底提示数组），便于日志与 LLM 摘要复用。
- `insight_meta.source` 为 `llm` 或 `rule`；降级时 `reason` 给出稳定原因码（见「AI 业务洞察引擎」），前端据此展示 `LLM INSIGHT` / `RULE ENGINE` 徽标。
- `total_duration_ms` 为整次清洗 + 洞察的总耗时，`metrics.duration_ms` / `summary.duration_ms` 只统计清洗阶段。

`flags` 的 `row` 是**清洗后行号**（已按去重后的顺序重映射），`field` 为 `null` 时表示整行级问题（去重前的重复行）。

### 4) 导出干净 CSV

```http
GET /api/export/{dataset_id}
```

需先执行过清洗，否则返回 `400 {"detail":"请先执行 AI 清洗，再导出干净 CSV","code":"EXPORT_NOT_READY"}`。
响应头包含 `Content-Disposition: attachment; filename="smartclean_cleaned_YYYYMMDD_HHMMSS.csv"`。

---

## 🧼 清洗规则明细

| 字段 | 规则 |
| --- | --- |
| `player_id` | 字符串去首尾空格；缺失填 `Unknown` |
| `country` | 去首尾空格并强制大写（` br ` → `BR`）；缺失填 `UNKNOWN`（与代码统一大写规则一致，保证重复清洗不变化） |
| `device_os` | 统一命名（`ios` → `iOS`，`android` → `Android`）；缺失填 `Unknown` |
| `level_reached` | 转数值；`< 1` 或 `> 100` 视为越界，用合理中位数修正；缺失按中位数填充；最终取整 |
| `iap_amount` | 转数值（支持 `$4.99`、`1,299`、`(12.5)` 等格式）；负数取绝对值（疑似退款符号错误）；`> 499.99` 按中位数修正；保留 2 位小数 |
| `session_duration` | 转数值；`<= 0` 或 `> 720` 分钟视为异常，按合理中位数修正；缺失按中位数填充；最终取整 |
| `last_login` | 兼容 `2024/03/06`、`07/03/2024 09:15`、ISO、非法日期等；统一为 `YYYY-MM-DD HH:MM`；无法解析或缺失按众数日期填充 |
| 重复数据 | `drop_duplicates(keep="first")` 移除完全重复行 |
| 中位数基准 | 仅使用**业务合理区间内**的值计算，避免异常值污染填充结果 |

清洗后会再次执行数据体检，确保 `remaining_issue_cells` 归零，健康度复评为 100。

### 清洗 summary 结构

`/api/clean-data` 除了返回前端使用的 `metrics` 外，还会返回扁平化的 `summary`：

| 字段 | 说明 |
| --- | --- |
| `duration_ms` | 清洗阶段耗时（毫秒） |
| `step_count` | 本次日志条数（含分步日志与「完成」日志） |
| `raw_total` / `clean_total` | 原始记录数 / 清洗后记录数 |
| `duplicate_removed` | 移除的完全重复行数 |
| `missing_filled` / `anomalies_fixed` / `format_normalized` | 缺失填充 / 异常修正 / 格式标准化处数 |
| `repaired_count` | 上述三类修复合计 |
| `raw_issue_cells` / `remaining_issue_cells` | 清洗前问题单元格数 / 清洗后残留问题单元格数 |
| `raw_health` / `clean_health` / `health_delta` | 清洗前健康度 / 清洗后健康度 / 提升值 |
| `warnings` | 兜底提示数组（如「清洗后仍有 N 个问题单元格，请人工复核」，最多随流程累积） |

数据为空时同样返回完整的 `summary` 结构（各计数为 0、健康度为 100.0、`warnings` 含「输入数据为空，未执行清洗」），保证前端与 LLM 摘要读取时字段齐全。

### 重复清洗幂等性

清洗后的结果可以直接再次清洗，第二次执行不会产生任何新增修复：

```text
第一次：NaN → UNKNOWN
导出 CSV → UNKNOWN
再次清洗 → UNKNOWN（repaired_count = 0）
```

- 国家缺失占位统一为 `UNKNOWN`，与「国家代码全部大写」规则一致；
- `player_id` / `device_os` 缺失仍使用 `Unknown`；
- 数值、日期、去重结果在二次清洗时保持不变。

回归测试：

```powershell
cd backend
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

该组用例属于 64 个单元测试的一部分；完整的测试清单与运行方式见「测试与验证」。

### 健康度算法

```text
数据健康度 = max(0, 100 - 问题单元格数 / (记录数 × 7) × 100)
```

- 缺失 / 异常 / 格式问题按单元格计数；
- 完全重复行按 `重复行数 × 7` 计为问题单元格；
- 前端展示清洗前健康度、清洗后健康度及相对提升百分比（`health_delta / raw_health × 100%`）。

### AI 业务洞察引擎（LLM 优先 / 规则兜底）

洞察生成器为 `backend/app/insights.py` 的 `generate_insights()`：先构建规则引擎洞察作为兜底，再尝试 LLM；无论成功还是降级，响应中的 `insights` 始终是结构一致的 3 条。

#### 1. 配置方式（环境变量）

| 变量 | 是否必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `SMARTCLEAN_LLM_API_KEY` | 必填 | — | API Key，仅内存使用，不写日志、不返回前端 |
| `SMARTCLEAN_LLM_BASE_URL` | 必填 | — | OpenAI 兼容地址，必须以 `http://` 或 `https://` 开头 |
| `SMARTCLEAN_LLM_MODEL` | 必填 | — | 模型名，例如 `gpt-4o-mini` / `deepseek-chat` |
| `SMARTCLEAN_LLM_ENABLED` | 可选 | 自动 | `0/false/off/no` 强制关闭；其他值按三个必填项是否齐全决定 |
| `SMARTCLEAN_LLM_TIMEOUT_SECONDS` | 可选 | `8.0` | 请求超时秒数，自动限制在 1~30 |
| `SMARTCLEAN_LLM_MAX_TOKENS` | 可选 | `900` | 输出上限，自动限制在 200~2000 |

三个必填项缺任意一个都不会启用 LLM：`insight_meta.reason = llm_not_configured`，`detail` 中只列出缺失的**变量名**，不包含任何密钥值。

#### 2. Token 成本控制：只发送服务端统计摘要

`build_prompt_summary()` 只输出聚合结果，不发送明细表，也不包含 `player_id`：

| 摘要键 | 内容 |
| --- | --- |
| `dataset` | 原始 / 清洗后记录数、健康度与提升值 |
| `repairs` | 缺失 / 异常 / 格式 / 重复 / 残留问题计数 |
| `payer` | 付费人数、付费率、ARPPU、总流水、Top 20% 付费玩家流水占比 |
| `country` | 按国家聚合的 Top 5 流水、Top 5 玩家数（含流水占比、平均在线） |
| `engagement` | 平均 / 中位在线时长、低等级玩家占比、「低等级 + 长在线」人数、按设备 OS 平均在线 |
| `levels` | 等级区间分布（该区间人数与占比） |
| `login_window` | 最近登录时间的最小 / 最大值 |
| `sample_rows` | 最多 3 行脱敏样本（仅除 `player_id` 外的 6 个字段） |
| `warnings` | 最多 3 条清洗兜底提示 |

- 序列化后受 `MAX_PROMPT_CHARS = 6000` 字符上限保护；超限时按「样本 3 → 1 → 移除 → 国家 Top 3 → 提示 1 条 → 仅保留核心统计 + `note`」逐级裁剪；
- 请求体固定 `stream=false`、`temperature=0.2`，输出上限由 `SMARTCLEAN_LLM_MAX_TOKENS` 控制。

#### 3. JSON 结构校验

LLM 必须输出 `{"insights": [ ... ]}`，服务端会逐条校验并规范化：

- 至少 3 条，实际只取前 3 条；
- `level` 只能是 `critical` / `warning` / `opportunity` / `success`；
- `title` / `finding` / `suggestion` 必须为非空字符串；`metric` 必须为对象且 `label` / `value` 非空；
- 容忍 Markdown 代码围栏（以三个反引号包裹的 JSON）与前后寒暄文本（自动提取最外层 `{...}`）；
- 超长文本按上限截断（标题 40、正文 / 建议 400、指标名 30、指标值 40 字符），重复 `id` 自动追加 `-2`、`-3` 后缀；
- 任何结构不符都会抛出稳定原因码并触发降级，不会把非法结构返回给前端。

#### 4. 自动降级与原因码

| `insight_meta.reason` | 触发场景 | 日志级别 |
| --- | --- | --- |
| `llm_not_configured` | 三个必填变量未配置齐全 / `BASE_URL` 非 http(s) | `info` |
| `llm_disabled` | `SMARTCLEAN_LLM_ENABLED` 显式关闭 | `info` |
| `llm_timeout` | 请求超时 | `warn` |
| `llm_network_error` | 网络不可达 / SSL 等底层网络异常 | `warn` |
| `llm_http_error` | 非 2xx 响应 | `warn` |
| `llm_empty_response` | 返回内容为空 | `warn` |
| `llm_invalid_json` | 返回内容不是合法 JSON | `warn` |
| `llm_schema_mismatch` | 条数不足 / 字段缺失 / `level` 非法 / `metric` 非法 | `warn` |
| `llm_exception` | 其他未预期异常（防御性兜底） | `warn` |

降级后 `insights` 仍为规则引擎的 3 条，`insight_meta.source = rule`；已尝试调用时 `model` 保留模型名、`latency_ms` / `prompt_chars` 尽量保留便于排查；`logs` 末尾追加「AI 洞察」日志说明成功或降级原因。

#### 5. 本地规则引擎选取逻辑

1. **数据质量诊断**：当存在修复项时优先输出，汇总缺失、异常、格式、重复与剩余问题。
2. **核心市场流水洞察**：按 `country` 聚合玩家数 / 流水 / 人均在线，识别 Top 市场集中度。
3. **付费结构与鲸鱼玩家**：计算付费率、ARPPU、Top 20% 玩家流水贡献，判断鲸鱼依赖度。
4. **平台体验与新手引导**：对比 `device_os` 平均在线时长，识别低等级长在线（疑似卡关）玩家。

从中选取 3 条返回；若数据本身干净（无修复项），则自动用第 4 条补足，保证始终 3 条。

---

## ✅ 测试与验证

后端单元测试共 **64** 个，覆盖接口边界、清洗健壮性、幂等性与洞察引擎（LLM 成功 + 自动降级），全部离线可运行，不需要外网、不需要 API Key。

| 测试文件 | 用例数 | 覆盖内容 |
| --- | --- | --- |
| `test_api_errors.py` | 7 | 统一错误响应结构、422 参数校验、上传类型 / 大小 / 空文件边界、字段映射冲突、数据集不存在等 |
| `test_cleaner_robustness.py` | 10 | 空数据、缺列、异常值、混合日期、健康度与 `summary` 字段一致性 |
| `test_idempotency.py` | 3 | 国家占位大写、二次清洗零修复、CSV 导出再导入结果稳定 |
| `test_insights_llm.py` | 34 | LLM 配置解析、规则引擎兼容、LLM 成功路径、9 类降级场景、传输请求构造、Prompt 摘要长度、`/api/clean-data` 集成（`insight_meta`） |

运行全部单元测试：

```powershell
cd backend
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

期望输出 `Ran 64 tests ...` 且结果为 `OK`。

前端构建校验：

```powershell
cd frontend
npm run build
```

本地联调：分别运行 `start_backend.bat` 与 `start_frontend.bat`，打开 <http://127.0.0.1:5173>；接口文档见 <http://127.0.0.1:8000/docs>。

> LLM 相关用例通过注入伪传输客户端验证，不会发起真实网络请求，因此可在完全离线环境下运行。

---

## 🔒 安全与工程边界

- **工作区隔离**：所有代码、依赖、脚本、临时文件均只落在项目根目录内。
- **Python 环境隔离**：`backend/venv` 独立虚拟环境，不污染全局 Python。
- **无敏感信息**：仓库与 README 不含任何真实 API Key / Token / 本地绝对路径；`sample_data` 均为脱敏样本。
- **可选 LLM，默认零外部依赖**：未配置时洞察由内置规则引擎本地生成，断网可用；配置后 Key 只从环境变量读取、仅在内存使用，不写日志也不出现在接口响应中。
- **Prompt 脱敏与体积控制**：只发送服务端聚合统计摘要，不含明细行与 `player_id`，并受 6000 字符上限保护。
- **统一错误不泄露内部细节**：错误响应只包含 `detail` / `code` / 可选 `hint`，不返回堆栈、密钥或文件系统路径。
- **数据不出本机**：上传文件只在内存中解析与缓存，不落盘；内存缓存最多 30 个数据集，超出自动淘汰。
- **输入防护**：文件类型白名单、10MB 上限、表头校验、文件名仅保留 basename、预检会话 30 分钟过期（最多缓存 12 个）。
- **跨域兜底**：Vite `/api` 代理 + FastAPI `CORSMiddleware` 双保险。

---

## ❓ 常见问题

**Q1：页面顶部提示「后端服务未连接」？**
先双击 `start_backend.bat`，确认控制台出现 `Uvicorn running on http://127.0.0.1:8000`，再点击页面上的「重新连接」。

**Q2：端口被占用？**

```powershell
Get-NetTCPConnection -LocalPort 8000,5173 -State Listen | Select-Object LocalPort,OwningProcess
Stop-Process -Id <OwningProcess> -Force
```

**Q3：上传后提示缺少必填字段？**
请确认表头包含 7 个标准字段（或受支持的别名）。示例文件见 `sample_data/messy_players.csv`。

**Q4：CSV 用 Excel 打开中文乱码？**
导出的 CSV 已带 UTF-8 BOM，直接双击打开即可；若使用旧版软件，请用「数据 → 从文本/CSV」并选择 UTF-8。

**Q5：依赖安装慢或失败？**
后端脚本已内置清华源，前端脚本已内置淘宝源。若公司网络有代理，请先配置代理环境变量后重试。

**Q6：重新加载数据后，右侧清洗结果为什么清空了？**
新数据集会重置清洗状态，避免展示上一份数据的指标；重新点击「一键执行 AI 清洗」即可。

**Q7：为什么每次示例数据清洗后的条数不一样？**
示例数据生成器每次会随机注入 **2~5 条完全重复行**，所以原始总记录固定为 20 条，清洗后会在 **15~18 条**之间变化，重复位置、修复数量和洞察指标也会随之变化，更接近真实运营数据场景。上传真实文件时，清洗条数取决于文件自身的重复行数量。

**Q8：上传后为什么弹出「字段映射」？**
说明文件表头没有全部自动对到 7 个标准字段。按弹窗把源列映射到 7 个目标字段即可；可以预览前 5 行，已占用的源列会禁止重复选择。实在没有对应列时可显式选择「使用默认值」，页面与日志会标记，但相应业务洞察会失真。全部自动识别时不会弹窗。

<<<<<<< HEAD
=======
**Q9：洞察面板为什么显示 `RULE ENGINE` 而不是 `LLM INSIGHT`？**
说明当前未配置 LLM，或 LLM 调用失败已自动降级。查看 `/api/clean-data` 返回的 `insight_meta.reason` 与终端日志中「AI 洞察」一行即可定位原因（例如 `llm_not_configured`、`llm_timeout`、`llm_schema_mismatch`）。降级不会影响接口可用性，仍是完整的 3 条洞察。

**Q10：如何启用真实 LLM？会不会把整张表发出去？**
按「可选：接入真实 LLM」小节设置 3 个必填环境变量后重启后端即可。服务端只发送聚合统计摘要（人数 / 流水 / Top 市场 / 在线时长分布等），不含明细行与 `player_id`，并受 6000 字符上限保护；密钥只从环境变量读取，不会写入代码、日志或响应。

---
>>>>>>> d059483 (feat: add backend validation, LLM insights with rule fallback, and general workbench docs)

**SmartClean AI** · 多源业务数据清洗与智能洞察工作台　|　许可证：[MIT](LICENSE)
