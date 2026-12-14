#!/usr/bin/env bash
# Run from the Mac as the repository administrator. No tokens on disk or in argv.
set -euo pipefail
cd "$(dirname "$0")/.."
server=nikolai@192.168.1.201
repo=Nikolay-Sergeev/plants
[[ $(gh api "repos/$repo/actions/runners" --jq .total_count) == 0 ]] || {
  echo "Plants already has registered runners. Check the existing services first." >&2
  exit 1
}
dir=$(ssh "$server" 'set -e; test "$(hostname)" = nikolai-server; mktemp -d /tmp/plants-setup.XXXXXXXX')
[[ "$dir" =~ ^/tmp/plants-setup\.[a-zA-Z0-9]+$ ]]
cleanup() {
  ssh "$server" "rm -f -- '$dir/token' '$dir/install.sh'; rmdir '$dir'" || true
}
trap cleanup EXIT
scp -q scripts/install-local-runners.sh "$server:$dir/install.sh"
ssh "$server" "mkfifo -m 600 '$dir/token'"
gh api --method POST "repos/$repo/actions/runners/registration-token" --jq .token |
  ssh "$server" "timeout 300 bash -c 'cat > $dir/token'" &
sender=$!
ssh -tt "$server" "sudo bash '$dir/install.sh' < '$dir/token'"
wait "$sender"
