#!/bin/bash
# -- The whole plugin release, from one command ------------------------------------------------
#
#   tools/release.sh             everything
#   tools/release.sh --check     every check and the zip, then stop: nothing is signed, pushed or changed
#   tools/release.sh --skip-tests
#
# 1. checks this repository, circuitRF's checkout and the GitHub login
# 2. builds circuitrf-snp2le-<version>.zip (tools/build_zip.py), the version being plugin.json's
# 3. runs circuitRF's snp2le tests against this folder
# 4. puts the version and its SHA-256 on circuitRF's plugin list, signs the list with the release key, and
#    checks the signature against the key built into circuitRF
# 5. asks once, then pushes main, uploads the zip to a draft release v<version>, checks it and publishes it
# 6. downloads the published zip and checks its SHA-256
# 7. commits plugins/index.json and its .sig in circuitRF. It does not push circuitRF.
#
# The list is written to circuitRF only after the release is public, so it never names a file nobody can
# download. If a step fails, run it again: a draft is resumed, and a published release with these same bytes
# goes straight on to the list. For a new release, change "version" in plugin.json and commit first.
#
# The key prompt, the upload and its check are circuitRF's own (packaging/github-release.sh), and so is the
# signer (tools/ReleaseSigner).
#
# Settings (environment):
#   CRF_CIRCUITRF       circuitRF's checkout (default: ../circuitRF beside this folder)
#   CRF_RELEASE_KEY     the release private key (default: asked for)
#   CRF_PUBLISH=1       do not ask before publishing
#   CRF_SNP2LE_PYTHON   a Python with snp2le, for the tests (default: this folder's .venv)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CHECK=0
TESTS=1
while [ $# -gt 0 ]; do
    case "$1" in
        --check)      CHECK=1; shift ;;
        --skip-tests) TESTS=0; shift ;;
        -h|--help)    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown argument: $1 (see --help)"; exit 2 ;;
    esac
done
die() { echo ""; echo "STOPPED: $*"; exit 1; }

# --- circuitRF's half -------------------------------------------------------------------------

CRF="${CRF_CIRCUITRF:-${ROOT}/../circuitRF}"
[ -f "$CRF/packaging/github-release.sh" ] || die "No circuitRF checkout with packaging/github-release.sh at $CRF. Set CRF_CIRCUITRF."
CRF="$(cd "$CRF" && pwd)"
source "$CRF/packaging/signing-status.sh"
source "$CRF/packaging/github-release.sh"
INDEX="plugins/index.json"
signer() { dotnet run --project "$CRF/tools/ReleaseSigner" -- "$@"; }

# --- what is being released -------------------------------------------------------------------

manifest() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))[sys.argv[2]])' "$ROOT/plugin.json" "$1"; }
ID="$(manifest id)"
VERSION="$(manifest version)"
TAG="v${VERSION}"
REPO="$(git -C "$ROOT" config --get remote.origin.url | sed -E 's#^(https://github\.com/|git@github\.com:)##; s#\.git$##')"
ZIP="circuitrf-snp2le-${VERSION}.zip"
URL="https://github.com/${REPO}/releases/download/${TAG}/${ZIP}"

echo "=== ${ID} ${VERSION} ==="

# --- preflight --------------------------------------------------------------------------------

# The zip is made from the files in this folder, so an uncommitted or stray file would go out in it.
[ -z "$(git -C "$ROOT" status --porcelain)" ] || { git -C "$ROOT" status --short; die "Commit or remove these first."; }
[ "$(git -C "$ROOT" branch --show-current)" = "main" ] || die "This folder is not on main."
[ "$(git -C "$CRF" branch --show-current)" = "main" ] || die "circuitRF is not on main: $CRF"
[ -z "$(git -C "$CRF" status --porcelain -- "$INDEX" "$INDEX.sig")" ] || die "circuitRF's $INDEX has uncommitted changes. Commit or undo them first."
crf_gh_ready || die "gh is needed."
git -C "$ROOT" fetch -q origin main || die "Could not reach GitHub."
git -C "$ROOT" merge-base --is-ancestor origin/main HEAD || die "GitHub's main has commits this folder does not. Pull first."
UNPUSHED="$(git -C "$ROOT" rev-list --count origin/main..HEAD)"
PUB="$(crf_release_public_key "$CRF/src/Ui/Updates/ReleaseKeys.cs")"
[ -n "$PUB" ] || die "No release key is built into this circuitRF, so no list can be signed."

