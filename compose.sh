#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
exec docker compose -p game-industry --env-file shared/.env -f compose.production.yml --profile moodle "$@"
