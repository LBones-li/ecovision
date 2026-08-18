#!/usr/bin/env bash
# 阶段 5 全链路 E2E 编排：起后端(8000) + 前端(5173) → Playwright 完整 UI → DB 落库断言
# 用法：bash backend/scripts/verify_e2e.sh
set -e

ROOT="Y:/Waste Classification System/newui"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend/web"
PY="/d/Anaconda/envs/waste-yolo-gpu/python.exe"
# 用显式 Windows 路径（正斜杠），避免 mktemp 的 MSYS /tmp 被 Windows Python 误读
TMP_DIR="C:/Users/ASUS/AppData/Local/Temp/e2e_$$"
mkdir -p "$TMP_DIR"
DB_PATH="$TMP_DIR/e2e.db"
IMG_PATH="$TMP_DIR/test.jpg"

export WASTE_DATABASE_PATH="$DB_PATH"

echo "== 生成测试图片 =="
"$PY" -c "from PIL import Image; Image.new('RGB',(320,320),'green').save('$IMG_PATH')"

echo "== 启动后端 (8000) =="
(cd "$BACKEND" && "$PY" -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1 > "$TMP_DIR/uvicorn.log" 2>&1) &
BACK_PID=$!

echo "== 启动前端 (5173) =="
(cd "$FRONTEND" && npm run dev > "$TMP_DIR/vite.log" 2>&1) &
FRONT_PID=$!

# subshell 后台 PID 杀不掉实际进程，改用 taskkill 按端口清理
cleanup() {
  for port in 8000 5173; do
    pid=$(netstat -ano | grep ":$port " | grep LISTENING | awk '{print $5}' | head -1)
    [ -n "$pid" ] && taskkill //PID "$pid" //F >/dev/null 2>&1 || true
  done
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "== 等待服务就绪 =="
sleep 10

echo "== 运行 Playwright E2E =="
(cd "$FRONTEND" && node e2e/full-flow.mjs "$IMG_PATH")

echo "== 后端落库断言 =="
"$PY" -c "
import sqlite3
conn = sqlite3.connect('$DB_PATH')
n = conn.execute('SELECT COUNT(*) FROM recognition_records').fetchone()[0]
u = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
conn.close()
print(f'records={n} users={u}')
assert n > 0, '识别记录未落库'
assert u > 0, '用户未落库'
print('DB ASSERT PASS')
"

echo "== E2E 完成 =="
