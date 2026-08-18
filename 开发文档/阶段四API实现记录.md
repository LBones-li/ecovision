# 阶段四 API 实现记录

> 后端 FastAPI 业务端点 · 全三批完成 · 完成日期：2026-08-12
> 对应 `开发任务顺序列表.md` 阶段 4（4.1~4.7 + 4.6 契约测试）
> 里程碑 **M1 API 冻结核心集达成**（30 HTTP 路径 + 1 WS；G/H/I/K 7 端点预留阶段 7/8）

## 批次总览

| 批次 | 子任务 | 端点 | 状态 |
|---|---|---|---|
| **第一批** | 4.1 认证 REST | `/auth/register` `/login` `/logout` `/me` | ✅ |
| 第一批 | 4.5 权限与数据归属 | L1 `AUTH_TOKEN` + L2 角色 + user_id 过滤 | ✅ |
| 第一批 | 4.7 统计聚合 | `/stats/summary` `/logs/summary` `/evaluate/snapshot` | ✅ |
| **第二批** | 4.2 识别 REST | `/detect/upload` `/batch` `/image` | ✅ |
| 第二批 | 4.3 会话 | `/detect/session/start` `/stop` | ✅ |
| **第三批** | 4.4 实时 WS | `/detect/realtime`（WS） | ✅ |
| 各批 | 4.6 契约测试 | `test_api_contract` 31 + `test_api_detect` 12 + `test_api_realtime` 8 = 51 项 | ✅ 全绿 |

**验收结论**：认证/识别/会话/统计/WS 契约全部对齐，两层鉴权 + 数据归属实测通过，全量 **203 项 unittest 全绿**，真实库迁移完成。

## 交付物

**新增（14）**：
- 第一批：`api/response.py`、`api/security.py`、`api/deps.py`、`api/schemas/auth.py`、`api/routers/auth.py` / `stats.py` / `logs.py` / `evaluate.py`、`test/test_api_contract.py`
- 第二批：`api/adapters.py`、`api/schemas/detect.py`、`api/routers/detect.py`、`test/test_api_detect.py`
- 第三批：`api/routers/realtime.py`、`test/test_api_realtime.py`

**修改（7）**：`api/settings.py`（token 字段）、`api/main.py`（middleware 鉴权 + 6 业务路由）、`routers/health.py`（复用 ok()）、`deps.py`（get_settings_repo / deploy_auth 改 middleware）、`recognition_repository.py`（user_id 过滤 + 会话方法 + `_insert_record` 16 列）、`user_repository.py`（is_device_revoked）、`recognition_service.py`（RecognitionRecord +9 字段）、`metrics_service.py`（dashboard user_id + build_log_summary/today_hourly_classes）

## 关键设计

### 第一批：认证 / 鉴权 / 统计
- **token**：HMAC 自签（payload `{user_id, exp}`），无 JWT 依赖；secret 空则项目根派生，生产须 `WASTE_TOKEN_SECRET`
- **鉴权**：L1 `AUTH_TOKEN` 空=内网全开 / 非空=HTTP middleware 全路由 Bearer（豁免 register/login，放行 OR 用户 token）；L2 游客只读、操作 403、token 无效 401
- **数据归属**：登录用户按 `user_id` 过滤，游客全局只读（NULL 归属行）

### 第二批：识别 / 会话
- **status 派生**：hazard 命中 → alert；max_conf < `alert.low_confidence_threshold` → low_confidence；否则 normal
- **落库**：`_insert_record` 写全 16 列；`RecognitionRecord` 加 user_id/session_id/confidence/status/remark/图片路径字段
- **会话码**：realtime `S{date}_{time}_{i}`、upload `S{date}_U{time}_{i}`；target_count 按节流间隔×时长估算
- **批次**：失败文件红徽不阻断整批，终态 `actual_count + failed_count = target_count`

### 第三批：实时 WS
- **丢帧**：receiver/processor 双任务，`latest` 只留最新帧（照搬 verify 脚本）
- **帧配额**：全局 50fps，超预算降频 5fps（补偿至 55），仍超限 429
- **节流落库**：`should_persist_realtime_result` + `realtime.throttle_seconds`，联动 `increment_session`
- **guest 只读**：可连可看，帧推理返回 403 消息（不推理不落库）
- **心跳**：ping → pong；**会话过期**：连接内自动 stop

## 实施中踩坑（已解决）

1. **PEP563**：`WebSocket`/`WebSocketDisconnect` 必须模块顶层 import（`from __future__ import annotations` 下函数内局部 import → NameError / 握手 403）
2. **deploy_auth 与 WS 不兼容**：应用级依赖在 WS 路由不注入 `Request` → 改为 **HTTP middleware**（只处理 HTTP），WS 内部按 `websocket.query_params` 自管 L1
3. **首帧 fps=1e9**：`compute_smoothed_fps` 首帧间隔取 `1e-9` → 下行 clamp 到 `realtime.fps_max`
4. **会话懒归档**：残留 active 会话超 `session_seconds`（断线未 stop）→ C-04 start 时先自动结束再建新（避免 409 堵死）

## 真实库迁移

- `data/app.db` 旧 3 表 → 8 表全量：重建 records（+6 列）+ 扩展 logs（+5 列）+ 180 条回填 + settings 22 键种子
- **备份**：`data/app.db.bak-20260812`；脚本 `-m scripts.migrate_schema` 幂等可重跑

## 风险收口

| 风险 | 状态 |
|---|---|
| PEP563 WS 注解 | ✅ 解决（模块顶层 import） |
| deploy_auth query token | ✅ 规避（改 HTTP middleware + WS 内部校验） |
| `_PREDICT_LOCK` 串行 | 🟢 可接受（单模型 GPU 物理约束，帧配额兜底） |
| FrameQuota 进程内存态 | 🟢 可接受（uvicorn 单 worker 强制约束内安全） |
| 会话 expires 归档 | ✅ 已修复（C-04 懒归档） |
| logout 吊销设备语义 | 🟡 待前端确认（当前默认不传则安全） |
| AUTH_TOKEN 下探针被拦 | 🟡 外网部署时 nginx 放行 `/health` `/ready` |
| `/docs` 开放 | 🟡 外网可接受（schema 非敏感） |
| login 撞库 | ⚠️ 外网上线前建议失败限速 |

## 测试与验证

- 契约测试 51 项全绿（contract 31 / detect 12 / realtime 8）
- 全量 `cd test && python -m unittest discover -s .` **203 项全绿**
- WS 冒烟：发帧→收下行（frame_id/detections/fps/persisted）、ping→pong、guest 403、坏会话关闭
