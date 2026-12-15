"""WasteApp Windows 桌面版入口（PyInstaller onedir 打包专用）。

隔离原则
--------
- 不改动原项目任何文件（backend/api/main.py、backend/config.py 等保持原样）。
- 前端静态托管、uploads 路径对齐全部在本入口层运行时完成：
  1) import api.main 拿到 app 实例后，运行时 mount `/assets` + 注册 SPA catch-all；
  2) 补丁 api.routers.files.UPLOADS_DIR，使其与 detect 落盘的 `Path(db).parent/uploads` 派生一致。
- 数据（app.db / uploads / logs）重定向到 exe 同目录 `data/`（不可写回退 %LOCALAPPDATA%）。

运行约束
--------
- 程序化 uvicorn 单进程单 worker（workers=1），模型缓存为进程内单例。
- 先设环境变量、后 import config（config.py 模块级 os.getenv 解析）。
- console=False 构建，无控制台黑窗；uvicorn 日志写 data/logs/server.log。
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _is_frozen() -> bool:
    """PyInstaller 冻结态判断。"""
    return getattr(sys, "frozen", False)


def _app_root() -> Path:
    """exe 所在目录（冻结态）或仓库根（源码直接运行时）。"""
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    # backend/packaging/launcher.py -> 仓库根
    return Path(__file__).resolve().parents[2]


def _resolve_data_dir(exe_dir: Path) -> Path:
    """可写数据目录：优先 WASTE_DATA_DIR，其次 exe 同目录 data/，不可写回退 LOCALAPPDATA。"""
    if os.environ.get("WASTE_DATA_DIR"):
        data_dir = Path(os.environ["WASTE_DATA_DIR"]).resolve()
    else:
        data_dir = exe_dir / "data"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        probe = data_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return data_dir
    except OSError:
        fallback = Path(os.environ.get("LOCALAPPDATA", str(exe_dir))) / "WasteClassificationSystem"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _port_in_use(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def _pick_port() -> int:
    """默认 8000（单实例约定）；可被 WASTE_PORT 覆盖。"""
    if os.environ.get("WASTE_PORT"):
        return int(os.environ["WASTE_PORT"])
    return 8000


def _open_browser_when_ready(port: int) -> None:
    """后台线程轮询端口就绪后打开默认浏览器。"""

    def _run() -> None:
        for _ in range(300):
            if _port_in_use(port):
                break
            time.sleep(0.2)
        time.sleep(0.6)
        try:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def _mount_static(app, static_dir: Path) -> None:
    """入口层为 app 挂载前端静态资源 + SPA 回退（不改 api/main.py）。

    - 注册序：业务路由已全部注册，此处追加 mount 与 catch-all 在最末尾，
      `/api/*`、根探针 `/health` `/ready` 均先匹配，不受影响。
    - SPA 深链（如 /records）回退 index.html；/api 透传 404，防吞 API 404。
    """
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles

    static_root = static_dir.resolve()

    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    def _spa_fallback(full_path: str):
        if full_path.split("/", 1)[0] == "api" or full_path in {"openapi.json", "docs", "redoc"}:
            return JSONResponse(status_code=404, content={"code": 404, "message": "Not Found", "data": None})
        candidate = (static_root / full_path).resolve()
        if not candidate.is_relative_to(static_root):
            return JSONResponse(status_code=404, content={"code": 404, "message": "Not Found", "data": None})
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(static_root / "index.html")

    app.add_api_route(
        "/{full_path:path}",
        _spa_fallback,
        methods=["GET"],
        include_in_schema=False,
    )


def main() -> int:
    exe_dir = _app_root()
    data_dir = _resolve_data_dir(exe_dir)
    port = _pick_port()

    # 单实例：默认端口已被占用（视为已在运行）→ 只开浏览器返回
    if _port_in_use(port):
        webbrowser.open(f"http://127.0.0.1:{port}/")
        return 0

    # 可写数据重定向：必须在 import config 之前设置
    os.environ.setdefault("DATABASE_PATH", str(data_dir / "app.db"))
    os.environ.setdefault("WASTE_HOST", "127.0.0.1")
    os.environ.setdefault("WASTE_PORT", str(port))
    # CPU 构建默认强制 cpu；GPU 构建（cu121）应去掉此行 / 显式 WASTE_DEVICE=auto 以启用 CUDA
    os.environ.setdefault("WASTE_DEVICE", "cpu")

    # console=False 下 stdout/stderr 为 None，接文件防第三方 print 崩溃
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    server_log = log_dir / "server.log"
    if sys.stdout is None:
        sys.stdout = open(server_log, "a", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(server_log, "a", encoding="utf-8")

    (data_dir / "server.pid").write_text(str(os.getpid()), encoding="utf-8")

    import uvicorn

    from api.main import app  # 此刻才 import，确保 env 已生效
    from api.routers import files as files_router
    from config import PROJECT_ROOT

    # 补丁 uploads 目录：与 detect.py 的 `Path(db).parent/uploads` 派生保持一致，
    # 避免 DATABASE_PATH 重定向后历史图片读写不一致（404）。
    if os.environ.get("DATABASE_PATH") != ":memory:":
        files_router.UPLOADS_DIR = Path(os.environ["DATABASE_PATH"]).resolve().parent / "uploads"

    # 前端静态托管：冻结态 = _internal/frontend/web/dist（sys._MEIPASS）；源码态 = 仓库 frontend/web/dist
    if getattr(sys, "frozen", False):
        static_dir = Path(sys._MEIPASS) / "frontend" / "web" / "dist"
    else:
        static_dir = PROJECT_ROOT.parent / "frontend" / "web" / "dist"
    _mount_static(app, static_dir)

    log_config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
        },
        "handlers": {
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": str(server_log),
                "maxBytes": 5_000_000,
                "backupCount": 3,
                "formatter": "default",
                "encoding": "utf-8",
            },
        },
        "loggers": {
            "uvicorn": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "uvicorn.error": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "uvicorn.access": {"handlers": ["file"], "level": "INFO", "propagate": False},
        },
    }

    _open_browser_when_ready(port)

    cfg = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        workers=1,
        log_config=log_config,
        log_level="info",
        reload=False,
    )
    server = uvicorn.Server(cfg)
    try:
        server.run()  # 阻塞；被 stop.bat / 强杀时进程退出
    finally:
        (data_dir / "server.pid").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
