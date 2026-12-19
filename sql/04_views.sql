-- =====================================================================
-- 视图：封装高频明细查询与统计口径，简化应用层 SQL 并统一数据口径
-- =====================================================================

USE smart_library;

CREATE OR REPLACE VIEW v_book_catalog AS
SELECT b.book_id,
       b.isbn,
       b.title,
       b.author,
       b.translator,
       b.category_id,
       c.name AS category_name,
       b.publisher_id,
       p.name AS publisher_name,
       b.publish_date,
       b.price,
       b.language,
       b.summary,
       b.total_copies,
       b.available_count,
       b.total_copies - b.available_count AS unavailable_count,
       b.created_at,
       b.updated_at
  FROM book b
  JOIN category c ON b.category_id = c.category_id
  JOIN publisher p ON b.publisher_id = p.publisher_id;

CREATE OR REPLACE VIEW v_copy_detail AS
SELECT cp.copy_id,
       cp.barcode,
       cp.book_id,
       b.isbn,
       b.title,
       b.author,
       b.price,
       cp.location,
       cp.status,
       cp.acquired_at,
       cp.remark,
       cp.created_at,
       cp.updated_at
  FROM copy cp
  JOIN book b ON cp.book_id = b.book_id;

CREATE OR REPLACE VIEW v_active_loan AS
SELECT l.loan_id,
       l.copy_id,
       cp.barcode,
       cp.location,
       l.reader_id,
       r.reader_no,
       r.name AS reader_name,
       r.department,
       lc.card_no,
       lc.max_borrow,
       b.book_id,
       b.isbn,
       b.title,
       b.author,
       l.borrow_date,
       l.due_date,
       l.renew_count,
       GREATEST(DATEDIFF(CURDATE(), l.due_date), 0) AS overdue_days,
       ROUND(GREATEST(DATEDIFF(CURDATE(), l.due_date), 0) *
             CAST(sc.config_value AS DECIMAL(10, 2)), 2) AS estimated_fine,
       l.borrowed_by,
       l.created_at
  FROM loan l
  JOIN copy cp ON l.copy_id = cp.copy_id
  JOIN book b ON cp.book_id = b.book_id
  JOIN reader r ON l.reader_id = r.reader_id
  JOIN library_card lc ON lc.reader_id = r.reader_id
  CROSS JOIN system_config sc
 WHERE l.status = 'BORROWED'
   AND sc.config_key = 'fine_per_day';

CREATE OR REPLACE VIEW v_loan_history AS
SELECT l.loan_id,
       l.copy_id,
       cp.barcode,
       l.reader_id,
       r.reader_no,
       r.name AS reader_name,
       r.department,
       b.book_id,
       b.isbn,
       b.title,
       b.author,
       l.borrow_date,
       l.due_date,
       l.return_date,
       l.status,
       l.renew_count,
       CASE WHEN l.status = 'BORROWED'
            THEN GREATEST(DATEDIFF(CURDATE(), l.due_date), 0)
            ELSE l.overdue_days END AS overdue_days,
       l.borrowed_by,
       l.returned_by,
       l.closed_at,
       l.remark,
       l.created_at,
       (SELECT COALESCE(SUM(f.amount), 0.00) FROM fine f WHERE f.loan_id = l.loan_id) AS fine_total,
       (SELECT COALESCE(SUM(f.amount), 0.00) FROM fine f
         WHERE f.loan_id = l.loan_id AND f.status = 'UNPAID') AS fine_unpaid,
       (SELECT COALESCE(SUM(f.amount), 0.00) FROM fine f
         WHERE f.loan_id = l.loan_id AND f.status = 'PAID') AS fine_paid
  FROM loan l
  JOIN copy cp ON l.copy_id = cp.copy_id
  JOIN book b ON cp.book_id = b.book_id
  JOIN reader r ON l.reader_id = r.reader_id;

CREATE OR REPLACE VIEW v_reader_borrow_summary AS
SELECT r.reader_id,
       r.reader_no,
       r.name,
       r.gender,
       r.department,
       r.major,
       r.grade,
       r.phone,
       r.email,
       lc.card_id,
       lc.card_no,
       lc.max_borrow,
       lc.status AS card_status,
       lc.issued_at,
       lc.expire_at,
       lc.reported_at,
       COUNT(l.loan_id) AS total_borrow_count,
       COALESCE(SUM(l.status = 'BORROWED'), 0) AS active_borrow_count,
       COALESCE(SUM(l.status = 'BORROWED' AND l.due_date < CURDATE()), 0) AS overdue_active_count,
       COALESCE(SUM(l.status = 'RETURNED'), 0) AS returned_count,
       COALESCE(SUM(l.status = 'LOST'), 0) AS lost_count,
       COALESCE(SUM(l.renew_count), 0) AS total_renew_count
  FROM reader r
  JOIN library_card lc ON lc.reader_id = r.reader_id
  LEFT JOIN loan l ON l.reader_id = r.reader_id
 GROUP BY r.reader_id, r.reader_no, r.name, r.gender, r.department, r.major, r.grade,
          r.phone, r.email, lc.card_id, lc.card_no, lc.max_borrow, lc.status,
          lc.issued_at, lc.expire_at, lc.reported_at;

