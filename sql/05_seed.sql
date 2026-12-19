-- =====================================================================
-- 初始演示数据：12 种图书、23 册馆藏、8 名读者、10 条借阅流水、
--               在借/逾期/预约/遗失赔偿等完整业务状态
-- 说明：日期均相对导入当天计算，便于任何时间导入后都能直接演示逾期、
--       预约到馆与续借限制。演示账号密码见 README（均为 PBKDF2 哈希存储）。
-- =====================================================================

USE smart_library;
SET NAMES utf8mb4;

-- 1. 业务参数
INSERT INTO system_config (config_key, config_value, value_type, description) VALUES
('loan_period_months',         '2',    'INT',     '借期（自然月），默认 2 个月'),
('fine_per_day',               '0.02', 'DECIMAL', '逾期罚款标准（元/天/册）'),
('max_renewals',               '1',    'INT',     '每条借阅记录最大续借次数'),
('renew_period_months',        '1',    'INT',     '每次续借延长月数'),
('reservation_hold_days',      '3',    'INT',     '预约到馆后的保留天数'),
('default_borrow_limit',       '5',    'INT',     '新办借阅证默认可借上限'),
('max_borrow_limit',           '20',   'INT',     '借阅证可借上限的最大值'),
('lost_compensation_rate',     '1.00', 'DECIMAL', '遗失赔偿金 = 定价 × 该系数');

-- 2. 分类与出版社
INSERT INTO category (name, description) VALUES
('计算机',   '程序设计、数据库、计算机系统与算法'),
('文学',     '中外文学作品与文学评论'),
('历史',     '中国史、世界史与历史人物研究'),
('经济管理', '经济学、管理学与公共政策'),
('自然科学', '物理、天文与自然科学普及'),
('社会科学', '社会学、人类学与社会科学通识');

INSERT INTO publisher (name, address, contact) VALUES
('人民邮电出版社',           '北京市丰台区成寿寺路11号', '010-81055000'),
('机械工业出版社',           '北京市西城区百万庄大街22号', '010-68326677'),
('人民文学出版社',           '北京市朝阳区农展馆南里10号', '010-65246082'),
('中华书局',                 '北京市丰台区太平桥西里38号', '010-63405716'),
('中国人民大学出版社',       '北京市海淀区中关村大街31号', '010-62511242'),
('湖南科学技术出版社',       '湖南省长沙市芙蓉中路416号', '0731-85783000'),
('南海出版公司',             '海南省海口市海府路49号', '0898-65350211'),
('上海人民出版社',           '上海市黄浦区绍兴路54号', '021-53594508'),
('生活·读书·新知三联书店',   '北京市东城区美术馆东街22号', '010-84010542');

-- 3. 图书书目
INSERT INTO book (isbn, title, author, translator, category_id, publisher_id, publish_date, price, language, summary) VALUES
('9787115618090', 'Python编程：从入门到实践（第3版）', 'Eric Matthes', '袁国忠', 1, 1, '2023-06-01', 89.80, '中文',
 '面向零基础读者的 Python 入门经典，覆盖语法基础、项目实践与数据分析入门。'),
('9787111544937', '深入理解计算机系统（原书第3版）', 'Randal E. Bryant', '龚奕利、贺莲', 1, 2, '2016-11-01', 139.00, '中文',
 '从程序员视角系统讲解程序表示、处理器体系结构、存储层次与链接加载。'),
('9787111677862', '数据库系统概念（原书第7版）', 'Abraham Silberschatz', '杨冬青、李红燕', 1, 2, '2021-03-01', 139.00, '中文',
 '数据库领域经典教材，涵盖关系模型、SQL、范式设计、事务与并发控制。'),
('9787020002207', '红楼梦', '曹雪芹', NULL, 2, 3, '1996-12-01', 59.70, '中文',
 '中国古典小说巅峰之作，以贾、史、王、薛四大家族的兴衰为背景。'),
('9787544766500', '活着', '余华', NULL, 2, 7, '2012-08-01', 45.00, '中文',
 '讲述福贵历经时代变迁与家庭苦难，依然坚韧活着的一生。'),
