-- =====================================================================
-- 智慧图书馆借阅管理系统 · 数据库结构定义（DDL）
-- 目标数据库：MySQL 8.0+ / MariaDB 10.6+    字符集：utf8mb4
-- 文件顺序：01_schema.sql -> 02_triggers.sql -> 03_procedures.sql
--           -> 04_views.sql -> 05_seed.sql -> 06_roles.sql
-- =====================================================================

CREATE DATABASE IF NOT EXISTS smart_library
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE smart_library;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ---------------------------------------------------------------------
-- 1. 系统配置表：将业务参数从代码中抽离，存储过程运行时读取
-- ---------------------------------------------------------------------
CREATE TABLE system_config (
  config_key    VARCHAR(50)  NOT NULL COMMENT '配置键',
  config_value  VARCHAR(100) NOT NULL COMMENT '配置值（数值型由程序/过程转换）',
  value_type    ENUM('INT','DECIMAL','STRING') NOT NULL DEFAULT 'STRING',
  description   VARCHAR(200) NOT NULL COMMENT '参数说明',
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (config_key)
) ENGINE=InnoDB COMMENT='系统业务参数配置表';

-- ---------------------------------------------------------------------
-- 2. 图书分类与出版社（消除书目表中的传递依赖）
-- ---------------------------------------------------------------------
CREATE TABLE category (
  category_id   INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name          VARCHAR(50)  NOT NULL,
  description   VARCHAR(200) NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (category_id),
  UNIQUE KEY uk_category_name (name)
) ENGINE=InnoDB COMMENT='图书分类表';

CREATE TABLE publisher (
  publisher_id  INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name          VARCHAR(100) NOT NULL,
  address       VARCHAR(200) NULL,
  contact       VARCHAR(50)  NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (publisher_id),
  UNIQUE KEY uk_publisher_name (name)
) ENGINE=InnoDB COMMENT='出版社表';

