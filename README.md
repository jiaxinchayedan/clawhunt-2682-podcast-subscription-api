# 节目订阅关系与订阅消息额度登记接口（S6-POD-027）

会员空间平台 · 创始人播客栏目的订阅数据与接口。**所有数据均为虚构**，不含任何真实个人或企业信息，
交付物中不出现客户名称；配置与密钥只从环境变量读取。

## 目录

| 路径 | 说明 |
| --- | --- |
| `app/models.py` | 四个模型：`podcast_columns`（栏目投影表）、`podcast_subscriptions`、`subscribe_message_quota`、`quota_events` |
| `app/services/podcast.py` | 订阅 / 取消 / 额度状态机 / 统计的业务逻辑 |
| `app/services/iam_stub.py` | S2-IAM 身份与数据范围接口桩（读 `fixtures/iam_users.json`） |
| `app/routers/mini.py` | 小程序端 4 个接口 |
| `app/routers/admin.py` | 管理端统计接口 |
| `app/deps.py` | 登录与管理端权限依赖 |
| `alembic/versions/0001_podcast_subscription_init.py` | 建表迁移（四张表） |
| `fixtures/` | 四份虚构数据：`iam_users.json`（11 账号）、`podcast_columns.json`（3 栏目）、`podcast_subscriptions.json`（18 行）、`subscribe_message_quota.json`（1 行额度 + 2 条事件） |
| `scripts/seed.py` | 灌 fixtures（幂等），打印计数 |
| `scripts/check_junit.py` | 校验 junitxml，输出 tests/failures/errors/skipped |
| `scripts/export_openapi.py` | 导出 `openapi.json` |
| `scripts/evidence_curl.ps1` | curl 冒烟脚本 |
| `tests/` | 五个文件：`conftest.py`、`test_subscriptions.py`、`test_quota.py`、`test_stats.py`、`test_seed_fixtures.py` |
| `evidence/` | 实际运行产物：`test.log`、`junit.xml`、`check_junit.txt`、`seed.txt`、`alembic_upgrade.txt`、`curl_raw.txt` |
| `pyproject.toml` / `docker-compose.yml` / `Makefile` / `.env.example` / `openapi.json` | 工程与契约文件 |

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/mini/podcast/subscriptions` | body `{column_id?, source?}`；首次 201，重复提交返回同一行且 200；`column_id` 为空表示订阅全部栏目 |
| DELETE | `/api/mini/podcast/subscriptions?column_id=` | 取消订阅（`status=cancelled` + `cancelled_at`）；无可取消订阅返回 404 |
| GET | `/api/mini/podcast/subscriptions/me` | 当前用户 active 订阅 + 各模板额度 + `remaining_remind_count`（各模板 `available_count` 之和） |
| POST | `/api/mini/podcast/subscribe-quota` | body `{template_id, result}`；`accept` 额度 +1 并写 `last_accepted_at`，`ban` 置 0 且 `needs_guide=true`，`reject` 只记录；每次都追加一条 `quota_events` |
| GET | `/api/admin/podcast/subscriptions/stats` | 各栏目 active 订阅数（以栏目投影表为左表，零订阅栏目也输出）+ `column_active_total` / `subscribe_all_active` / `total_active` |

全部接口要求已登录（未登录 401）；管理端接口还要求角色 `IAM_ADMIN_ROLE`（默认 `platform_admin`），否则 403。
未登记的 `column_id` 返回 400，未登记的 `template_id` 返回 400，`source` / `result` 非法返回 422。

## 字段与约定

- 业务表统一字段：`id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`（软删除，查询统一过滤）。
- 金额一律以「分」存整数：本单各表没有金额字段，未新增金额列。
- `available_count`：用户每同意一次 +1，发送一次 -1。发送扣减入口为 `app/services/podcast.py::consume_one`（不低于 0）；发送流程本身不在本单范围。
- `quota_events` 只追加不修改，记录 `result`、`available_count_before/after`、`needs_guide_after`，用于对账。
- 模板 ID 只从环境变量 `WX_SUBSCRIBE_TEMPLATE_IDS` 读取；未配置时 `/subscribe-quota` 返回 500。
- 统计按 `org_id` 隔离（管理端只看本组织）。

### column_id 为空的唯一约束

订单要求「同一用户同一 column_id 唯一」，而 PostgreSQL 与 SQLite 都把 NULL 视为互不相同，
`(user_id, column_id)` 在 `column_id` 为空时无法保证唯一。做法：

- 增加 `column_key` 列：`column_id` 有值时取 `column_id`，否则取哨兵 `__ALL__`；
- 主唯一约束 `uq_podcast_sub_user_column_key` 建在 `(org_id, user_id, column_key)` 上，跨库行为一致；
- 同时保留 `uq_podcast_sub_user_column_id`（`(org_id, user_id, column_id)`）以便按订单字段名核对，它只对 `column_id` 非空的行生效。

唯一约束不区分是否软删除，因此取消订阅或软删除后重新订阅都**复用同一行**并清空 `cancelled_at` / `deleted_at`，不会新建行。

## 桩与对接点

| 依赖 | 本单做法 | 对接点 |
| --- | --- | --- |
| S2-IAM（身份、角色与数据范围） | `app/services/iam_stub.py`：按 `X-User-Id` 查 `fixtures/iam_users.json`（11 个虚构账号），返回 `user_id/org_id/site_id/roles`；**不校验令牌签名，不能用于生产** | 把 `authenticate()` 换成真实 IAM 的令牌校验与数据范围解析，保持 `UserContext` 字段不变 |
| 栏目目录（栏目内容管理工单） | `podcast_columns` 投影表，由 `fixtures/podcast_columns.json` 投影 3 行，用于校验 `column_id` 与输出零订阅栏目 | 栏目管理工单落库后，把投影表的写入换成同步/订阅其变更；`column_id` 仍是字符串关联，不建外键 |
| 微信一次性订阅消息 | 只登记小程序端上报的 `result`，不校验微信回调、不下发消息、不申请模板 | 发送工单调用 `consume_one()` 扣减额度 |
| Redis | 本单不需要缓存或队列，未引入 | 如后续需要限流/队列，另行接入 |

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy 连接串；生产形如 `postgresql+psycopg://user:pass@host:5432/podcast`，本地默认 `sqlite:///./podcast.db` |
| `WX_SUBSCRIBE_TEMPLATE_IDS` | 允许登记的微信订阅消息模板 ID，逗号分隔 |
| `IAM_ADMIN_ROLE` | 管理端角色名，默认 `platform_admin` |
| `IAM_FIXTURE_PATH` | 身份桩数据文件，默认 `fixtures/iam_users.json` |

