#!/usr/bin/env bash
# 阶段十材质链路 E2E 编排：起后端(8000)+前端(5173) → seed 注入材质记录 → Playwright 断言
# 覆盖链：材质落库(seed) → API 读回(/records/{id}) → 前端 DOM(Records 详情 .det-mat)
# 用法：bash backend/scripts/verify_material_e2e.sh
set -e

ROOT="Y:/Waste Classification System/newui"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend/web"
PY="/d/Anaconda/envs/waste-yolo-gpu/python.exe"
# 用显式 Windows 路径（正斜杠），避免 mktemp 的 MSYS /tmp 被 Windows Python 误读
TMP_DIR="C:/Users/ASUS/AppData/Local/Temp/mat_e2e_$$"
mkdir -p "$TMP_DIR"
DB_PATH="$TMP_DIR/e2e.db"

export WASTE_DATABASE_PATH="$DB_PATH"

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

echo "== 注入材质记录 =="
SEED_OUT=$("$PY" "$BACKEND/scripts/seed_material_record.py" --db "$DB_PATH")
echo "$SEED_OUT"
RECORD_ID=$(echo "$SEED_OUT" | sed -n 's/.*record_id=\([0-9][0-9]*\).*/\1/p')
[ -n "$RECORD_ID" ] || { echo "[error] 未能解析 record_id"; exit 1; }

echo "== 运行材质 Playwright E2E =="
(cd "$FRONTEND" && node e2e/material-detail.mjs "$RECORD_ID")

echo "== 材质 E2E 完成 =="
