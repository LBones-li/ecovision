# AI 智能检测平台 · CLAUDE.md

> 项目级协作手册。本文档是 Claude Code 与开发者在本仓库内工作的**唯一权威约定**，与 `需求文档/`、`开发文档/` 配套使用。

## 项目概览

基于 **React 18 + Vite + TypeScript + Ant Design 5 前端 + FastAPI + SQLite 后端** 的新架构。旧版 Streamlit 前端（`frontend/legacy-streamlit/`）已随仓库整理退役删除；`backend/` 保存核心业务代码 + **FastAPI API 层已实现**（`backend/api/main.py` 入口 + routers 业务端点）。

## 当前状态

| 状态 | 说明 |
|---|---|
| ✅ `frontend/web/`（React 前端） | 6 页面已实现（Home/Upload/Stats/Records/Settings/Login + 布局 + i18n + MSW Mock）；开发按 `原型图/` + `需求文档/` PRD 进行 |
| ✅ `backend/` | 核心业务代码（services/repositories/config）+ **FastAPI API 层已实现**（`backend/api/main.py` + routers 业务端点） |
| 🚫 `frontend/legacy-streamlit/` | **已删除退役**（旧版 Streamlit 前端，如需回溯走 git 历史） |
| 🎯 开发分支 | 当前 `dev`（`master` 为发布）；按里程碑验收 |

## 快速开始

### 当前（React + FastAPI 为主力）

> 环境搭建（conda 推理层 + API 层）见 `开发文档/环境搭建.md`；一键启动用 `开发文档/启动脚本.bat`。

后端（localhost:8000，必须单 worker）：

```bash
cd backend
# ⚠️ 必须用 conda 环境 waste-yolo-gpu 的 python 启动：backend/.venv（uv）仅含 API 层依赖，
# 缺 numpy 推理栈（torch/ultralytics 等由 conda 管理），api.main 顶层 import 会失败。
# 环境路径以 `conda env list` 为准，无 GPU 用 waste-yolo-py312。
/d/Anaconda/envs/waste-yolo-gpu/python.exe -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --reload
```

> ⚠️ **uvicorn 必须单 worker（`--workers 1`）**：训练状态已持久化到 `training_tasks` 表（RA-11），但**模型缓存仍为进程内内存态**，多 worker 会导致模型重复加载与状态不同步。

前端（localhost:5173）：

```bash
cd frontend/web
npm install
npm run dev          # Vite 开发服务器（默认 localhost:5173）
```

测试：

```bash
cd test
python -m unittest discover -s . -v   # path_setup.py 自动注入 backend 导入路径
```

### 生产构建（目标）

```bash
cd frontend/web
npm run build        # 输出到 dist/，nginx 托管
```

部署：nginx 托管 `dist/` + `/api` 反向代理至 backend（8000）。开发期 Vite proxy `/api → localhost:8000`。

## 技术栈

### 当前现状

| 领域 | 选型 | 说明 |
|---|---|---|
| 前端 | Streamlit | 服务端渲染单体（`frontend/legacy-streamlit/`） |
| 后端 | Python 纯业务层 | `backend/services` + `backend/repositories` + `backend/config.py`，**无 Web API 入口** |
| 依赖 | conda + pip（推理层） | `waste-yolo-gpu` 环境 + `backend/requirements-gpu.txt`（见 `开发文档/环境搭建.md`）；API 层依赖由 uv 管理（`backend/pyproject.toml` + `uv.lock`） |
| 数据库 | SQLite | WAL 模式 |

### 目标技术栈（React + FastAPI 重构，规划中）

> 以下为重构落地后的选型，当前均未实现。

#### 前端

| 领域 | 选型 | 说明 |
|---|---|---|
| 框架 | React 18 + Vite + TypeScript | Vite 冷启动快，TS 保证可维护 |
| UI | Ant Design 5 | 内置 dark token，深色主题 |
| 路由 | react-router v6 | 6 页懒加载（React.lazy + Suspense） |
| 状态 | Zustand | 轻量，避免 Redux 样板 |
| 服务端状态 | TanStack Query | 轮询训练进度、缓存、重试 |
| 图表 | ECharts | 评估曲线 / 混淆矩阵 / 统计趋势 |
| 国际化 | i18next + react-i18next | JSON 字典，禁止硬编码文案 |
| API 契约 | openapi-typescript | 后端 OpenAPI → TS 类型，**禁止手写字段映射** |
| Mock | MSW | 契约先行，前后端并行；M1 后统一替换为真实 API |

