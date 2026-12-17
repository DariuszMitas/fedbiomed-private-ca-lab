.PHONY: help up smoke tour e6 lint test down
PY ?= python3

help:
	@echo "make up     build and start the lab (generates secrets/password on first run)"
	@echo "make smoke  full smoke run, 5-minute leaves (about 20-35 min)"
	@echo "make tour   short run: Model A mTLS, plan approval, one short training"
	@echo "make e6     what an approved plan can do on a node (run right after smoke)"
	@echo "make lint   ruff"
	@echo "make test   unit tests (port 50052 checks)"
	@echo "make down   stop the lab, keep volumes"

up:
	$(PY) scripts/host/start_lab.py

smoke:
	SMOKE_RESET=1 FEDLAB_FAST=1 $(PY) scripts/host/run_all_smoke.py

tour:
	RESET_LAB_I_MEAN_IT=1 $(PY) scripts/host/reset_lab_baseline.py
	$(PY) scripts/host/exp_e1_native_mtls.py
	$(PY) scripts/host/request_training_plan.py
	$(PY) scripts/host/approve_training_plan.py
	FEDLAB_CONTACT_RENEW=0 $(PY) scripts/host/run_short_train.py

e6:
	$(PY) scripts/host/exp_e6_plan_probe.py

lint:
	ruff check .

test:
	$(PY) -m pytest tests

down:
	docker compose -p fedlab_cu down
