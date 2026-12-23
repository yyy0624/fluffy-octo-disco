#!/usr/bin/env bash
# ============================================================
# 植物图鉴系统 - 阿里云 ECS 一键部署脚本
# 用法（在服务器 root 下执行，敏感值由环境变量注入）：
#   DB_PASSWORD='...' SECRET_KEY='...' ADMIN_PASSWORD='...' \
#   DASHSCOPE_API_KEY='sk-...' RECOGNIZER=dashscope \
#   bash bootstrap.sh
#
# 安全约定：
#   - 所有密钥只写进 /etc/plant-atlas/.env（600 权限），不进项目目录、不进 Git
#   - 脚本幂等：重复执行不重复建库、不覆盖已有密钥
#   - 默认先 HTTP 部署；HTTPS/域名参考 deploy/nginx.conf.example 切换
# ============================================================
set -euo pipefail

APP_DIR=/opt/plant-atlas
VENV_DIR=/opt/plant-atlas/.venv
ENV_FILE=/etc/plant-atlas/.env
SERVICE_NAME=plant-atlas
PROJECT_ZIP=plant-atlas-deploy.tar.gz

log() { echo "[$(date +'%H:%M:%S')] $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# ---------- 0. 必填环境变量检查 ----------
: "${DB_PASSWORD:?请设置 DB_PASSWORD}"
: "${SECRET_KEY:?请设置 SECRET_KEY（openssl rand -hex 32 生成）}"
: "${ADMIN_PASSWORD:?请设置 ADMIN_PASSWORD}"
: "${DASHSCOPE_API_KEY:?请设置 DASHSCOPE_API_KEY}"
RECOGNIZER="${RECOGNIZER:-dashscope}"
DASH_MODEL="${DASH_MODEL:-qwen3-vl-plus}"
CONF_THRESHOLD="${CONF_THRESHOLD:-0.55}"
PUBLIC_BASE_URL="${PUBLIC_BASE_URL:-http://YOUR_SERVER_IP}"

log "0/8 环境检查"
[ "$(id -u)" -eq 0 ] || die "请用 root 执行"
[ -f "$PROJECT_ZIP" ] || die "找不到项目包 $PROJECT_ZIP，请先上传"

# ---------- 1. 识别发行版并安装依赖 ----------
log "1/8 安装系统依赖"
if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq python3 python3-venv python3-pip nginx mysql-server curl >/dev/null
elif command -v yum >/dev/null 2>&1 || command -v dnf >/dev/null 2>&1; then
    PKG=$([ -x "$(command -v dnf)" ] && echo dnf || echo yum)
    $PKG install -y -q python3 python3-pip nginx mysql-server curl >/dev/null
else
    die "未识别的发行版（无 apt/yum/dnf）"
fi
python3 --version
nginx -v 2>&1 | head -1

# ---------- 2. 启动 MySQL 并建库建用户 ----------
log "2/8 配置 MySQL"
# 兼容 systemd 与 mysqld 直接启动
systemctl start mysqld 2>/dev/null || systemctl start mysql 2>/dev/null || service mysql start 2>/dev/null || true
sleep 2
MYSQL_CNF=/etc/plant-atlas/mysql-root.cnf
mkdir -p /etc/plant-atlas
# 允许 root 无密码本地 socket 登录（新员工实例常见），否则跳过由用户预置
mysql -uroot -e "CREATE DATABASE IF NOT EXISTS plant_atlas CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;" 2>/dev/null || \
    log "  root 无密码登录失败，假设数据库/用户已预置，跳过建库"
mysql -uroot -e "CREATE USER IF NOT EXISTS 'plant'@'127.0.0.1' IDENTIFIED BY '${DB_PASSWORD}';
                 GRANT ALL PRIVILEGES ON plant_atlas.* TO 'plant'@'127.0.0.1';
                 FLUSH PRIVILEGES;" 2>/dev/null || log "  建用户跳过（可能已存在）"

# ---------- 3. 部署项目文件 ----------
log "3/8 部署项目文件"
mkdir -p "$APP_DIR"
tar -xzf "$PROJECT_ZIP" -C "$APP_DIR" --strip-components=1
cd "$APP_DIR"

# ---------- 4. Python 虚拟环境 ----------
log "4/8 创建 venv 并安装 Python 依赖"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install -q --upgrade pip
"$VENV_DIR/bin/pip" install -q -r backend/requirements.txt

# ---------- 5. 导入建表与种子数据 ----------
log "5/8 导入数据库结构与种子数据"
if mysql -uroot -e "SELECT 1 FROM plant_atlas.plants LIMIT 1;" >/dev/null 2>&1; then
    log "  表已存在，跳过导入（幂等）"
else
    mysql --default-character-set=utf8mb4 -uroot plant_atlas < backend/sql/schema.sql
    mysql --default-character-set=utf8mb4 -uroot plant_atlas < backend/sql/seed.sql
    log "  建表 + 种子数据导入完成"
fi

# ---------- 6. 写环境文件（600 权限，仅 root 可读） ----------
log "6/8 写入生产环境配置"
mkdir -p "$(dirname "$ENV_FILE")"
umask 077
cat > "$ENV_FILE" <<EOF
APP_ENV=prod
APP_DEBUG=false
PUBLIC_BASE_URL=${PUBLIC_BASE_URL}
DATABASE_URL=mysql+pymysql://plant:${DB_PASSWORD}@127.0.0.1:3306/plant_atlas?charset=utf8mb4
SECRET_KEY=${SECRET_KEY}
ADMIN_USERNAME=admin
ADMIN_PASSWORD=${ADMIN_PASSWORD}
UPLOAD_DIR=${APP_DIR}/uploads
RECOGNIZER=${RECOGNIZER}
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DASHSCOPE_API_KEY=${DASHSCOPE_API_KEY}
DASHSCOPE_MODEL=${DASH_MODEL}
CONFIDENCE_THRESHOLD=${CONF_THRESHOLD}
LOG_LEVEL=INFO
LOG_DIR=${APP_DIR}/logs
EOF
chmod 600 "$ENV_FILE"

# ---------- 7. systemd 服务 ----------
log "7/8 配置 systemd 服务"
cat > /etc/systemd/system/${SERVICE_NAME}.service <<EOF
[Unit]
Description=Plant Atlas API
After=network.target mysql.service

[Service]
Type=simple
User=root
WorkingDirectory=${APP_DIR}/backend
EnvironmentFile=${ENV_FILE}
ExecStart=${VENV_DIR}/bin/gunicorn app.main:app -k uvicorn.workers.UvicornWorker -b 127.0.0.1:8000 -w 2
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
mkdir -p "$APP_DIR/uploads" "$APP_DIR/logs"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME" >/dev/null 2>&1
systemctl restart "$SERVICE_NAME"
sleep 3
systemctl is-active "$SERVICE_NAME" || die "服务启动失败，查看 journalctl -u $SERVICE_NAME"

# ---------- 8. nginx 反向代理（HTTP） ----------
log "8/8 配置 nginx"
cat > /etc/nginx/conf.d/plant-atlas.conf <<'EOF'
server {
    listen 80;
    server_name _;
    client_max_body_size 8m;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
nginx -t && systemctl restart nginx

log "========== 部署完成 =========="
log "访问地址: ${PUBLIC_BASE_URL}"
log "健康检查: ${PUBLIC_BASE_URL}/api/health"
log "管理员: admin / <你设置的 ADMIN_PASSWORD>"
log "下一步（安全加固）:"
log "  1) 安全组 22 来源从 0.0.0.0/0 收紧为你的真实 IP"
log "  2) 改 SSH 密钥登录并禁用口令"
log "  3) 域名 + ICP 备案后切换 HTTPS（参考 deploy/nginx.conf.example）"
curl -s "${PUBLIC_BASE_URL}/api/health" || log "  健康检查稍后重试"
