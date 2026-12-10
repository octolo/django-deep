#!/bin/sh
# Start the disposable Oracle container, run the Oracle contract, then remove
# only that Compose project. A failure still removes the container.
set -eu

cd "$(dirname "$0")/.."

if [ -z "${ORACLE_PASSWORD:-}" ]; then
  echo "Set ORACLE_PASSWORD to a disposable password. Do not commit it." >&2
  exit 1
fi

if [ -n "${PYTHON:-}" ]; then
  py="$PYTHON"
elif [ -x .venv/bin/python ]; then
  py=".venv/bin/python"
else
  py="python"
fi

compose() {
  docker compose -p django-deep-oracle -f docker-compose.oracle.yml "$@"
}

cleanup() {
  compose down --remove-orphans
}
trap cleanup EXIT

compose up --detach --wait --wait-timeout 360

export DJANGO_DEEP_DATABASE=oracle
export ORACLE_HOST="${ORACLE_HOST:-127.0.0.1}"
export ORACLE_PORT="${ORACLE_PORT:-1521}"
export ORACLE_SERVICE="${ORACLE_SERVICE:-FREEPDB1}"

"$py" manage.py check --settings=tests.settings_oracle --database default
"$py" -m pytest --ds=tests.settings_oracle tests/test_oracle_contract.py -q --tb=short
