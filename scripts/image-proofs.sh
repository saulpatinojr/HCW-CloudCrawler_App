#!/usr/bin/env bash
# Prove that an appliance image behaves as the repository promises, by running it. publish-images.yml runs this file in
# both of its jobs: on the image a dry run builds, and on the digest a tag pushed, before that digest is signed or
# tagged (ADR 0008, decisions 4 and 5.3). A person can run it too.
#
# Usage:   bash scripts/image-proofs.sh IMAGE
#   IMAGE is an image already in the local Docker (for example hcw-cloud-crawler-appliance:dev after `make image`).
#
# What it needs: Docker, bash, curl and `timeout` (GNU coreutils; Git Bash has it). It starts containers on this
# computer's own address only (127.0.0.1), uses
# placeholder ids, calls nothing outside this computer, and removes every container it started.
#
# The proofs, in order. Each prints one "ok" line; the first that fails stops the script with exit 1.
#   1. The image runs the Python that infrastructure/docker/versions.env names (PYTHON_VERSION).
#   2. It runs as user 10001, not root.
#   3. It carries no pip, no Node.js and no npx (so it cannot start Azure MCP Server itself).
#   4. No cloud SDK can be imported (azure, msal, boto3).
#   4b. The programs two accepted-risk entries rely on being absent are absent: no sqlite3 command-line shell (where
#      CVE-2026-119586 is) and no dpkg-source (where CVE-2026-91094 is).
#   4c. No yi_US, CP1255 or CP1258 locale and no such locale setting: the precondition of CVE-2026-146838 in glibc.
#      It fails, rather than passes, when locale -a cannot be run.
#   5. It refuses to start (exit 3) when AZURE_CLIENT_SECRET is present.
#   6. It refuses to start (exit 3) with no sign-in: the image listens on every address (ADR 0004).
#   7. With the lab opt-out it starts and /api/health is flat and says edition "appliance".
#   8. With sign-in on, on a READ-ONLY root file system with only /tmp writable, it starts, /api/health says
#      auth "entra", and a request without a token is answered 401.
# ci.yml's `image` job makes proofs 1, 2, 5, 6, 7 and 8 (without the read-only file system) and the pip part of 3 on
# every pull request, inline; tests/unit/test_publish_images.py holds this file to those.

set -euo pipefail