#### 后端

| 领域 | 选型 | 说明 |
|---|---|---|
| 框架 | Python + FastAPI | **API 层脚手架已建，业务端点待实现** |
| 服务器 | uvicorn | **必须单 worker（--workers 1）** |
| 数据库 | SQLite | WAL 模式 |
| 依赖管理 | uv | 已落地（pyproject.toml + uv.lock） |
| 部署 | nginx | 生产托管 + /api 反代 |

## 目录结构

```
├── backend/                          # 后端（FastAPI）
│   ├── api/                          # FastAPI API 层脚手架（RA-01 阶段 0，业务端点待实现）
│   │   ├── main.py                   # app 入口 / lifespan / CORS / 健康探针
│   │   ├── settings.py               # pydantic-settings（WASTE_ 前缀）
│   │   └── routers/  schemas/        # 业务路由 / 数据模型（空占位）
│   ├── config.py                     # 配置（数据库路径、CAMERA_SESSION_SECONDS 等）
│   ├── data/
│   │   ├── app.db                    # SQLite 数据库
│   │   ├── m0_realtime_report.txt    # M0 实时链路实测报告
│   │   └── m1_*.txt                  # 阶段1 SPIKE 报告（模型推理 / WS 延迟 / 帧流治理）
│   ├── datasets/垃圾四类检测YOLO/    # 垃圾四类数据集
│   ├── models/                       # yolov8n.pt / yolo26n.pt / face_detection/ / yolov8/
│   │                                 # （face_detection 的 caffemodel/prototxt 可缺失，config 已降级）
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   └── recognition_repository.py # 识别记录仓库
│   ├── runs/detect/                  # 推理输出
│   ├── scripts/                      # 验证/辅助脚本（create_pr / run_eval / verify_*.py）
│   └── services/                     # camera/face_detection/log/metrics/model_cache/
│                                     # perturbation/recognition/report/safe_text/
│                                     # training/yolo_service.py
│
├── frontend/
│   ├── web/                          # ✅ React 前端（当前主力）
│   │   └── src/
│   │       ├── main.tsx  App.tsx
│   │       ├── router/index.tsx      # 6 路由（/login + 5 业务）+ 懒加载 + 游客态守卫
│   │       ├── theme/index.ts        # AntD dark token（主题唯一配置点）
│   │       ├── layouts/MainLayout.tsx # 顶部导航(品牌+语言+游客提示条) + 侧边导航(5 项)
│   │       ├── layouts/AuthLayout.tsx # 登录/注册独立布局（不走 MainLayout）
│   │       ├── pages/                # Login（登录/注册/游客入口）+ Home/Upload/Stats/
│   │       │                         # Records/Settings（六页面结构；除 Home 外均为占位）
│   │       ├── components/           # EmptyState/PlaceholderPage/charts(TrendLine) 已建；
│   │       │                         # StatCard/DetectionCanvas 规划中
│   │       ├── api/                  # client.ts 已建；types.ts(openapi 生成) 已建；ws.ts 规划中
│   │       ├── mocks/                # MSW handler（按 OpenAPI 契约）
│   │       ├── stores/               # Zustand（useAuth/useTheme/useLang 已建；
│   │       │                         # useSettings/useDetection 规划中）
│   │       ├── hooks/                # useCamera/useWebSocket/useTrainingProgress（规划中·阶段 6）
│   │       ├── styles/               # global.css / layout.css
│   │       └── i18n/                 # index.ts / zh.json / en.json
│
├── contracts/                        # openapi.yaml（frontend/web src/api/types.ts 的生成源）
├── test/                             # 测试（unittest）
│   ├── __init__.py  path_setup.py
│   └── test_*.py                     # camera/config/db_concurrency/i18n/safe_text/
│                                     # services/training/yolo 等
│
├── 原型图/                           # React 重构 UI 原型（_shell + 首页/上传/历史记录/概览/设置/登录；历史记录页正式名"识别历史"）
├── 开发文档/                         # 接口设计/数据库设计/业务术语/开发任务顺序 等
└── 需求文档/                         # 用户故事 + 9 份需求文档（见「需求与规格」）
```

## 接口契约

> 🚧 **目标（规划中）**：以下端点与响应格式为 React + FastAPI 重构目标，**当前仅 /health /ready 探针已实现**，40 业务端点未实现，以 `开发文档/接口设计.md` 为权威。