-- ---------------------------------------------------------------------
-- 3. 图书书目（逻辑品种）与馆藏副本（物理册）
--    total_copies / available_count 为反规范化汇总字段，由触发器维护
-- ---------------------------------------------------------------------
CREATE TABLE book (
  book_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  isbn            VARCHAR(20)  NOT NULL COMMENT 'ISBN-13（唯一）',
  title           VARCHAR(200) NOT NULL COMMENT '书名',
  author          VARCHAR(120) NOT NULL COMMENT '作者',
  translator      VARCHAR(120) NULL COMMENT '译者',
  category_id     INT UNSIGNED NOT NULL,
  publisher_id    INT UNSIGNED NOT NULL,
  publish_date    DATE NULL,
  price           DECIMAL(8,2) NOT NULL DEFAULT 0.00 COMMENT '定价（元）',
  language        VARCHAR(20) NOT NULL DEFAULT '中文',
  summary         VARCHAR(1000) NULL COMMENT '内容简介',
  total_copies    INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '馆藏副本总数',
  available_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '在架可借副本数',
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (book_id),
  UNIQUE KEY uk_book_isbn (isbn),
  KEY idx_book_title (title),
  KEY idx_book_category (category_id, title),
  KEY idx_book_publisher (publisher_id),
  CONSTRAINT fk_book_category FOREIGN KEY (category_id) REFERENCES category (category_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_book_publisher FOREIGN KEY (publisher_id) REFERENCES publisher (publisher_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_book_price CHECK (price >= 0),
  CONSTRAINT chk_book_counts CHECK (available_count <= total_copies)
) ENGINE=InnoDB COMMENT='图书书目表（逻辑品种）';

CREATE TABLE copy (
  copy_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  barcode      VARCHAR(32) NOT NULL COMMENT '馆藏条码（唯一）',
  book_id      BIGINT UNSIGNED NOT NULL,
  location     VARCHAR(80) NOT NULL COMMENT '馆藏位置（区域-排-架）',
  status       ENUM('AVAILABLE','BORROWED','RESERVED','LOST','DAMAGED','WITHDRAWN')
               NOT NULL DEFAULT 'AVAILABLE' COMMENT '副本状态',
  acquired_at  DATE NOT NULL COMMENT '入藏日期',
  remark       VARCHAR(200) NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (copy_id),
  UNIQUE KEY uk_copy_barcode (barcode),
  KEY idx_copy_book_status (book_id, status),
  KEY idx_copy_location (location),
  CONSTRAINT fk_copy_book FOREIGN KEY (book_id) REFERENCES book (book_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_copy_barcode CHECK (CHAR_LENGTH(barcode) >= 4)
) ENGINE=InnoDB COMMENT='馆藏副本表（物理册）';

-- ---------------------------------------------------------------------
-- 4. 读者、借阅证与应用账号
-- ---------------------------------------------------------------------
CREATE TABLE reader (
  reader_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reader_no    VARCHAR(20) NOT NULL COMMENT '读者编号（学号/工号）',
  name         VARCHAR(50) NOT NULL,
  gender       ENUM('M','F','U') NOT NULL DEFAULT 'U',
  department   VARCHAR(100) NOT NULL COMMENT '院系',
  major        VARCHAR(100) NOT NULL COMMENT '专业',
  grade        VARCHAR(20) NULL COMMENT '年级',
  phone        VARCHAR(20) NULL,
  email        VARCHAR(100) NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (reader_id),
  UNIQUE KEY uk_reader_no (reader_no),
  KEY idx_reader_name (name),
  KEY idx_reader_department (department),
  CONSTRAINT chk_reader_email CHECK (email IS NULL OR email LIKE '%@%')
) ENGINE=InnoDB COMMENT='读者信息表';

CREATE TABLE library_card (
  card_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  card_no      VARCHAR(24) NOT NULL COMMENT '借阅证号（唯一）',
  reader_id    BIGINT UNSIGNED NOT NULL,
  max_borrow   TINYINT UNSIGNED NOT NULL DEFAULT 5 COMMENT '可借上限（册）',
  status       ENUM('ACTIVE','LOST','FROZEN','CANCELLED') NOT NULL DEFAULT 'ACTIVE',
  issued_at    DATE NOT NULL,
  expire_at    DATE NOT NULL,
  reported_at  DATETIME NULL COMMENT '挂失时间',
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (card_id),
  UNIQUE KEY uk_card_no (card_no),
  UNIQUE KEY uk_card_reader (reader_id),
  KEY idx_card_status (status),
  CONSTRAINT fk_card_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_card_limit CHECK (max_borrow BETWEEN 1 AND 20),
  CONSTRAINT chk_card_expire CHECK (expire_at > issued_at)
) ENGINE=InnoDB COMMENT='借阅证表（与读者 1:1）';

CREATE TABLE app_user (
  user_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  username       VARCHAR(40) NOT NULL,
  password_hash  VARCHAR(255) NOT NULL COMMENT 'PBKDF2-SHA256 加盐哈希',
  role           ENUM('ADMIN','LIBRARIAN','READER') NOT NULL DEFAULT 'READER',
  reader_id      BIGINT UNSIGNED NULL COMMENT '读者账号关联的读者',
  display_name   VARCHAR(60) NOT NULL,
  enabled        TINYINT(1) NOT NULL DEFAULT 1,
  last_login_at  DATETIME NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  UNIQUE KEY uk_user_username (username),
  UNIQUE KEY uk_user_reader (reader_id),
  CONSTRAINT fk_user_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='系统登录账号表';

-- ---------------------------------------------------------------------
-- 5. 借阅记录（核心业务流水）
--    active_copy_id 为触发器维护的唯一键列，数据库层保证同一副本仅有一条在借记录
-- ---------------------------------------------------------------------
CREATE TABLE loan (
  loan_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  copy_id        BIGINT UNSIGNED NOT NULL,
  reader_id      BIGINT UNSIGNED NOT NULL,
  borrow_date    DATE NOT NULL,
  due_date       DATE NOT NULL COMMENT '应还日期 = 借出日 + 2 个自然月',
  return_date    DATE NULL COMMENT '实际归还日（遗失时为注销登记日）',
  status         ENUM('BORROWED','RETURNED','LOST') NOT NULL DEFAULT 'BORROWED',
  renew_count    TINYINT UNSIGNED NOT NULL DEFAULT 0,
  overdue_days   INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '归还/遗失时核定的逾期天数',
  borrowed_by    BIGINT UNSIGNED NULL COMMENT '经办馆员账号',
  returned_by    BIGINT UNSIGNED NULL COMMENT '归还经办账号',
  closed_at      DATETIME NULL,
  remark         VARCHAR(300) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  active_copy_id BIGINT UNSIGNED NULL COMMENT '在借副本键：由 BEFORE 触发器维护，用于唯一约束',
  PRIMARY KEY (loan_id),
  UNIQUE KEY uk_loan_active_copy (active_copy_id),
  KEY idx_loan_reader_status (reader_id, status),
  KEY idx_loan_copy (copy_id),
  KEY idx_loan_due_status (due_date, status),
  KEY idx_loan_borrow_date (borrow_date),
  KEY idx_loan_return_date (return_date),
  CONSTRAINT fk_loan_copy FOREIGN KEY (copy_id) REFERENCES copy (copy_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_loan_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_loan_borrower FOREIGN KEY (borrowed_by) REFERENCES app_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_loan_returner FOREIGN KEY (returned_by) REFERENCES app_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_loan_due CHECK (due_date > borrow_date),
  CONSTRAINT chk_loan_dates CHECK (return_date IS NULL OR return_date >= borrow_date),
  CONSTRAINT chk_loan_renew CHECK (renew_count <= 1)
) ENGINE=InnoDB COMMENT='借阅记录表';

-- ---------------------------------------------------------------------
-- 6. 预约记录：同一读者对同一书目最多一条有效预约（生成列唯一索引）
-- ---------------------------------------------------------------------
CREATE TABLE reservation (
  reservation_id   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reader_id        BIGINT UNSIGNED NOT NULL,
  book_id          BIGINT UNSIGNED NOT NULL,
  copy_id          BIGINT UNSIGNED NULL COMMENT 'READY 时为保留副本',
  status           ENUM('WAITING','READY','FULFILLED','CANCELLED','EXPIRED')
                   NOT NULL DEFAULT 'WAITING',
  queue_no         INT UNSIGNED NOT NULL COMMENT '书目内单调递增排队号',
  reserved_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ready_at         DATETIME NULL,
  expires_at       DATETIME NULL COMMENT 'READY 保留截止时间',
  fulfilled_at     DATETIME NULL,
  cancelled_at     DATETIME NULL,
  remark           VARCHAR(200) NULL,
  active_reader_id BIGINT UNSIGNED NULL COMMENT '有效预约读者键：由 BEFORE 触发器维护',
  active_book_id   BIGINT UNSIGNED NULL COMMENT '有效预约书目键：由 BEFORE 触发器维护',
  PRIMARY KEY (reservation_id),
  UNIQUE KEY uk_reservation_queue (book_id, queue_no),
  UNIQUE KEY uk_reservation_active (active_reader_id, active_book_id),
  KEY idx_reservation_book_status (book_id, status, queue_no),
  KEY idx_reservation_reader (reader_id, status),
  KEY idx_reservation_copy (copy_id),
  CONSTRAINT fk_reservation_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_reservation_book FOREIGN KEY (book_id) REFERENCES book (book_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_reservation_copy FOREIGN KEY (copy_id) REFERENCES copy (copy_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_reservation_queue CHECK (queue_no >= 1)
) ENGINE=InnoDB COMMENT='预约记录表';

-- ---------------------------------------------------------------------
-- 7. 罚款单：逾期罚款与遗失赔偿分类型记账
-- ---------------------------------------------------------------------
CREATE TABLE fine (
  fine_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  loan_id     BIGINT UNSIGNED NOT NULL,
  reader_id   BIGINT UNSIGNED NOT NULL,
  fine_type   ENUM('OVERDUE','LOST','DAMAGE') NOT NULL,
  amount      DECIMAL(10,2) NOT NULL COMMENT '应缴金额（元）',
  status      ENUM('UNPAID','PAID','WAIVED') NOT NULL DEFAULT 'UNPAID',
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at     DATETIME NULL,
  paid_by     BIGINT UNSIGNED NULL,
  remark      VARCHAR(200) NULL,
  PRIMARY KEY (fine_id),
  UNIQUE KEY uk_fine_loan_type (loan_id, fine_type),
  KEY idx_fine_reader_status (reader_id, status),
  KEY idx_fine_created (created_at),
  CONSTRAINT fk_fine_loan FOREIGN KEY (loan_id) REFERENCES loan (loan_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_fine_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_fine_payer FOREIGN KEY (paid_by) REFERENCES app_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_fine_amount CHECK (amount > 0),
  CONSTRAINT chk_fine_paid CHECK
    ((status = 'PAID' AND paid_at IS NOT NULL) OR (status <> 'PAID' AND paid_at IS NULL))
) ENGINE=InnoDB COMMENT='罚款单表';

-- ---------------------------------------------------------------------
-- 8. 消息通知与审计日志
-- ---------------------------------------------------------------------
CREATE TABLE notification (
  notification_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reader_id  BIGINT UNSIGNED NOT NULL,
  type       ENUM('RESERVATION_READY','RESERVATION_EXPIRED','OVERDUE','BORROW','RETURN','FINE','SYSTEM')
             NOT NULL DEFAULT 'SYSTEM',
  title      VARCHAR(100) NOT NULL,
  content    VARCHAR(500) NOT NULL,
  related_id BIGINT UNSIGNED NULL,
  is_read    TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (notification_id),
  KEY idx_notification_reader (reader_id, is_read, created_at),
  CONSTRAINT fk_notification_reader FOREIGN KEY (reader_id) REFERENCES reader (reader_id)
    ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='读者消息通知表';

CREATE TABLE audit_log (
  log_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  actor_id    BIGINT UNSIGNED NULL,
  action      VARCHAR(40) NOT NULL,
  target_type VARCHAR(30) NOT NULL,
  target_id   VARCHAR(60) NULL,
  detail      VARCHAR(500) NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (log_id),
  KEY idx_audit_created (created_at),
  KEY idx_audit_actor (actor_id, created_at),
  KEY idx_audit_action (action, created_at),
  CONSTRAINT fk_audit_actor FOREIGN KEY (actor_id) REFERENCES app_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='业务审计日志表';

SET FOREIGN_KEY_CHECKS = 1;
