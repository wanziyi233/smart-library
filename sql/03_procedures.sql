-- =====================================================================
-- 存储过程：封装借书、还书、续借、预约、取消预约、过期释放、缴费、遗失、
--           借阅证挂失/恢复等核心事务，保证业务原子性与并发一致性
-- 锁顺序约定：借阅证(card) -> 书目(book) -> 副本(copy) -> 借阅记录(loan)
--             -> 预约(reservation) -> 罚款(fine)，所有过程遵循同一顺序。
-- 隔离级别：所有顶层过程在事务开始前设置 READ COMMITTED，避免 REPEATABLE READ 下
-- 等待行锁后仍读取旧快照而放过并发校验（如并发借书突破上限）。
-- 异常约定：业务校验失败使用 SIGNAL SQLSTATE '45000'，应用层解析 message。
-- =====================================================================

USE smart_library;
DELIMITER $$

DROP PROCEDURE IF EXISTS sp_assign_reserved_copy_inner$$
CREATE PROCEDURE sp_assign_reserved_copy_inner(
  IN p_copy_id BIGINT UNSIGNED,
  IN p_book_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED
)
BEGIN
  -- 内部过程：不接受外部直接调用；调用方必须已锁定 book 与 copy 行并开启事务。
  -- 作用：将刚归还/释放的副本交给队首预约者，或恢复为在架可借。
  DECLARE v_has_waiting INT DEFAULT 0;
  DECLARE v_next_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_next_reader BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_next_queue INT UNSIGNED DEFAULT 0;
  DECLARE v_hold_days INT DEFAULT 3;

  SELECT COUNT(*) INTO v_has_waiting
    FROM reservation
   WHERE book_id = p_book_id AND status = 'WAITING';

  IF v_has_waiting > 0 THEN
    SELECT reservation_id, reader_id, queue_no
      INTO v_next_id, v_next_reader, v_next_queue
      FROM reservation
     WHERE book_id = p_book_id AND status = 'WAITING'
     ORDER BY queue_no ASC
     LIMIT 1
     FOR UPDATE;

    SELECT CAST(config_value AS UNSIGNED) INTO v_hold_days
      FROM system_config WHERE config_key = 'reservation_hold_days';
    SET v_hold_days = COALESCE(v_hold_days, 3);

    UPDATE reservation
       SET status = 'READY',
           copy_id = p_copy_id,
           ready_at = NOW(),
           expires_at = DATE_ADD(NOW(), INTERVAL v_hold_days DAY)
     WHERE reservation_id = v_next_id;

    UPDATE copy
       SET status = 'RESERVED'
     WHERE copy_id = p_copy_id
       AND status IN ('AVAILABLE', 'BORROWED', 'RESERVED');

    INSERT INTO notification (reader_id, type, title, content, related_id)
    VALUES (v_next_reader, 'RESERVATION_READY', '预约到馆通知',
            CONCAT('您预约的图书已到馆，请在 ', DATE_FORMAT(DATE_ADD(NOW(), INTERVAL v_hold_days DAY), '%Y-%m-%d %H:%i'),
                   ' 前到借阅台办理借阅，逾期将释放给下一位读者。'),
            v_next_id);

    INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
    VALUES (p_actor_id, 'RESERVATION_READY', 'reservation', CAST(v_next_id AS CHAR),
            CONCAT('预约转待到馆，队列号=', v_next_queue, '，保留副本=', p_copy_id));
  ELSE
    UPDATE copy
       SET status = 'AVAILABLE'
     WHERE copy_id = p_copy_id
       AND status IN ('BORROWED', 'RESERVED');
  END IF;
END$$


