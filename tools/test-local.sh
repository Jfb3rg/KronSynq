#!/bin/bash
# Fristående test av den senaste lokala committen eller det som förberetts med git add.
set -euo pipefail
umask 077
cd "$(git rev-parse --show-toplevel)"
tree=HEAD
if [[ "${1-}" == --staged ]]; then
    tree=$(git write-tree)
    shift
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT TERM HUP
git archive "$tree" | tar -xf - -C "$work"
cd "$work"
export DATA_DIR="$work/data" BACKUP_DIR="$work/data/backups" HOST=127.0.0.1
unset SCREENSHOT_DIR
python3 -m tools.make_test_xlsx
python3 -m unittest "${@:-discover}"
