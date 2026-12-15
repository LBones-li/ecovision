# 智能垃圾分类识别系统 · GPU / CPU 环境切换指南

> 在同一台机器上 **GPU ⇄ CPU 自由切换运行**，**源码零改动**。
> 核心思路：**两个 conda 环境各装一套推理栈 → 启动时换 python 可执行文件即为切换**。
> 关联文档：`环境搭建.md`（从零搭建）、`智能垃圾分类识别系统-环境依赖清单.md`（全栈依赖）、`启动脚本.bat`（一键启动）。

---

## 一、原理：device 自动探测，无需改码

后端推理设备由 `backend/services/model_cache.py::get_device()` 在**运行时动态解析**，不写死：

- 默认配置 `WASTE_DEVICE=auto`（`backend/config.py`），解析逻辑：
  - `torch.cuda.is_available() = True` → `cuda:0`
  - `torch.cuda.is_available() = False` → 自动回退 `cpu`
- 显式设置 `WASTE_DEVICE=cpu` / `cuda` / `cuda:<index>` 可强制指定。
- 实测验证（同一份代码，零改动）：

| 环境 | torch | `get_device('auto')` 结果 |
|---|---|---|
| `waste-yolo-gpu` | 2.5.1+cu121 | `cuda:0` |
| `waste-yolo-py312` | 2.13.0+cpu | `cpu` |

---

## 二、环境现状（2026-08-20 实测锁定）

### 2.1 推理环境两个，各装一套 torch

> ⚠️ **GPU 版与 CPU 版 torch 同名**（`torch`），装进同一环境会互相覆盖。
> 因此必须**两个环境各装一套**，通过启动命令切换，而不是在单环境内换包。

| 环境 | torch | CUDA | 定位 | API 层依赖 |
|---|---|---|---|---|
| `waste-yolo-gpu` | 2.5.1+cu121 | ✅ 可用（1 卡） | **默认 / 推荐**（GPU 推理） | ✅ 齐全 |
| `waste-yolo-py312` | 2.13.0+cpu | ❌ 无 | **无 GPU 机器备选**（CPU 推理） | ✅ 已补装（见 §2.3） |

> 注：两个环境 ultralytics 均为 8.4.114，模型推理结果一致，仅速度不同。

### 2.2 推理层（conda 管理，两环境相同，仅 torch 构建不同）

| 包 | GPU 环境 | CPU 环境 | 用途 |
|---|---|---|---|
| torch | 2.5.1+cu121 | 2.13.0+cpu | 推理框架 |
| torchvision | 0.20.1 | 随 torch | torch 配套 |
| torchaudio | 2.5.1 | 随 torch | torch 配套 |
| ultralytics | 8.4.114 | 8.4.114 | YOLO 推理 |
| opencv-python | 4.14.0 | 4.14.0 | 图像处理 |
| numpy / pillow / pyyaml | 同 | 同 | 数值 / 标注图 / 配置 |

### 2.3 API 层（两个环境都需安装，注意 CPU 环境易缺）

API 层依赖（fastapi / uvicorn / websockets / python-multipart / pydantic-settings）在 **GPU 环境默认齐全**；
但 **CPU 环境往往只装了推理栈，缺 API 层依赖**，首次切换前需补装：

```bash
/d/Anaconda/envs/waste-yolo-py312/python.exe -m pip install \
    "fastapi>=0.115.0" "uvicorn[standard]>=0.30.0" "websockets>=12.0" \
    "python-multipart>=0.0.9" "pydantic-settings>=2.4.0"
```

> `sqlalchemy` **无需安装**：`backend/repositories/database.py` 用的是标准库 `sqlite3`，不依赖 ORM。

---

## 三、切换操作手册

> 前端（Vite，`localhost:5173`）**不涉及 torch，切换时无需动**。
> 仅需停旧后端 → 换 python 重启后端（`localhost:8000`）。

### 3.1 GPU → CPU

**① 停掉当前后端**
- 手动起：在启动窗口按 `Ctrl+C`
- 后台任务：在 Claude Code 中用任务 ID 停止

**② 首次补装 CPU 环境 API 依赖**（§2.3，之后跳过）

**③ 用 CPU 环境启动后端**

```bash
cd backend
/d/Anaconda/envs/waste-yolo-py312/python.exe -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --reload
```

**④ 前端保持运行，不动**

### 3.2 CPU → GPU（切回）

```bash
# 先停掉当前后端（Ctrl+C / 任务停止）
cd backend
/d/Anaconda/envs/waste-yolo-gpu/python.exe -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --reload
```

### 3.3 一键启动脚本（默认 GPU 环境）

`开发文档/启动脚本.bat` 内写死了 GPU 环境 python 路径（`set PY=D:\Anaconda\envs\waste-yolo-gpu\python.exe`），
切到 CPU 时将该行改为 `D:\Anaconda\envs\waste-yolo-py312\python.exe` 即可。

---

## 四、切换后验证

> ⚠️ **`/ready` 探针的 `device` 字段是硬编码占位**（`api/routers/health.py` 固定返回 `"cpu"`），
> **不能用于验证实际设备**。

可靠验证方式：

```bash
# 1) 服务探针（确认存活 + 数据库 ok）
curl http://localhost:8000/health
curl http://localhost:8000/ready

# 2) 确认后端进程用的 python 归属哪个环境
#    Windows（PowerShell）：查 uvicorn 进程的 ExecutablePath
#    应为 D:\Anaconda\envs\waste-yolo-py312\python.exe（CPU）或 waste-yolo-gpu（GPU）

# 3) 跑一次单图识别看耗时：GPU 秒级内出结果，CPU 明显变慢（数百 ms ~ 秒级）
```

---

## 五、注意事项

1. **勿设死 `WASTE_DEVICE=cuda`**：保持默认 `auto` 即可自动探测。若设死 `cuda` 而切到 CPU 环境，启动会按 `model_cache.py` 抛错提示改用 `cpu`。
2. **模型文件共用**：`backend/models/`（`best.pt` 等）两个环境共用同一份，**无需复制**。
3. **uvicorn 必须单 worker**（`--workers 1`）：模型缓存为进程内内存态，多 worker 会导致重复加载与状态不同步。
4. **性能差异**：GPU 实时 WS 实测 480p p95=24.72ms；CPU 上 YOLOv8n 单帧通常达**秒级**，**实时检测（WebSocket）不建议在 CPU 上跑**，上传单图识别可接受。
5. **训练脚本** `train_detect.py --device auto` 同样遵循自动探测，两个环境均可训练，但 CPU 训练极慢，建议训练始终用 GPU 环境。

---

## 六、快速决策表

| 场景 | 用哪个环境 |
|---|---|
| 默认开发 / 实时检测 / 训练 | `waste-yolo-gpu` |
| 无 GPU 机器跑通功能链路 | `waste-yolo-py312` |
| 仅上传单图识别 | 两者皆可（CPU 慢但可用） |