DROP PROCEDURE IF EXISTS sp_expire_reservations$$
CREATE PROCEDURE sp_expire_reservations(
  IN p_actor_id BIGINT UNSIGNED,
  OUT p_expired_count INT
)
BEGIN
  -- 懒清理：在借书、还书、预约列表等入口调用，将超过保留期的 READY 预约置为
  -- EXPIRED，并顺延给下一位或将在架数量恢复。
  DECLARE v_done TINYINT DEFAULT 0;
  DECLARE v_res_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_exists INT DEFAULT 0;
  DECLARE v_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE cur CURSOR FOR
    SELECT reservation_id FROM reservation
     WHERE status = 'READY' AND expires_at < NOW();
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_done = 1;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_expired_count = 0;
  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;
  OPEN cur;
  expire_loop: LOOP
    FETCH cur INTO v_res_id;
    IF v_done = 1 THEN
      LEAVE expire_loop;
    END IF;

    SELECT COUNT(*) INTO v_exists
      FROM reservation
     WHERE reservation_id = v_res_id AND status = 'READY' AND expires_at < NOW();

    IF v_exists > 0 THEN
      SELECT book_id, copy_id, reader_id
        INTO v_book_id, v_copy_id, v_reader_id
        FROM reservation WHERE reservation_id = v_res_id;

      -- 按统一锁顺序加锁：book -> copy -> reservation
      SELECT book_id INTO v_lock FROM book WHERE book_id = v_book_id FOR UPDATE;
      IF v_copy_id IS NOT NULL THEN
        SELECT COUNT(*) INTO v_exists FROM copy WHERE copy_id = v_copy_id;
        IF v_exists > 0 THEN
          SELECT copy_id INTO v_lock FROM copy WHERE copy_id = v_copy_id FOR UPDATE;
        END IF;
      END IF;

      SELECT COUNT(*) INTO v_exists
        FROM reservation
       WHERE reservation_id = v_res_id AND status = 'READY' AND expires_at < NOW();

      IF v_exists > 0 THEN
        UPDATE reservation
           SET status = 'EXPIRED', remark = '保留期届满，系统自动释放'
         WHERE reservation_id = v_res_id;

        INSERT INTO notification (reader_id, type, title, content, related_id)
        VALUES (v_reader_id, 'RESERVATION_EXPIRED', '预约保留已过期',
                CONCAT('预约单 #', v_res_id, ' 超过保留期，系统已自动释放并通知下一位读者。'),
                v_res_id);

        IF v_copy_id IS NOT NULL THEN
          CALL sp_assign_reserved_copy_inner(v_copy_id, v_book_id, p_actor_id);
        END IF;

        INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
        VALUES (p_actor_id, 'RESERVATION_EXPIRE', 'reservation', CAST(v_res_id AS CHAR),
                CONCAT('保留期届满自动释放，副本=', COALESCE(v_copy_id, 0)));
        SET p_expired_count = p_expired_count + 1;
      END IF;
    END IF;
  END LOOP;
  CLOSE cur;
  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_reserve_book$$
