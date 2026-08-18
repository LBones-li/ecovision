"""测试路径引导：让 test/ 与 backend 模块共享统一的导入路径。

backend 模块（config/services/repositories）位于 backend/ 下。
本文件在 import 前注入 sys.path，使各测试可 `from config import ...`、
`from services... import ...`、`from repositories... import ...`。
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
