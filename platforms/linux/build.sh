#!/usr/bin/env bash
# Build the Linux packages: a .deb, an .rpm and an AppImage. Run it on Linux:
#
#     platforms/linux/build.sh
#
# Needs: uv, and libportaudio2 (Debian/Ubuntu) or portaudio (Fedora) installed on the build machine.
# Each package is built only if its tool is installed, and the script says which ones it skipped:
#   .deb and .rpm   fpm            https://fpm.readthedocs.io
#   AppImage        appimagetool   https://github.com/AppImage/appimagetool
# Build on the oldest distribution you want to support. The bundle needs a glibc at least as new as the
# one it was built with.
set -euo pipefail
cd "$(dirname "$0")/../.."

uv run --extra build pyinstaller --noconfirm platforms/splitservice.spec

version=$(uv run python -c "import splitservice; print(splitservice.__version__)")
arch=$(uname -m)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# deb and rpm: the bundle in /opt, a command in /usr/bin, and the launcher entry with its icons.
if command -v fpm > /dev/null; then
    root="$work/root"
    mkdir -p "$root/opt" "$root/usr/bin" "$root/usr/share/applications" "$root/usr/share/icons"
    cp -R dist/splitservice "$root/opt/splitservice"
    ln -s /opt/splitservice/splitservice "$root/usr/bin/splitservice"
    install -m 644 platforms/linux/splitservice.desktop "$root/usr/share/applications/"
    cp -R platforms/linux/icons/hicolor "$root/usr/share/icons/hicolor"
    for type in deb rpm; do
        if [ "$type" = deb ]; then
            depends=(--depends "libasound2t64 | libasound2" --depends libxcb-cursor0)
        else
            depends=(--depends alsa-lib --depends xcb-util-cursor)
        fi
        fpm -s dir -t "$type" -n splitservice -v "$version" \
            --license GPL-3.0-or-later \
            --description "Record a church service and split it into separate tracks." \
            "${depends[@]}" -p dist/ -C "$root" .
    done
else
    echo "fpm not found: skipped the .deb and .rpm"
fi

# AppImage: one file that runs without installing.
if command -v appimagetool > /dev/null; then
    appdir="$work/SplitService.AppDir"
    mkdir -p "$appdir/usr"
    cp -R dist/splitservice "$appdir/usr/splitservice"
    printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/splitservice/splitservice" "$@"\n' > "$appdir/AppRun"
    chmod +x "$appdir/AppRun"
    cp platforms/linux/splitservice.desktop "$appdir/"
    cp platforms/linux/icons/hicolor/256x256/apps/splitservice.png "$appdir/"
    ln -s splitservice.png "$appdir/.DirIcon"
    ARCH="$arch" appimagetool "$appdir" "dist/SplitService-${version}-linux-${arch}.AppImage"
else
    echo "appimagetool not found: skipped the AppImage"
fi
