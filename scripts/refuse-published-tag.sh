#!/usr/bin/env bash
# Refuse to go on when a version tag already exists on Docker Hub. publish-images.yml runs this in its `publish` job
# before anything is built or pushed, because a published version must never change:
#
#   IMAGE=docker.io/hybridcloudworks/img-cc-appliance-app bash scripts/refuse-published-tag.sh "${IMAGE}:v<version>"
#
# Why it exists: every build of the image applies Debian's security upgrade, so a second build of the same commit is
# a different image with a different digest. Without this check, "Re-run failed jobs" on a tag whose image was already
# published would build a new image and MOVE the version tag to it. With it, the re-run stops here and changes nothing.
#
# How it asks: one question to Docker Hub's registry, "does this tag exist?", answered by an HTTP status. It first
# gets an anonymous read token for the repository (the repository is public; the token only allows reading it), then
# asks for the tag's manifest with a HEAD request, which downloads nothing.
#   404  the tag does not exist: exit 0, the release may go on.
#   200  the tag exists: exit 1, "this version is already published; nothing was changed".
#   anything else (no answer, 401, 403, 429, 5xx, no token): exit 1. Not being able to tell is NOT read as "not
#   published": the script fails closed, nothing is built or pushed, and the job can simply be run again.
# Exit 2 means the script was called wrongly. It prints no token. Needs bash, curl and jq.
# IMAGE is the one image name this repository publishes (see sign-image.sh); only a vMAJOR.MINOR.PATCH tag of that
# image is accepted, so this cannot be pointed at another repository.
set -euo pipefail

REF="${1:-}"
say_error() {
  if [ "${GITHUB_ACTIONS:-}" = "true" ]; then echo "::error::$*"; fi
  printf 'ERROR: %s\n' "$*" >&2
}
if [ $# -ne 1 ] || ! [[ "${IMAGE:-}" =~ ^docker\.io/([a-z0-9]+(-[a-z0-9]+)*/[a-z0-9]+(-[a-z0-9]+)*)$ ]]; then
  say_error "usage: IMAGE=docker.io/<organisation>/<repository> bash scripts/refuse-published-tag.sh \"\${IMAGE}:v<version>\" (IMAGE is '${IMAGE:-}')"
  exit 2
fi
REPOSITORY="${BASH_REMATCH[1]}"
TAG="${REF#"${IMAGE}:"}"
if [ "$REF" != "${IMAGE}:${TAG}" ] || ! [[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  say_error "refuse-published-tag.sh expects ${IMAGE}:vMAJOR.MINOR.PATCH (got '${REF}')."
  exit 2
fi

cannot_tell() {
  say_error "could not tell whether ${REF} is already published ($*). Nothing was built, pushed or changed. This is treated as a failure on purpose; run the job again."
  exit 1
}

token_json="$(curl -sS --fail --max-time 30 "https://auth.docker.io/token?service=registry.docker.io&scope=repository:${REPOSITORY}:pull")" \
  || cannot_tell "Docker Hub gave no read token"
token="$(jq -r '.token // empty' <<<"$token_json" 2>/dev/null)" || cannot_tell "the read token answer could not be read"
[ -n "$token" ] || cannot_tell "the read token answer held no token"

accept="application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json"
accept+=", application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
status="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 30 --head -H "Authorization: Bearer ${token}" -H "Accept: ${accept}" \
  "https://registry-1.docker.io/v2/${REPOSITORY}/manifests/${TAG}")" || cannot_tell "the registry did not answer"

case "$status" in
  404)
    echo "ok: ${REF} is not published yet"
    ;;
  200)
    say_error "this version is already published; nothing was changed. ${REF} exists on Docker Hub, and a published version is never rebuilt or moved. If this is a re-run of a release whose image was published, there is nothing left to do; if a change is needed, release the next version."
    exit 1
    ;;
  429)
    # Seen on 2026-12-18 from a shared address: Docker Hub limits anonymous requests for a tag that EXISTS, while a
    # missing tag still answers 404. So a 429 here often means the version is already published.
    cannot_tell "the registry answered HTTP 429, too many anonymous requests from this address; Docker Hub gives this answer for a tag that exists more often than for one that does not, so first look for the tag on the repository's Tags page"
    ;;
  *)
    cannot_tell "the registry answered HTTP ${status}"
    ;;
esac