### 响应格式

所有接口统一返回：

```json
{
  "code": 200,
  "message": "success",
  "data": { ... }
}
```

### 接口总览

> 完整契约（**40 HTTP + 1 WS**，含请求/响应示例、错误码、鉴权矩阵）以 `开发文档/接口设计.md` 为**端点权威**，字段约束以 `开发文档/数据库设计.md` 为权威；服务复用映射见接口设计文档 §5.2。

| 模块 | 端点数 | 前缀 |
|---|---|---|
| A 认证 auth | 4 | `/api/v1/auth` |
| B 用户 user | 6 | `/api/v1/user` |
| C 识别 detect | 6 + 1 WS | `/api/v1/detect` |
| D 记录 records | 4 | `/api/v1/records` |
| E 会话 sessions | 2 | `/api/v1/sessions` |
| F 统计 stats | 3 | `/api/v1/stats` |
| G 训练 train | 3 | `/api/v1/train` |
| H 评估 evaluate | 1 | `/api/v1/evaluate` |
| I 鲁棒性 robust | 1 | `/api/v1/robust` |
| J 日志 logs | 2 | `/api/v1/logs` |
| K 报表 reports | 2 | `/api/v1/reports` |
| L 设置 settings | 3 | `/api/v1/settings` |
| M 文件 files | 1 | `/api/v1/files` |
| N 系统 system | 2 | `/api/v1` |

核心端点示例：`/auth/register`、`/auth/login`、`/auth/logout`、`/auth/me`、`/detect/upload`、`/detect/batch`、`/detect/realtime`（WS）、`/train`、`/train/status`、`/records`、`/stats/summary`、`/stats/trend`、`/logs`、`/reports/recognition.csv`、`/reports/logs.csv`。

## 关键数据流

> 🚧 **目标（规划中）**：以下数据流依赖上述业务端点与 `frontend/web/`，当前均未实现。

### 上传识别

前端上传文件 → `POST /detect/upload`（多文件走 `/detect/batch`）→ 复用 `recognize_image()` → 返回检测框 + 标注图 base64 → 前端渲染 + `save_recognition_result()` 落库

### 实时识别（首页板块）

首页实时检测窗口：Canvas 压缩 → WebSocket 推理 → 返回结果（含部署场景分叉与多用户吞吐约束）；实时识别运行状态与首页中央大圆双向共享

## 主题设计系统（AntD Token 映射）

> 🚧 **目标设计（规划中）**：重构实现时遵循，对应 `原型图/`。

| 原型实测样式 | AntD Token 映射 |
|---|---|
| 页面背景 `#0B0B0D`、卡片 `#17171B`、内嵌块 `#1E1E23`、边框 `rgba(255,255,255,.06)` | `colorBgLayout` / `colorBgContainer` / `colorFillSecondary` / `colorBorder` |
| 主色 `#E8542F`（橙） | `colorPrimary` |
| 强调色 `#3DDC84`（绿）/ `#F5B841`（黄）/ `#FF4D4F`（红）/ `#4C8DFF`（蓝） | `success` / `warning` / `error` / `info` |
| 侧边栏 `#17171B` | `Layout.Sider` token |

> 色值以 `原型图/_shell.css` 实测为准（**原型为还原权威**），不沿用 spec 抄录值。还原验收对照原型逐像素核验。
| 夜间模式亮度滤镜 | AntD `darkAlgorithm` 切换（替代 CSS 滤镜 hack） |
| `@media` 多断点响应式（1160/1000/900/768/560，以原型实测为准） | AntD Grid + 响应式 token |

主题统一通过 `src/theme/index.ts` 的 AntD `ConfigProvider` token 配置，**禁止硬编码 CSS 颜色值**。

## 布局与导航

> 🚧 **目标设计（规划中）**：重构实现时遵循，对应 `原型图/`。

- **顶部导航栏**：品牌 Logo + 语言切换 + 主题切换 + **游客态提示条（"游客模式·仅可浏览" + 去登录）**
- **左侧导航栏**：5 项（对齐原型 `首页.html` `_shell.js` NAV），高亮当前路由：首页 `/`、上传识别 `/upload`、数据概览 `/stats`、识别历史 `/records`、设置 `/settings`（侧边 label 按原型为"设置"，页面正式名为"系统设置"）；**设置项对游客隐藏**
- **认证路由**：`/login`（登录 / 注册 / 以游客身份浏览），独立 AuthLayout，不走左侧导航
- **右侧内容区**：页面主体
- **语言切换**：顶部下拉 → `useLang` store → 持久化 `localStorage`

