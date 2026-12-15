<p align="center"><img src="Artwork/Icon.png" width="144" alt="Flurry snowman"></p>

# Flurry

Flurry is a desktop app for macOS, Windows and Linux (X11) that brings interactive snowfall to your desktop. Snow settles on window edges, moves with them and falls when a window gets narrower. Inspired by [Snowy Mac](https://snowymac.app), Flurry uses Swift and AppKit on macOS and Python with Qt on Windows and Linux.

## Downloads

Choose an archive from [GitHub Releases](https://github.com/abarrenap/Flurry/releases/latest). The Windows and Linux ports are a first public beta. No separate Python installation is needed for the packaged versions.

| Platform | Archive | Getting started |
| --- | --- | --- |
| Windows x64 | `Flurry-Windows-x64.exe` | Double-click the standalone executable. No installation or extraction is required. Right-click the tray icon for controls. |
| Linux x86-64 | `Flurry-Linux-X11-x64.tar.gz` | Use an X11 session with compositing and an EWMH window manager. Extract the archive and run `./Flurry/Flurry`. |
| macOS Apple silicon | `Flurry-macOS-arm64.zip` | Extract and move Flurry.app into Applications. Open the snowflake in the menu bar. |

The Windows executable is unsigned. The macOS build is ad hoc signed. Linux uses the Qt XCB plugin and requires system graphics libraries. Wayland sessions are unsupported. The Linux package is built on Ubuntu 22.04. On minimal Ubuntu installations, install the following runtime packages if missing.

```sh
sudo apt install libegl1 libgl1 libx11-xcb1 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libxkbcommon-x11-0
```

The desktop ports approximate window corners. The **Flakes behind windows** switch masks falling flakes over detected windows. Changes in display layout or scaling may require restarting Flurry.

## Play with the snow

- Open Flurry from the menu bar or system tray. Select **Weather** to browse the ten illustrated scenes. Pick an intensity, turn on window lights or pause directly in the main panel.
- Choose **Snow**. Drag through accumulated snow to roll a ball. Roll it through more snow to grow it, up to 30 points across.
- Stack three balls from largest to smallest to build a snowman. Throw a ball at it to knock it apart. Double-click a ball or snowman to remove it.
- Choose **Send Snowplow** and drag the truck onto a window. The blade starts at the pointer and clears to the right. Snow spills over the edge and the truck waits there until you move it or the window disappears.

## Run from source on Windows or Linux

Use Python 3.12 in a virtual environment and run the following from the repository root.

```sh
python -m pip install -r desktop/requirements.txt
python desktop/flurry.py
```

Run `python desktop/flurry.py --test` in a graphical session for a short desktop integration test. The [Desktop workflow](.github/workflows/desktop.yml) builds a single executable on Windows and a standalone folder on Linux with PyInstaller, starts the packaged executables and tests window detection, weather rendering, snow transfer, snowball stacking and impacts. The tests use Windows runners and Xvfb with Openbox on Linux. They do not cover every desktop environment or real mouse gesture.

## Penguins and manual driving

Up to three penguins arrive per screen. They waddle along ledges, slide on snow and jump to dodge the truck. Grab a penguin and flick it to throw it. Toggle **Penguins** in the menu to hide them.

Double-click the snowplow to drive it. Use Left and Right to drive. Drag the truck with the mouse to move between windows while keeping manual control. Drive past a window edge to drop to the next ledge or the ground. Hold the arrow to keep driving after landing, or release it to stop there. The truck stops at screen edges. Double-click it again or press Esc to resume automatic clearing. If it is in the air, it drops to the next ledge.

## Build on macOS

Install Xcode Command Line Tools, then run these commands from the repository root.

```sh
./build.sh
open build/Flurry.app
```

The script compiles for the local Mac, signs the bundle ad hoc and creates `build/Flurry.zip`. You can copy the app to Applications. The app is not notarized. The macOS release build targets Apple silicon and was tested on macOS 27.2.1.

## Test

From a logged-in macOS desktop, run the following command. The app briefly displays its overlay, tests the snow, truck and snowball interactions, then exits.

```sh
build/Flurry.app/Contents/MacOS/Flurry --test
```

## How it works

On macOS, Flurry reads on-screen window bounds through Core Graphics and draws transparent overlays. It uses approximate corner radii and stores preferences locally. The editable SVG drawings are in `Artwork`. The build uses the pre-rendered files in `Resources`.

Windows uses DWM and Win32 for window positions. Linux reads X11 window geometry through python-xlib. Both ports use [Qt for Python](https://doc.qt.io/qtforpython-6/) and load the packaged Qt libraries dynamically.