CREATE OR REPLACE VIEW v_reader_fine_summary AS
SELECT r.reader_id,
       r.reader_no,
       r.name,
       COUNT(f.fine_id) AS fine_count,
       COALESCE(SUM(f.amount), 0.00) AS total_fine,
       COALESCE(SUM(CASE WHEN f.status = 'PAID' THEN f.amount ELSE 0.00 END), 0.00) AS paid_fine,
       COALESCE(SUM(CASE WHEN f.status = 'UNPAID' THEN f.amount ELSE 0.00 END), 0.00) AS unpaid_fine,
       COALESCE(SUM(f.status = 'UNPAID'), 0) AS unpaid_count
  FROM reader r
  LEFT JOIN fine f ON f.reader_id = r.reader_id
 GROUP BY r.reader_id, r.reader_no, r.name;

CREATE OR REPLACE VIEW v_unpaid_fines AS
SELECT f.fine_id,
       f.loan_id,
       f.reader_id,
       r.reader_no,
       r.name AS reader_name,
       r.department,
       f.fine_type,
       f.amount,
       f.status,
       f.created_at,
       f.remark,
       l.due_date,
       l.return_date,
       b.title AS book_title,
       cp.barcode
  FROM fine f
  JOIN reader r ON f.reader_id = r.reader_id
  JOIN loan l ON f.loan_id = l.loan_id
  JOIN copy cp ON l.copy_id = cp.copy_id
  JOIN book b ON cp.book_id = b.book_id
 WHERE f.status = 'UNPAID';

CREATE OR REPLACE VIEW v_reservation_queue AS
SELECT rs.reservation_id,
       rs.reader_id,
       r.reader_no,
       r.name AS reader_name,
       r.phone,
       rs.book_id,
       b.title AS book_title,
       b.isbn,
       rs.copy_id,
       cp.barcode AS copy_barcode,
       rs.status,
       rs.queue_no,
       CASE WHEN rs.status = 'WAITING' THEN
         (SELECT COUNT(*) FROM reservation r2
           WHERE r2.book_id = rs.book_id AND r2.status = 'WAITING'
             AND r2.queue_no <= rs.queue_no)
         ELSE NULL END AS queue_position,
       rs.reserved_at,
       rs.ready_at,
       rs.expires_at,
       rs.fulfilled_at,
       rs.cancelled_at,
       rs.remark
  FROM reservation rs
  JOIN reader r ON rs.reader_id = r.reader_id
  JOIN book b ON rs.book_id = b.book_id
  LEFT JOIN copy cp ON rs.copy_id = cp.copy_id;

CREATE OR REPLACE VIEW v_book_borrow_rank AS
SELECT b.book_id,
       b.isbn,
       b.title,
       b.author,
       c.name AS category_name,
       b.total_copies,
       b.available_count,
       b.price,
       COUNT(l.loan_id) AS borrow_count,
       COALESCE(SUM(l.status = 'BORROWED'), 0) AS active_borrow_count,
       COALESCE(SUM(l.status = 'LOST'), 0) AS lost_count,
       MAX(l.borrow_date) AS last_borrow_date
  FROM book b
  JOIN category c ON b.category_id = c.category_id
  LEFT JOIN copy cp ON cp.book_id = b.book_id
  LEFT JOIN loan l ON l.copy_id = cp.copy_id
 GROUP BY b.book_id, b.isbn, b.title, b.author, c.name,
          b.total_copies, b.available_count, b.price;

CREATE OR REPLACE VIEW v_monthly_borrow_stats AS
SELECT DATE_FORMAT(l.borrow_date, '%Y-%m') AS stat_month,
       COUNT(*) AS borrow_count,
       COUNT(DISTINCT l.reader_id) AS borrower_count,
       COALESCE(SUM(l.status = 'RETURNED'), 0) AS returned_count,
       COALESCE(SUM(l.status = 'LOST'), 0) AS lost_count,
       COALESCE(SUM(l.overdue_days > 0), 0) AS overdue_count
  FROM loan l
 GROUP BY DATE_FORMAT(l.borrow_date, '%Y-%m');

CREATE OR REPLACE VIEW v_category_inventory AS
SELECT c.category_id,
       c.name AS category_name,
       COUNT(b.book_id) AS title_count,
       COALESCE(SUM(b.total_copies), 0) AS total_copies,
       COALESCE(SUM(b.available_count), 0) AS available_copies
  FROM category c
  LEFT JOIN book b ON b.category_id = c.category_id
 GROUP BY c.category_id, c.name;
