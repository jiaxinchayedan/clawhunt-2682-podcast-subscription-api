# 交付说明：节目订阅关系与订阅消息额度登记接口

## 做了什么

按订单范围交付订阅数据与接口：两张业务表（`podcast_subscriptions`、`subscribe_message_quota`）及配套的栏目投影表、额度事件流水表，含模型与 Alembic 迁移；小程序端订阅、取消、我的订阅与额度登记接口；管理端各栏目订阅统计接口；接口测试与 README。所有数据均为虚构测试数据，不含客户名称与真实个人信息；代码以 GitHub 公开仓库交付，附 README（运行与测试方法）与测试结果，便于验收。

- 模型与迁移：`repo/app/models.py:48`（栏目投影）、`repo/app/models.py:67`（订阅）、`repo/app/models.py:101`（额度）、`repo/app/models.py:131`（额度事件）；迁移 `repo/alembic/versions/0001_podcast_subscription_init.py`，业务表统一带 id(UUID)/org_id/site_id/created_at/created_by/updated_at/updated_by/deleted_at。
- 小程序端接口（`repo/app/routers/mini.py`）：POST `/api/mini/podcast/subscriptions`（:55）、DELETE（:70）、GET `/subscriptions/me`（:79）、POST `/subscribe-quota`（:93）。
- 管理端接口（`repo/app/routers/admin.py:16`）：GET `/api/admin/podcast/subscriptions/stats`。
- 业务逻辑集中在 `repo/app/services/podcast.py`：订阅（:58）、额度状态机（:156）、发送侧扣减入口（:197）。
- 配套：`repo/fixtures/` 四份虚构数据、`repo/scripts/seed.py`、`repo/tests/`、`repo/README.md`、`repo/openapi.json`、`repo/docker-compose.yml`、`repo/Makefile`、`repo/.env.example`。

## 逐条验收对照

1) 重复订阅同一栏目只保留一条 active 记录（有测试）
   - 怎么满足：订阅前按 (org_id, user_id, column_key) 查唯一行，已 active 则原样返回、不新增行；cancelled 或软删的行复用同一行恢复，不新建行；库约束 `uq_podcast_sub_user_column_key` 兜底。
   - 证据：`repo/tests/test_subscriptions.py::test_repeat_subscribe_same_column_keeps_one_active`（:23）、`test_subscribe_all_columns_null_column_id`（:59）、`test_db_unique_constraint_blocks_duplicate`（:80）、`test_soft_deleted_rows_are_ignored`（:172）；真实 HTTP 实跑 `evidence-server/pg2682_uvicorn_curl.log`：u_a06 订阅 col_ops 首次 HTTP 201、重复 HTTP 200，两次返回同一 id `5988de51-06ad-43be-bb46-1f4beeab9a8b`。

2) 连续提交 3 次 accept 后剩余次数为 3，再提交 ban 后为 0（有测试）
   - 怎么满足：accept 对 available_count 加 1 并写 last_accepted_at；ban 置 0 并标记需要引导；reject 只记录不改额度；每次提交追加一条额度事件。
   - 证据：`repo/tests/test_quota.py::test_three_accepts_then_ban`（:22）、`test_every_submit_appends_quota_event`（:45）、`test_reject_only_records_without_changing_quota`（:63）；真实 HTTP 实跑 `evidence-server/pg2682_quota_ban.log`：u_a07 三次 accept 均 HTTP 200，available_count 依次 1、2、3，`/subscriptions/me` 返回 remaining_remind_count=3；ban 返回 HTTP 200、available_count=0、needs_guide=true、remaining_remind_count=0。库内流水见 `evidence-server/pg2682_pg_proof.log`：accept 0→1、1→2、2→3，ban 3→0。

3) 统计接口返回的各栏目订阅数与测试数据一致（有测试）
   - 怎么满足：以栏目投影表为左表，只计 status='active' 且 deleted_at IS NULL 的行，按 org_id 隔离，零订阅栏目也输出 0。
   - 证据：`repo/tests/test_stats.py::test_stats_match_seed_fixture`（:9，基线 [5,3,0]、column_active_total=8、subscribe_all_active=4、total_active=12）、`test_stats_excludes_cancelled_and_soft_deleted`（:25）、`test_stats_reflects_new_subscription`（:38）；seed 组成断言 `repo/tests/test_seed_fixtures.py::test_seed_counts_and_composition`（:26）；真实 HTTP 实跑 `evidence-server/pg2682_uvicorn_curl.log` stats 段：HTTP 200，active_count [5,3,1]、column_active_total=9、subscribe_all_active=4、total_active=13（比基线多 1，因同一流程中 u_a06 新订了 col_ops）。

