#!/usr/bin/env bash
# 每日备份 SQLite。WAL 模式下不能直接 cp，必须用 sqlite3 的 backup API。
set -euo pipefail

APP_DIR=/opt/lol-ledger
DB="$APP_DIR/data/ledger.db"
OUT="$APP_DIR/data/backups"
KEEP_DAYS=30

mkdir -p "$OUT"
STAMP=$(TZ=Asia/Shanghai date +%Y%m%d-%H%M%S)
TARGET="$OUT/backup-$STAMP.db"

# 通过管道传脚本，避免 systemd 环境下的 heredoc 转义问题
"$APP_DIR/venv/bin/python" - "$DB" "$TARGET" <<'PY'
import sqlite3
import sys

source_path, target_path = sys.argv[1], sys.argv[2]
source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
target = sqlite3.connect(target_path)
try:
    with target:
        source.backup(target)
    result = target.execute("PRAGMA integrity_check").fetchone()[0]
finally:
    target.close()
    source.close()
if result != "ok":
    raise SystemExit(f"备份完整性检查失败: {result}")
PY

find "$OUT" -name 'backup-*.db' -type f -mtime +"$KEEP_DAYS" -delete
echo "备份完成：$TARGET"

VOUCHER_DIR="$APP_DIR/data/channel_vouchers"
if [ -d "$VOUCHER_DIR" ] && [ -n "$(find "$VOUCHER_DIR" -mindepth 1 -print -quit 2>/dev/null)" ]; then
  VOUCHER_TARGET="$OUT/vouchers-$STAMP.tar.gz"
  tar -czf "$VOUCHER_TARGET" -C "$APP_DIR/data" channel_vouchers
  find "$OUT" -name 'vouchers-*.tar.gz' -type f -mtime +"$KEEP_DAYS" -delete
  echo "凭证备份完成：$VOUCHER_TARGET"
fi

POSTER_DIR="$APP_DIR/data/roster_posters"
if [ -d "$POSTER_DIR" ] && [ -n "$(find "$POSTER_DIR" -mindepth 1 -print -quit 2>/dev/null)" ]; then
  POSTER_TARGET="$OUT/roster-posters-$STAMP.tar.gz"
  tar -czf "$POSTER_TARGET" -C "$APP_DIR/data" roster_posters
  find "$OUT" -name 'roster-posters-*.tar.gz' -type f -mtime +"$KEEP_DAYS" -delete
  echo "赛事海报备份完成：$POSTER_TARGET"
fi

# 场次图片仅做自动清理（茶水开局图 14 天，清包战绩图 30 天），不打进每日备份包，避免备份体积倍增
SESSION_IMG_DIR="$APP_DIR/data/session_images"
if [ -d "$SESSION_IMG_DIR/normal" ]; then
  find "$SESSION_IMG_DIR/normal" -type f -mtime +14 -delete
fi
if [ -d "$SESSION_IMG_DIR" ]; then
  find "$SESSION_IMG_DIR" -path "$SESSION_IMG_DIR/normal" -prune -o -type f -mtime +"$KEEP_DAYS" -delete
fi