('9787101132328', '万历十五年', '黄仁宇', NULL, 3, 4, '2018-05-01', 58.00, '中文',
 '以万历十五年前后为切面，剖析明代政治、经济与官僚体系的结构性困境。'),
('9787300291234', '管理学（第13版）', '斯蒂芬·罗宾斯、玛丽·库尔特', '刘刚、程熙镕', 4, 5, '2021-09-01', 79.00, '中文',
 '系统介绍计划、组织、领导、控制四大管理职能及现代管理实践。'),
('9787535732309', '时间简史', '史蒂芬·霍金', '许明贤、吴忠超', 5, 6, '2010-04-01', 45.00, '中文',
 '从大爆炸到黑洞，以通俗语言讲述宇宙学与时空理论的核心问题。'),
('9787544253994', '百年孤独', '加西亚·马尔克斯', '范晔', 2, 7, '2011-06-01', 55.00, '中文',
 '布恩迪亚家族七代人的传奇故事，魔幻现实主义文学代表作。'),
('9787111407010', '算法导论（原书第3版）', 'Thomas H. Cormen 等', '殷建平 等', 1, 2, '2013-01-01', 128.00, '中文',
 '全面覆盖排序、图算法、动态规划、贪心算法与 NP 完全性等算法主题。'),
('9787208171026', '置身事内：中国政府与经济发展', '兰小欢', NULL, 4, 8, '2021-08-01', 65.00, '中文',
 '从地方政府投融资与产业政策切入，解释中国经济增长的微观机制。'),
('9787108063106', '乡土中国', '费孝通', NULL, 6, 9, '2013-04-01', 32.00, '中文',
 '以差序格局、礼治秩序等概念概括中国传统乡土社会的基本特征。');

-- 4. 馆藏副本（初始均为 AVAILABLE，触发器自动累加书目总数与在架数）
INSERT INTO copy (barcode, book_id, location, status, acquired_at) VALUES
('LIB0001', 1,  'A区1排A01', 'AVAILABLE', '2026-09-01'),
('LIB0002', 1,  'A区1排A02', 'AVAILABLE', '2026-09-01'),
('LIB0003', 1,  'A区1排A03', 'AVAILABLE', '2026-09-01'),
('LIB0004', 2,  'A区1排A04', 'AVAILABLE', '2026-09-01'),
('LIB0005', 2,  'A区1排A05', 'AVAILABLE', '2026-09-01'),
('LIB0006', 3,  'A区2排A01', 'AVAILABLE', '2026-09-01'),
('LIB0007', 3,  'A区2排A02', 'AVAILABLE', '2026-09-01'),
('LIB0008', 4,  'B区1排B01', 'AVAILABLE', '2026-09-01'),
('LIB0009', 4,  'B区1排B02', 'AVAILABLE', '2026-09-01'),
('LIB0010', 5,  'B区1排B03', 'AVAILABLE', '2026-09-01'),
('LIB0011', 6,  'B区2排B01', 'AVAILABLE', '2026-09-01'),
('LIB0012', 6,  'B区2排B02', 'AVAILABLE', '2026-09-01'),
('LIB0013', 7,  'C区1排C01', 'AVAILABLE', '2026-09-01'),
('LIB0014', 7,  'C区1排C02', 'AVAILABLE', '2026-09-01'),
('LIB0015', 8,  'D区1排D01', 'AVAILABLE', '2026-09-01'),
('LIB0016', 9,  'B区1排B04', 'AVAILABLE', '2026-09-01'),
('LIB0017', 9,  'B区1排B05', 'AVAILABLE', '2026-09-01'),
('LIB0018', 10, 'A区2排A03', 'AVAILABLE', '2026-09-01'),
('LIB0019', 10, 'A区2排A04', 'AVAILABLE', '2026-09-01'),
('LIB0020', 11, 'C区1排C03', 'AVAILABLE', '2026-09-01'),
('LIB0021', 11, 'C区1排C04', 'AVAILABLE', '2026-09-01'),
('LIB0022', 12, 'C区2排C01', 'AVAILABLE', '2026-09-01'),
('LIB0023', 12, 'C区2排C02', 'AVAILABLE', '2026-09-01');