4) 仅已登录用户可调用
   - 怎么满足：`repo/app/deps.py:10` 的 `get_current_user` 对缺身份头或查不到账号返回 401；`require_admin`（:19）对非管理员返回 403。
   - 证据：`repo/tests/test_subscriptions.py::test_requires_login`（:148）、`test_unknown_user_is_rejected_by_iam_stub`（:156）、`repo/tests/test_quota.py::test_quota_requires_login`（:111）、`repo/tests/test_stats.py::test_stats_requires_login`（:55）与 `test_stats_requires_admin`（:50）；实跑 `pg2682_uvicorn_curl.log` 首段：不带身份头访问 `/subscriptions/me` 得 HTTP 401。

5) 模板 ID 从环境变量读取
   - 怎么满足：`repo/app/config.py:22` 只从 `WX_SUBSCRIBE_TEMPLATE_IDS` 解析白名单，代码内无硬编码模板串；白名单外的 template_id 返回 400。
   - 证据：`repo/tests/test_quota.py::test_unknown_template_rejected`（:101）、`test_quota_is_per_template`（:90）、`repo/.env.example`；实跑 `pg2682_quota_ban.log` 末段：未登记的 `tpl_not_registered` 返回 HTTP 400。

6) 幂等与取消语义
   - 怎么满足：首次订阅 201、重复 200 且返回同一 id，重复提交不改 subscribed_at 与 source；取消后重订复用同一行。
   - 证据：`repo/tests/test_subscriptions.py::test_repeat_subscribe_is_idempotent_keeps_original_time`（:35）、`test_cancel_then_resubscribe_reuses_row`（:104）；实跑 `pg2682_uvicorn_curl.log`：DELETE col_ops 返回 HTTP 200、status=cancelled，随后 `/subscriptions/me` 中该订阅已不在列表。

7) 额度发送扣减入口
   - 怎么满足：`repo/app/services/podcast.py:197` 的 `consume_one` 每次减 1 且不低于 0，供发送侧调用。
   - 证据：`repo/tests/test_quota.py::test_consume_one_decrements_and_floors_at_zero`（:119）。

## 运行与验证

```bash
cp .env.example .env
pip install -e ".[dev,postgres]"
docker compose up -d                       # PostgreSQL 16
export DATABASE_URL="postgresql+psycopg://<user>:***@127.0.0.1:55432/clawhunt_2682"
alembic upgrade head
python scripts/seed.py                     # columns=3 subscriptions=18 quota_rows=1 quota_events=2
uvicorn app.main:app --host 127.0.0.1 --port 8104
python -m pytest -q
```

本次实跑环境变量：`DATABASE_URL` 指向本单 PostgreSQL 16 库 clawhunt_2682、`WX_SUBSCRIBE_TEMPLATE_IDS=tpl_podcast_update,tpl_podcast_live`、`IAM_ADMIN_ROLE=platform_admin`，uvicorn 监听 8104。关键结果：

- 迁移：`evidence-server/pg2682_alembic.log` — `alembic upgrade head` 退出码 0、`Context impl PostgresqlImpl`、`alembic current` = `0001_podcast_sub_init (head)`；`psql \dt` 列出 alembic_version 与四张业务表。
- seed：`evidence-server/pg2682_seed.log` — `columns=3 subscriptions=18 quota_rows=1 quota_events=2`，退出码 0，库内行数一致。
- 真实 HTTP：`evidence-server/pg2682_uvicorn_curl.log` — 未登录 401；订阅 201 / 重复 200；`/subscriptions/me` 200；stats 200（[5,3,1]、9/4/13）；DELETE 200。
- 额度与封禁：`evidence-server/pg2682_quota_ban.log` — 三次 accept 后 3，ban 后 0 且 needs_guide=true；未登记模板 400。
- 库内核对：`evidence-server/pg2682_pg_proof.log` — PostgreSQL 16.16、当前库 clawhunt_2682、额度事件流水四条、u_a06 col_ops 为 cancelled。
- 本地测试：`evidence-server/pg2682_pytest_status.log` — `pytest -q` 33 passed，PYTEST_EXIT=0。

## 已知限制

1. 身份与栏目目录目前是接口桩（`repo/app/services/iam_stub.py` 读 `fixtures/iam_users.json`），生产接入时按 README 写明的对接点替换为 S2-IAM。
2. 微信订阅消息的实际下发与模板申请、小程序页面、栏目内容管理后台不在本单范围。
3. 交付仓库地址在本单交付资产（github_repo）中，本地 `repo/` 副本未配置 git remote，正文不重复写链接。

## 回滚方式

本单迁移为初始迁移（`down_revision = None`），回滚即 `alembic downgrade base`，会依次删除 `quota_events`、`subscribe_message_quota`、`podcast_subscriptions`、`podcast_columns` 四张表及其索引，库内数据一并丢失，回滚前需自行备份。服务侧无状态，回滚只需停掉本服务并切回上一版本代码；由于是首个迁移，不存在需要保留的旧表结构。
