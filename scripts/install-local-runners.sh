#!/usr/bin/env bash
set -euo pipefail

# Run as root on nikolai-server. Pass a temporary registration token on stdin.
[[ "$(id -u)" == 0 ]] || { echo 'Run as root on the local server.' >&2; exit 1; }
[[ "$(hostname)" == nikolai-server && "$(uname -m)" == x86_64 ]] || exit 1
IFS= read -r ACTIONS_RUNNER_INPUT_TOKEN
[[ -n "$ACTIONS_RUNNER_INPUT_TOKEN" ]]
trap 'unset ACTIONS_RUNNER_INPUT_TOKEN; rm -f -- "${archive:-}"' EXIT

runner_version=2.338.2
runner_checksum=baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40
repository=https://github.com/Nikolay-Sergeev/plants

# Refuse existing installations rather than replacing runner registrations.
for kind in docker lightweight; do
  directory="/srv/runners/plants-$kind"
  if id "github-plants-$kind" >/dev/null 2>&1; then
    echo "Existing Plants account, refusing to replace it." >&2
    exit 1
  fi
  [[ ! -e "$directory" && ! -L "$directory" ]] || { echo "Already exists: $directory" >&2; exit 1; }
done
getent group docker >/dev/null
archive="$(mktemp /var/tmp/plants-runner.XXXXXX.tar.gz)"
curl --fail --location --retry 3 \
  "https://github.com/actions/runner/releases/download/v$runner_version/actions-runner-linux-x64-$runner_version.tar.gz" \
  --output "$archive"
printf '%s  %s\n' "$runner_checksum" "$archive" | sha256sum --check --status

for kind in docker lightweight; do
  directory="/srv/runners/plants-$kind"
  account="github-plants-$kind"
  name="nikolai-server-plants-$kind"
  if ! id "$account" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "$directory" --shell /usr/sbin/nologin "$account"
  fi
  [[ "$(getent passwd "$account" | cut -d: -f6)" == "$directory" ]]
  if [[ "$kind" == docker ]]; then
    usermod --append --groups docker "$account"
  elif id -nG "$account" | tr ' ' '\n' | grep -Fx docker >/dev/null; then
    echo 'The lightweight account must not have Docker access.' >&2
    exit 1
  fi
  install -d -m 0750 -o "$account" -g "$account" "$directory"
  tar --extract --gzip --no-same-owner --file "$archive" --directory "$directory"
  chown -R "$account:$account" "$directory"
  chmod 0750 "$directory"
  (
    cd "$directory"
    ACTIONS_RUNNER_INPUT_TOKEN="$ACTIONS_RUNNER_INPUT_TOKEN" runuser -u "$account" -- ./config.sh --unattended \
      --url "$repository" --name "$name" --work _work --labels "home-server,$kind"
    unset ACTIONS_RUNNER_INPUT_TOKEN
    ./svc.sh install "$account"
    service="$(cat .service)"
    install -d -m 0755 "/etc/systemd/system/$service.d"
    if [[ "$kind" == lightweight ]]; then
      memory_high=1G
      memory_max=2G
    else
      memory_high=3G
      memory_max=4G
    fi
    cat > "/etc/systemd/system/$service.d/resources.conf" <<UNIT
[Service]
CPUWeight=100
MemoryHigh=$memory_high
MemoryMax=$memory_max
MemorySwapMax=0
Restart=always
RestartSec=5
UNIT
    systemctl daemon-reload
    systemctl enable --now "$service"
    systemctl is-active "$service"
    systemctl is-enabled "$service"
    systemctl show "$service" --property=User,MemoryHigh,MemoryMax,MemorySwapMax,CPUWeight
  )
done
