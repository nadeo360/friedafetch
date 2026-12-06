#!/usr/bin/env bash
# Check a release before installing it by hand: the zip's checksum and GitHub's signed build provenance
# (Sigstore). Prints the folder with the checked zip; install from that zip only if everything says OK.
#
#   scripts/verify_release.sh            # the latest release
#   scripts/verify_release.sh v2.0.29    # a given one
#
# Needs the GitHub CLI (gh). The provenance says: this zip was built by this repository's release workflow from
# the tagged source, and nobody changed it afterwards.
set -euo pipefail

REPO="${REPO:-nadeo360/friedafetch}"
NAME="friedafetch"
TAG="${1:-$(gh release view -R "$REPO" --json tagName -q .tagName)}"
DIR="$(mktemp -d)"

gh release download "$TAG" -R "$REPO" -D "$DIR" -p "$NAME.zip" -p "$NAME.zip.sha256" -p "$NAME.zip.sigstore.json"
cd "$DIR"
if command -v sha256sum >/dev/null; then sha256sum -c "$NAME.zip.sha256"; else shasum -a 256 -c "$NAME.zip.sha256"; fi
# signed by this repository's release workflow, for exactly this tag
gh attestation verify "$NAME.zip" -R "$REPO" --bundle "$NAME.zip.sigstore.json" \
  --signer-workflow "$REPO/.github/workflows/release.yml" --source-ref "refs/tags/$TAG" >/dev/null
gh attestation verify "$NAME.zip" -R "$REPO" --signer-workflow "$REPO/.github/workflows/release.yml" \
  --source-ref "refs/tags/$TAG" >/dev/null
unzip -p "$NAME.zip" manifest.json | grep -q "\"version\": \"${TAG#v}\"" || { echo "manifest is not ${TAG#v}" >&2; exit 1; }
echo "OK: $NAME.zip $TAG (checksum, signed provenance, version) in $DIR"
