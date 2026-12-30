#!/usr/bin/env bash
# One-command NobiStore catalog update.
# Edit catalog.json (bump "version", update updatedAt, change/add app entries),
# drop any new icon into icons/<package>.png, then run:  ./update.sh
# It pushes catalog.json + index.html + icons/ to the nobistore-server repo,
# which NobiStore reads on launch / refresh. No app reinstall needed.
set -euo pipefail
cd "$(dirname "$0")"

GH_PY="$HOME/workspace/custom-connectors/custom.github-pat/bin/gh.py"
OWNER="tale92266-hash"
REPO="nobistore-server"
BRANCH="main"

python3 -m json.tool catalog.json > /dev/null || { echo "catalog.json is not valid JSON"; exit 1; }

ARGS=("catalog.json:$PWD/catalog.json" "index.html:$PWD/index.html" "README.md:$PWD/README.md" "update.sh:$PWD/update.sh" "upload-apk.py:$PWD/upload-apk.py" "upload-apk.sh:$PWD/upload-apk.sh" "extract-icon.py:$PWD/extract-icon.py" ".gitignore:$PWD/.gitignore")
for icon in icons/*.png; do
  ARGS+=("$icon:$PWD/$icon")
done

python3 "$GH_PY" push "$OWNER" "$REPO" "$BRANCH" "catalog update $(date -u +%Y-%m-%dT%H:%MZ)" "${ARGS[@]}"
echo "Pushed. Live catalog: https://raw.githubusercontent.com/$OWNER/$REPO/$BRANCH/catalog.json"
