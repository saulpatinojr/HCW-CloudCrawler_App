#!/usr/bin/env bash
# The base image in infrastructure/docker/versions.env (PYTHON_IMAGE@PYTHON_IMAGE_DIGEST, and PYTHON_VERSION inside the
# tag) equals every FROM in the Dockerfile that is not an earlier stage. Ported from the Cloud Assessor App's
# scripts/check-versions.sh. Run by ci.yml (lint job) and `make lint`; exits non-zero on drift.
# It also holds the Azure MCP Server image of the hosted run (ADR 0008): AZURE_MCP_IMAGE and AZURE_MCP_IMAGE_DIGEST in
# versions.env must be <registry path>:<tag> and a sha256 digest, and the default of the Terraform variable
# `azure_mcp_image_ref` must be that path at that digest, so the deployment code cannot drift from the recorded pin.
# Usage: bash scripts/check-versions.sh [Dockerfile] [versions.env] [variables.tf]
set -euo pipefail
cd "$(dirname "$0")/.."
DOCKERFILE=${1:-infrastructure/docker/Dockerfile}
VERSIONS=${2:-infrastructure/docker/versions.env}
TF_VARIABLES=${3:-infrastructure/terraform/appliance-azure/variables.tf}
image="$(sed -n 's/^PYTHON_IMAGE=//p' "$VERSIONS")"
digest="$(sed -n 's/^PYTHON_IMAGE_DIGEST=//p' "$VERSIONS")"
version="$(sed -n 's/^PYTHON_VERSION=//p' "$VERSIONS")"
want="${image}@${digest}"
if ! [[ "$want" =~ ^python:[^@[:space:]]+@sha256:[0-9a-f]{64}$ ]]; then
  echo "::error file=${VERSIONS}::PYTHON_IMAGE@PYTHON_IMAGE_DIGEST is not python:<tag>@sha256:<64 lowercase hex>"; exit 1
fi
case "$image" in
  "python:${version}-"*) ;;
  *) echo "::error file=${VERSIONS}::PYTHON_IMAGE ${image} does not carry PYTHON_VERSION ${version:-<empty>}"; exit 1 ;;
esac
# The Dockerfile without the bodies of its heredocs (`RUN <<EOF` ... `EOF`): a line inside one is text, not an
# instruction, so a `FROM` there must not be read as a stage. A marker is `<<` or `<<-` outside quotes and comments,
# then the word, bare or quoted (`<<'PY'`); `<<-` strips leading tabs before the closing word, as Docker does;
# several heredocs on one line close in order; `<<<` (a here-string) opens none. A heredoc that never closes is an
# error, so a misread marker cannot hide the FROM lines after it.
instructions() {
  awk '
    n > 0 {
      line = $0
      if (dash[1]) sub(/^\t+/, "", line)
      if (line == word[1]) { for (i = 1; i < n; i++) { word[i] = word[i + 1]; dash[i] = dash[i + 1] }; n-- }
      next
    }
    {
      print
      len = length($0); quote = ""
      for (i = 1; i <= len; i++) {
        c = substr($0, i, 1)
        if (quote != "") { if (c == quote) quote = ""; else if (c == "\\" && quote == "\"") i++; continue }
        if (c == "\\") { i++; continue }
        if (c == "\047" || c == "\"") { quote = c; continue }
        if (c == "#" && (i == 1 || substr($0, i - 1, 1) ~ /[ \t]/)) break
        if (substr($0, i, 2) != "<<" || substr($0, i + 2, 1) == "<" || (i > 1 && substr($0, i - 1, 1) == "<")) continue
        j = i + 2; d = 0
        if (substr($0, j, 1) == "-") { d = 1; j++ }
        while (substr($0, j, 1) ~ /[ \t]/) j++
        q = substr($0, j, 1); if (q == "\047" || q == "\"") j++; else q = ""
        w = ""
        while (substr($0, j, 1) ~ /[A-Za-z0-9_]/) { w = w substr($0, j, 1); j++ }
        if (w == "" || w ~ /^[0-9]/ || (q != "" && substr($0, j, 1) != q)) continue
        if (q != "") j++
        n++; word[n] = w; dash[n] = d; i = j - 1
      }
    }
    END { if (n > 0) { print "unterminated heredoc: no line closes <<" word[1] > "/dev/stderr"; exit 1 } }' "$1"
}
if ! parsed="$(instructions "$DOCKERFILE")"; then
  echo "::error file=${DOCKERFILE}::a heredoc never closes, so its FROM lines cannot be told from instructions"; exit 1
fi
stages=" "; bad=0; seen=0
# Docker reads instruction keywords in any case and allows leading whitespace; flags such as --platform come first.
while read -r -a words; do
  set -- "${words[@]:1}"
  while [ $# -gt 0 ] && [[ "$1" == --* ]]; do shift; done
  from=${1:-}; as=${2:-}; name=${3:-}
  seen=$((seen + 1))
  if [[ "$stages" == *" ${from} "* ]]; then echo "ok FROM ${from} (earlier stage)"
  elif [ "$from" = "$want" ]; then echo "ok FROM ${from}"
  else echo "::error file=${DOCKERFILE}::FROM ${from} is neither an earlier stage nor ${want}"; bad=1; fi
  if [ "${as,,}" = as ] && [ -n "$name" ]; then stages="${stages}${name} "; fi
done < <(grep -iE '^[[:space:]]*FROM[[:space:]]' <<<"$parsed")
if [ "$seen" -eq 0 ]; then echo "::error file=${DOCKERFILE}::no FROM line"; exit 1; fi

# The Azure MCP Server image: one line each in versions.env, and the same image and digest as the Terraform default.
mcp_image="$(sed -n 's/^AZURE_MCP_IMAGE=//p' "$VERSIONS" | tr -d '\r')"
mcp_digest="$(sed -n 's/^AZURE_MCP_IMAGE_DIGEST=//p' "$VERSIONS" | tr -d '\r')"
if ! [[ "$mcp_image" =~ ^[a-z0-9.-]+(/[a-z0-9._-]+)+:[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "::error file=${VERSIONS}::AZURE_MCP_IMAGE must appear once as <registry>/<path>:<major.minor.patch>; it reads '${mcp_image}'"; exit 1
fi
if ! [[ "$mcp_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "::error file=${VERSIONS}::AZURE_MCP_IMAGE_DIGEST must appear once as sha256:<64 lowercase hex>; it reads '${mcp_digest}'"; exit 1
fi
mcp_want="${mcp_image%:*}@${mcp_digest}"
if [ ! -f "$TF_VARIABLES" ]; then
  echo "::error file=${TF_VARIABLES}::the Terraform variables file is missing, so the default of azure_mcp_image_ref cannot be compared with ${VERSIONS}"; exit 1
fi
# The `default = "..."` line inside the block `variable "azure_mcp_image_ref" { ... }`; the block ends at a `}` in
# the first column.
mcp_have="$(awk '
  /^variable[ \t]+"azure_mcp_image_ref"[ \t]*\{/ { inside = 1; next }
  inside && /^\}/ { inside = 0 }
  inside && /^[ \t]*default[ \t]*=/ { line = $0; sub(/^[^"]*"/, "", line); sub(/".*$/, "", line); print line }
' "$TF_VARIABLES")"
if [ "$mcp_have" = "$mcp_want" ]; then
  echo "ok azure_mcp_image_ref default ${mcp_have}"
else
  echo "::error file=${TF_VARIABLES}::the default of azure_mcp_image_ref is '${mcp_have}', but ${VERSIONS} records ${mcp_want}; change the two together"; bad=1
fi
exit $bad