CREATE PROCEDURE sp_reserve_book(
  IN p_reader_id BIGINT UNSIGNED,
  IN p_book_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED,
  OUT p_reservation_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_card_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_card_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_expire DATE DEFAULT NULL;
  DECLARE v_book_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_queue_no INT UNSIGNED DEFAULT 1;
  DECLARE v_waiting INT DEFAULT 0;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_reservation_id = NULL;
  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM book WHERE book_id = p_book_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：图书不存在';
  END IF;

  SELECT COUNT(*) INTO v_count FROM reader WHERE reader_id = p_reader_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：读者不存在';
  END IF;

  -- 锁顺序：card -> book
  SELECT COUNT(*) INTO v_count FROM library_card WHERE reader_id = p_reader_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：该读者尚未办理借阅证';
  END IF;

  SELECT card_id, status, expire_at
    INTO v_card_id, v_card_status, v_expire
    FROM library_card WHERE reader_id = p_reader_id FOR UPDATE;

  IF v_card_status <> 'ACTIVE' THEN
    SET v_msg = CONCAT('预约失败：借阅证状态为', v_card_status, '，请先恢复借阅证');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;
  IF v_expire < CURDATE() THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：借阅证已过有效期';
  END IF;

  SELECT book_id INTO v_book_lock FROM book WHERE book_id = p_book_id FOR UPDATE;

  SELECT COUNT(*) INTO v_count
    FROM loan l JOIN copy c ON l.copy_id = c.copy_id
   WHERE l.reader_id = p_reader_id AND l.status = 'BORROWED' AND c.book_id = p_book_id;
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：您已借阅该图书，无需预约';
  END IF;

  SELECT COUNT(*) INTO v_count
    FROM reservation
   WHERE reader_id = p_reader_id AND book_id = p_book_id
     AND status IN ('WAITING', 'READY');
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '预约失败：您已预约该图书，请勿重复预约';
  END IF;

  SELECT COUNT(*) INTO v_count FROM copy WHERE book_id = p_book_id AND status = 'AVAILABLE';
  IF v_count > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该书有在架副本，可直接借阅，无需预约';
  END IF;

  SELECT COUNT(*) INTO v_count FROM copy WHERE book_id = p_book_id AND status IN ('BORROWED', 'RESERVED');
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该书暂无可借副本（已遗失或注销），无法预约';
  END IF;

  SELECT COALESCE(MAX(queue_no), 0) + 1 INTO v_queue_no
    FROM reservation WHERE book_id = p_book_id;

  INSERT INTO reservation (reader_id, book_id, status, queue_no)
  VALUES (p_reader_id, p_book_id, 'WAITING', v_queue_no);
  SET p_reservation_id = LAST_INSERT_ID();

  SELECT COUNT(*) INTO v_waiting
    FROM reservation WHERE book_id = p_book_id AND status = 'WAITING';
  SET v_waiting = (
    SELECT COUNT(*) FROM reservation
     WHERE book_id = p_book_id AND status = 'WAITING' AND queue_no <= v_queue_no
  );

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (p_reader_id, 'SYSTEM', '预约登记成功',
          CONCAT('您已成功预约《', (SELECT title FROM book WHERE book_id = p_book_id),
                 '》，当前排队第 ', v_waiting, ' 位，到馆后将通知您。'), p_reservation_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'RESERVE', 'reservation', CAST(p_reservation_id AS CHAR),
          CONCAT('读者=', p_reader_id, '，图书=', p_book_id, '，队列号=', v_queue_no));

  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_cancel_reservation$$
CREATE PROCEDURE sp_cancel_reservation(
  IN p_reservation_id BIGINT UNSIGNED,
  IN p_actor_reader_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM reservation WHERE reservation_id = p_reservation_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '取消失败：预约记录不存在';
  END IF;

  SELECT book_id, copy_id, reader_id
    INTO v_book_id, v_copy_id, v_reader_id
    FROM reservation WHERE reservation_id = p_reservation_id;

  -- 锁顺序：book -> copy -> reservation
  SELECT book_id INTO v_lock FROM book WHERE book_id = v_book_id FOR UPDATE;
  IF v_copy_id IS NOT NULL THEN
    SELECT COUNT(*) INTO v_count FROM copy WHERE copy_id = v_copy_id;
    IF v_count > 0 THEN
      SELECT copy_id INTO v_lock FROM copy WHERE copy_id = v_copy_id FOR UPDATE;
    END IF;
  END IF;

  SELECT reader_id, status, copy_id
    INTO v_reader_id, v_status, v_copy_id
    FROM reservation WHERE reservation_id = p_reservation_id FOR UPDATE;

  IF p_actor_reader_id IS NOT NULL AND v_reader_id <> p_actor_reader_id THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '取消失败：无权取消他人的预约';
  END IF;

  IF v_status NOT IN ('WAITING', 'READY') THEN
    SET v_msg = CONCAT('取消失败：当前预约状态为 ', v_status, '，不可取消');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  UPDATE reservation
     SET status = 'CANCELLED', cancelled_at = NOW(), remark = '读者或馆员取消预约'
   WHERE reservation_id = p_reservation_id;

  IF v_status = 'READY' AND v_copy_id IS NOT NULL THEN
    CALL sp_assign_reserved_copy_inner(v_copy_id, v_book_id, p_actor_id);
  END IF;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'SYSTEM', '预约已取消',
          CONCAT('预约单 #', p_reservation_id, ' 已取消。'), p_reservation_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'CANCEL_RESERVATION', 'reservation', CAST(p_reservation_id AS CHAR),
          CONCAT('取消前状态=', v_status, '，读者=', v_reader_id));

  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_borrow_book$$
CREATE PROCEDURE sp_borrow_book(
  IN p_reader_id BIGINT UNSIGNED,
  IN p_copy_barcode VARCHAR(32),
  IN p_actor_id BIGINT UNSIGNED,
  OUT p_loan_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_card_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_max_borrow INT DEFAULT 0;
  DECLARE v_card_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_expire DATE DEFAULT NULL;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_copy_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_book_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_title VARCHAR(200) DEFAULT NULL;
  DECLARE v_res_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_res_reader BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_res_expires DATETIME DEFAULT NULL;
  DECLARE v_active_loans INT DEFAULT 0;
  DECLARE v_same_title INT DEFAULT 0;
  DECLARE v_unpaid INT DEFAULT 0;
  DECLARE v_loan_months INT DEFAULT 2;
  DECLARE v_due DATE DEFAULT NULL;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_loan_id = NULL;
  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  -- 1. 锁定借阅证（锁顺序：card -> book -> copy -> reservation）
  SELECT COUNT(*) INTO v_count FROM library_card WHERE reader_id = p_reader_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：该读者尚未办理借阅证';
  END IF;
  SELECT card_id, max_borrow, status, expire_at
    INTO v_card_id, v_max_borrow, v_card_status, v_expire
    FROM library_card WHERE reader_id = p_reader_id FOR UPDATE;

  IF v_card_status <> 'ACTIVE' THEN
    SET v_msg = CONCAT('借阅失败：借阅证状态为', v_card_status, '，不能借书');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;
  IF v_expire < CURDATE() THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：借阅证已过有效期';
  END IF;

  -- 2. 定位书目并锁定，再锁定副本
  SELECT COUNT(*) INTO v_count FROM copy WHERE barcode = p_copy_barcode;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：馆藏条码不存在';
  END IF;
  SELECT book_id INTO v_book_id FROM copy WHERE barcode = p_copy_barcode;
  SELECT book_id, title INTO v_book_lock, v_title FROM book WHERE book_id = v_book_id FOR UPDATE;

  SELECT copy_id, book_id, status
    INTO v_copy_id, v_book_id, v_copy_status
    FROM copy WHERE barcode = p_copy_barcode FOR UPDATE;

  -- 3. 校验副本状态；处理预约保留副本
  IF v_copy_status = 'RESERVED' THEN
    SELECT COUNT(*) INTO v_count
      FROM reservation WHERE copy_id = v_copy_id AND status = 'READY';
    IF v_count = 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：副本保留信息异常，请联系管理员';
    END IF;

    SELECT reservation_id, reader_id, expires_at
      INTO v_res_id, v_res_reader, v_res_expires
      FROM reservation
     WHERE copy_id = v_copy_id AND status = 'READY'
     LIMIT 1 FOR UPDATE;

    IF v_res_reader <> p_reader_id THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：该副本已为预约读者保留，请借阅其他副本';
    END IF;

    IF v_res_expires < NOW() THEN
      -- 保留期已过：释放副本并顺延，提交后向前端返回业务提示
      UPDATE reservation
         SET status = 'EXPIRED', remark = '借阅时发现保留期已过，系统自动释放'
       WHERE reservation_id = v_res_id;
      INSERT INTO notification (reader_id, type, title, content, related_id)
      VALUES (v_res_reader, 'RESERVATION_EXPIRED', '预约保留已过期',
              CONCAT('预约单 #', v_res_id, ' 已超过保留期，系统已释放副本。'), v_res_id);
      CALL sp_assign_reserved_copy_inner(v_copy_id, v_book_id, p_actor_id);
      INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
      VALUES (p_actor_id, 'RESERVATION_EXPIRE', 'reservation', CAST(v_res_id AS CHAR),
              '借阅入口触发保留期届满释放');
      COMMIT;
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：预约保留期已满，系统已释放副本并通知下一位读者';
    END IF;
  ELSEIF v_copy_status <> 'AVAILABLE' THEN
    SET v_msg = CONCAT('借阅失败：副本当前状态为 ', v_copy_status, '，不可借阅');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  ELSE
    -- 在架副本：若读者已有同书目的到馆预约，应优先借阅为其保留的副本
    SELECT COUNT(*) INTO v_count
      FROM reservation
     WHERE reader_id = p_reader_id AND book_id = v_book_id AND status = 'READY';
    IF v_count > 0 THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '您有预约到馆的副本，请借阅为该预约保留的副本';
    END IF;
  END IF;

  -- 4. 业务规则校验：上限、同书限借一册、未缴罚款
  SELECT COUNT(*) INTO v_active_loans
    FROM loan WHERE reader_id = p_reader_id AND status = 'BORROWED';
  IF v_active_loans >= v_max_borrow THEN
    SET v_msg = CONCAT('借阅失败：已达可借上限（', v_max_borrow, ' 册）');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  SELECT COUNT(*) INTO v_same_title
    FROM loan l JOIN copy c ON l.copy_id = c.copy_id
   WHERE l.reader_id = p_reader_id AND l.status = 'BORROWED' AND c.book_id = v_book_id;
  IF v_same_title > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：同一书目限借一册，您已借阅该书';
  END IF;

  SELECT COUNT(*) INTO v_unpaid
    FROM fine WHERE reader_id = p_reader_id AND status = 'UNPAID';
  IF v_unpaid > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '借阅失败：存在未结清罚款，缴清后方可借书';
  END IF;

  -- 5. 借期取配置参数（默认 2 个自然月）
  SELECT CAST(config_value AS UNSIGNED) INTO v_loan_months
    FROM system_config WHERE config_key = 'loan_period_months';
  SET v_loan_months = COALESCE(v_loan_months, 2);
  SET v_due = DATE_ADD(CURDATE(), INTERVAL v_loan_months MONTH);

  UPDATE copy SET status = 'BORROWED' WHERE copy_id = v_copy_id;

  INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by)
  VALUES (v_copy_id, p_reader_id, CURDATE(), v_due, 'BORROWED', p_actor_id);
  SET p_loan_id = LAST_INSERT_ID();

  IF v_res_id IS NOT NULL THEN
    UPDATE reservation
       SET status = 'FULFILLED', fulfilled_at = NOW()
     WHERE reservation_id = v_res_id;
  END IF;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (p_reader_id, 'BORROW', '借阅成功',
          CONCAT('您已借阅《', v_title, '》，应还日期：', DATE_FORMAT(v_due, '%Y-%m-%d'), '。'),
          p_loan_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'BORROW', 'loan', CAST(p_loan_id AS CHAR),
          CONCAT('读者=', p_reader_id, '，条码=', p_copy_barcode, '，应还=', v_due));

  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_return_book$$
CREATE PROCEDURE sp_return_book(
  IN p_copy_barcode VARCHAR(32),
  IN p_actor_id BIGINT UNSIGNED,
  OUT p_loan_id BIGINT UNSIGNED,
  OUT p_overdue_days INT,
  OUT p_fine_amount DECIMAL(10,2)
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_loan_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_due DATE DEFAULT NULL;
  DECLARE v_copy_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_title VARCHAR(200) DEFAULT NULL;
  DECLARE v_fine_rate DECIMAL(10,2) DEFAULT 0.02;
  DECLARE v_overdue INT DEFAULT 0;
  DECLARE v_fine DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_loan_id = NULL;
  SET p_overdue_days = 0;
  SET p_fine_amount = 0.00;

  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM copy WHERE barcode = p_copy_barcode;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '还书失败：馆藏条码不存在';
  END IF;

  SELECT copy_id, book_id INTO v_copy_id, v_book_id FROM copy WHERE barcode = p_copy_barcode;

  -- 锁顺序：book -> copy -> loan
  SELECT title INTO v_title FROM book WHERE book_id = v_book_id FOR UPDATE;
  SELECT status INTO v_copy_status FROM copy WHERE copy_id = v_copy_id FOR UPDATE;

  IF v_copy_status <> 'BORROWED' THEN
    SET v_msg = CONCAT('还书失败：副本当前状态为 ', v_copy_status, '，没有在借记录');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  SELECT COUNT(*) INTO v_count FROM loan WHERE copy_id = v_copy_id AND status = 'BORROWED';
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '还书失败：未找到对应的在借记录';
  END IF;

  SELECT loan_id, reader_id, due_date
    INTO v_loan_id, v_reader_id, v_due
    FROM loan WHERE copy_id = v_copy_id AND status = 'BORROWED' FOR UPDATE;

  SELECT CAST(config_value AS DECIMAL(10,2)) INTO v_fine_rate
    FROM system_config WHERE config_key = 'fine_per_day';
  SET v_fine_rate = COALESCE(v_fine_rate, 0.02);

  SET v_overdue = GREATEST(DATEDIFF(CURDATE(), v_due), 0);
  SET v_fine = ROUND(v_overdue * v_fine_rate, 2);

  UPDATE loan
     SET status = 'RETURNED',
         return_date = CURDATE(),
         overdue_days = v_overdue,
         returned_by = p_actor_id,
         closed_at = NOW()
   WHERE loan_id = v_loan_id;

  IF v_fine > 0 THEN
    INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, remark)
    VALUES (v_loan_id, v_reader_id, 'OVERDUE', v_fine, 'UNPAID',
            CONCAT('逾期 ', v_overdue, ' 天，按每天 ', v_fine_rate, ' 元计收'));
    INSERT INTO notification (reader_id, type, title, content, related_id)
    VALUES (v_reader_id, 'FINE', '逾期罚款通知',
            CONCAT('《', v_title, '》逾期 ', v_overdue, ' 天，产生罚款 ', FORMAT(v_fine, 2),
                   ' 元，请在借阅台或“我的罚款”中缴纳。'), v_loan_id);
  END IF;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'RETURN', '还书成功',
          CONCAT('《', v_title, '》已归还，感谢您按时归还图书。'), v_loan_id);

  -- 归还后：优先分配给预约队列首位，否则恢复在架
  CALL sp_assign_reserved_copy_inner(v_copy_id, v_book_id, p_actor_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'RETURN', 'loan', CAST(v_loan_id AS CHAR),
          CONCAT('条码=', p_copy_barcode, '，逾期天数=', v_overdue, '，罚款=', v_fine));

  SET p_loan_id = v_loan_id;
  SET p_overdue_days = v_overdue;
  SET p_fine_amount = v_fine;
  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_renew_loan$$
