#!/usr/bin/env bash
set -euo pipefail

[[ "$GITHUB_REF" == refs/heads/main && "$GITHUB_REPOSITORY" == Nikolay-Sergeev/plants ]]
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]
image="ghcr.io/${GITHUB_REPOSITORY,,}"
# Create the shared lock on first use after reboot. Never replace its inode.
lock=/tmp/double-tt-verification.lock
if [[ ! -e "$lock" ]]; then
  (umask 000; set -C; : > "$lock") || test -f "$lock"
fi
[[ -f "$lock" && ! -L "$lock" ]]
exec 9<"$lock"
flock -w 1800 9
docker build --pull --platform linux/amd64 \
  --label "org.opencontainers.image.source=$GITHUB_SERVER_URL/$GITHUB_REPOSITORY" \
  --label "org.opencontainers.image.version=$VERSION" \
  --label "org.opencontainers.image.revision=$GITHUB_SHA" \
  --tag "$image:$GITHUB_SHA" .
docker run --rm --network none -e PLANTS_DATA_DIR=/tmp/check "$image:$GITHUB_SHA" \
  python -c 'import sys; from app.main import app; assert app.version == sys.argv[1]' "$VERSION"
DOCKER_CONFIG=$(mktemp -d "$RUNNER_TEMP/plants-docker.XXXXXXXX")
export DOCKER_CONFIG
trap 'rm -f -- "$DOCKER_CONFIG/config.json"; rmdir "$DOCKER_CONFIG" || true' EXIT
printf '%s' "$GH_TOKEN" | docker login ghcr.io --username "$GITHUB_ACTOR" --password-stdin
docker push "$image:$GITHUB_SHA"
for tag in "v$VERSION" latest; do
  docker tag "$image:$GITHUB_SHA" "$image:$tag"
  docker push "$image:$tag"
done