## 关键约束

### 后端约束

**当前有效**

- 沿用现有 `escape_text()` / `_safe_cell()` 防护动态文本与 CSV 注入
- 密码明文处理，不加密
- 用户只能查看和操作自己的数据（数据归属校验）

**目标（规划中）**

- uvicorn 必须单 worker（`--workers 1`）：训练状态已持久化到 `training_tasks`（RA-11），但**模型缓存仍为进程内内存态**，多 worker 导致模型重复加载与状态不同步
- CORS：开发期允许 `http://localhost:5173`
- 外网部署强制 `AUTH_TOKEN`，内网可关闭

### 前端约束（目标，规划中）

- 基于 Ant Design 5 组件开发，保持深色主题风格
- 所有页面路由懒加载（`React.lazy` + `Suspense`）
- 状态管理使用 Zustand，服务端状态使用 TanStack Query
- 国际化必须使用 i18next，禁止硬编码文案
- 禁止组件内直接 fetch/axios，统一走 services 层
- 禁止手写 API 类型定义，必须从 openapi-typescript 生成

### 退役清单（已完成）

- ✅ `frontend/legacy-streamlit/` 已随仓库整理删除（旧版 Streamlit 前端）
- ✅ Streamlit 依赖不再需要

### 保留清单（不改动）

- `backend/services/`
- `backend/repositories/`
- `backend/config.py`
- `test/`
- 模型资源文件（`backend/models/`、`backend/datasets/`）

## 代码风格

### Python（后端）

- 变量名：`snake_case`；类名：`PascalCase`；常量：`UPPER_SNAKE_CASE`
- 必须添加类型注解
- 优先使用 `async def`

### TypeScript（前端）

- 变量名：`camelCase`；组件名 / 类型名：`PascalCase`；常量：`UPPER_SNAKE_CASE`
- ES6+ 语法；函数组件 + Hooks
- 禁止 `any`，必须显式类型标注

### CSS / 样式

- 优先使用 AntD token 系统
- 自定义样式使用 CSS Modules
- 类名遵循 BEM：`block__element--modifier`
- 禁止内联样式（除动态计算值外）

## 开发规范

### Git 分支

- 当前分支：`dev`（`master` 为发布分支）
- 重构启动后建主开发分支 `feature/react-rebuild`
- 按里程碑验收，未通过不进入下一里程碑

### Mock 策略

- 使用 MSW 进行契约先行开发
- M1 里程碑后统一替换为真实 API
- Mock 数据必须与 OpenAPI schema 一致

### 错误处理

- 前端：统一错误边界组件 + TanStack Query 错误重试
- 后端：统一异常中间件，返回 `{code, message, data}` 格式

## 需求与规格

- 需求文档目录：`需求文档/`
- **用户故事**：`user-stories.md`（US-01 ~ US-11，游客 / 注册用户两角色）
- **9 份需求文档**：7 份 PRD（首页 / 上传识别 / 数据概览 / 识别历史 / 系统设置，其中实时识别-PRD 与边缘计算-PRD 为首页功能详设）+ 用户注册、用户登录 2 份需求描述
- **游客模式口径**：游客可浏览只读内容（首页 / 上传识别 / 数据概览 / 识别历史），操作被拦截并引导登录；**系统设置页对游客隐藏入口**
- **角色口径**：仅游客 / 注册用户两角色（US-01~11），观察员角色已移除
- 开发与验收以 PRD 为准；页面结构与 9 份需求文档功能列表一一对应

## 注意事项

1. 不要修改 `backend/services/`、`backend/repositories/` 中已有的业务逻辑，除非明确要求
2. 不要引入 Redux、MobX 等重量级状态管理
3. 不要使用全局样式文件，优先 AntD token
4. 不要手写 API 类型定义，必须从 openapi-typescript 生成
5. 不要在组件中直接写 fetch/axios，统一走 services 层
6. 训练相关接口必须考虑长时间运行场景，使用后台任务 + 轮询模式
7. CSV 导出必须经过 `_safe_cell()` 防注入处理
8. 前端基于原型 HTML（`原型图/`）开发，保持深色主题风格