CREATE PROCEDURE sp_renew_loan(
  IN p_loan_id BIGINT UNSIGNED,
  IN p_actor_reader_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_due DATE DEFAULT NULL;
  DECLARE v_renew_count TINYINT UNSIGNED DEFAULT 0;
  DECLARE v_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_max_renewals INT DEFAULT 1;
  DECLARE v_renew_months INT DEFAULT 1;
  DECLARE v_reservations INT DEFAULT 0;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM loan WHERE loan_id = p_loan_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '续借失败：借阅记录不存在';
  END IF;

  SELECT copy_id, reader_id INTO v_copy_id, v_reader_id FROM loan WHERE loan_id = p_loan_id;
  SELECT book_id INTO v_book_id FROM copy WHERE copy_id = v_copy_id;

  -- 锁顺序：book -> loan
  SELECT book_id INTO v_lock FROM book WHERE book_id = v_book_id FOR UPDATE;
  SELECT status, due_date, renew_count, reader_id
    INTO v_status, v_due, v_renew_count, v_reader_id
    FROM loan WHERE loan_id = p_loan_id FOR UPDATE;

  IF p_actor_reader_id IS NOT NULL AND v_reader_id <> p_actor_reader_id THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '续借失败：无权操作他人的借阅记录';
  END IF;

  IF v_status <> 'BORROWED' THEN
    SET v_msg = CONCAT('续借失败：借阅记录状态为 ', v_status, '，不可续借');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  IF v_due < CURDATE() THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '续借失败：图书已逾期，请先归还并缴纳罚款';
  END IF;

  SELECT CAST(config_value AS UNSIGNED) INTO v_max_renewals
    FROM system_config WHERE config_key = 'max_renewals';
  SET v_max_renewals = COALESCE(v_max_renewals, 1);
  IF v_renew_count >= v_max_renewals THEN
    SET v_msg = CONCAT('续借失败：每条借阅记录最多续借 ', v_max_renewals, ' 次');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  SELECT COUNT(*) INTO v_reservations
    FROM reservation
   WHERE book_id = v_book_id AND status IN ('WAITING', 'READY');
  IF v_reservations > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '续借失败：该书已有其他读者预约，请按时归还';
  END IF;

  SELECT CAST(config_value AS UNSIGNED) INTO v_renew_months
    FROM system_config WHERE config_key = 'renew_period_months';
  SET v_renew_months = COALESCE(v_renew_months, 1);

  UPDATE loan
     SET due_date = DATE_ADD(due_date, INTERVAL v_renew_months MONTH),
         renew_count = renew_count + 1
   WHERE loan_id = p_loan_id;

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'RENEW', 'loan', CAST(p_loan_id AS CHAR),
          CONCAT('原应还=', v_due, '，续借月数=', v_renew_months, '，续借次数=', v_renew_count + 1));

  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_pay_fine$$
