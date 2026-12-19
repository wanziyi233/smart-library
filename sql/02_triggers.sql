-- =====================================================================
-- 触发器：
--   1) 由馆藏副本状态自动维护书目的 total_copies 与 available_count；
--   2) 维护借阅/预约的“有效键”列，配合唯一索引在数据库层杜绝重复在借、重复预约。
-- 设计说明：
--   * 仅 AVAILABLE 计入在架可借数量；RESERVED 为预约保留，BORROWED 为借出，
--     LOST/DAMAGED/WITHDRAWN 均不计入在架量；
--   * total_copies 统计登记在册的副本数（WITHDRAWN 副本在注销删除时减 1）；
--   * 应用层与存储过程不得手工修改两个汇总字段，避免重复计数。
-- =====================================================================

USE smart_library;
DELIMITER $$

DROP TRIGGER IF EXISTS trg_copy_after_insert$$
CREATE TRIGGER trg_copy_after_insert
AFTER INSERT ON copy
FOR EACH ROW
BEGIN
  UPDATE book
     SET total_copies = total_copies + 1,
         available_count = available_count + IF(NEW.status = 'AVAILABLE', 1, 0)
   WHERE book_id = NEW.book_id;
END$$

DROP TRIGGER IF EXISTS trg_copy_after_update$$
CREATE TRIGGER trg_copy_after_update
AFTER UPDATE ON copy
FOR EACH ROW
BEGIN
  IF OLD.book_id = NEW.book_id THEN
    IF (OLD.status = 'AVAILABLE') <> (NEW.status = 'AVAILABLE') THEN
      UPDATE book
         SET available_count = available_count
             + IF(NEW.status = 'AVAILABLE', 1, 0)
             - IF(OLD.status = 'AVAILABLE', 1, 0)
       WHERE book_id = NEW.book_id;
    END IF;
  ELSE
    -- 副本调整归属书目：原书目减 1，新书目加 1
    UPDATE book
       SET total_copies = total_copies - 1,
           available_count = available_count - IF(OLD.status = 'AVAILABLE', 1, 0)
     WHERE book_id = OLD.book_id;
    UPDATE book
       SET total_copies = total_copies + 1,
           available_count = available_count + IF(NEW.status = 'AVAILABLE', 1, 0)
     WHERE book_id = NEW.book_id;
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_copy_after_delete$$
CREATE TRIGGER trg_copy_after_delete
AFTER DELETE ON copy
FOR EACH ROW
BEGIN
  UPDATE book
     SET total_copies = total_copies - 1,
         available_count = available_count - IF(OLD.status = 'AVAILABLE', 1, 0)
   WHERE book_id = OLD.book_id;
END$$

DROP TRIGGER IF EXISTS trg_loan_before_insert$$
CREATE TRIGGER trg_loan_before_insert
BEFORE INSERT ON loan
FOR EACH ROW
BEGIN
  -- 只将在借记录写入唯一键，已归还/遗失记录置 NULL，从而允许同一副本多次借阅
  SET NEW.active_copy_id = IF(NEW.status = 'BORROWED', NEW.copy_id, NULL);
END$$

DROP TRIGGER IF EXISTS trg_loan_before_update$$
CREATE TRIGGER trg_loan_before_update
BEFORE UPDATE ON loan
FOR EACH ROW
BEGIN
  SET NEW.active_copy_id = IF(NEW.status = 'BORROWED', NEW.copy_id, NULL);
END$$

DROP TRIGGER IF EXISTS trg_reservation_before_insert$$
CREATE TRIGGER trg_reservation_before_insert
BEFORE INSERT ON reservation
FOR EACH ROW
BEGIN
  -- 有效预约（WAITING/READY）才占用 (reader_id, book_id) 唯一键
  IF NEW.status IN ('WAITING', 'READY') THEN
    SET NEW.active_reader_id = NEW.reader_id;
    SET NEW.active_book_id = NEW.book_id;
  ELSE
    SET NEW.active_reader_id = NULL;
    SET NEW.active_book_id = NULL;
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_reservation_before_update$$
CREATE TRIGGER trg_reservation_before_update
BEFORE UPDATE ON reservation
FOR EACH ROW
BEGIN
  IF NEW.status IN ('WAITING', 'READY') THEN
    SET NEW.active_reader_id = NEW.reader_id;
    SET NEW.active_book_id = NEW.book_id;
  ELSE
    SET NEW.active_reader_id = NULL;
    SET NEW.active_book_id = NULL;
  END IF;
END$$

DELIMITER ;