IMAGE="${1:-}"
if [ -z "$IMAGE" ] || [ $# -ne 1 ]; then
  echo "usage: bash scripts/image-proofs.sh IMAGE" >&2
  exit 2
fi
cd "$(dirname "${BASH_SOURCE[0]}")/.."
VERSIONS="infrastructure/docker/versions.env"
# Host ports for the two containers that are started; change them with the variables if they are taken.
LAB_PORT="${CC_PROOF_LAB_PORT:-18080}"
ENTRA_PORT="${CC_PROOF_ENTRA_PORT:-18081}"
# How long a container that must refuse to start may take to stop, in seconds.
REFUSAL_SECONDS="${CC_PROOF_REFUSAL_SECONDS:-60}"
# How many times /api/health is asked, one second apart, before a start counts as failed.
HEALTH_TRIES="${CC_PROOF_HEALTH_TRIES:-20}"

ok() { printf 'ok: %s\n' "$*"; }
fail() {
  if [ "${GITHUB_ACTIONS:-}" = "true" ]; then echo "::error::$*"; fi
  printf 'FAILED: %s\n' "$*" >&2
  exit 1
}

started=()
# shellcheck disable=SC2329 # called by the EXIT trap below
cleanup() {
  for cid in "${started[@]}"; do docker rm -f "$cid" >/dev/null 2>&1 || true; done
}
trap cleanup EXIT

command -v docker >/dev/null 2>&1 || fail "docker was not found on PATH"
command -v curl >/dev/null 2>&1 || fail "curl was not found on PATH"
command -v timeout >/dev/null 2>&1 || fail "timeout was not found on PATH (it is part of GNU coreutils and of Git Bash)"
docker image inspect "$IMAGE" >/dev/null 2>&1 || fail "image '$IMAGE' is not in the local Docker"

# The exit code of a container that is expected to stop by itself. A refusal happens at once, so a container that is
# still running after REFUSAL_SECONDS did not refuse: `timeout` then stops waiting and answers 124, which is not 3, so
# the proof fails instead of hanging the job. The container is named so that one left running can be removed.
exit_code_of() {
  local code=0 name="cc-proof-refusal-$$-${RANDOM}"
  timeout "$REFUSAL_SECONDS" docker run --rm --name "$name" "$@" >/dev/null 2>&1 || code=$?
  if [ "$code" != "3" ]; then docker rm -f "$name" >/dev/null 2>&1 || true; fi
  printf '%s' "$code"
}
# What an exit code other than 3 means, in words.
not_refused() {
  if [ "$1" = "124" ]; then printf 'was still running after %s seconds (it did not refuse)' "$REFUSAL_SECONDS"; else printf 'exited %s, not 3' "$1"; fi
}
wait_for_health() {
  local port="$1"
  for _ in $(seq 1 "$HEALTH_TRIES"); do
    if curl -fsS "http://127.0.0.1:${port}/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

# 1. The Python the image runs.
lines="$(grep -c '^PYTHON_VERSION=' "$VERSIONS" || true)"
want="$(sed -n 's/^PYTHON_VERSION=//p' "$VERSIONS" | tr -d '\r')"
if [ "$lines" != 1 ] || ! [[ "$want" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  fail "PYTHON_VERSION must appear once in $VERSIONS as major.minor.patch; it reads '${want}'"
fi
have="$(docker run --rm --entrypoint python "$IMAGE" --version 2>&1)" || fail "could not run python --version in the image: ${have}"
have="${have#Python }"
[ "$have" = "$want" ] || fail "the image runs Python ${have}, but PYTHON_VERSION in $VERSIONS is ${want}"
ok "the image runs Python ${have}, the version PYTHON_VERSION names"

# 2. Not root.
uid="$(docker run --rm "$IMAGE" id -u 2>/dev/null)" || fail "could not ask the image for its user id"
[ "$uid" = "10001" ] || fail "the image runs as user ${uid}, not 10001"
ok "the image runs as user 10001"

# 3. No pip, no Node.js, no npx.
if docker run --rm "$IMAGE" python -m pip --version >/dev/null 2>&1; then fail "pip is present in the image"; fi
for program in node npx; do
  if docker run --rm "$IMAGE" sh -c "command -v $program" >/dev/null 2>&1; then
    fail "$program is present in the image"
  fi
done
ok "no pip, no Node.js and no npx in the image"

# 4. No cloud SDK.
probe='import importlib.util, sys; sys.exit(1 if any(importlib.util.find_spec(n) for n in ("azure", "msal", "boto3")) else 0)'
docker run --rm "$IMAGE" python -c "$probe" >/dev/null 2>&1 || fail "a cloud SDK (azure, msal or boto3) can be imported in the image"
ok "no cloud SDK can be imported"

# 4b. Programs that an accepted-risk entry in .trivyignore.yaml relies on being absent.
if docker run --rm "$IMAGE" sh -c "command -v sqlite3" >/dev/null 2>&1; then
  fail "the sqlite3 command-line shell is present in the image (the accepted-risk entry for CVE-2026-119586 relies on its absence)"
fi
if docker run --rm "$IMAGE" sh -c "command -v dpkg-source" >/dev/null 2>&1; then
  fail "dpkg-source is present in the image (the accepted-risk entry for CVE-2026-91094 relies on its absence)"
fi
ok "no sqlite3 shell and no dpkg-source in the image"

# 4c. CVE-2026-146838 (glibc) needs the CP1255 or CP1258 character set; only the yi_US locale uses CP1255. The settings
#     check matches yi_US, CP1255 and CP1258 in any letter case, as the locale -a check does.
if docker run --rm "$IMAGE" sh -c 'l=$(locale -a) || exit 0; printf "%s\n" "$l" | grep -qiE "yi_us|cp125[58]" && exit 0; case "${LANG:-}${LC_ALL:-}${LC_CTYPE:-}" in *[Yy][Ii]_[Uu][Ss]*|*[Cc][Pp]125[58]*) exit 0;; esac; exit 1' >/dev/null 2>&1; then
  fail "the image has a yi_US, CP1255 or CP1258 locale, or its locale settings name one (the accepted-risk entry for CVE-2026-146838 relies on its absence)"
fi
ok "no yi_US, CP1255 or CP1258 locale in the image or its settings"

# 5 and 6. The two start-up refusals. Exit 3 is the appliance's own refusal; any other code is a different failure.
code="$(exit_code_of -e AZURE_CLIENT_SECRET=x "$IMAGE")"
[ "$code" = "3" ] || fail "with AZURE_CLIENT_SECRET present the image $(not_refused "$code") (the start-up refusal)"
ok "refused to start with a client secret in the environment (exit 3)"
code="$(exit_code_of "$IMAGE")"
[ "$code" = "3" ] || fail "with no sign-in and no opt-out the image $(not_refused "$code") (it listens on every address)"
ok "refused to start without sign-in (exit 3)"

# 7. The lab path: the explicit opt-out is the only way to start the image without sign-in.
cid="$(docker run -d -p "127.0.0.1:${LAB_PORT}:8080" -e CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true "$IMAGE")" || fail "could not start the image with the lab opt-out"
started+=("$cid")
wait_for_health "$LAB_PORT" || fail "with the lab opt-out, /api/health did not answer within ${HEALTH_TRIES} seconds"
health="$(curl -fsS "http://127.0.0.1:${LAB_PORT}/api/health")"
[[ "$health" == *'"edition":"appliance"'* ]] || fail "/api/health does not say edition appliance"
docker rm -f "$cid" >/dev/null
ok "with the lab opt-out it starts and /api/health says edition appliance"

# 8. Sign-in on, read-only root file system, /tmp the only writable path. Placeholder ids; no network is used.
entra=(-e CC_AUTH_MODE=entra -e CC_ENTRA_TENANT_ID=00000000-0000-0000-0000-000000000002)
entra+=(-e CC_ENTRA_AUDIENCE=api://00000000-0000-0000-0000-000000000003)
cid="$(docker run -d --read-only --tmpfs /tmp -p "127.0.0.1:${ENTRA_PORT}:8080" "${entra[@]}" "$IMAGE")" || fail "could not start the image on a read-only file system"
started+=("$cid")
wait_for_health "$ENTRA_PORT" || fail "on a read-only file system with sign-in on, /api/health did not answer within ${HEALTH_TRIES} seconds"
health="$(curl -fsS "http://127.0.0.1:${ENTRA_PORT}/api/health")"
[[ "$health" == *'"auth":"entra"'* ]] || fail "/api/health does not say auth entra"
status="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${ENTRA_PORT}/api/nope")"
[ "$status" = "401" ] || fail "a request without a token was answered ${status}, not 401"
docker rm -f "$cid" >/dev/null
ok "read-only file system, sign-in on: it starts, /api/health says auth entra, and no token means 401"

echo "all image proofs passed for $IMAGE"