CREATE PROCEDURE sp_pay_fine(
  IN p_fine_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED,
  OUT p_paid_amount DECIMAL(10,2)
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_type VARCHAR(16) DEFAULT NULL;
  DECLARE v_amount DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_paid_amount = 0.00;
  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM fine WHERE fine_id = p_fine_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '缴费失败：罚款单不存在';
  END IF;

  SELECT reader_id, fine_type, amount, status
    INTO v_reader_id, v_type, v_amount, v_status
    FROM fine WHERE fine_id = p_fine_id FOR UPDATE;

  IF v_status <> 'UNPAID' THEN
    SET v_msg = CONCAT('缴费失败：罚款单状态为 ', v_status, '，无需重复缴纳');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  UPDATE fine
     SET status = 'PAID', paid_at = NOW(), paid_by = p_actor_id
   WHERE fine_id = p_fine_id;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'FINE', '罚款缴纳成功',
          CONCAT('罚款单 #', p_fine_id, ' 已缴清，金额 ', FORMAT(v_amount, 2), ' 元。'), p_fine_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'PAY_FINE', 'fine', CAST(p_fine_id AS CHAR),
          CONCAT('读者=', v_reader_id, '，类型=', v_type, '，金额=', v_amount));

  SET p_paid_amount = v_amount;
  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_report_loss$$
