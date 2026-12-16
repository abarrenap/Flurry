<p align="center"><img src="Artwork/Icon.png" width="144" alt="Flurry snowman"></p>

# Flurry

Flurry is a desktop app for macOS, Windows and Linux (X11) that brings interactive snowfall to your desktop. Snow settles on window edges, moves with them and falls when a window gets narrower. Inspired by [Snowy Mac](https://snowymac.app), Flurry uses Python and Qt on all three platforms.

## Downloads

Choose an archive from [GitHub Releases](https://github.com/abarrenap/Flurry/releases/latest). The Windows and Linux ports are a first public beta. No separate Python installation is needed for the packaged versions.

| Platform | Archive | Getting started |
| --- | --- | --- |
| Windows x64 | `Flurry-Windows-x64.exe` | Double-click the standalone executable. No installation or extraction is required. Right-click the tray icon for controls, or click Pip on the desktop to open the same menu next to him. |
| Linux x86-64 | `Flurry-Linux-X11-x64.tar.gz` | Use an X11 session with compositing and an EWMH window manager. Extract the archive and run `./Flurry/Flurry`. |
| macOS Apple silicon | `Flurry-macOS-arm64.zip` | Extract and move Flurry.app into Applications. Open the Flurry icon in the menu bar. |

The Windows executable is unsigned. The macOS build is ad hoc signed. Linux uses the Qt XCB plugin and requires system graphics libraries. Wayland sessions are unsupported. The Linux package is built on Ubuntu 22.04. On minimal Ubuntu installations, install the following runtime packages if missing.

```sh
sudo apt install libegl1 libgl1 libx11-xcb1 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libxkbcommon-x11-0
```

The desktop ports approximate window corners. The **Flakes behind windows** switch masks falling flakes over detected windows. Flurry rebuilds its overlays when the display layout or scaling changes.

## Play with the snow

- Open Flurry from the menu bar or system tray, or click Pip, to change the weather, adjust intensity, turn on festive lights or pause. Select **Weather** to browse the ten illustrated scenes. Pick an intensity, turn on window lights or pause directly in the main panel.
- Choose **Real Weather > Match Real Weather** to follow the current conditions in your city. Choose **Set City...** to find your city. It uses Open-Meteo, needs no account or API key and asks for no location permission. Pip announces weather changes with a small note above him; turn this off with **Pip Notices**.
- Choose **Snow**. Drag through accumulated snow to roll a ball. The ball collects snow across its full width. **Limit snowballs to 30** caps the diameter at 30 logical pixels by default. Switch it off for unlimited growth. Move the pointer through a drift without clicking to brush snow aside. Balls collide and push each other instead of passing through. Snow hangs over window corners, slides off tall piles and drips in chunks onto windows below.
- Click **Snowmen** to switch styles. **Classic** (default) takes three balls, largest at the bottom and smallest on top. **Quirky** accepts two to four balls of any size and assigns a random design. Flurry remembers your choice. Dragging has inertia: release a ball or a snowman to throw it. A thrown ball knocks a snowman apart. Double-click a ball or snowman to burst it into snow.
- Choose **Send Snowplow** and drag the truck onto a window. The blade starts at the pointer and clears to the right. The blade pushes a pile up to 24 pixels high. Snow spills over the edge and the truck waits there until you move it or the window disappears.

## Meet Pip, your great tit

Pip is a tiny great tit (carbonero común), about 34 pixels tall, who lives on your desktop. He is the friendly face of Flurry and the fastest way to control the app. He sits side-on when perched and is seen from behind when flying; he never faces you head-on.

- **Click Pip** to open the Flurry menu next to him. It is the same menu as the tray icon: change the weather, set intensity, find your city, match real weather, switch window lights, put flakes behind windows, turn on **Calm mode**, pause Flurry or quit. You can also send the snowplow, clear drifts, remove snowballs and snowmen, and hide Pip from the desktop.
- **He hops and flies.** Pip gives two to four quick hops at a time on the snow along the bottom of the screen, on the top edge of an open window or on its bottom edge (sill), then rests, pecks, preens or chirps. Every few seconds he flies to another window top or bottom edge, to a long horizontal line he sees on screen (a divider, a box border, a chat input bar) or down to the snow, leaving tiny footprints when he lands on snow. The ground sits above the Windows taskbar. If you close the window or the line he is perched on disappears, he flies down to the snow. To find those lines, Flurry takes a small local snapshot of each screen every few seconds while Pip chooses where to go; the image is never sent anywhere. There is no branch or perch window: Pip lives directly on your desktop.
- **Grab Pip and throw him.** Drag him with the mouse. A short click opens the Flurry menu; a real drag picks him up and throws him with your motion. He lands on window edges or on the snow, gets dizzy when he hits the ground hard and then shakes it off.
- **He changes outfit with the weather.** In snow he wears a red beanie and scarf, in rain a yellow raincoat hood, in a storm a blue hooded cape, with falling leaves an autumn leaf, with petals a pink flower, with fireflies two glowing lanterns, with meteors a star nightcap, in fog a teal scarf, with clouds a little cloud puff and in clear skies sunglasses. If it is cold he adds a scarf to outfits that have none. He blinks, hops and chirps.
- **He reacts to real snowballs.** Roll a snowball or throw one in Flurry's snow and hit him: the bird is knocked off, tumbles, gets up after a moment and hops or flies away. Pip does not roll snowballs or build snowmen, and his panel has no snowball or snowman buttons; Flurry's own snow, balls and snowmen work as before.
- **Calm mode** turns off his automatic hops and flights: he only rests, pecks, preens and chirps. Turn it on in the Flurry menu.
- **Removing Pip.** Untick **Pip on desktop** in the Flurry menu. Pip disappears without leaving any window behind; tick **Pip on desktop** again to bring him back on the snow.
- **Left-click the tray icon** opens the same Flurry menu. Turn off his weather announcements with **Pip notices**.

## Run from source on macOS, Windows or Linux

Use Python 3.12 in a virtual environment and run the following from the repository root.

```sh
python -m pip install -r desktop/requirements.txt
python desktop/flurry.py
```

Run `python desktop/flurry.py --test` in a graphical session for a short desktop integration test. The [Desktop workflow](.github/workflows/desktop.yml) builds a single executable on Windows and a standalone folder on Linux with PyInstaller, starts the packaged executables and tests window detection, weather rendering, snow transfer, snowball stacking and impacts. The tests use Windows runners and Xvfb with Openbox on Linux. They do not cover every desktop environment or real mouse gesture.

## Penguins and manual driving

Up to three penguins arrive per screen. They waddle along ledges, slide on snow and jump to dodge the truck. Grab a penguin and flick it to throw it. Toggle **Penguins** in the menu to hide them.

Double-click the snowplow to drive it. Use Left and Right to drive. Tap Up to jump over snowballs or land on a nearby higher window. Hold a direction to steer in the air. Drag the truck with the mouse to move between windows while keeping manual control. Drive past a window edge to drop to the next ledge or the ground. Hold the arrow to keep driving after landing, or release it to stop there. The truck stops at screen edges. Double-click it again or press Esc to resume automatic clearing. If it is in the air, it drops to the next ledge.

## Build on macOS

Install Xcode Command Line Tools, then run these commands from the repository root.

```sh
python3 -m pip install -r desktop/requirements.txt pyinstaller==6.16.0
./build.sh
open build/mac/Flurry.app
```

The script creates an ad hoc signed Apple silicon app and `build/Flurry-macOS-arm64.zip`. It is not notarized. The older Swift implementation remains available via `build-swift.sh`. Start with the Python environment described above.

## Test

From a logged-in macOS desktop, run the following command. The app briefly displays its overlay, tests the snow, truck and snowball interactions, then exits.

```sh
build/mac/Flurry.app/Contents/MacOS/Flurry --test
```

## How it works

On macOS, Flurry reads on-screen window bounds through Core Graphics and draws transparent overlays. It uses approximate corner radii and stores preferences locally. The editable SVG drawings are in `Artwork`. The build uses the pre-rendered files in `Resources`. Pip the great tit is drawn and animated with Qt vector paths in `desktop/tit.py`; the avatar and his weather lines live in `desktop/pip_avatar.py`; `Artwork/Pip.svg` and `Artwork/Pip.png` show the design.

Windows uses DWM and Win32 for window positions. Linux reads X11 window geometry through python-xlib. All platforms use [Qt for Python](https://doc.qt.io/qtforpython-6/) and load the packaged Qt libraries dynamically.

The optional **Real Weather** feature reads current conditions from Open-Meteo. Data by [Open-Meteo](https://open-meteo.com/) (CC BY 4.0).

## Publishing

Update the version in Info.plist, commit and push main, then push a matching version tag (for example `git tag v1.4.0 && git push origin v1.4.0`). GitHub Actions builds and tests all three packages on hosted runners. Only after all three pass does the release job publish them with SHA256SUMS.txt. Pull requests and manual workflow runs test without publishing.
