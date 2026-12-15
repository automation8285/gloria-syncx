#!/bin/bash
# Build SyncX-x.y.z.dmg from dist/SyncX.app (drag to Applications).
set -euo pipefail
VERSION="${SYNCX_VERSION:-3.0.0}"
cd "$(dirname "$0")/../.."
STAGE="$(mktemp -d)"
cp -R dist/SyncX.app "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SyncX $VERSION" -srcfolder "$STAGE" -ov -format UDZO "dist/SyncX-$VERSION.dmg"
echo "dist/SyncX-$VERSION.dmg"
