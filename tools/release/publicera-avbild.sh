#!/bin/bash
# Körs bara efter godkända prov i GitHub Actions på main.
set -euo pipefail
[[ "$GITHUB_EVENT_NAME" == push && "$GITHUB_REF" == refs/heads/main ]]
[[ "$TAG" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
kontrollera_main() {
    git fetch --quiet --no-tags origin refs/heads/main
    git merge-base --is-ancestor "$GITHUB_SHA" FETCH_HEAD
    git diff --quiet "$GITHUB_SHA" FETCH_HEAD -- app static Dockerfile .dockerignore requirements.txt LICENSE
}
kontrollera_main
test "$(docker image inspect "$IMAGE:$TAG" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$GITHUB_SHA"
test "$(docker image inspect "$IMAGE:$TAG" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "${TAG#v}"
public=$(mktemp -d)
docker --config "$public" pull "$IMAGE:latest"
current=$(docker image inspect "$IMAGE:latest" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')
python3 - "$current" "${TAG#v}" <<'PY'
import sys
old, new = (tuple(map(int, v.split("."))) for v in sys.argv[1:])
if len(old) != 3 or new <= old:
    sys.exit("Höj versionsnumret före publicering. Befintliga avbilder lämnas orörda.")
PY
echo "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
if result=$(docker buildx imagetools inspect "$IMAGE:$TAG" 2>&1); then
    # Efter en avbruten körning kan en verifierad version redan finnas.
    echo "Kontrollerar redan uppladdad version utan att skriva över den."
else
    if [[ "$result" != *"not found"* && "$result" != *"MANIFEST_UNKNOWN"* ]]; then
        echo "Registret kunde inte bekräfta att versionen är ledig." >&2
        exit 1
    fi
    kontrollera_main
    docker push "$IMAGE:$TAG"
fi
digest=$(docker buildx imagetools inspect "$IMAGE:$TAG" | awk '/^Digest:/ {print $2}')
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
docker --config "$public" pull "$IMAGE@$digest"
test "$(docker image inspect "$IMAGE@$digest" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$GITHUB_SHA"
test "$(docker image inspect "$IMAGE@$digest" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "${TAG#v}"
kontrollera_main
docker tag "$IMAGE@$digest" "$IMAGE:latest"
docker push "$IMAGE:latest"
test "$digest" = "$(docker buildx imagetools inspect "$IMAGE:latest" | awk '/^Digest:/ {print $2}')"
docker --config "$public" pull "$IMAGE:latest"
printf 'Avbild `%s@%s`\n' "$IMAGE" "$digest" >> "$GITHUB_STEP_SUMMARY"
