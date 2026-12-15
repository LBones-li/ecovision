# -*- mode: python ; coding: utf-8 -*-
"""WasteApp · PyInstaller 打包配置（onedir / 仅识别 / CPU 优先）。

构建（仓库根目录下，Python 3.12 venv）：
    pyinstaller backend\\packaging\\WasteApp.spec --noconfirm --clean \
        --distpath backend\\packaging\\dist --workpath backend\\packaging\\build

产物：backend/packaging/dist/WasteApp/（整体 zip 分发，zip 内删除 data/）

GPU 变体：构建环境装 torch 2.5.1+cu121 即可，源码不变（config.WASTE_DEVICE 留 auto）。
"""

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

# SPECPATH 为 spec 所在目录 backend/packaging/
ROOT = Path(SPECPATH).resolve().parent.parent   # 仓库根
BACKEND = ROOT / "backend"
PACKAGING = BACKEND / "packaging"

# ===== 数据资源 =====
datas = [
    # 前端静态产物（vite base="/"，挂根路径）
    (str(ROOT / "frontend" / "web" / "dist"), "frontend/web/dist"),
    # 主检测模型：落 _internal/models/...（冻结态 config.PROJECT_ROOT=_internal/，默认路径命中）
    (str(BACKEND / "models" / "yolov8" / "best.pt"), "models/yolov8"),
    # 材质分类模型（缺失自动降级，仍打包以增强识别）
    (str(BACKEND / "models" / "material_cls" / "best.pt"), "models/material_cls"),
    # 注：stop.bat / 用户手册.md 由 build_cpu.bat 在打包后 copy 到 exe 同目录（不放 _internal/）
]
# ultralytics 数据文件：Arial.ttf 字体 / cfg/*.yaml / assets（缺则标注或加载报错）
datas += collect_data_files("ultralytics")

# ===== 隐藏导入（程序化 uvicorn 不走 CLI，需显式声明）=====
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "websockets.routing",
    "websockets.asyncio.server",
    "websockets.asyncio.client",
    "anyio._backends._asyncio",
    # ultralytics 反序列化 YOLO 权重所需，但源码不显式 import（运行时检查）→ 必须显式打进
    "dill",
]
hiddenimports += collect_submodules("ultralytics")

# ===== 动态库 =====
binaries = (
    collect_dynamic_libs("cv2")
    + collect_dynamic_libs("torch")
    + collect_dynamic_libs("torchvision")
)

# ===== 排除项 =====
# streamlit 仅 model_cache.py try/except 兜底引用，可安全排除；
# IPython 在 ultralytics 中为函数内延迟 import，可排除；
# ⚠️ matplotlib 不能排除：ultralytics.models.yolo.semantic.train 顶层 import matplotlib.pyplot（会随 ultralytics.models.yolo 一起加载）
excludes = ["streamlit", "IPython", "jupyter", "tkinter", "pytest"]

a = Analysis(
    [str(PACKAGING / "launcher.py")],
    pathex=[str(BACKEND)],  # 使 `from api.main import app` / `from config import ...` 可解析
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

icon_path = PACKAGING / "icon.ico"
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="WasteApp",
    console=False,   # 无黑窗；调试期可改 True
    upx=False,       # 关 UPX 防杀软误报
    icon=str(icon_path) if icon_path.exists() else None,
)

coll = COLLECT(exe, a.binaries, a.datas, name="WasteApp", upx=False)

# 拷贝最终用户可见文件到 exe 同目录（不随 datas 进 _internal/）。
# stop.bat 需与 exe 同级才能读到 data\server.pid；用户手册同放根目录便于分发。
import shutil

_dist_dir = Path(DISTPATH) / "WasteApp"
for _fname in ("stop.bat", "用户手册.md"):
    shutil.copy2(PACKAGING / _fname, _dist_dir / _fname)
