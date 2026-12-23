#!/usr/bin/env bash
# ============================================================
# 植物图鉴系统 - 任务书合规加固脚本（幂等）
# 前置：已执行 bootstrap.sh，且已把本机公钥写入 /root/.ssh/authorized_keys
# 用法：PUBLIC_IP=47.111.206.237 bash harden.sh
#
# 覆盖任务书要求：
#   - 自签名 SSL 证书 + Nginx 443 HTTPS，80 自动跳转 443
#   - MySQL 默认端口改为 13306，应用连接串同步更新
#   - SSH 仅密钥登录、禁用口令登录
#   - 应用与 Nginx 日志每日轮转、保留 14 天
#   - 数据库每日定时备份（cron 02:00）+ 备份专用 600 凭据
# ============================================================
set -euo pipefail

APP_DIR=/opt/plant-atlas
ENV_FILE=/etc/plant-atlas/.env
BACKUP_ENV=/etc/plant-atlas/backup.env
CERT_DIR=/etc/nginx/cert
PUBLIC_IP="${PUBLIC_IP:-47.111.206.237}"

log() { echo "[$(date +'%H:%M:%S')] $*"; }
[ "$(id -u)" -eq 0 ] || { echo "请用 root 执行" >&2; exit 1; }

# ---------- 1. 自签名证书 ----------
log "1/7 生成自签名 SSL 证书"
mkdir -p "$CERT_DIR"
if [ ! -f "$CERT_DIR/plant-atlas.crt" ]; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
      -keyout "$CERT_DIR/plant-atlas.key" \
      -out "$CERT_DIR/plant-atlas.crt" \
      -subj "/C=CN/ST=Zhejiang/L=Hangzhou/O=PlantAtlas/CN=${PUBLIC_IP}" \
      -addext "subjectAltName=IP:${PUBLIC_IP},DNS:localhost" >/dev/null 2>&1
fi
chmod 600 "$CERT_DIR/plant-atlas.key"
chmod 644 "$CERT_DIR/plant-atlas.crt"

# ---------- 2. Nginx HTTPS（80 跳 443） ----------
log "2/7 配置 Nginx HTTPS"
sed 's|/etc/nginx/cert/plant-atlas|/etc/nginx/cert/plant-atlas|g' \
    "$APP_DIR/deploy/nginx.conf.example" > /etc/nginx/conf.d/plant-atlas.conf
# 关闭 nginx.conf 自带默认 server，避免 server_name _ 冲突告警
sed -i 's/^        listen       80;$/        # listen       80;/' /etc/nginx/nginx.conf
sed -i 's/^        listen       \[::\]:80;$/        # listen       [::]:80;/' /etc/nginx/nginx.conf
sed -i 's/^        server_name  _;$/        # server_name  _;/' /etc/nginx/nginx.conf
nginx -t && systemctl reload nginx

# ---------- 3. 应用对外地址 ----------
log "3/7 更新 PUBLIC_BASE_URL"
sed -i "s|^PUBLIC_BASE_URL=.*|PUBLIC_BASE_URL=https://${PUBLIC_IP}|" "$ENV_FILE"
systemctl restart plant-atlas

# ---------- 4. MySQL 改默认端口 ----------
log "4/7 修改 MySQL 端口为 13306"
mkdir -p /etc/my.cnf.d
printf '[mysqld]\nport=13306\n' > /etc/my.cnf.d/plant-atlas-port.cnf
systemctl restart mysqld
for _ in $(seq 1 30); do
    mysqladmin --protocol=tcp -h 127.0.0.1 -P 13306 ping >/dev/null 2>&1 && break
    sleep 1
done
sed -i 's|127.0.0.1:3306/plant_atlas|127.0.0.1:13306/plant_atlas|' "$ENV_FILE"
sed -i 's/After=network.target mysql.service/After=network.target mysqld.service/' \
    /etc/systemd/system/plant-atlas.service
systemctl daemon-reload
systemctl restart plant-atlas

# ---------- 5. 备份凭据与定时任务 ----------
log "5/7 配置每日备份"
DB_PASS_VALUE="$(sed -nE 's|^DATABASE_URL=mysql\+pymysql://plant:([^@]+)@.*|\1|p' "$ENV_FILE")"
[ -n "$DB_PASS_VALUE" ] || { echo "无法从 DATABASE_URL 提取数据库密码" >&2; exit 1; }
umask 077
cat > "$BACKUP_ENV" <<EOF
DB_HOST=127.0.0.1
DB_PORT=13306
DB_USER=plant
DB_PASS=${DB_PASS_VALUE}
EOF
chmod 600 "$BACKUP_ENV"
mysql -uroot -e "CREATE USER IF NOT EXISTS 'plant'@'localhost' IDENTIFIED BY '${DB_PASS_VALUE}'; GRANT ALL PRIVILEGES ON plant_atlas.* TO 'plant'@'localhost'; FLUSH PRIVILEGES;"
(crontab -l 2>/dev/null | grep -v "$APP_DIR/deploy/backup.sh" || true; \
 echo "0 2 * * * $APP_DIR/deploy/backup.sh >> $APP_DIR/logs/backup.log 2>&1") | crontab -

# ---------- 6. 日志轮转 ----------
log "6/7 配置日志轮转"
cat > /etc/logrotate.d/plant-atlas <<EOF
$APP_DIR/logs/*.log {
    daily
    rotate 14
    compress
    missingok
    notifempty
    copytruncate
    dateext
}
EOF

# ---------- 7. SSH 仅密钥登录 ----------
log "7/7 禁用 SSH 口令登录"
[ -s /root/.ssh/authorized_keys ] || { echo "请先安装 SSH 公钥，避免失去登录权限" >&2; exit 1; }
cp -a /etc/ssh/sshd_config /etc/ssh/sshd_config.bak."$(date +%Y%m%d)" 2>/dev/null || true
sed -i 's/^PermitRootLogin yes$/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
sed -i 's/^PasswordAuthentication yes$/PasswordAuthentication no/' /etc/ssh/sshd_config
grep -q '^PubkeyAuthentication yes$' /etc/ssh/sshd_config || echo 'PubkeyAuthentication yes' >> /etc/ssh/sshd_config
grep -q '^KbdInteractiveAuthentication no$' /etc/ssh/sshd_config || echo 'KbdInteractiveAuthentication no' >> /etc/ssh/sshd_config
sshd -t && systemctl reload sshd

log "========== 加固完成 =========="
log "访问地址: https://${PUBLIC_IP}"
log "请确认阿里云安全组仅放行 22 / 80 / 443，否则 443 无法从公网访问"
log "自签证书浏览器会提示不受信任，可将 $CERT_DIR/plant-atlas.crt 导入本机信任根证书"
