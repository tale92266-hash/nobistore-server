#!/usr/bin/env bash
# Upload/replace one APK on the nobistore-server "apps" GitHub Release,
# then extract its real launcher icon from inside that exact APK into
# icons/<package>.png (the store always serves the hosted APK's icon).
# Usage: ./upload-apk.sh <apk-path> [asset-name]
set -euo pipefail
cd "$(dirname "$0")"
python3 upload-apk.py "$@"
python3 extract-icon.py "$1"
echo "Icon refreshed from APK. Next: bump catalog.json, then ./update.sh"
