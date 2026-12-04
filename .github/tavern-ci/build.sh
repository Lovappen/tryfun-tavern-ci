#!/usr/bin/env bash
set -euo pipefail

test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
umask 077
work=$(mktemp -d "$RUNNER_TEMP/tavern-synthetic.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/output"
printf 'Synthetic bundle for %s\n' "$GITHUB_SHA" > "$work/output/synthetic.txt"
tar --sort=name -czf "$work/bundle.tar.gz" -C "$work/output" .
digest=$(sha256sum "$work/bundle.tar.gz" | cut -d ' ' -f 1)
jq -n --arg source_sha "$GITHUB_SHA" --arg bundle_sha256 "$digest" \
  '{source_sha: $source_sha, target: "smoke", bundle_sha256: $bundle_sha256}' > "$work/build.json"

jq -e --arg sha "$GITHUB_SHA" --arg digest "$digest" \
  '.source_sha == $sha and .target == "smoke" and .bundle_sha256 == $digest' "$work/build.json" >/dev/null
tar -tzf "$work/bundle.tar.gz" > "$work/inventory"
tar -xOzf "$work/bundle.tar.gz" ./synthetic.txt > "$work/extracted"
cmp -s "$work/inventory" <(printf './\n./synthetic.txt\n')
cmp -s "$work/extracted" <(printf 'Synthetic bundle for %s\n' "$GITHUB_SHA")
