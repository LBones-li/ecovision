# 智能垃圾分类识别系统

基于 YOLOv8 的垃圾分类识别平台：**React 18 + Vite + TypeScript + Ant Design 5** 前端，**FastAPI + SQLite** 后端。支持上传识别、实时识别（WebSocket）、识别历史、数据概览、系统设置、训练与鲁棒性测试。

## 快速开始（开发）

### 后端（conda 环境 `waste-yolo-gpu`）

> ⚠️ 首次使用：先按 `开发文档/环境搭建.md` 创建 conda 环境并安装推理层依赖（`pip install -r backend/requirements-gpu.txt`）。

```bash
cd backend
uv sync                    # API 依赖（fastapi/uvicorn/websockets/...）
uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1
```

⚠️ **必须单 worker**（`--workers 1`）：模型缓存为进程内内存态，多 worker 导致重复加载与状态不同步。

推理层依赖（torch/ultralytics/opencv）由 conda 环境管理，版本锁定见 `backend/requirements-gpu.txt`，搭建步骤见 `开发文档/环境搭建.md`。

### 前端

```bash
cd frontend/web
npm install
npm run mock      # MSW Mock 模式（无需后端）
npm run dev       # 真实 API 模式（需后端 8000，Vite proxy /api）
npm run build     # 生产构建 → dist/
```

## 测试

```bash
# 后端契约/单元测试（test/ 自动注入 backend 导入路径）
cd test && python -m unittest discover -s . -v

# 前端单测（vitest：i18n 键一致性 + 组件渲染）
cd frontend/web && npx vitest run

# 全链路 E2E（真实后端 + Playwright，需 GPU 与系统 Chrome）
bash backend/scripts/verify_e2e.sh
```

## Docker 一键部署

```bash
cd frontend/web && npm run build   # 生成 dist/
cd ../..
docker compose up -d              # 起 backend + nginx → http://localhost
```

- 后端：`pytorch/pytorch:2.5.1-cuda12.1` GPU 基镜像，`--workers 1`
- nginx：托管前端 `dist/` + `/api` 反代（含 WebSocket Upgrade，实时识别）
- 数据卷：`backend/data`（SQLite）、`models`、`datasets`、`runs`
- 部署级鉴权：`.env` 设 `WASTE_AUTH_TOKEN`（外网必须）

## CI

GitHub Actions（`.github/workflows/ci.yml`）：后端 unittest + 前端 lint/build。

## 文档

- `开发文档/`：接口设计、数据库设计、开发任务顺序、各阶段实现记录
- `需求文档/`：9 份需求文档 + 用户故事
- `原型图/`：UI 原型（React 还原权威）
