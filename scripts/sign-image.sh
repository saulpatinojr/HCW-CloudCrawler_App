#!/usr/bin/env bash
# Sign one pushed image digest with cosign and attach the build's provenance to it (ADR 0008, decision 5.5).
# publish-images.yml calls this in its `publish` job, after the pushed digest has passed the start-up proofs and the
# Trivy scan, and always by digest, never by tag:
#
#   IMAGE=docker.io/hybridcloudworks/img-cc-appliance-app bash scripts/sign-image.sh "${IMAGE}@sha256:<64 hex>"
#
# IMAGE is the one image name this repository publishes. The workflow writes it once (its workflow-level `env`) and
# this script only checks the reference against it, so a digest of any other repository is refused.
#
# Keyless: cosign asks Sigstore for a short-lived certificate that names this workflow run (the job needs
# `id-token: write`), signs the digest and records the signature in Sigstore's public log. No key exists anywhere.
# scripts/verify-signed-image.sh is the checking side; it accepts only:
#
#   certificate identity   https://github.com/<owner>/<repository>/.github/workflows/publish-images.yml@refs/tags/<tag>
#   OIDC issuer            https://token.actions.githubusercontent.com
#   attestation type       slsaprovenance02 (https://slsa.dev/provenance/v0.2)
#   predicate.builder.id   https://github.com/<owner>/<repository>/actions/runs/<run id>/attempts/<n>
#
# The provenance is BuildKit's own statement about the build (build-push-action, `provenance: mode=max,version=v0.2`),
# read back from the pushed image, so what is signed describes exactly the build that made this digest.
# Adapted from the NetworkEyes App's scripts/ci/sign_image.sh. Needs cosign 3, docker buildx and jq (all on the
# runner after the workflow's set-up steps). It runs inside GitHub Actions only.
set -euo pipefail

REF="${1:-}"
if ! [[ "${IMAGE:-}" =~ ^docker\.io/[a-z0-9]+(-[a-z0-9]+)*/[a-z0-9]+(-[a-z0-9]+)*$ ]]; then
  echo "::error::IMAGE must be the image name docker.io/<organisation>/<repository> (got '${IMAGE:-}')." >&2
  exit 1
fi
if ! [[ "$REF" =~ ^docker\.io/[a-z0-9/-]+@sha256:[0-9a-f]{64}$ ]] || [ "${REF%@*}" != "$IMAGE" ]; then
  echo "::error::sign-image.sh expects the digest reference ${IMAGE}@sha256:<64 hex> (got '${REF}')." >&2
  exit 1
fi
for v in GITHUB_SERVER_URL GITHUB_REPOSITORY GITHUB_RUN_ID; do
  if [ -z "${!v:-}" ]; then
    echo "::error::${v} is not set; sign-image.sh runs inside GitHub Actions only." >&2
    exit 1
  fi
done
EXPECTED_BUILDER_PREFIX="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}/"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "Signing ${REF}"
cosign sign --yes "$REF"

# BuildKit stores the provenance as an in-toto statement in an attestation manifest next to the image; imagetools
# unwraps it. A single-platform build prints {"SLSA": {...}}; a multi-platform build prints a platform -> {"SLSA": ...}
# map, from which the first platform's statement is taken.
docker buildx imagetools inspect "$REF" --format '{{json .Provenance}}' > "$WORK/provenance.json"
if ! jq -e '
      if type == "object" and has("SLSA") then .SLSA
      elif type == "object" then (to_entries | map(select(.value | type == "object" and has("SLSA"))) | .[0].value.SLSA)
      else empty end
    ' "$WORK/provenance.json" > "$WORK/predicate.json"; then
  echo "::error::No BuildKit provenance found on ${REF} (is provenance set on its build step?)." >&2
  exit 1
fi
# BuildKit writes SLSA v1 (buildDefinition / runDetails) when the build step leaves the schema version unset; this
# script and verify-signed-image.sh read v0.2 (builder.id, cosign type slsaprovenance02).
if jq -e 'has("buildDefinition")' "$WORK/predicate.json" >/dev/null; then
  echo "::error::The provenance on ${REF} is SLSA v1, but signing and verifying read SLSA v0.2. Build with provenance: mode=max,version=v0.2 (publish-images.yml pins it)." >&2
  exit 1
fi
BUILDER_ID="$(jq -r '.builder.id // empty' "$WORK/predicate.json")"
if [[ "$BUILDER_ID" != "$EXPECTED_BUILDER_PREFIX"* ]]; then
  echo "::error::Provenance builder.id '${BUILDER_ID}' does not name this run (expected prefix ${EXPECTED_BUILDER_PREFIX}); refusing to attest." >&2
  exit 1
fi

echo "Attaching the build provenance (builder ${BUILDER_ID})"
cosign attest --yes --type slsaprovenance02 --predicate "$WORK/predicate.json" "$REF"
echo "Signed ${REF} and attached its provenance"
