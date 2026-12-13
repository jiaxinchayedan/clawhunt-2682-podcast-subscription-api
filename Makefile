# 本机若未安装 make，可直接执行每条目标下的命令（见 README「证据与限制」）。
PY ?= python
DATABASE_URL ?= sqlite:///./podcast.db
export DATABASE_URL

.PHONY: dev migrate seed test junit openapi run evidence

dev:            ## 建表（alembic upgrade head）并导出 openapi.json
	alembic upgrade head
	$(PY) scripts/export_openapi.py

migrate:        ## 仅执行迁移
	alembic upgrade head

seed:           ## 灌入 fixtures/（幂等）
	$(PY) scripts/seed.py

test:           ## pytest（SQLite 内存库）
	$(PY) -m pytest

junit:          ## pytest + 校验 junitxml
	$(PY) -m pytest --junitxml=evidence/junit.xml | tee evidence/test.log
	$(PY) scripts/check_junit.py evidence/junit.xml

openapi:
	$(PY) scripts/export_openapi.py

run:            ## 启动服务（默认 8099 端口）
	uvicorn app.main:app --host 127.0.0.1 --port 8099

evidence:       ## 需要服务已启动（make run）
	powershell -File scripts/evidence_curl.ps1