CREATE PROCEDURE sp_report_loss(
  IN p_loan_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED,
  IN p_remark VARCHAR(200),
  OUT p_compensation DECIMAL(10,2),
  OUT p_overdue_fine DECIMAL(10,2)
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_copy_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_book_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_due DATE DEFAULT NULL;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_price DECIMAL(8,2) DEFAULT 0.00;
  DECLARE v_title VARCHAR(200) DEFAULT NULL;
  DECLARE v_lock BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_fine_rate DECIMAL(10,2) DEFAULT 0.02;
  DECLARE v_lost_rate DECIMAL(5,2) DEFAULT 1.00;
  DECLARE v_overdue INT DEFAULT 0;
  DECLARE v_overdue_fine DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_comp DECIMAL(10,2) DEFAULT 0.00;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET p_compensation = 0.00;
  SET p_overdue_fine = 0.00;
  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;

  SELECT COUNT(*) INTO v_count FROM loan WHERE loan_id = p_loan_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '遗失登记失败：借阅记录不存在';
  END IF;

  SELECT copy_id, reader_id INTO v_copy_id, v_reader_id FROM loan WHERE loan_id = p_loan_id;
  SELECT book_id INTO v_book_id FROM copy WHERE copy_id = v_copy_id;

  -- 锁顺序：book -> copy -> loan
  SELECT title, price INTO v_title, v_price FROM book WHERE book_id = v_book_id FOR UPDATE;
  SELECT copy_id INTO v_lock FROM copy WHERE copy_id = v_copy_id FOR UPDATE;

  SELECT status, due_date, reader_id
    INTO v_status, v_due, v_reader_id
    FROM loan WHERE loan_id = p_loan_id FOR UPDATE;

  IF v_status <> 'BORROWED' THEN
    SET v_msg = CONCAT('遗失登记失败：借阅记录状态为 ', v_status, '，不可办理');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  SELECT CAST(config_value AS DECIMAL(10,2)) INTO v_fine_rate
    FROM system_config WHERE config_key = 'fine_per_day';
  SET v_fine_rate = COALESCE(v_fine_rate, 0.02);
  SELECT CAST(config_value AS DECIMAL(5,2)) INTO v_lost_rate
    FROM system_config WHERE config_key = 'lost_compensation_rate';
  SET v_lost_rate = COALESCE(v_lost_rate, 1.00);

  SET v_overdue = GREATEST(DATEDIFF(CURDATE(), v_due), 0);
  SET v_overdue_fine = ROUND(v_overdue * v_fine_rate, 2);
  SET v_comp = ROUND(v_price * v_lost_rate, 2);

  UPDATE loan
     SET status = 'LOST',
         return_date = CURDATE(),
         overdue_days = v_overdue,
         returned_by = p_actor_id,
         closed_at = NOW(),
         remark = LEFT(CONCAT('遗失注销：', COALESCE(p_remark, '')), 300)
   WHERE loan_id = p_loan_id;

  IF v_overdue_fine > 0 THEN
    INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, remark)
    VALUES (p_loan_id, v_reader_id, 'OVERDUE', v_overdue_fine, 'UNPAID',
            CONCAT('遗失前逾期 ', v_overdue, ' 天，按每天 ', v_fine_rate, ' 元计收'));
  END IF;

  IF v_comp > 0 THEN
    INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, remark)
    VALUES (p_loan_id, v_reader_id, 'LOST', v_comp, 'UNPAID',
            CONCAT('遗失赔偿：定价 ', v_price, ' 元 × ', v_lost_rate));
  END IF;

  UPDATE copy SET status = 'LOST' WHERE copy_id = v_copy_id;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'FINE', '图书遗失处理通知',
          CONCAT('《', v_title, '》已办理遗失注销，赔偿金 ', FORMAT(v_comp, 2),
                 ' 元', IF(v_overdue_fine > 0, CONCAT('，逾期罚款 ', FORMAT(v_overdue_fine, 2), ' 元'), ''),
                 '，请及时缴纳。'), p_loan_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'REPORT_LOSS', 'loan', CAST(p_loan_id AS CHAR),
          CONCAT('赔偿金=', v_comp, '，逾期罚款=', v_overdue_fine, '，副本=', v_copy_id));

  SET p_compensation = v_comp;
  SET p_overdue_fine = v_overdue_fine;
  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_report_card_lost$$