-- 5. 读者与借阅证
INSERT INTO reader (reader_no, name, gender, department, major, grade, phone, email) VALUES
('2026001', '张明远', 'M', '计算机学院',           '软件工程',     '2026级', '13800001001', '2026001@stu.example.edu'),
('2026002', '李思琪', 'F', '文学院',               '汉语言文学',   '2026级', '13800001002', '2026002@stu.example.edu'),
('2026003', '王浩然', 'M', '经济学院',             '工商管理',     '2025级', '13800001003', '2026003@stu.example.edu'),
('2026004', '赵雨桐', 'F', '历史学院',             '历史学',       '2025级', '13800001004', '2026004@stu.example.edu'),
('2026005', '陈子轩', 'M', '信息学院',   '软件工程',     '2026级', '13800001005', '2026005@stu.example.edu'),
('2026006', '刘语嫣', 'F', '新闻传播学院',         '新闻学',       '2026级', '13800001006', '2026006@stu.example.edu'),
('2026007', '周嘉豪', 'M', '计算机学院',           '计算机科学与技术', '2024级', '13800001007', '2026007@stu.example.edu'),
('2026008', '孙悦',   'F', '管理学院',             '图书馆学',     '2025级', '13800001008', '2026008@stu.example.edu');

INSERT INTO library_card (card_no, reader_id, max_borrow, status, issued_at, expire_at, reported_at) VALUES
('C2026001', 1, 5, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026002', 2, 5, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026003', 3, 8, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026004', 4, 5, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026005', 5, 5, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026006', 6, 5, 'LOST',   '2026-09-01', '2030-08-31', '2026-11-20 09:30:00'),
('C2026007', 7, 3, 'ACTIVE', '2026-09-01', '2030-08-31', NULL),
('C2026008', 8, 5, 'ACTIVE', '2026-09-01', '2030-08-31', NULL);

-- 6. 登录账号（密码均为 PBKDF2-SHA256 哈希）
--    admin / Admin@123，lib01 / Lib@12345，2026001 与 2026005 / Reader@123
INSERT INTO app_user (username, password_hash, role, reader_id, display_name) VALUES
('admin', 'pbkdf2:sha256:1000000$lzNxrYx9ygDgIQaT$40a6cc89178df278e6077afa3c27e72ce739d44ac507f87d32f7cf152428c705',
 'ADMIN', NULL, '系统管理员'),
('lib01', 'pbkdf2:sha256:1000000$nrMrIT04IFtm33Uy$df4d4906ccd10200abf64e9405e8e42627c7a2110ec79a96eb1e41a9ad5949fe',
 'LIBRARIAN', NULL, '借阅台馆员'),
('2026001', 'pbkdf2:sha256:1000000$BgiJj0q1boj2J8oo$340318780f90bb4b595bc165f550383e4e39c7b503985008e09a03fca01b510e',
 'READER', 1, '张明远'),
('2026005', 'pbkdf2:sha256:1000000$BgiJj0q1boj2J8oo$340318780f90bb4b595bc165f550383e4e39c7b503985008e09a03fca01b510e',
 'READER', 5, '陈子轩');

-- 7. 借阅流水（使用相对日期，保证导入后即可演示各种状态）
SET @d_today = CURDATE();

-- 7.1 在借：张明远《Python编程》已逾期 15 天（用于演示续借被拒、逾期列表）
SET @due_a = DATE_SUB(@d_today, INTERVAL 15 DAY);
SET @borrow_a = DATE_SUB(@due_a, INTERVAL 2 MONTH);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0001'), 1, @borrow_a, @due_a, 'BORROWED', 2, DATE_ADD(@borrow_a, INTERVAL 9 HOUR));

-- 7.2 在借：陈子轩《深入理解计算机系统》
SET @borrow_d = DATE_SUB(@d_today, INTERVAL 10 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0004'), 5, @borrow_d, DATE_ADD(@borrow_d, INTERVAL 2 MONTH), 'BORROWED', 2, DATE_ADD(@borrow_d, INTERVAL 10 HOUR));

-- 7.3 在借：周嘉豪《数据库系统概念》副本 1
SET @borrow_g = DATE_SUB(@d_today, INTERVAL 30 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0006'), 7, @borrow_g, DATE_ADD(@borrow_g, INTERVAL 2 MONTH), 'BORROWED', 2, DATE_ADD(@borrow_g, INTERVAL 11 HOUR));

-- 7.4 在借：王浩然《数据库系统概念》副本 2（两册全部借出，触发预约排队）
SET @borrow_h = DATE_SUB(@d_today, INTERVAL 25 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0007'), 3, @borrow_h, DATE_ADD(@borrow_h, INTERVAL 2 MONTH), 'BORROWED', 2, DATE_ADD(@borrow_h, INTERVAL 14 HOUR));

-- 7.5 在借：赵雨桐《万历十五年》
SET @borrow_e = DATE_SUB(@d_today, INTERVAL 5 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0011'), 4, @borrow_e, DATE_ADD(@borrow_e, INTERVAL 2 MONTH), 'BORROWED', 2, DATE_ADD(@borrow_e, INTERVAL 15 HOUR));

-- 7.6 在借：王浩然《管理学》（无预约，可正常续借）
SET @borrow_c = DATE_SUB(@d_today, INTERVAL 20 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by, created_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0013'), 3, @borrow_c, DATE_ADD(@borrow_c, INTERVAL 2 MONTH), 'BORROWED', 2, DATE_ADD(@borrow_c, INTERVAL 16 HOUR));

-- 7.7 已还逾期：李思琪《红楼梦》逾期 2 天，产生未缴罚款 0.04 元（用于演示欠费禁借）
SET @due_b = DATE_SUB(@d_today, INTERVAL 20 DAY);
SET @borrow_b = DATE_SUB(@due_b, INTERVAL 2 MONTH);
SET @return_b = DATE_SUB(@d_today, INTERVAL 18 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, return_date, status, overdue_days, borrowed_by, returned_by, closed_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0008'), 2, @borrow_b, @due_b, @return_b, 'RETURNED', 2, 2, 2, DATE_ADD(@return_b, INTERVAL 15 HOUR));
INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, created_at, remark)
VALUES (LAST_INSERT_ID(), 2, 'OVERDUE', 0.04, 'UNPAID', DATE_ADD(@return_b, INTERVAL 15 HOUR), '逾期 2 天，按每天 0.02 元计收');

-- 7.8 今日归还：《活着》归还后分配给预约者赵雨桐（READY，保留 2 天）
SET @borrow_i = DATE_SUB(@d_today, INTERVAL 40 DAY);
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, return_date, status, overdue_days, borrowed_by, returned_by, closed_at)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0010'), 8, @borrow_i, DATE_ADD(@borrow_i, INTERVAL 2 MONTH), @d_today, 'RETURNED', 0, 2, 2, NOW());

SET @lost_borrow = DATE_SUB(@d_today, INTERVAL 100 DAY);
SET @lost_due = DATE_ADD(@lost_borrow, INTERVAL 2 MONTH);
SET @lost_return = DATE_SUB(@d_today, INTERVAL 35 DAY);
SET @lost_days = GREATEST(DATEDIFF(@lost_return, @lost_due), 0);

-- 7.9 遗失注销：周嘉豪《时间简史》，逾期罚款与遗失赔偿分别记账且已缴清
INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, return_date, status, overdue_days, borrowed_by, returned_by, closed_at, remark)
VALUES ((SELECT copy_id FROM copy WHERE barcode = 'LIB0015'), 7, @lost_borrow, @lost_due, @lost_return, 'LOST', @lost_days, 2, 2,
        DATE_ADD(@lost_return, INTERVAL 16 HOUR), '遗失注销：暑期遗失');
SET @loan_lost_id = LAST_INSERT_ID();
INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, created_at, paid_at, paid_by, remark)
VALUES (@loan_lost_id, 7, 'OVERDUE', ROUND(@lost_days * 0.02, 2), 'PAID',
        DATE_ADD(@lost_return, INTERVAL 16 HOUR), DATE_ADD(@lost_return, INTERVAL 17 HOUR), 2,
        CONCAT('遗失前逾期 ', @lost_days, ' 天，按每天 0.02 元计收'));
INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, created_at, paid_at, paid_by, remark)
VALUES (@loan_lost_id, 7, 'LOST', 45.00, 'PAID',
        DATE_ADD(@lost_return, INTERVAL 16 HOUR), DATE_ADD(@lost_return, INTERVAL 17 HOUR), 2,
        '遗失赔偿：定价 45.00 元 × 1.00');

-- 8. 同步副本状态（触发器自动调整在架数量）
UPDATE copy SET status = 'BORROWED'
 WHERE barcode IN ('LIB0001', 'LIB0004', 'LIB0006', 'LIB0007', 'LIB0011', 'LIB0013');
UPDATE copy SET status = 'RESERVED', remark = '为赵雨桐预约保留' WHERE barcode = 'LIB0010';
UPDATE copy SET status = 'LOST', remark = CONCAT('遗失注销（借阅记录 #', @loan_lost_id, '）') WHERE barcode = 'LIB0015';

-- 9. 预约队列
-- 9.1 《数据库系统概念》两册均在借：陈子轩第 1 位，孙悦第 2 位
INSERT INTO reservation (reader_id, book_id, copy_id, status, queue_no, reserved_at)
VALUES (5, 3, NULL, 'WAITING', 1, DATE_SUB(NOW(), INTERVAL 2 DAY));
INSERT INTO notification (reader_id, type, title, content, related_id)
VALUES (5, 'SYSTEM', '预约登记成功', '您已成功预约《数据库系统概念（原书第7版）》，当前排队第 1 位。', LAST_INSERT_ID());
INSERT INTO reservation (reader_id, book_id, copy_id, status, queue_no, reserved_at)
VALUES (8, 3, NULL, 'WAITING', 2, DATE_SUB(NOW(), INTERVAL 1 DAY));
INSERT INTO notification (reader_id, type, title, content, related_id)
VALUES (8, 'SYSTEM', '预约登记成功', '您已成功预约《数据库系统概念（原书第7版）》，当前排队第 2 位。', LAST_INSERT_ID());

-- 9.2 《活着》今日归还，赵雨桐的预约转为 READY，保留至两天后
INSERT INTO reservation (reader_id, book_id, copy_id, status, queue_no, reserved_at, ready_at, expires_at)
VALUES (4, 5, (SELECT copy_id FROM copy WHERE barcode = 'LIB0010'), 'READY', 1,
        DATE_SUB(NOW(), INTERVAL 5 DAY), DATE_SUB(NOW(), INTERVAL 1 HOUR), DATE_ADD(NOW(), INTERVAL 2 DAY));
INSERT INTO notification (reader_id, type, title, content, related_id)
VALUES (4, 'RESERVATION_READY', '预约到馆通知',
        CONCAT('您预约的《活着》已到馆，请在 ', DATE_FORMAT(DATE_ADD(NOW(), INTERVAL 2 DAY), '%Y-%m-%d %H:%i'), ' 前到借阅台办理借阅。'),
        LAST_INSERT_ID());

-- 10. 读者的历史通知与审计日志
INSERT INTO notification (reader_id, type, title, content, related_id, created_at) VALUES
(1, 'BORROW', '借阅成功', CONCAT('您已借阅《Python编程：从入门到实践（第3版）》，应还日期：', @due_a, '。'), 1, DATE_ADD(@borrow_a, INTERVAL 9 HOUR)),
(2, 'FINE', '逾期罚款通知', '《红楼梦》逾期 2 天，产生罚款 0.04 元，请及时缴纳。', 7, DATE_ADD(@return_b, INTERVAL 15 HOUR)),
(4, 'BORROW', '借阅成功', CONCAT('您已借阅《万历十五年》，应还日期：', DATE_ADD(@borrow_e, INTERVAL 2 MONTH), '。'), 5, DATE_ADD(@borrow_e, INTERVAL 15 HOUR));

INSERT INTO audit_log (actor_id, action, target_type, target_id, detail) VALUES
(1, 'INIT_DATABASE', 'system', 'seed', '导入课程设计初始演示数据：12 种图书、23 册馆藏、8 名读者'),
(2, 'BORROW', 'loan', '1', '演示数据：张明远借阅《Python编程》'),
(2, 'RETURN', 'loan', '7', '演示数据：李思琪归还《红楼梦》，逾期 2 天，罚款 0.04 元');
