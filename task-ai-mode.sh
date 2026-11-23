#!/bin/bash
set -euo pipefail
umask 077
case "${1:-}" in
    test) evaluation=disabled ;;
    yandex) evaluation=yandex ;;
    *) printf 'Usage: %s {test|yandex}\n' "$0" >&2; exit 2 ;;
esac
cd -- "$(dirname -- "$0")"
exec 9>.deploy.lock
flock -n 9
env_file=shared/.env
candidate=$(mktemp shared/.env.task-mode.XXXXXX)
backup=$(mktemp shared/.env.task-mode-rollback.XXXXXX)
rollback=0
finish() {
    status=$?
    trap - EXIT
    if [ "$rollback" -eq 1 ]; then
        if cp -p "$backup" "$candidate" && mv -T "$candidate" "$env_file" &&
            ./compose.sh up -d --no-deps --no-build --wait --wait-timeout 40 web; then
            printf 'Previous task mode restored.\n'
        else
            printf 'Could not restore the previous task mode.\n' >&2
        fi
    fi
    rm -f -- "$candidate" "$backup"
    exit "$status"
}
trap finish EXIT
cp -p "$env_file" "$backup"
cp -p "$env_file" "$candidate"
python3 - "$candidate" "$evaluation" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
evaluation = sys.argv[2]
source = path.read_text(encoding="utf-8")
if evaluation == "yandex":
    for key in ("YANDEX_API_KEY", "YANDEX_FOLDER_ID"):
        if not re.search(r"^" + key + r"=[A-Za-z0-9_-]+$", source, re.M):
            raise SystemExit(f"Missing {key} in the production environment.")
source = re.sub(r"^(TASK_CREATION_MODE|TASK_EVALUATION_MODE)=[^\n]*(?:\n|$)", "", source, flags=re.M)
suffix = "" if not source or source.endswith("\n") else "\n"
source += suffix + f"TASK_CREATION_MODE=direct\nTASK_EVALUATION_MODE={evaluation}\n"
path.write_text(source, encoding="utf-8")
PY
docker compose -p game-industry --env-file "$candidate" -f compose.production.yml --profile moodle config --quiet
rollback=1
mv -T "$candidate" "$env_file"
./compose.sh up -d --no-deps --no-build --wait --wait-timeout 40 web
docker exec game-industry-web-1 python -c 'import os,sys; assert os.environ["TASK_CREATION_MODE"] == "direct"; assert os.environ["TASK_EVALUATION_MODE"] == sys.argv[1]' "$evaluation"
rollback=0
printf 'Task mode: %s\n' "$1"
