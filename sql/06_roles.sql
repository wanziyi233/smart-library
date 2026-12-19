-- =====================================================================
-- 数据库安全：角色划分与最小权限应用账号
-- 说明：
--   1. 应用运行账号 lib_app 仅具备 SELECT / INSERT / UPDATE 与存储过程执行权限，
--      不授予 DELETE、DROP、ALTER、GRANT 等高风险权限，避免应用被注入后删库。
--   2. 角色用于说明业务权限边界；实际部署可按需把角色授予不同的数据库账号。
--   3. 生产环境必须修改示例口令，并通过环境变量注入应用，不得写入代码仓库。
-- 兼容性：MySQL 8.0+ / MariaDB 10.6+；若数据库账号不允许创建用户，可仅执行角色部分。
-- =====================================================================

USE smart_library;

-- 应用最小权限账号（本地开发与演示）
CREATE USER IF NOT EXISTS 'lib_app'@'localhost' IDENTIFIED BY 'LibApp@2026';
CREATE USER IF NOT EXISTS 'lib_app'@'127.0.0.1' IDENTIFIED BY 'LibApp@2026';
-- 容器 / 远程演示（如 GitHub Actions 服务容器）：数据库看到的来源是网桥地址，需 '%' 账号
CREATE USER IF NOT EXISTS 'lib_app'@'%' IDENTIFIED BY 'LibApp@2026';

GRANT SELECT, INSERT, UPDATE ON smart_library.* TO 'lib_app'@'localhost';
GRANT SELECT, INSERT, UPDATE ON smart_library.* TO 'lib_app'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE ON smart_library.* TO 'lib_app'@'%';
GRANT EXECUTE ON smart_library.* TO 'lib_app'@'localhost';
GRANT EXECUTE ON smart_library.* TO 'lib_app'@'127.0.0.1';
GRANT EXECUTE ON smart_library.* TO 'lib_app'@'%';

-- 业务角色（权限模型说明）
CREATE ROLE IF NOT EXISTS 'lib_admin_role';
CREATE ROLE IF NOT EXISTS 'lib_librarian_role';
CREATE ROLE IF NOT EXISTS 'lib_reader_role';

GRANT ALL PRIVILEGES ON smart_library.* TO 'lib_admin_role';
GRANT SELECT, INSERT, UPDATE ON smart_library.* TO 'lib_librarian_role';
GRANT EXECUTE ON smart_library.* TO 'lib_librarian_role';

GRANT SELECT ON smart_library.v_book_catalog TO 'lib_reader_role';
GRANT SELECT ON smart_library.v_copy_detail TO 'lib_reader_role';
GRANT SELECT ON smart_library.v_reservation_queue TO 'lib_reader_role';
GRANT SELECT ON smart_library.notification TO 'lib_reader_role';
GRANT EXECUTE ON PROCEDURE smart_library.sp_reserve_book TO 'lib_reader_role';
GRANT EXECUTE ON PROCEDURE smart_library.sp_cancel_reservation TO 'lib_reader_role';
GRANT EXECUTE ON PROCEDURE smart_library.sp_renew_loan TO 'lib_reader_role';

-- 注意：lib_app 不授予 DELETE 权限；馆藏副本注销采用 WITHDRAWN 状态而非物理删除，
--       历史借阅与罚款记录因此不可被抹除，满足审计可追溯性要求。
