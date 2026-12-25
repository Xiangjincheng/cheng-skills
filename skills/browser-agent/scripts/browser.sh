#!/usr/bin/env bash
set -euo pipefail
umask 077
skill=$(cd "$(dirname "$0")/.." && pwd)
base=${BROWSER_AGENT_HOME:-"$HOME/.local/share/cheng-browser-agent"}
[[ $base = /* && $base != / && $base != "$HOME" && $base != "$skill"* && ! -L $base ]] || { echo 'Use a dedicated absolute private data directory' >&2; exit 2; }
mkdir -p "$base"
[[ -O $base && $(stat -c %a "$base") = 700 ]] || { echo 'Data directory must be owned by this user with mode 700' >&2; exit 2; }
[[ $(node -p 'Number(process.versions.node.split(".")[0])>=22') = true ]] || { echo 'Node.js 22+ required' >&2; exit 2; }
version=$(sha256sum "$skill/package-lock.json" | cut -c1-16)
export BA_RUNTIME="$base/tools/$version" BROWSER_AGENT_HOME="$base"
if [[ ${1:-} == setup ]]; then
  (
    flock -w 120 9
    if [[ ! -x $BA_RUNTIME/node_modules/.bin/playwright-cli ]]; then
      mkdir -p "$base/tools"
      tmp=$(mktemp -d "$base/tools/.install.XXXXXXXX")
      cp "$skill"/package{,-lock}.json "$tmp/"
      npm ci --prefix "$tmp" --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
      mv -T "$tmp" "$BA_RUNTIME"
    fi
    "$BA_RUNTIME/node_modules/.bin/playwright-cli" --version
    google-chrome --version
  ) 9>"$base/install.lock"
  exit
fi
[[ -x $BA_RUNTIME/node_modules/.bin/playwright-cli ]] || { echo 'Run browser.sh setup first' >&2; exit 2; }
# Close the lock descriptor in child processes, including the long-lived Playwright daemon.
exec flock -w 30 -o "$base/action.lock" node "$skill/scripts/driver.mjs" "$@"
