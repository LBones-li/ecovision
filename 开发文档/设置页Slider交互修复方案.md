# 设置页 Slider 交互修复方案

> 日期：2026-08-17 · 关联：系统设置 PRD、`frontend/web/src/pages/Settings.tsx`、`stores/useSettings.ts`
> 状态：✅ 已实施（2026-08-17），待栗爹浏览器验收

## 1. 问题现象（栗爹验收反馈）

设置页 5 个滑块异常：**没有滑块圆点、轨道左端有小圆点/竖线、点击无反应**：

1. 识别配置·置信度阈值（应 0.6）
2. 实时阈值（应 0.5）
3. 上传阈值（应 0.6）
4. 实时·FPS 上限（应 30）
5. 历史与告警·低置信阈值（应 0.6）

同时账户区域（顶部昵称 / 设备管理 / 登录历史 / 操作日志）**也为空**（栗爹已确认，账户问题另行处理）。

## 2. 根因链（代码已证）

1. `Settings.tsx::loadAll` 用 `Promise.all` 并行请求 `GET /settings` + `GET /user/profile`——**任一个失败整批失败**，`catch` 静默吞掉（`Settings.tsx:36-58`）
2. `settings` state 保持空 → 5 个 slider 的 `value={Number(settings[key] ?? min)}`（`Settings.tsx:131-139`）**全部退化为 `min` 兜底** → handle 停轨道最左端（视觉上"没有滑块、左端小圆点"）
3. 右侧 mono 数字 `Number(settings[key] ?? 0.6)` 同样兜底 → 显示 0.60
4. **账户区域空 = 同一批请求失败**（`GET /user/profile` / `/user/devices` / `/user/login-history` / `/settings/log`），与滑块**同源**

**结论**：滑块退化**不是独立的 slider bug**，而是「设置页数据加载失败」的连锁表现；也不是 2026-08-17 第一批设置项接入引入（第一批未触碰 Slider 渲染/交互，`Settings.tsx` 仅加 `onPrefNight` 两行）。

## 3. 对识别能力的影响（确认：无）

- 修复**只改前端交互层**（`Settings.tsx` slider 值源 / marks / 保存逻辑），**不触碰后端推理路径**（`yolo_service`、`detect.py` 阈值消费已正常）
- 不改变任何默认值（0.6/0.5/0.6/30/0.6），不改变识别算法；仅恢复「用户可调参」能力
- 用户调低阈值 → 可能增加背景误检、调高 → 可能增加漏检：参数调整的自然结果（同 2026-08-12 阈值实测口径），非代码修改导致的行为退化

## 4. 修复方案

### 4.1 slider 值源改为 useSettings store（独立于 loadAll 的本地 settings state）

`frontend/web/src/pages/Settings.tsx`：
- 组件顶层用 `useSettings` 读 5 个 slider 相关值（fallback = DB 种子默认）：
  - `threshold.value` → 0.6、`threshold.realtime` → 0.5、`threshold.upload` → 0.6、`realtime.fps_max` → 30、`alert.low_confidence_threshold` → 0.6
- `slider` helper 改为接收 `value` + 专属 `onChange`（普通函数不能用 hook）：
  ```tsx
  const slider = (key: string, value: number, min: number, max: number, step: number) => (
    <Slider
      min={min} max={max} step={step}
      value={value}
      onChange={(v) => { useSettings.getState().setValue(key, v); setKey(key, v) }}
      marks={{ [min]: String(min), [max]: String(max) }}
    />
  )
  ```
- `marks` 两端显示 min/max **可点击刻度**（解决"左端小圆点/竖线"不可点问题；mark 点击触发 onChange 跳转）

### 4.2 保存逻辑统一从 useSettings 读

`saveSettings` 改为遍历 `useSettings.getState().values` 全量 PUT（而非 `settings` state——后者在 loadAll 失败时为空）。

### 4.3 根因定位（与账户问题一并处理）

- 实测 `GET /api/v1/settings`、`GET /api/v1/user/profile` 响应码/错误，定位 loadAll 失败点（401 token 失效 / 500 端点异常 / 403）
- 账户区域修复与根因同步，不单独提前

### 4.4 边界

- **不改**后端（settings/detect/realtime 消费逻辑已正常）
- **不改** `useSettings` store / `services/settings.ts`（已具 `coerceValue` 强转与容错）
- switch/select 当前也读 `settings[key]`，loadAll 失败时同样退化；是否同迁移至 useSettings 视实测根因范围定（数据加载修复后能统一恢复则不改，否则一并迁移）

## 5. 验证

1. 启动前后端 → 登录 → 设置页：5 个 slider 正常渲染 handle（值正确），两端显示 min/max 可点击刻度；拖动/点击两端 → 值变化 → 保存 → `GET /settings` 落库、`/settings/log` 出现记录
2. 加载失败容错：临时让 `GET /user/profile` 失败 → slider 仍显示默认值且可交互（不再退化）
3. 后端全量 unittest：`cd test && waste-yolo-gpu python -m unittest discover -s .`
4. 前端：`npm run build` + `npx vitest run`

## 6. 关键文件

| 操作 | 文件 |
|---|---|
| 修改 | `frontend/web/src/pages/Settings.tsx`（slider 值源 / marks / 保存逻辑） |
| 诊断 | 后端 `GET /settings`、`GET /user/profile`（实测定位 loadAll 失败点） |
| 复用 | `stores/useSettings.ts`（`get`/`setValue`）、`services/settings.ts`（`coerceValue`） |

## 7. 实施记录（2026-08-17）

- **已完成**：`Settings.tsx` 5 个 slider 值源改为 `useSettings` store（fallback = DB 种子默认 0.6/0.5/0.6/30/0.6）；`slider()` helper 加两端 `marks`（可点击刻度）+ `slider-cell` 弹性容器（避免刻度重叠）；`saveSettings` 合并 `useSettings.values` + 本地 `settings` state
- **后端 L-02 修复（验收追加）**：一次保存仅写**一条聚合日志**（原先按 key 各写一条 → "保存一次 N 条记录"，违反契约 L-02）；只记录实际变化的 key；message 用**中文显示名**（`SETTING_LABELS` 映射，对齐契约示例「置信度阈值 0.60→0.75」）
- **实测**：启动前后端后 curl 带 token 实测 `GET /settings`、`GET /user/profile` 均 **200 正常**（后端数据加载无问题）；token secret 从 `PROJECT_ROOT` 派生、重启稳定
- **遗留**：栗爹此前浏览器所见「账户区域空 + 滑块退化」的具体触发场景（loadAll 失败点）待复现定位——curl 无法复现，可能与当时服务状态/浏览器状态有关；账户问题按栗爹约定另行处理
- **验证**：`npm run build` ✅、`npx vitest run` 12 项 ✅；待栗爹浏览器刷新 `/settings` 验收 5 个 slider 可调
