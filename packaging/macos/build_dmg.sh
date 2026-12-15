#!/bin/bash
# Build SyncX-x.y.z.dmg from dist/SyncX.app (drag to Applications).
set -euo pipefail
VERSION="${SYNCX_VERSION:-3.0.0}"
cd "$(dirname "$0")/../.."
STAGE="$(mktemp -d)"
cp -R "dist/Gloria Sync Manager.app" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "Gloria Sync Manager $VERSION" -srcfolder "$STAGE" -ov -format UDZO "dist/GloriaSyncManager-$VERSION.dmg"
echo "dist/GloriaSyncManager-$VERSION.dmg"
