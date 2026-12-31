#!/usr/bin/env bash
# Build SplitService.app and a .dmg with it inside. Run it on a Mac:
#
#     platforms/macos/build.sh
#
# Needs uv (brew install uv). The result is dist/SplitService-<version>-macos-<arch>.dmg.
# The app is not signed or notarized yet, so macOS shows a warning the first time it is opened
# (right-click the app and choose Open). Signing belongs in the release workflow.
set -euo pipefail
cd "$(dirname "$0")/../.."

uv run --extra build pyinstaller --noconfirm platforms/splitservice.spec

version=$(uv run python -c "import splitservice; print(splitservice.__version__)")
dmg="dist/SplitService-${version}-macos-$(uname -m).dmg"

# The disk image shows the app next to a shortcut to the Applications folder to drag it onto.
staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
cp -R dist/SplitService.app "$staging/"
ln -s /Applications "$staging/Applications"

rm -f "$dmg"
hdiutil create -volname "SplitService" -srcfolder "$staging" -format UDZO -ov "$dmg"
echo "Built $dmg"
