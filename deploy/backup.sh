#!/usr/bin/env bash
# MySQL 每日备份脚本（任务书验收材料：备份）
# cron: 0 2 * * * /opt/plant-atlas/deploy/backup.sh >> /opt/plant-atlas/logs/backup.log 2>&1
set -euo pipefail
[ -f /etc/plant-atlas/backup.env ] && source /etc/plant-atlas/backup.env

DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-13306}"
DB_USER="${DB_USER:-plant}"
DB_PASS="${DB_PASS:?请在 /etc/plant-atlas/backup.env 设置 DB_PASS}"
DB_NAME="${DB_NAME:-plant_atlas}"
BACKUP_DIR="/opt/plant-atlas/backups"
KEEP_DAYS=14

mkdir -p "$BACKUP_DIR"
TS="$(date +%Y%m%d_%H%M%S)"
FILE="$BACKUP_DIR/${DB_NAME}_${TS}.sql.gz"

# --no-tablespaces 避开 MySQL 8 PROCESS 权限限制；--single-transaction 保证一致性
mysqldump -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p"$DB_PASS" \
  --no-tablespaces --single-transaction --routines --triggers \
  --default-character-set=utf8mb4 "$DB_NAME" | gzip > "$FILE"

echo "[backup] 生成备份：$FILE ($(du -h "$FILE" | cut -f1))"
chmod 600 "$FILE"

# 异地备份扩展位：配置 ossutil 后可取消注释上传 OSS
# ossutil cp "$FILE" oss://your-bucket/plant-atlas/db/ -f

find "$BACKUP_DIR" -name "${DB_NAME}_*.sql.gz" -mtime +"$KEEP_DAYS" -delete
echo "[backup] 完成，保留最近 ${KEEP_DAYS} 天"
