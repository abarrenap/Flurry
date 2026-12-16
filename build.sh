#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Keep the release bundle separate from the Swift reference build.
export PYINSTALLER_CONFIG_DIR="$PWD/build/pyi-cache"
mkdir -p build
python3 -m PyInstaller --clean --noconfirm --windowed --onedir --name Flurry \
  --distpath build/mac --workpath build/objects --target-arch arm64 \
  --osx-bundle-identifier local.desktop.Flurry --icon Resources/Flurry.icns \
  --add-data 'Resources/Skies:Skies' --add-data 'Resources/Glide.png:.' \
  --add-data 'Resources/Penguin.png:.' --add-data 'Resources/Plow.png:.' \
  --add-data 'Artwork/Icon.png:.' --add-data 'Artwork/Pip.png:Artwork' \
  --add-data 'Artwork/Icon.png:Artwork' desktop/flurry.py
APP=build/mac/Flurry.app
plist="$APP/Contents/Info.plist"
plutil -insert LSUIElement -bool true "$plist"
for key in CFBundleVersion CFBundleShortVersionString; do
  plutil -replace "$key" -string "$(plutil -extract "$key" raw Info.plist)" "$plist"
done
codesign --force --sign - "$APP"
codesign --verify --deep --strict "$APP"
ditto -c -k --keepParent "$APP" build/Flurry-macOS-arm64.zip
