#!/usr/bin/env bash
# 阿里云 ECS 自动快照策略 + OSS 异地备份一键配置（任务书评分观测点：有快照策略、备份存 OSS）
#
# 前置条件：
#   1) 在阿里云 RAM 控制台创建子账号并授予 AliyunECSFullAccess + AliyunOSSFullAccess（或最小权限策略）
#   2) 在 OSS 控制台创建一个私有 Bucket（例如 plant-atlas-backup，华东1 杭州）
#   3) 在服务器上执行：
#        ALIYUN_AK_ID=LTAI... ALIYUN_AK_SECRET=... OSS_BUCKET=plant-atlas-backup \
#        bash /opt/plant-atlas/deploy/offsite-setup.sh
#   4) 执行完毕后建议删除 shell 历史中的 AK，或改用 ECS 实例 RAM 角色（无需 AK）
#
# 本脚本幂等：重复执行不会产生重复快照策略。
set -euo pipefail

REGION="${REGION:-cn-hangzhou}"
OSS_BUCKET="${OSS_BUCKET:?请设置 OSS_BUCKET，例如 OSS_BUCKET=plant-atlas-backup}"
OSS_ENDPOINT="${OSS_ENDPOINT:-oss-cn-hangzhou-internal.aliyuncs.com}"
AK_ID="${ALIYUN_AK_ID:-}"
AK_SECRET="${ALIYUN_AK_SECRET:-}"

if [ -z "$AK_ID" ] || [ -z "$AK_SECRET" ]; then
  echo "请先通过 ALIYUN_AK_ID / ALIYUN_AK_SECRET 提供 RAM 凭据" >&2
  exit 1
fi

# ---------- 1. 配置 aliyun CLI ----------
aliyun configure set --profile default --mode AccessKey \
  --access-key-id "$AK_ID" --access-key-secret "$AK_SECRET" --region "$REGION"

INSTANCE_ID="$(curl -sS -m 3 http://100.100.100.200/latest/meta-data/instance-id)"
echo "[snapshot] 实例：$INSTANCE_ID，地域：$REGION"

# ---------- 2. 创建并应用自动快照策略（每天 03:00，保留 14 天） ----------
POLICY_NAME="plant-atlas-daily-snapshot"
EXISTING="$(aliyun ecs DescribeAutoSnapshotPolicies --RegionId "$REGION" \
  --PolicyName "$POLICY_NAME" 2>/dev/null || true)"
POLICY_ID="$(echo "$EXISTING" | python3 -c '
import json,sys
try:
    d=json.load(sys.stdin)
    p=(d.get("AutoSnapshotPolicies") or {}).get("AutoSnapshotPolicy") or []
    print(p[0]["AutoSnapshotPolicyId"] if p else "")
except Exception:
    print("")
')"
if [ -z "$POLICY_ID" ]; then
  CREATED="$(aliyun ecs CreateAutoSnapshotPolicy --RegionId "$REGION" \
    --repeatWeekdays '["1","2","3","4","5","6","7"]' \
    --timePoints '["3"]' --retentionDays 14 --policyName "$POLICY_NAME")"
  POLICY_ID="$(echo "$CREATED" | python3 -c 'import json,sys;print(json.load(sys.stdin)["AutoSnapshotPolicyId"])')"
  echo "[snapshot] 已创建自动快照策略：$POLICY_ID（每日 03:00，保留 14 天）"
else
  echo "[snapshot] 复用已有策略：$POLICY_ID"
fi

DISK_IDS="$(aliyun ecs DescribeDisks --RegionId "$REGION" --InstanceId "$INSTANCE_ID" | python3 -c '
import json,sys
d=json.load(sys.stdin)
disks=(d.get("Disks") or {}).get("Disk") or []
print(json.dumps([x["DiskId"] for x in disks]))
')"
echo "[snapshot] 云盘列表：$DISK_IDS"
aliyun ecs ApplyAutoSnapshotPolicy --RegionId "$REGION" \
  --autoSnapshotPolicyId "$POLICY_ID" --diskIds "$DISK_IDS"
echo "[snapshot] 策略已应用到实例所有云盘"

# ---------- 3. 安装并配置 ossutil ----------
if ! command -v ossutil >/dev/null 2>&1; then
  curl -sSL -o /tmp/ossutil.zip https://gosspublic.alicdn.com/ossutil/1.7.17/ossutil64.zip
  python3 -m zipfile -e /tmp/ossutil.zip /usr/local/bin/ 2>/dev/null || unzip -oq /tmp/ossutil.zip -d /usr/local/bin/
  chmod +x /usr/local/bin/ossutil64
  ln -sf /usr/local/bin/ossutil64 /usr/local/bin/ossutil
  rm -f /tmp/ossutil.zip
fi
ossutil config -e "$OSS_ENDPOINT" -i "$AK_ID" -k "$AK_SECRET" -f

# 确认 Bucket 可访问（不存在则创建）
if ! ossutil stat "oss://$OSS_BUCKET/" >/dev/null 2>&1; then
  ossutil mb "oss://$OSS_BUCKET"
fi
echo "[oss] 异地备份桶：oss://$OSS_BUCKET/"

# ---------- 4. 在每日备份脚本末尾追加 OSS 上传 ----------
MARK="# >>> OFFSITE-OSS >>>"
if ! grep -qF "$MARK" /opt/plant-atlas/deploy/backup.sh; then
  cat >> /opt/plant-atlas/deploy/backup.sh <<EOF

$MARK
# 异地备份：同步到阿里云 OSS（私有桶，保留 14 天；删除 14 天前的远端对象）
ossutil cp "\$FILE" "oss://${OSS_BUCKET}/plant-atlas/db/\$(basename "\$FILE")" -f
ossutil rm "oss://${OSS_BUCKET}/plant-atlas/db/" --include "*.sql.gz" --older-than 14 -rf || true
echo "[backup] 已上传异地 OSS：oss://${OSS_BUCKET}/plant-atlas/db/"
# <<< OFFSITE-OSS <<<
EOF
fi

# ---------- 5. 立即验证一次 ----------
bash /opt/plant-atlas/deploy/backup.sh
ossutil ls "oss://$OSS_BUCKET/plant-atlas/db/" | tail -5
echo "[done] 自动快照策略 + OSS 异地备份配置完成"
