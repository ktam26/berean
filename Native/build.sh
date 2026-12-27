#!/bin/bash
# Build either the compact offline reader or the larger Emmaus edition.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
revision=d896711fb071372fb7e11ed584e83a4127e093f0
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
src="$work/emmaus"
edition=emmaus
if [[ "${1:-}" == "--reader" ]]; then edition=reader; shift; fi
if [[ "$edition" == reader && -n "${EMMAUS_FILES:-}" ]]; then
    # Use only the Emmaus files needed by the compact reader, even in a non-git archive.
    src="$EMMAUS_FILES"
    (cd "$src" && shasum -a 256 -c - <<'HASH'
79b07b9ffd499e747c75c312f6534fa9c82d6b5aacd6a1d7200f316474ae123e  Sources/Emmaus/Database.swift
88665083b856e7d4ce6081f533f177d59bb669e35a2d78165e75c42b3841ce82  Sources/Emmaus/Theme.swift
881003d6df5aa541a5ccba4dbdd109a13b384eceee3035fb918acb8d9771b322  LICENSE
1c1714b38d396f265318b01b6bae4e545777a6a642fec84fda95e44574397383  NOTICE
0bf14d5fc57ad9d31c8f53711c08e64a76f3aa72f4f8f159e925ed7777575246  DATA-LICENSES.md
HASH
    )
elif [[ -n "${EMMAUS_CHECKOUT:-}" ]]; then
    test "$(git -C "$EMMAUS_CHECKOUT" rev-parse HEAD)" = "$revision"
    mkdir "$src"
    git -C "$EMMAUS_CHECKOUT" archive HEAD | tar xf - -C "$src"
else
    git init -q "$src"
    git -C "$src" fetch --depth=1 https://github.com/helioryn/emmaus.git "$revision"
    git -C "$src" checkout -q --detach "$revision"
fi
app="$work/Berean.app"
res="$app/Contents/Resources"
bin="$app/Contents/MacOS/Berean"
mkdir -p "$res" "$app/Contents/MacOS" "$work/AppIcon.iconset"
if [[ -n "${BEREAN_DB_SOURCE:-}" ]]; then
    test "$#" = 0 || { echo "Use a prepared database or importer arguments, not both." >&2; exit 2; }
    cp "$BEREAN_DB_SOURCE" "$res/research.sqlite"
else
    python3 Research/corpus.py "$res/research.sqlite" "$@"
fi
python3 Native/prepare.py "$res/research.sqlite"
export CLANG_MODULE_CACHE_PATH="${CLANG_MODULE_CACHE_PATH:-$work/cache}"
export SDKROOT="${EMMAUS_SDK:-$(xcrun --sdk macosx --show-sdk-path)}"
target="$(uname -m)-apple-macosx14.0"
swiftc -target "$target" "$src/Sources/Emmaus/Database.swift" Native/BereanQuery.swift Native/QueryTest.swift -o "$work/check"
"$work/check" "$res/research.sqlite"
swift Native/icon.swift "$work/AppIcon.iconset"
python3 Native/icon.py "$work/AppIcon.iconset" "$res/AppIcon.icns"
cp "$src"/{NOTICE,LICENSE,DATA-LICENSES.md} "$res/"
cp Native/README.md "$res/Berean.md"
cp Research/DATA.md "$res/Research.md"
if [[ -f Research/LEXICON.md ]]; then cp Research/LEXICON.md "$res/"; fi
if [[ "$edition" == reader ]]; then
    swiftc -target "$target" -O "$src"/Sources/Emmaus/{Database,Theme}.swift Native/{Reader,BereanQuery,BereanResearch}.swift -o "$bin"
else
    python3 Native/apply.py "$src"
    if [[ -n "${EMMAUS_DB_SOURCE:-}" ]]; then
        cp "$EMMAUS_DB_SOURCE" "$res/bible.db"
    else
        curl -fLsS --retry 3 -o "$res/bible.db" https://github.com/helioryn/emmaus/releases/download/packs-v3/bible.db
    fi
    echo "cc7b37ea8364fdd6980c94e6c59bfb3b155ddaba27be6dc7644234c0db168147  $res/bible.db" | shasum -a 256 -c -
    cp "$src/Resources/journey-scene-v2.webp" "$res/"
    (cd "$src" && swift build -c release)
    cp "$src/.build/release/Emmaus" "$bin"
fi
python3 - "$app/Contents/Info.plist" "$edition" <<'PY'
import plistlib, sys
with open(sys.argv[1], 'wb') as f:
    plistlib.dump(dict(CFBundleName='Berean', CFBundleDisplayName='Berean', CFBundleExecutable='Berean',
        CFBundleIdentifier='org.berean.localstudy'+('.reader' if sys.argv[2]=='reader' else ''), CFBundlePackageType='APPL', CFBundleIconFile='AppIcon',
        CFBundleShortVersionString='0.2.0', CFBundleVersion='2', LSMinimumSystemVersion='14.0',
        NSHumanReadableCopyright='Based on Emmaus © 2026 Helioryn. See NOTICE and LICENSE.',
        NSHighResolutionCapable=True, NSPrincipalClass='NSApplication'), f)
PY
codesign --force --sign - "$app"
codesign --verify --strict "$app"
mkdir -p "$root/dist"
archive="$root/dist/Berean-mac-$edition-$(uname -m).zip"
ditto -c -k --sequesterRsrc --keepParent "$app" "$archive"
ditto -x -k "$archive" "$work/roundtrip"
codesign --verify --strict "$work/roundtrip/Berean.app"
if [[ "$edition" == reader ]]; then "$work/roundtrip/Berean.app/Contents/MacOS/Berean" --check-library; fi
shasum -a 256 "$archive"