WORK="$(mktemp -d "${TMPDIR:-/tmp}/snp2le-release.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

python3 "$ROOT/tools/build_zip.py" -o "$WORK" >/dev/null
sha_of() { shasum -a 256 "$1" | cut -d' ' -f1; }
SHA="$(sha_of "$WORK/$ZIP")"
echo "$ZIP  sha256 $SHA"

# Whether the public URL serves exactly the bytes built here. GitHub can take a moment after publishing.
published_matches() {
    local i
    for i in 1 2 3 4 5 6; do
        if curl -fsSL -o "$WORK/public.zip" "$URL" 2>/dev/null; then
            [ "$(sha_of "$WORK/public.zip")" = "$SHA" ]; return
        fi
        sleep 5
    done
    return 1
}

DRAFT="$(gh release view "$TAG" -R "$REPO" --json isDraft -q .isDraft 2>/dev/null || true)"
if [ "$DRAFT" = "false" ]; then
    published_matches || die "$TAG is already PUBLISHED with different contents, or cannot be downloaded. Raise \"version\" in plugin.json."
    echo "$TAG is already published with these bytes: only the plugin list is left."
fi

# --- the tests --------------------------------------------------------------------------------

if [ "$TESTS" = "1" ]; then
    export CRF_SNP2LE_PLUGIN="$ROOT"
    export CRF_SNP2LE_PYTHON="${CRF_SNP2LE_PYTHON:-$ROOT/.venv/bin/python}"
    # Without snp2le the tests skip themselves, which would read as a pass.
    "$CRF_SNP2LE_PYTHON" -c "import snp2le" 2>/dev/null || die "$CRF_SNP2LE_PYTHON has no snp2le, so the tests cannot run. Set CRF_SNP2LE_PYTHON, or pass --skip-tests."
    echo ""
    echo "Running circuitRF's snp2le tests ..."
    dotnet build "$CRF/tests/Ui.Tests" -v q -clp:ErrorsOnly || die "circuitRF's tests did not build."
    dotnet test "$CRF/tests/Ui.Tests" --no-build --filter "FullyQualifiedName~Snp2le" || die "The tests did not pass."
fi

# --- the plugin list --------------------------------------------------------------------------

python3 - "$CRF/$INDEX" "$ROOT/plugin.json" "$WORK/index.json" "$REPO" "$TAG" "$URL" "$SHA" <<'PY'
import datetime, json, sys
index, plugin, out, repo, tag, url, sha = sys.argv[1:]
root = json.load(open(index, encoding="utf-8"))
m = json.load(open(plugin, encoding="utf-8"))
entry = next((p for p in root["plugins"] if p["id"] == m["id"]), None)
if entry is None:
    entry = {"id": m["id"]}
    root["plugins"].append(entry)
entry.update(name=m["name"], summary=m["summary"], repo="https://github.com/" + repo, contexts=m.get("contexts", []))
versions = entry.pop("versions", [])
old = next((v for v in versions if v["version"] == m["version"]), None)
new = {"version": m["version"], "tag": tag, "apiVersion": m["apiVersion"], "assets": {"any": {"url": url, "sha256": sha}},
       "reviewed": datetime.date.today().isoformat()}
if old and old["assets"] == new["assets"]:
    new["reviewed"] = old["reviewed"]           # the same bytes again: the review stands