## 运行

```bash
cp .env.example .env            # 按环境填写，.env 已被 .gitignore 忽略
pip install -e ".[dev,postgres]"

# 方式一：docker-compose 起 PostgreSQL 16
docker compose up -d
export DATABASE_URL="postgresql+psycopg://podcast:podcast_dev@127.0.0.1:5432/podcast"

# 方式二：不装 docker，直接用 SQLite 文件库
export DATABASE_URL="sqlite:///./podcast.db"

alembic upgrade head             # make dev
python scripts/seed.py           # make seed
uvicorn app.main:app --host 127.0.0.1 --port 8099
```

Makefile 目标：`dev` / `migrate` / `seed` / `test` / `junit` / `openapi` / `run` / `evidence`。

## 测试

```bash
python -m pytest -q
python -m pytest -v --junitxml=evidence/junit.xml
python scripts/check_junit.py evidence/junit.xml
```

测试默认用 SQLite 内存库（`sqlite://` + `create_all`），不依赖 PostgreSQL 服务；冻结时间用 `monkeypatch` 替换
`app.services.podcast.now_utc`。同一套代码在 `DATABASE_URL` 指向 PostgreSQL 时直接可用（模型与迁移只用通用类型）。

## 证据与限制

### 已产出的证据（均为实际运行产物，见 `evidence/`）

