#!/bin/bash
# Körs med skrivrätt till GitHub först när den publika avbilden har godkänts.
set -euo pipefail
[[ "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_EVENT_NAME" == push || "$GITHUB_EVENT_NAME" == workflow_dispatch ]]
[[ "$TAG" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]

digest=$(docker buildx imagetools inspect "$IMAGE:$TAG" | awk '/^Digest:/ {print $2}')
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
test "$(docker buildx imagetools inspect "$IMAGE:latest" | awk '/^Digest:/ {print $2}')" = "$digest"
docker pull "$IMAGE@$digest"
test "$(docker image inspect "$IMAGE@$digest" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "${TAG#v}"
revision=$(docker image inspect "$IMAGE@$digest" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
if [[ "$GITHUB_EVENT_NAME" == push ]]; then
    test "$revision" = "$GITHUB_SHA"
else
    # Efter en avbruten körning kan main ha fått rena dokumentationsändringar.
    git merge-base --is-ancestor "$revision" "$GITHUB_SHA"
    git diff --quiet "$revision" "$GITHUB_SHA" -- app static Dockerfile .dockerignore requirements.txt LICENSE
fi

# Hämta bilagor och text från exakt den revision som användes för avbilden.
files=(unraid/kronsynq.xml static/kronsynq.png LICENSE)
folder=$(mktemp -d "$RUNNER_TEMP/utgava.XXXXXXXX")
git archive "$revision" -- tools/release/versionsinformation.md "${files[@]}" | tar -xf - -C "$folder"
notes="$folder/utgava.md"
script="$PWD/tools/release/versionsinformation.sh"
(cd "$folder" && bash "$script" "$TAG") > "$notes"
printf '\nAvbild `%s@%s`\n' "$IMAGE" "$digest" | tee -a "$GITHUB_STEP_SUMMARY" "$notes"
for file in "${files[@]}"; do test -s "$folder/$file"; done

repo="repos/$GITHUB_REPOSITORY"
if git show-ref --verify --quiet "refs/tags/$TAG"; then
    test "$(git rev-parse "refs/tags/$TAG^{commit}")" = "$revision"
    # En befintlig utgåva får aldrig skrivas över. Tillåt enbart en saknad utgåva.
    if result=$(gh api "$repo/releases/tags/$TAG" --jq '.html_url' 2>&1); then
        echo "Utgåvan finns redan och lämnas orörd. $result"
        exit 0
    elif [[ "$result" != *"HTTP 404"* ]]; then
        echo "$result" >&2
        exit 1
    fi
else
    gh api --method POST "$repo/git/refs" -f ref="refs/tags/$TAG" -f sha="$revision" --silent
fi
test "$(gh api "$repo/commits/$TAG" --jq .sha)" = "$revision"
cd "$folder"
GH_REPO="$GITHUB_REPOSITORY" gh release create "$TAG" --verify-tag --title "KronSynq $TAG" --notes-file "$notes" "${files[@]}"
