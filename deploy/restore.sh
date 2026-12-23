#!/usr/bin/env bash
# 恢复演练脚本（任务书验收材料：至少一次恢复演练记录）
# 用法：bash restore.sh /path/to/backup.sql.gz
# 默认写入 plant_atlas_restore_test 测试库；恢复生产库需显式 DB_NAME=plant_atlas
set -euo pipefail
[ -f /etc/plant-atlas/backup.env ] && source /etc/plant-atlas/backup.env

BACKUP_FILE="${1:?用法: bash restore.sh <备份文件.sql.gz>}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-13306}"
DB_USER="${DB_USER:-plant}"
DB_PASS="${DB_PASS:?请在 /etc/plant-atlas/backup.env 设置 DB_PASS}"
DB_NAME="${DB_NAME:-plant_atlas_restore_test}"

if [ ! -f "$BACKUP_FILE" ]; then
  echo "[restore] 备份文件不存在：$BACKUP_FILE" >&2
  exit 1
fi

echo "[restore] 目标库：$DB_NAME（演练默认使用测试库）"
if [ "${AUTO_CONFIRM:-no}" != "yes" ]; then
  read -r -p "确认恢复？输入 yes 继续: " CONFIRM
  [ "$CONFIRM" = "yes" ] || { echo "已取消"; exit 0; }
fi

gunzip -c "$BACKUP_FILE" | mysql -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p"$DB_PASS" "$DB_NAME"
echo "[restore] 恢复完成。校验数据行数："
mysql -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p"$DB_PASS" -e "SELECT COUNT(*) AS plants FROM $DB_NAME.plants;"