CREATE PROCEDURE sp_report_card_lost(
  IN p_card_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_card_no VARCHAR(24) DEFAULT NULL;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;
  SELECT COUNT(*) INTO v_count FROM library_card WHERE card_id = p_card_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '挂失失败：借阅证不存在';
  END IF;

  SELECT status, reader_id, card_no
    INTO v_status, v_reader_id, v_card_no
    FROM library_card WHERE card_id = p_card_id FOR UPDATE;

  IF v_status <> 'ACTIVE' THEN
    SET v_msg = CONCAT('挂失失败：借阅证当前状态为 ', v_status, '，仅正常状态的借阅证可以挂失');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  UPDATE library_card
     SET status = 'LOST', reported_at = NOW()
   WHERE card_id = p_card_id;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'SYSTEM', '借阅证挂失成功',
          CONCAT('借阅证 ', v_card_no, ' 已挂失，挂失期间不能借书和预约；补办后可申请恢复。'), p_card_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'CARD_LOST', 'library_card', CAST(p_card_id AS CHAR),
          CONCAT('借阅证=', v_card_no, '，读者=', v_reader_id));

  COMMIT;
END$$


DROP PROCEDURE IF EXISTS sp_restore_card$$
CREATE PROCEDURE sp_restore_card(
  IN p_card_id BIGINT UNSIGNED,
  IN p_actor_id BIGINT UNSIGNED,
  IN p_remark VARCHAR(200)
)
BEGIN
  DECLARE v_count INT DEFAULT 0;
  DECLARE v_status VARCHAR(16) DEFAULT NULL;
  DECLARE v_reader_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_card_no VARCHAR(24) DEFAULT NULL;
  DECLARE v_expire DATE DEFAULT NULL;
  DECLARE v_msg VARCHAR(128) DEFAULT '';
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
  START TRANSACTION;
  SELECT COUNT(*) INTO v_count FROM library_card WHERE card_id = p_card_id;
  IF v_count = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '恢复失败：借阅证不存在';
  END IF;

  SELECT status, reader_id, card_no, expire_at
    INTO v_status, v_reader_id, v_card_no, v_expire
    FROM library_card WHERE card_id = p_card_id FOR UPDATE;

  IF v_status NOT IN ('LOST', 'FROZEN') THEN
    SET v_msg = CONCAT('恢复失败：借阅证当前状态为 ', v_status, '，无需恢复');
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
  END IF;

  IF v_expire < CURDATE() THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '恢复失败：借阅证已过有效期，请先办理续期';
  END IF;

  UPDATE library_card
     SET status = 'ACTIVE', reported_at = NULL
   WHERE card_id = p_card_id;

  INSERT INTO notification (reader_id, type, title, content, related_id)
  VALUES (v_reader_id, 'SYSTEM', '借阅证已恢复',
          CONCAT('借阅证 ', v_card_no, ' 已恢复正常使用。', IFNULL(CONCAT('备注：', p_remark), '')), p_card_id);

  INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
  VALUES (p_actor_id, 'CARD_RESTORE', 'library_card', CAST(p_card_id AS CHAR),
          CONCAT('借阅证=', v_card_no, '，原状态=', v_status, '，备注=', COALESCE(p_remark, '')));

  COMMIT;
END$$

DELIMITER ;
