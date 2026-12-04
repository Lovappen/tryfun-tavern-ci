#!/usr/bin/env bash
set -euo pipefail

test "$1" = smoke
test -z "${SOURCE_READ_TOKEN:-}"
test -z "${MAVEN_SETTINGS_FILE:-}"
printf 'Synthetic bundle for %s\n' "$GITHUB_SHA" > "$2/synthetic.txt"
