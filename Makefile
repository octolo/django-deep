PYTHON ?= python

.PHONY: audit oracle-test oracle-down
audit:
	"$(PYTHON)" scripts/audit.py

oracle-test:
	scripts/oracle-test.sh

oracle-down:
	docker compose -p django-deep-oracle -f docker-compose.oracle.yml down --remove-orphans
