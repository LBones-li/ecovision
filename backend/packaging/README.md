# WasteApp 打包（PyInstaller onedir）

> 本目录**与项目其他部分隔离**：打包所需文件全部在此，**不改动原项目任何文件**，不影响原项目开发与运行。

## 已确定决策

| 项 | 选择 |
|---|---|
| 分发形态 | onedir 文件夹（`dist/WasteApp/`），整体 zip 分发 |
| 功能范围 | **仅识别**（上传 / 实时 WS / 统计 / 历史 / 设置 / 登录）；训练+评估不入包，数据集完全外置 |
| torch | **CPU 版优先**（对方无需 N 卡/驱动，解压即用）；GPU 版同源码，换构建环境即可 |
| Python 3.12 来源 | **conda 隔离环境 `build-py312`**（`D:\Anaconda\envs\build-py312`，零污染：不碰系统 Python/注册表/PATH） | 本机默认 3.14 不支持 torch 2.5.1；winget 装 3.12 会改 PATH |

## 原理（为什么不改原项目文件）

- 后端 `config.py` 所有路径基于 `__file__` 定位 `backend/`，onedir 下冻结态命中 `_internal/backend/`，模型/前端目录**零环境变量**。
- launcher（入口）在 `import api.main` **之后**运行时完成两件事：
  1. 挂载前端静态资源 `/assets` + SPA 深链回退（catch-all，不挡 `/api/*`）；
  2. 补丁 `api.routers.files.UPLOADS_DIR` 与 `detect.py` 的 `Path(db).parent/uploads` 派生一致（DATABASE_PATH 重定向后历史图片不 404）。
- 可写数据（app.db / uploads / logs）由 launcher 在 import 前设 `DATABASE_PATH` 指向 exe 同目录 `data/`（不可写回退 `%LOCALAPPDATA%\WasteClassificationSystem`）。
- 程序化 uvicorn `workers=1`，满足模型缓存进程内单例约束。

## 构建（CPU 版）

一键脚本：**双击 `build_cpu.bat`**（自动建 3.12 venv、装依赖、构建前端、PyInstaller）。

> ⚠️ 前置：**Python 3.12**。本机采用 conda 隔离环境 `build-py312`（`D:\Anaconda\envs\build-py312`），
> 零污染（不碰系统 Python、不进注册表、不改 PATH）。脚本自动按 `PY312` → `build-py312` 环境 → `py -3.12` → `python` 顺序定位。

手动等价命令（仓库根目录）：
```bash
cd frontend/web && npm install && npm run build && cd ../..
# Python 3.12 venv（由 conda 隔离环境 build-py312 提供）
D:\Anaconda\envs\build-py312\python.exe -m venv Y:\build\wc-venv
Y:\build\wc-venv\Scripts\pip install -U pip pyinstaller
Y:\build\wc-venv\Scripts\pip install "fastapi>=0.115" "uvicorn[standard]>=0.30" websockets python-multipart "pydantic-settings>=2.4"
Y:\build\wc-venv\Scripts\pip install torch==2.5.1 torchvision==0.20.1 --extra-index-url https://download.pytorch.org/whl/cpu
Y:\build\wc-venv\Scripts\pip install "ultralytics==8.4.114" "opencv-python==4.14.0.94" "numpy==2.5.1" "pillow==12.3.0" "PyYAML==6.0.3" "matplotlib" "dill"
Y:\build\wc-venv\Scripts\pyinstaller backend\packaging\WasteApp.spec --noconfirm --clean --distpath backend\packaging\dist --workpath backend\packaging\build
```

⚠️ 必须 Python 3.12（系统默认 3.14 不支持 torch）。未装时用 conda 建隔离环境：`conda create -n build-py312 python=3.12 -y`；构建前在 venv 里 `python -c "import torch,cv2,ultralytics"` 自检。

## GPU 版（可选）

同一份源码，只把构建环境的 torch 换成 cu121 版：
```bash
Y:\build\wc-venv\Scripts\pip install torch==2.5.1+cu121 torchvision==0.20.1+cu121 --extra-index-url https://download.pytorch.org/whl/cu121
```
然后 `WASTE_DEVICE` 留 auto（launcher 里 `os.environ.setdefault("WASTE_DEVICE", "cpu")` 需改为 `"auto"` 或删除）。体积 ~4-6GB，且**对方必须 N 卡 + 驱动**。

## 分发注意（重要）

- 产物 `backend/packaging/dist/WasteApp/`，**打包 zip 前删除 `data/` 目录**（含你的数据库与识别记录）。
- **`用户手册.md` 已由 spec 拷入 dist 根目录**，随包分发给最终用户（快速开始/使用说明/注意事项/FAQ）。
- 未签名 exe 首次运行会弹 SmartScreen「已保护你的电脑」→ 让用户点「更多信息 → 仍要运行」；国产杀软可能误报。要无感分发需代码签名证书。
- 对方环境要求：Windows x64（Win10/11）、浏览器、磁盘 ≥4GB、首次启动等 5-20s。
- 建议在干净无 Python 的 Windows 机器/虚拟机解压验证一次。

## 运行 / 退出

- **启动**：双击 `WasteApp.exe`（无黑窗）→ 浏览器自动打开 `http://127.0.0.1:8000/`。
- **退出**：双击同目录 `stop.bat`（读 `data/server.pid` 结束进程）。
- **日志**：`data/logs/server.log`；**数据**：`data/app.db` + `data/uploads/`。
- **换端口**：设环境变量 `WASTE_PORT=9000`（8000 被占用时）。

## 排障

| 现象 | 处理 |
|---|---|
| 双击无反应 / 端口被占用 | 看 `data/logs/server.log`；或设 `WASTE_PORT` 换端口 |
| SmartScreen / 杀软拦截 | 「更多信息 → 仍要运行」；加白名单；或做代码签名 |
| 历史记录图片 404 | 确认用了最新 launcher（UPLOADS_DIR 补丁生效） |
| 首次上传很慢 | 首次加载模型正常，后续已缓存 |
| 想改无黑窗为黑窗调试 | spec 里 `console=False` 改 `True` 重新打包 |
| 建 conda 环境报 `pkgs/free` 404 | 本机 `.condarc` 含清华已停用频道；临时绕过：`conda create ... --override-channels -c https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/main -c https://mirrors.tuna.tsinghua.edu.cn/anaconda/cloud/conda-forge` |
| bat 窗口一闪而过 / 乱码命令 | 已修复：bat 一律 ASCII，出错会 `pause` 停住显示原因（旧版含中文 UTF-8 会因 GBK 解析崩掉） |