entry["versions"] = [new] + [v for v in versions if v is not old]
with open(out, "w", encoding="utf-8", newline="\n") as f:
    f.write(json.dumps(root, indent=2, ensure_ascii=False) + "\n")
PY
if ! cmp -s "$CRF/$INDEX" "$WORK/index.json"; then
    echo ""
    echo "circuitRF's plugin list will change by:"
    diff -u "$CRF/$INDEX" "$WORK/index.json" | sed '1,2d; s/^/  /' || true
fi

if [ "$CHECK" = "1" ]; then
    echo ""
    echo "Check done. Nothing was signed, pushed or changed."
    exit 0
fi

crf_ask_release_key
[ "$KEY" != "skip" ] || die "The list has to be signed, so nothing was released."
[ -f "$KEY" ] || die "No such file: $KEY"
signer sign-index "$WORK/index.json" "$KEY" >/dev/null || die "That key could not sign the list."
# A signature by another key is valid and useless: only the key built into circuitRF counts.
signer verify "$WORK/index.json" "$WORK/index.json.sig" "$PUB" || die "That is NOT the key built into circuitRF. Nothing was released."

# --- the release ------------------------------------------------------------------------------

if [ "$DRAFT" != "false" ]; then
    if [ "${CRF_PUBLISH:-}" != "1" ]; then
        echo ""
        printf 'Push %s commit(s) to %s and PUBLISH release %s? [y/N]: ' "$UNPUSHED" "$REPO" "$TAG"
        answer=""; read -r answer || answer="n"
        case "$answer" in [yY]*) ;; *) echo "  Nothing was pushed or released."; exit 0 ;; esac
    fi
    git -C "$ROOT" push -q origin main || die "The push failed. Nothing was released."

    # A draft first: nobody sees a release whose file is still uploading. The tag is made when it is published.
    if [ "$DRAFT" != "true" ]; then
        gh release create "$TAG" -R "$REPO" --draft --target "$(git -C "$ROOT" rev-parse HEAD)" --title "snp2le for circuitRF ${VERSION}" --notes ""
    else
        echo "Resuming the draft $TAG."
        gh release edit "$TAG" -R "$REPO" --target "$(git -C "$ROOT" rev-parse HEAD)" >/dev/null
    fi
    crf_upload_assets "$REPO" "$TAG" "$WORK/$ZIP" || die "$TAG is still a draft. Run this again."
    gh release edit "$TAG" -R "$REPO" --draft=false >/dev/null || die "$TAG could not be published. It is still a draft; run this again."
    echo "Published $TAG."
    published_matches || die "The published zip does not download as the bytes built here. The plugin list was NOT changed. Look at the release, then run this again."
fi

# --- circuitRF's list -------------------------------------------------------------------------

# Signing the same list twice gives two different signatures, so a list already in place is left alone.
if cmp -s "$WORK/index.json" "$CRF/$INDEX" && [ -f "$CRF/$INDEX.sig" ] && signer verify "$CRF/$INDEX" "$CRF/$INDEX.sig" "$PUB" >/dev/null; then
    echo "circuitRF's list already names it, signed."
else
    cp "$WORK/index.json" "$CRF/$INDEX"
    cp "$WORK/index.json.sig" "$CRF/$INDEX.sig"
    git -C "$CRF" add -- "$INDEX" "$INDEX.sig"
    git -C "$CRF" commit -q -m "The plugin list names snp2le ${VERSION}, signed" -- "$INDEX" "$INDEX.sig"
    echo "Committed the signed list in circuitRF ($(git -C "$CRF" rev-parse --short HEAD))."
fi

echo ""
echo "Done. https://github.com/${REPO}/releases/tag/${TAG}"
echo "Users see it in Settings > Plugins once circuitRF is released from this checkout. Pushing circuitRF"
echo "is enough for those who press Refresh List."
