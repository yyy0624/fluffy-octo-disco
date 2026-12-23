-- ============================================================
-- 植物识别图鉴系统 · MySQL 建表脚本
-- 字符集 utf8mb4，引擎 InnoDB；时间统一 UTC 存储由后端写入
-- 所有查询在代码层使用 SQLAlchemy 参数化绑定，杜绝字符串拼接
-- ============================================================
CREATE DATABASE IF NOT EXISTS plant_atlas
  DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE plant_atlas;

-- ---------- 1. 用户表 ----------
-- 密码只存 bcrypt 加盐哈希，绝不存明文
CREATE TABLE IF NOT EXISTS users (
  id            BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  username      VARCHAR(64)  NOT NULL COMMENT '登录用户名',
  email         VARCHAR(128) NULL COMMENT '邮箱（可选登录方式）',
  password_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt 加盐哈希',
  role          ENUM('user','admin') NOT NULL DEFAULT 'user',
  is_active     TINYINT(1) NOT NULL DEFAULT 1,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_username (username),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户与管理员账号';

-- ---------- 2. 植物图鉴（知识库）表 ----------
-- 一条 = 一个物种的标准科普 + 核心学习资料；管理员维护
CREATE TABLE IF NOT EXISTS plants (
  id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  chinese_name      VARCHAR(128) NOT NULL COMMENT '中文名',
  latin_name        VARCHAR(191) NULL COMMENT '拉丁学名',
  family            VARCHAR(128) NULL COMMENT '科',
  genus             VARCHAR(128) NULL COMMENT '属',

  -- 科普基础信息
  morphology        TEXT NULL COMMENT '外形特征',
  habitat           TEXT NULL COMMENT '生长环境',
  distribution      TEXT NULL COMMENT '野外分布',
  flowering_fruit   VARCHAR(255) NULL COMMENT '花期果期',

  -- 核心学习：药理
  medicinal_efficacy    TEXT NULL COMMENT '传统药用功效',
  active_compounds      TEXT NULL COMMENT '现代研究活性成分',
  medicinal_parts       VARCHAR(255) NULL COMMENT '药用部位',
  usage_reference       TEXT NULL COMMENT '用法参考',
  contraindications     TEXT NULL COMMENT '禁忌',
  toxicity_risk         TEXT NULL COMMENT '毒性与误食风险',

  -- 核心学习：营养
  edible_parts       VARCHAR(255) NULL COMMENT '可食用部位',
  nutrition          TEXT NULL COMMENT '营养成分',
  flavor             VARCHAR(255) NULL COMMENT '风味特点',
  eating_methods     TEXT NULL COMMENT '适合食用方式',

  -- 核心学习：野外生存
  is_edible          ENUM('yes','no','caution','unknown') NOT NULL DEFAULT 'unknown' COMMENT '是否可食用',
  is_toxic           TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否有毒',
  preprocess         TEXT NULL COMMENT '食用前处理（焯水/去毒/蒸煮）',
  confused_species   TEXT NULL COMMENT '易混淆有毒相似种对比',
  warning            TEXT NULL COMMENT '绝对不能采食的警示',

  -- 图鉴展示
  cover_image        VARCHAR(512) NULL COMMENT '标准图鉴封面图相对路径',
  gallery_images     TEXT NULL COMMENT '多角度图集路径 JSON 数组，如 ["assets/gallery/xxx-a.svg"]',
  review_status      ENUM('draft','published') NOT NULL DEFAULT 'published',
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_plants_name (chinese_name),
  KEY idx_plants_family (family),
  KEY idx_plants_edible (is_edible),
  KEY idx_plants_toxic (is_toxic)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='植物图鉴知识库';

-- ---------- 3. 用户图鉴解锁表 ----------
-- 用户 + 物种 唯一：保证首次解锁、重复识别不重复解锁
CREATE TABLE IF NOT EXISTS user_collection (
  id           BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  user_id      BIGINT UNSIGNED NOT NULL,
  plant_id     BIGINT UNSIGNED NOT NULL,
  first_seen_at DATETIME NOT NULL COMMENT '首次解锁日期',
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_collection_user_plant (user_id, plant_id),
  KEY idx_collection_user_time (user_id, first_seen_at),
  CONSTRAINT fk_collection_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_collection_plant FOREIGN KEY (plant_id) REFERENCES plants(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户已解锁图鉴';

-- ---------- 4. 识别记录表 ----------
-- 每次识别（含重复识别、校正）都落一条记录
CREATE TABLE IF NOT EXISTS recognition_record (
  id               BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  user_id          BIGINT UNSIGNED NOT NULL,
  plant_id         BIGINT UNSIGNED NULL COMMENT '最终确认的物种（校正后指向校正物种）',
  image_path       VARCHAR(512) NOT NULL COMMENT '本次实拍照片相对路径',
  raw_species      VARCHAR(128) NULL COMMENT 'AI 原始返回的物种名',
  raw_confidence   DECIMAL(5,4) NULL COMMENT 'AI 原始置信度 0-1',
  final_species    VARCHAR(128) NULL COMMENT '最终物种名（含手动校正）',
  was_corrected    TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否经过手动校正',
  low_confidence   TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否触发低置信度提示',
  status           ENUM('success','uncertain','failed') NOT NULL DEFAULT 'success',
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_rec_user_time (user_id, created_at),
  KEY idx_rec_plant (plant_id),
  CONSTRAINT fk_rec_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_rec_plant FOREIGN KEY (plant_id) REFERENCES plants(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='识别历史记录';

-- ---------- 5. 发现记录（含位置、笔记） ----------
-- 与某次识别关联，承载用户个人发现：位置（授权后）+ 笔记
CREATE TABLE IF NOT EXISTS discovery_note (
  id             BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  record_id      BIGINT UNSIGNED NOT NULL,
  user_id        BIGINT UNSIGNED NOT NULL,
  plant_id       BIGINT UNSIGNED NOT NULL,
  -- 位置（用户授权才写入，可为空）
  location_granted  TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否授权位置',
  latitude       DECIMAL(10,7) NULL COMMENT '纬度',
  longitude      DECIMAL(10,7) NULL COMMENT '经度',
  place_name     VARCHAR(255) NULL COMMENT '地点名称',
  -- 用户笔记
  note           TEXT NULL COMMENT '野外观察心得/采食体验/采集提醒',
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_note_user_plant (user_id, plant_id),
  KEY idx_note_place (place_name),
  CONSTRAINT fk_note_record FOREIGN KEY (record_id) REFERENCES recognition_record(id) ON DELETE CASCADE,
  CONSTRAINT fk_note_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_note_plant FOREIGN KEY (plant_id) REFERENCES plants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='个人发现记录与笔记';

-- ---------- 6. 操作审计日志 ----------
-- 记录应用关键操作（登录、识别、校正、知识库变更等），配日志轮转
CREATE TABLE IF NOT EXISTS operation_log (
  id          BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  user_id     BIGINT UNSIGNED NULL,
  action      VARCHAR(64) NOT NULL COMMENT '操作类型',
  detail      TEXT NULL COMMENT '操作详情（脱敏，不含密钥/密码）',
  ip          VARCHAR(64) NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_oplog_time (created_at),
  KEY idx_oplog_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='应用关键操作审计日志';
