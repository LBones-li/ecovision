# 智能垃圾分类识别系统 · Windows exe 打包方案（CPU 分发版）

> 内部开发文档：记录「AI 智能检测平台」打包为 Windows 桌面 exe 的分发方案。
> 面向最终用户的说明书见 `backend/packaging/用户手册.md`（随包分发）。

## 1. 背景与结论

项目为 React + FastAPI + SQLite 架构，需交付为可直接分发的 Windows 桌面程序。
**结论：可以打包**，采用 **PyInstaller onedir + 仅识别 + CPU torch 优先** 方案，产物整体 zip 分发，目标用户**解压即用、无需装 Python/conda/Node/显卡驱动**。

| 决策项 | 选择 | 理由 |
|---|---|---|
| 打包工具 | PyInstaller（onedir） | torch 场景标准做法；onedir 启动快、可独立更新数据 |
| 功能范围 | **仅识别**（上传/实时 WS/统计/历史/设置/登录） | 训练+评估不入包；1.5 万张数据集完全外置（识别链路不读 datasets） |
| torch 版本 | **CPU 优先** | 体积 2.5-3.5GB、打包稳定；对方无需 N 卡/驱动即解压可用 |
| GPU 变体 | 同源码可选构建 | 换 cu121 wheel + `WASTE_DEVICE=auto` 即可；对方必须 N 卡+驱动 |
| Python 3.12 来源 | **conda 隔离环境 `build-py312`**（零污染，不碰系统/注册表/PATH） | 本机默认 3.14 不支持 torch 2.5.1；winget 装 3.12 会改 PATH、写注册表 |

## 2. 隔离原则（核心约束）

**打包所需全部文件收进 `backend/packaging/`，不改动原项目任何文件**：

- 不修改 `backend/api/main.py`：前端静态托管由 launcher **运行时**挂载
- 不修改 `backend/api/routers/files.py`：uploads 路径对齐由 launcher **运行时补丁**
- 不修改 `backend/config.py`：数据重定向用现成的环境变量覆盖（`DATABASE_PATH` 等）
- 保留清单（services / repositories / config / test / 模型 / datasets）全部遵守

> 唯一共享点：launcher 会 `import api.main`（与正常启动同一份代码），不产生任何副作用。

## 3. 技术原理

### 3.1 路径为什么在打包后天然成立

`backend/config.py` 中 `PROJECT_ROOT = Path(__file__).resolve().parent`（即 backend/），
onedir 冻结态下模块 `__file__` 固定指向 `_internal/backend/...`，因此：

- 模型 `PROJECT_ROOT/models/yolov8/best.pt` → 打包进 `_internal/backend/models/`，**零环境变量**命中
- 前端静态目录 `PROJECT_ROOT.parent / "frontend" / "web" / "dist"` → `_internal/frontend/web/dist`，冻结/开发两态通用
- 不依赖 cwd，exe 从任意目录（含中文/空格路径）启动不找错

### 3.2 可写数据重定向

app.db / uploads / logs 不能进 `_internal`（Program Files 只读、升级即失）。launcher 在
`import config` **之前**设 `DATABASE_PATH` → exe 同目录 `data/`（写探针失败回退 `%LOCALAPPDATA%\WasteClassificationSystem`）。

### 3.3 前端静态托管（不动 main.py）

launcher 拿到 `api.main.app` 实例后运行时挂载：

1. `app.mount("/assets", StaticFiles(...))` → hashed 资源
2. `app.add_api_route("/{full_path:path}")` SPA catch-all：深链回退 index.html；`/api` 首段透传 404；路径穿越防护

注册序在业务路由之后 → `/api/v1/*`、根探针 `/health` `/ready` 均先匹配，不被吞（已冒烟验证）。

### 3.4 uploads 路径补丁

`detect.py` 落盘用 `Path(repo.database_path).parent / "uploads"`（跟随 DB），而 `files.py` 写死
`PROJECT_ROOT/data/uploads`。DB 重定向后两者会不一致 → 历史图片 404。
launcher 在请求前重赋值 `files_router.UPLOADS_DIR = Path(DATABASE_PATH).parent / "uploads"`，对齐派生逻辑。

### 3.5 运行形态

- 程序化 `uvicorn.Config(app, host="127.0.0.1", port=8000, workers=1)` → **单 worker**，模型缓存进程内单例
- `console=False` 无黑窗；uvicorn 日志 RotatingFileHandler → `data/logs/server.log`；stdout/stderr 兜底
- 后台线程轮询端口就绪后 `webbrowser.open` 自动开浏览器
- 单实例：8000 被占用 → 视为已在运行，只开浏览器返回；可用 `WASTE_PORT` 换端口
- 退出：`stop.bat` 读 `data/server.pid` `taskkill` 结束

## 4. backend/packaging/ 文件清单

| 文件 | 作用 |
|---|---|
| `launcher.py` | exe 入口（见 §3，全部运行时装配） |
| `WasteApp.spec` | PyInstaller 配置（datas / hiddenimports / binaries / excludes） |
| `build_cpu.bat` | 一键构建：建 3.12 venv → 装 API 层 + CPU torch 栈 → 前端 build → PyInstaller |
| `stop.bat` | 运行时退出脚本（随包分发，spec 拷入 dist 根） |
| `用户手册.md` | 面向最终用户的说明书（随包分发，spec 拷入 dist 根） |
| `README.md` | 打包内部说明（构建/GPU 变体/分发/排障） |

