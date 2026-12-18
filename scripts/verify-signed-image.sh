#!/usr/bin/env bash
# Verify that one pushed image digest was signed by publish-images.yml of this repository, for one tag, in this run,
# and was built from one commit. scripts/sign-image.sh is the signing side. publish-images.yml calls this before it
# gives the digest a tag, so a digest that fails any check below never gets one:
#
#   IMAGE=docker.io/hybridcloudworks/img-cc-appliance-app EXPECTED_REF=refs/tags/v<version> \
#     EXPECTED_REVISION=<40 hex commit> bash scripts/verify-signed-image.sh "${IMAGE}@sha256:<64 hex>"
#
# Checks, all of which must pass:
#   1. cosign verify: a keyless signature on exactly this digest, whose certificate names this repository's
#      publish-images.yml at EXPECTED_REF, issued through GitHub's OIDC provider, recorded in the public log;
#   2. cosign verify-attestation: a SLSA v0.2 provenance attestation under the same identity;
#   3. the provenance names this digest as its subject, and its builder is THIS run of this repository
#      (https://github.com/<repository>/actions/runs/<run id>/...);
#   4. the image's `org.opencontainers.image.revision` label, which is part of the signed digest, equals
#      EXPECTED_REVISION, so the digest is tied to the commit and not only to the workflow.
# cosign 3 accepts one proof of signing time per verification (a signed timestamp, or the public log's own
# timestamp), so each verification tries the first form and then the second; identity, issuer and inclusion in the
# public log are enforced on both.
# Adapted from the NetworkEyes App's scripts/ci/verify_signed_digest.sh. Needs cosign 3, docker buildx and jq. It runs
# inside GitHub Actions only. IMAGE is the one image name this repository publishes (see sign-image.sh).
set -euo pipefail

REF="${1:-}"
if ! [[ "${IMAGE:-}" =~ ^docker\.io/[a-z0-9]+(-[a-z0-9]+)*/[a-z0-9]+(-[a-z0-9]+)*$ ]]; then
  echo "::error::IMAGE must be the image name docker.io/<organisation>/<repository> (got '${IMAGE:-}')." >&2
  exit 1
fi
if ! [[ "$REF" =~ ^docker\.io/[a-z0-9/-]+@sha256:([0-9a-f]{64})$ ]]; then
  echo "::error::verify-signed-image.sh expects the digest reference ${IMAGE}@sha256:<64 hex> (got '${REF}')." >&2
  exit 1
fi
DIGEST_HEX="${BASH_REMATCH[1]}"
DIGEST="sha256:${DIGEST_HEX}"
if [ "${REF%@*}" != "$IMAGE" ]; then
  echo "::error::verify-signed-image.sh expects the digest reference ${IMAGE}@sha256:<64 hex> (got '${REF}')." >&2
  exit 1
fi
for v in GITHUB_SERVER_URL GITHUB_REPOSITORY GITHUB_RUN_ID; do
  if [ -z "${!v:-}" ]; then
    echo "::error::${v} is not set; verify-signed-image.sh runs inside GitHub Actions only." >&2
    exit 1
  fi
done
EXPECTED_REF="${EXPECTED_REF:-}"
EXPECTED_REVISION="${EXPECTED_REVISION:-}"
if ! [[ "$EXPECTED_REF" =~ ^refs/tags/v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "::error::EXPECTED_REF must be refs/tags/vMAJOR.MINOR.PATCH (got '${EXPECTED_REF}')." >&2
  exit 1
fi
if ! [[ "$EXPECTED_REVISION" =~ ^[0-9a-f]{40}$ ]]; then
  echo "::error::EXPECTED_REVISION must be a full 40-character commit id (got '${EXPECTED_REVISION}')." >&2
  exit 1
fi
IDENTITY="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/.github/workflows/publish-images.yml@${EXPECTED_REF}"
ISSUER="https://token.actions.githubusercontent.com"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

cosign_with_either_timestamp() {
  local out="$1"; shift
  if cosign "$@" --use-signed-timestamps > "$out" 2> "$WORK/stderr.tsa"; then
    return 0
  fi
  if cosign "$@" > "$out" 2> "$WORK/stderr.tlog"; then
    return 0
  fi
  echo "::error::cosign ${1} failed for ${REF} with both timestamp policies; the digest is not signed by ${IDENTITY}." >&2
  echo "--- --use-signed-timestamps:" >&2; cat "$WORK/stderr.tsa" >&2
  echo "--- the public log's timestamp:" >&2; cat "$WORK/stderr.tlog" >&2
  return 1
}

echo "Verifying the signature on ${REF}"
cosign_with_either_timestamp "$WORK/signatures.json" verify \
  --certificate-identity "$IDENTITY" \
  --certificate-oidc-issuer "$ISSUER" \
  --output json "$REF"
if ! jq -e --arg d "$DIGEST" \
     'type == "array" and length >= 1 and all(.[]; .critical.image["docker-manifest-digest"] == $d)' \
     < "$WORK/signatures.json" > /dev/null; then
  echo "::error::cosign reported no signature on exactly ${DIGEST}." >&2
  exit 1
fi

echo "Verifying the provenance attestation on ${REF}"
cosign_with_either_timestamp "$WORK/attestations.jsonl" verify-attestation \
  --type slsaprovenance02 \
  --certificate-identity "$IDENTITY" \
  --certificate-oidc-issuer "$ISSUER" \
  "$REF"
if ! [ -s "$WORK/attestations.jsonl" ]; then
  echo "::error::cosign reported no provenance attestation for ${REF}." >&2
  exit 1
fi

# One signed envelope per line; the statement is its base64 payload.
: > "$WORK/statements.jsonl"
while IFS= read -r payload; do
  [ -n "$payload" ] || continue
  printf '%s' "$payload" | base64 -d >> "$WORK/statements.jsonl"
  echo >> "$WORK/statements.jsonl"
done < <(jq -r '.payload // empty' < "$WORK/attestations.jsonl")

# The builder of this run: .../actions/runs/<run id>/attempts/<n>.
RUN_PREFIX="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}/"
VERDICT="$(jq -s -r --arg d "$DIGEST_HEX" --arg prefix "$RUN_PREFIX" '
  map(select(.predicateType == "https://slsa.dev/provenance/v0.2"))
  | map(select((.subject // []) | map(.digest.sha256) | index($d) != null))
  | map(.predicate.builder.id // "")
  | map(select(startswith($prefix)))
  | if length > 0 then .[0] else "none" end
' < "$WORK/statements.jsonl")"
if [ "$VERDICT" = "none" ] || [ -z "$VERDICT" ]; then
  echo "::error::No provenance statement names ${DIGEST} as its subject with a builder under ${RUN_PREFIX}." >&2
  exit 1
fi
echo "Provenance subject is ${DIGEST}, built by ${VERDICT}"

docker buildx imagetools inspect "$REF" --format '{{json .Image}}' > "$WORK/image.json"
REVISION="$(jq -r '
  (if type == "object" and has("config") then .
   else (to_entries | map(select(.key | startswith("linux/"))) | .[0].value) end)
  | .config.Labels["org.opencontainers.image.revision"] // empty
' < "$WORK/image.json")"
if [ "$REVISION" != "$EXPECTED_REVISION" ]; then
  echo "::error::The image's org.opencontainers.image.revision label is '${REVISION}', not the commit ${EXPECTED_REVISION}." >&2
  exit 1
fi
echo "Revision label ${REVISION} matches the commit"
echo "Verified ${REF}: signed by ${IDENTITY}, provenance attached"