| 合同证据 | 状态 | 产物 |
| --- | --- | --- |
| 前置 dev + seed 输出 `subscriptions=18 quota_rows=1` | 已产出（等价命令，见下方限制 2） | `evidence/alembic_upgrade.txt`、`evidence/seed.txt`：`columns=3 subscriptions=18 quota_rows=1 quota_events=2` |
| 重复 POST 201→200 且 id 相同 | 已产出 | `evidence/curl_raw.txt`（首次 `HTTP 201`，重复 `HTTP 200`，id 同为 `f50c52d4-…`）；另有 `tests/test_subscriptions.py` |
| 三次 accept 后 `available_count=3`，ban 后 0 | 已产出 | `evidence/curl_raw.txt`（1→2→3，ban 后 `available_count=0`、`needs_guide=true`）；另有 `tests/test_quota.py` |
| 统计：18 行 = orgA 14（8 column active + 4 NULL + 1 cancelled + 1 软删）+ orgB 4（2 column active + 2 cancelled）；`active_count=[5,3,0]`、`column_active_total=8`、`subscribe_all_active=4` | 已产出 | `evidence/curl_raw.txt` 的 `GET admin stats`；组成断言在 `tests/test_seed_fixtures.py::test_seed_counts_and_composition` |
| `pytest --junitxml` + `check_junit` 输出 `tests>0 failures=0 errors=0 skipped=0` | 已产出 | `evidence/junit.xml`、`evidence/test.log`、`evidence/check_junit.txt`：`tests=33 failures=0 errors=0 skipped=0` |

### 远程 PostgreSQL 16 补跑证据（2026-12-13，日志在 `evidence-server/`）

| 证据 | 结果 |
| --- | --- |
| `pg2682_alembic.log` | `alembic upgrade head` exit=0（`Context impl PostgresqlImpl`）；`psql \dt` exit=0，5 张表 |
| `pg2682_seed.log` | `python scripts/seed.py` exit=0：`columns=3 subscriptions=18 quota_rows=1 quota_events=2` |
| `pg2682_uvicorn_curl.log` | 真实 uvicorn（端口 8104，库 `clawhunt_2682`，模板 ID 已登记）+ curl：未登录 401；首订 201、重复 200 同 id；统计 200；取消 200 `status=cancelled`；curl 全部 exit=0 |
| `pg2682_quota_ban.log` | 三次 accept → 1/2/3（remaining=3），ban → 200 `available_count=0`、`needs_guide=true`；未登记模板 400 |
| `pg2682_pg_proof.log` | `version()` = PostgreSQL 16.16、`current_database()` = `clawhunt_2682`、行数 3/19/2/6、quota_events accept 0→1→2→3、ban 3→0 |
| `pg2682_pytest_status.log` | `pytest -q` 33 passed，exit=0 —— **仅 SQLite**（见下方限制 1） |

### 限制（未产出或未验证的部分）

1. **pytest 套件未在 PostgreSQL 16 上运行**。`tests/conftest.py` 写死了 `os.environ["DATABASE_URL"] = "sqlite://"`，
   所以 `pytest` 永远用 SQLite 内存库；迁移、seed 与真实 HTTP 接口已在 PG16 上实跑（见上一节），但测试套件本身没有。
   要让 pytest 连 PG 需要改 conftest，本交付未改。旧的 `evidence-server/pg_2682.log` 里 pytest 那一段同样是 SQLite。
   `docker-compose.yml`（pg16）仍未在本机实跑。
2. **`make` 未安装**，Makefile 的目标本身没有实跑；`make dev` / `make seed` 的等价命令（`alembic upgrade head`、`python scripts/seed.py`）已实跑并留证。
   复现：安装 GNU make 后在仓库根目录执行 `make dev && make seed && make junit`。
3. **`jq` 未安装**，因此 `evidence/curl_raw.txt` 保留的是 curl 原始 JSON，没有 `| jq` 的输出。装 jq 后可用下列等价命令复现：
   ```bash
   curl -s -X POST localhost:8099/api/mini/podcast/subscriptions -H 'X-User-Id: u_a01' \
     -H 'Content-Type: application/json' -d '{"column_id":"col_ops"}' | jq '{id,status}'
   curl -s localhost:8099/api/admin/podcast/subscriptions/stats -H 'X-User-Id: admin_a01' \
     | jq '{active:[.columns[].active_count], column_active_total, subscribe_all_active}'
   ```
4. **`docker-compose.yml`（pg16）未实跑**，仅按 PostgreSQL 16 官方镜像编写。
5. **`openapi.json` 由 `scripts/export_openapi.py` 从运行中的 app 导出**（`evidence/openapi_export.txt`），未做第三方校验器验证。
6. 身份与栏目目录是桩（见上表），微信订阅消息的真实授权结果由小程序端上报，本单不校验微信回调。
7. 本环境没有 Redis；本单不需要缓存/队列，因此没有引入内存实现。

## 不在本单范围

微信一次性订阅消息的实际下发与消息模板申请、小程序端页面与样式、栏目内容管理后台、生产部署与监控告警、
按用户画像的推送策略与发送频控。
