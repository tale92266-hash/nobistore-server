#!/usr/bin/env bash
# Upload/replace one APK on the nobistore-server "apps" GitHub Release.
# Usage: ./upload-apk.sh <apk-path> [asset-name]
set -euo pipefail
cd "$(dirname "$0")"
exec python3 upload-apk.py "$@"