## 5. 构建步骤

### 5.1 CPU 版（一键）

双击 `backend/packaging/build_cpu.bat`。前置：**Python 3.12**（本机用 conda 隔离环境 `build-py312`：
`conda create -n build-py312 python=3.12 -y`；脚本按 `PY312` → `build-py312` 环境 → `py -3.12` → `python` 自动定位）、前端 `npm install` 过。

> 注：bat 一律使用 ASCII 文本——Windows cmd 按 GBK 解析 bat，含中文的 UTF-8 bat 会因编码错位导致脚本解析失败、窗口闪退（曾踩过此坑，现已修复）。

### 5.2 CPU 版（手动，等价命令）

```bash
cd frontend/web && npm install && npm run build && cd ../..
# Python 3.12 由 conda 隔离环境 build-py312 提供
D:\Anaconda\envs\build-py312\python.exe -m venv Y:\build\wc-venv
Y:\build\wc-venv\Scripts\pip install -U pip pyinstaller
Y:\build\wc-venv\Scripts\pip install "fastapi>=0.115" "uvicorn[standard]>=0.30" websockets python-multipart "pydantic-settings>=2.4"
Y:\build\wc-venv\Scripts\pip install torch==2.5.1 torchvision==0.20.1 --extra-index-url https://download.pytorch.org/whl/cpu
Y:\build\wc-venv\Scripts\pip install "ultralytics==8.4.114" "opencv-python==4.14.0.94" "numpy==2.5.1" "pillow==12.3.0" "PyYAML==6.0.3" "matplotlib" "dill"
Y:\build\wc-venv\Scripts\pyinstaller backend\packaging\WasteApp.spec --noconfirm --clean --distpath backend\packaging\dist --workpath backend\packaging\build
```

构建前在 venv 里自检：`python -c "import torch,cv2,ultralytics"`。

### 5.3 GPU 变体（可选）

同一份源码，构建环境把 torch 换成 cu121，launcher 的 `WASTE_DEVICE` 默认值改 `auto`：

```bash
Y:\build\wc-venv\Scripts\pip install torch==2.5.1+cu121 torchvision==0.20.1+cu121 --extra-index-url https://download.pytorch.org/whl/cu121
```

体积 ~4-6GB，且**对方必须 N 卡 + 驱动**。

## 6. 产物与分发

```
backend/packaging/dist/WasteApp/
├─ WasteApp.exe          # 双击启动
├─ stop.bat              # 退出
├─ 用户手册.md            # 最终用户说明书
├─ _internal/            # 程序本体 + 模型 + 前端
└─ data/                 # 运行时生成（首发为空）
```

**分发前**：删除 `data/`（含本机数据库与识别记录），整体打 zip。

**对方环境要求**：Windows x64（Win10/11）、浏览器、磁盘 ≥4GB；未签名 exe 首次运行有 SmartScreen 提示（点「更多信息 → 仍要运行」）；建议在干净无 Python 的机器/虚拟机解压验证一次。

## 7. 验证

- 冒烟测试（静态挂载后 API 不被吞、SPA 回退正常、UPLOADS_DIR 可补丁）：临时脚本验证全过
- 原项目 unittest：`cd test && python -m unittest discover -s .` → 230 用例全过（零回归）
- 端到端：打包后按「干净机解压 → 双击 → 浏览器打开 → 上传识别 → 历史图片 → 报表 → stop.bat 退出」逐项验证

## 8. 风险与排障（内部视角）

| 风险 | 对策 |
|---|---|
| torch/cv2 DLL 缺失（0xc000007b） | 干净 3.12 venv + pip CPU wheel（避开 conda MKL）；构建前 import 自检 |
| ultralytics 字体/asset 缺失 | `collect_data_files("ultralytics")` |
| uvicorn/websockets 子模块漏打 | hiddenimports 显式声明（程序化 uvicorn 不走 CLI） |
| 杀软/SmartScreen 误报 | `upx=False`、onedir；正式发布可做代码签名 |
| 首次启动慢 5-20s | 就绪轮询开浏览器；可选后台预热模型 |
| 8000 端口冲突 | 单实例检测；`WASTE_PORT` 兜底 |
| Python 版本不匹配 | 构建必须 3.12（系统 3.14 不支持 torch）；用 conda 建 `build-py312` 隔离环境提供 |
| conda 建环境报 `pkgs/free` 404 | 本机 `.condarc` 清华镜像含已停用频道；用 `--override-channels -c …/anaconda/pkgs/main -c …/anaconda/cloud/conda-forge` 绕过（不改 .condarc） |
| bat 窗口闪退 / 乱码命令 | 已修复：bat 全 ASCII + 错误 `pause`；新脚本按 `PY312` → conda `build-py312` → `py -3.12` → `python` 定位 3.12 |

## 9. 与现有部署形态的关系

仓库已有 nginx + docker-compose 生产形态（nginx 托管 dist + /api 反代）。本方案与之一致：
前端同为 `frontend/web/dist`、后端同为单 worker uvicorn，只是把「nginx」换成「后端运行时挂载静态」，
把「源码 + conda 环境」换成「PyInstaller 自包含」。两者互不影响。
