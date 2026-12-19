# 智慧图书馆借阅管理系统（Smart Library）

[![CI](https://github.com/wanziyi233/smart-library/actions/workflows/ci.yml/badge.svg)](https://github.com/wanziyi233/smart-library/actions/workflows/ci.yml)

> 数据库原理课程设计（2026）· 课题三：智慧图书馆借阅管理系统
>
> 版本控制仓库：<https://github.com/wanziyi233/smart-library>（Git 提交历史按“骨架 → 数据库 → 核心 → Web → 测试 → 文档”分阶段记录）

一个面向高校图书馆真实流通场景的数据库课程设计项目：以 **MySQL 8 / MariaDB 11** 为数据底座，采用 **Python 3 + Flask** 分层实现，覆盖图书采编、多副本馆藏、读者与借阅证、借书、还书、续借、预约排队、逾期罚款、遗失赔偿、统计报表与系统参数配置等完整业务闭环。项目严格记录 AI 辅助过程，所有核心代码均在真实数据库上通过自动化测试验证。

---

## 1. 快速开始

### 1.1 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.10+（开发环境 3.13） | 运行应用与测试 |
| 数据库 | MySQL 8.0+ 或 MariaDB 10.6+（开发验证 11.4.5） | InnoDB、utf8mb4、存储过程与触发器 |
| 浏览器 | Chrome / Edge 等现代浏览器 | 管理端与读者端界面 |

### 1.2 安装与初始化

```bash
# 1) 创建虚拟环境并安装依赖
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2) 配置环境变量：复制模板并填写数据库连接信息
cp .env.example .env
#   DB_USER / DB_PASSWORD        应用账号（默认 lib_app / LibApp@2026）
#   DB_ADMIN_USER / DB_ADMIN_PASSWORD  初始化脚本使用的高权限账号（如 root）

# 3) 初始化数据库：建库建表、触发器、存储过程、视图、演示数据、账号角色
python scripts/init_db.py

# 4) 启动应用
python run.py
# 浏览器访问 http://127.0.0.1:5000
```

> `scripts/init_db.py` 默认会 `DROP DATABASE IF EXISTS smart_library` 后重建，请勿对生产库执行。

### 1.3 演示账号

| 角色 | 用户名 | 密码 | 说明 |
|---|---|---|---|
| 系统管理员 | `admin` | `Admin@123` | 全部功能，含采编、参数配置、审计日志 |
| 借阅台馆员 | `lib01` | `Lib@12345` | 借还、续借、预约、罚款、读者管理、报表 |
| 读者（张明远） | `2026001` | `Reader@123` | 个人书桌：在借（逾期 15 天）、续借、检索、预约 |
| 读者（陈子轩） | `2026005` | `Reader@123` | 有排队预约，可体验取消/到馆借阅流程 |

> 口令均以 PBKDF2-SHA256 加盐哈希存储；以上为课程演示初始口令，正式部署前请修改。

### 1.4 运行测试

```bash
pytest -q            # 41 个用例，连接真实数据库，逐用例重建演示数据
pytest -v            # 查看每个用例与耗时
```

测试覆盖：借阅上限、同书限借一册、欠费禁借、借阅证挂失/恢复、还书逾期精确计费、罚款一次缴清、预约排队与到馆分配、取消/过期顺延、预约副本保护、续借规则、遗失赔偿分账、并发抢最后一册、同一读者并发超限、RBAC 越权、CSRF、SQL 注入、XSS、开放重定向、最小权限账号、唯一约束/CHECK、视图口径一致性、采编与读者建档、参数即时生效等。

---

## 2. 功能与任务书对应

| 任务书要求（课题三） | 系统实现 | 关键代码 / 对象 |
|---|---|---|
| 图书与多副本馆藏、位置、总数与在架数 | 书目与副本分离；条码唯一；6 种副本状态；`total_copies`、`available_count` 触发器自动汇总 | `book`、`copy`、`trg_copy_after_*`、`v_book_catalog` |
| 读者与借阅证、唯一证号、借书上限、挂失与恢复 | 读者建档同时发证；`max_borrow` 可调；ACTIVE/LOST/FROZEN/CANCELLED 状态机 | `reader`、`library_card`、`sp_report_card_lost`、`sp_restore_card` |
| 借书校验上限、在架、欠费、同书限借、借期两个月 | 单一事务内加锁校验；欠费禁借；同书一册；`DATE_ADD(CURDATE(), INTERVAL 2 MONTH)` | `sp_borrow_book`、`tests/test_borrow_rules.py` |
| 还书计算逾期天数与罚款（0.02 元/天），支持缴纳 | 按自然日差与配置单价计费，生成 `OVERDUE` 罚款单；全额缴纳一次有效 | `sp_return_book`、`sp_pay_fine` |
| 预约在借图书、归还通知队首、符合条件续借 | READY 保留副本 3 天；归还/取消/过期统一顺延；有预约或逾期不可续借，最多续借 1 次 | `reservation`、`sp_reserve_book`、`sp_assign_reserved_copy_inner`、`sp_expire_reservations`、`sp_renew_loan` |
| 明细查询与统计 | 读者借阅历史、图书借出与库存、借出量排行、读者借书总数与累计罚金 | 11 个视图、`/reports` 报表页、驾驶舱 |
| 借还、罚款结算事务化 | 10 个顶层事务过程 + 1 个内部过程；`READ COMMITTED` + `FOR UPDATE` + 异常回滚 | `sql/03_procedures.sql` |
| 副本级数据模型、触发器维护在架、逾期准确性、预约排序 | 副本级 `copy`；7 个触发器；逾期用 `GREATEST(DATEDIFF(...),0)`；队列号单调递增 + READY 过期时间 | 见 ER 图与 SQL |
| 遗失与污损：注销副本、赔偿金与逾期罚款区分 | 遗失生成 `LOST` 赔偿单与 `OVERDUE` 罚款单，分别记账；副本置 LOST | `sp_report_loss` |
| 权限、敏感信息加密、防 SQL 注入 | ADMIN/LIBRARIAN/READER 三角色；PBKDF2 哈希；全部参数化查询；CSRF；输出转义；最小权限数据库账号 | `app/security.py`、`sql/06_roles.sql` |
| 分层架构、Git、代码规范、自动化测试 | 表现层/业务层/数据访问层/数据库层；Git 提交历史；41 个 pytest 用例 | `app/`、`tests/` |
| AI 使用记录与声明 | 独立 AI 使用记录表 + 论文第 9 章说明 | `deliverables/` 与论文 |

---

## 3. 技术架构

```text
浏览器
  │  HTTP + Session Cookie + CSRF Token
  ▼
表现层  app/web/*.py（Flask 蓝图）＋ app/templates（Jinja2）＋ static（CSS/JS）
  │  登录校验、角色校验、表单解析、Flash 反馈
  ▼
业务逻辑层  app/services/*.py
  │  输入校验、业务编排、权限归属判断、BusinessError 统一提示
  ▼
数据访问层  app/repositories/*.py + app/db.py
  │  参数化 SQL、DictCursor、call_proc() 读取 OUT 参数、transaction() 上下文
  ▼
数据库层  MySQL 8 / MariaDB 11
    13 张 InnoDB 表 · 7 个触发器 · 10 个事务型存储过程 + 1 个内部过程 · 11 个视图 · 角色与最小权限账号
```

架构图与流程图见 `docs/diagrams/`：

| 文件 | 内容 |
|---|---|
| `er_diagram.png` | 概念 E-R 图（实体、属性、联系、1:1 / 1:N / M:N 说明） |
| `architecture.png` | 分层架构、横切关注点与安全边界 |
| `flow_borrow.png` | 借书事务流程（加锁顺序、分支与异常处理） |
| `flow_return.png` | 还书入账、预约到馆分配、保留期过期/取消顺延流程 |

### 3.1 数据模型概览

- **核心实体**：`reader`（读者）、`library_card`（借阅证，1:1）、`book`（书目）、`copy`（馆藏副本，1:N）、`loan`（借阅记录，读者与图书 M:N 的联系实体）、`reservation`（预约记录，M:N 联系实体）、`fine`（罚款单）、`notification`（通知）。
- **辅助实体**：`category`、`publisher`（消除书目传递依赖）、`system_config`（业务参数）、`app_user`（登录账号）、`audit_log`（审计）。
- **规范化**：所有关系模式满足 3NF；`book.total_copies / available_count` 与 `reservation.active_*` 是有意的反规范化/约束辅助列，由触发器维护，并在论文中论证权衡。
- **完整性**：主键、外键、`CHECK`、唯一索引；`uk_loan_active_copy` 保证同一副本仅一条在借记录；`uk_reservation_active` 保证同一读者同一书目仅一条有效预约；`uk_fine_loan_type` 防止同一借阅重复生成同类型罚款。

### 3.2 并发与事务要点

- 统一锁顺序：`library_card → book → copy → loan → reservation → fine`，降低死锁概率。
- 顶层过程在事务开始前设置 `READ COMMITTED`：等待行锁后读取最新已提交数据，修复了 `REPEATABLE READ` 下“同一读者并发借两册突破上限”的隐蔽缺陷（测试 `test_concurrent_same_reader_cannot_exceed_limit` 可复现并验证修复）。
- `FOR UPDATE` 行锁保证“最后一册只有一个赢家”；`uk_loan_active_copy` 是数据库层最后防线。
- 存储过程使用 `EXIT HANDLER FOR SQLEXCEPTION` 统一 `ROLLBACK + RESIGNAL`；应用层解析 `1644` 业务错误为中文提示。
- 预约保留期采用“请求前置惰性清理 + 借阅瞬间二次校验”：过期副本先释放/顺延并提交，再拒绝借阅，避免“报错但状态未释放”。

### 3.3 安全与备份

- 会话 Cookie：`HttpOnly`、`SameSite=Lax`；登录后重新生成会话；站内 `next` 跳转白名单校验。
- 所有 POST 表单校验 CSRF Token；所有 SQL 使用 `%s` 参数绑定；Jinja2 自动转义。
- 数据库应用账号 `lib_app` 仅拥有 `SELECT / INSERT / UPDATE / EXECUTE`，无 `DELETE / DROP / ALTER`；历史借阅与罚款记录不可物理删除。
- 口令：PBKDF2-SHA256 加盐哈希（种子账号 1,000,000 次迭代），不保存明文。
- 备份：`bash scripts/backup.sh` 生成全量逻辑备份（含存储过程、触发器、事件），自动生成 SHA-256；`bash scripts/restore.sh <file>` 恢复前校验，已实测通过。
- 建议策略：每日全量 + binlog 增量，RPO ≤ 15 分钟、RTO ≤ 30 分钟；备份文件加密并保存异地副本。

---

## 4. 项目结构

```text
smart-library/
├── app/                      # 应用包
│   ├── __init__.py           # 应用工厂、蓝图注册、模板过滤器、错误页
│   ├── db.py                 # 连接、参数化查询、事务上下文、过程调用、错误翻译
│   ├── security.py           # 密码哈希、CSRF、登录态、角色装饰器、安全跳转
│   ├── repositories/         # 数据访问层（9 个模块）
│   ├── services/             # 业务逻辑层（7 个模块）
│   ├── web/                  # 表现层蓝图（auth/main/circulation/readers/admin）
│   ├── templates/            # Jinja2 模板（登录、驾驶舱、目录、流通、读者、后台、错误页）
│   └── static/               # CSS 设计系统与原生 JavaScript
├── sql/
│   ├── 01_schema.sql         # 13 张表、主外键、CHECK、索引
│   ├── 02_triggers.sql       # 7 个触发器
│   ├── 03_procedures.sql     # 10 个事务过程 + 1 个内部过程
│   ├── 04_views.sql          # 11 个视图
│   ├── 05_seed.sql           # 12 种图书 / 23 册 / 8 读者 / 9 条借阅流水演示数据
│   └── 06_roles.sql          # 最小权限应用账号与角色
├── scripts/
│   ├── init_db.py            # 一键重建数据库（支持 DELIMITER 拆分）
│   ├── backup.sh             # 全量备份 + SHA-256
│   └── restore.sh            # 校验并恢复
├── tests/                    # 41 个 pytest 用例（真实数据库）
├── docs/
│   ├── diagrams/             # ER 图、架构图、流程图（PNG + HTML 源）
│   ├── screenshots/          # 系统运行截图（真实浏览器渲染）
│   └── test_run.txt          # 完整测试执行输出
├── .github/workflows/ci.yml  # GitHub Actions：MariaDB 11.4 + 初始化 + 全量测试
├── config.py / run.py / requirements.txt / .env.example
└── README.md
```

> 交付目录（`deliverables/`，位于本仓库同级或项目根，见提交包）包含：课程设计论文 DOCX、测试报告 DOCX、AI 使用记录表 XLSX、答辩 PPTX、选题申请表、里程碑检查记录表、源代码压缩包、提交前填写说明等。

---

## 5. 团队分工（提交前替换姓名）

| 角色 | 成员 | 主要职责 |
|---|---|---|
| 项目经理 / 需求分析 / 前端 | 【姓名A】（组长） | 需求规格、进度统筹、界面与交互设计、演示 PPT、答辩组织 |
| 数据库设计师（DBA） | 【姓名B】 | E-R 模型、关系模式、范式分析、DDL/触发器/存储过程/视图、索引与安全、备份恢复 |
| 后端开发 / 测试与质量保障 | 【姓名C】 | Flask 分层架构、业务服务、测试用例、并发与安全验证、缺陷跟踪、AI 使用记录汇总 |

一人多岗说明：3 人小组按任务书 4 个建议角色合并，测试与质量保障由成员 C 主责、全体交叉评审；文档由全员共同校对。

---

## 6. 已知边界与改进方向

- 预约到期清理采用请求触发的惰性清理，未启用 MySQL Event Scheduler；生产环境可增加每分钟定时事件，降低首次访问延迟。
- 当前为单体应用与单库部署；高并发场景可引入 Redis 缓存书目检索与会话、读写分离、队列削峰。
- 罚款线上缴纳为课程演示的模拟支付；生产环境应接入校园一卡通/聚合支付，并保留支付流水与对账机制。
- 尚未实现短信/邮件通知，站内通知已落表；可通过通知适配器扩展。
- 尚未实现图书封面图片上传与全文检索（中文分词）；可扩展对象存储与 Elasticsearch/MySQL FULLTEXT。

---

## 7. 许可与学术诚信

本项目为《数据库原理》课程设计成果，仅用于教学与学习交流。项目在 AI 辅助下完成，具体使用环节、提示词要点、采纳与人工验证情况见随附《AI 使用记录表》及论文第 9 章；所有测试结论均来自真实数据库执行输出，提交前请由小组成员逐项理解、复核并补充个人体会。
