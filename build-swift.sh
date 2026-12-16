#!/bin/sh
set -eu
cd "$(dirname "$0")"
APP=build/Swift/Flurry.app
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp Info.plist "$APP/Contents/"
mkdir -p "$APP/Contents/Resources/Skies"
cp Resources/Skies/*.png "$APP/Contents/Resources/Skies/"
cp Resources/Glide.png Resources/Penguin.png Resources/Flurry.icns Resources/Plow.png "$APP/Contents/Resources/"
mkdir -p "$APP/Contents/Resources/Artwork"
cp Artwork/Icon.png "$APP/Contents/Resources/Artwork/"
xcrun swiftc -O -module-cache-path "$PWD/build/cache" Sources/Flurry.swift -o "$APP/Contents/MacOS/Flurry"
codesign --force --sign - "$APP"
codesign --verify --strict "$APP"
ditto -c -k --keepParent "$APP" build/Swift/Flurry.zip
