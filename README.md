<p align="center"><img src="Artwork/Icon.png" width="144" alt="Flurry snowman"></p>

# Flurry

Flurry is a native macOS menu bar app that brings interactive snowfall to your desktop. Snow settles on window edges, moves with them and falls when a window gets narrower. Inspired by [Snowy Mac](https://snowymac.app), Flurry uses Swift and AppKit.

## Play with the snow

- Open the snowflake menu to change the weather, adjust intensity, turn on festive lights or pause.
- Choose **Snow** and leave **Behind Windows** off. Drag through accumulated snow to roll a ball. Roll it through more snow to grow it, up to 30 points across.
- Stack three balls from largest to smallest to build a snowman. Throw a ball at it to knock it apart. Double-click a ball or snowman to remove it.
- Choose **Send Snowplow** and drag the truck onto a window. The blade starts at the pointer and clears to the right. Snow spills over the edge and the truck waits there until you move it or the window disappears.

## Build on macOS

Install Xcode Command Line Tools, then run these commands from the repository root.

```sh
./build.sh
open build/Flurry.app
```

The script compiles for the local Mac, signs the bundle ad hoc and creates `build/Flurry.zip`. You can copy the app to Applications. The app is not notarized. The release build targets Apple silicon and was tested on macOS 27.2.1.

## Test

From a logged-in macOS desktop, run the following command. The app briefly displays its overlay, tests the snow, truck and snowball interactions, then exits.

```sh
build/Flurry.app/Contents/MacOS/Flurry --test
```

## How it works

Flurry reads on-screen window bounds through Core Graphics and draws transparent overlays. It uses approximate corner radii and stores preferences locally. The editable SVG drawings are in `Artwork`. The build uses the pre-rendered files in `Resources`.
