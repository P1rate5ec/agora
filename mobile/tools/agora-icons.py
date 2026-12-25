#!/usr/bin/env python3
"""Draws the app's icons and launch images from Agora's logo (infra/branding/logo/agora-mark.svg).

Run from anywhere, after the logo changes: python3 mobile/tools/agora-icons.py   (needs Pillow)
Writes the iPhone icon (light, dark and tinted), the launch mark, and Android's icon and notification glyph.
"""
import json
import re
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw

MOBILE = Path(__file__).resolve().parents[1]
LOGO = MOBILE.parent / "infra/branding/logo/agora-mark.svg"
ASSETS = MOBILE / "ios/Runner/Assets.xcassets"
RES = MOBILE / "android/app/src/main/res"
SVG = "{http://www.w3.org/2000/svg}"

BACKGROUND = "#15111e"  # the logo's own square (agora-app-icon.svg)
DUSK = ("#bb9af7", "#f479b8")  # lines, dots: on dark
LIGHT = ("#6b3fc6", "#b02a73")  # on light (theme.dart: primary, pink)
W, H = 80, 92  # the logo's viewBox
SS = 4  # drawn this much larger, then scaled down, for smooth edges


def logo():
    root = ElementTree.parse(LOGO).getroot()
    assert root.get("viewBox") == f"0 0 {W} {H}"
    paths = [p.get("d") for p in root.iter(f"{SVG}path")]
    lines = [[tuple(map(float, pt.split())) for pt in re.split(r"[ML]", d) if pt.strip()] for d in paths]
    dots = [tuple(float(c.get(k)) for k in ("cx", "cy", "r")) for c in root.iter(f"{SVG}circle")]
    width = float(next(g for g in root.iter(f"{SVG}g") if g.get("stroke-width")).get("stroke-width"))
    return paths, lines, dots, width


PATHS, LINES, DOTS, STROKE = logo()


def draw(size, mark_height, colors, background=None):
    """The mark centred on a square; transparent without a background. `mark_height` is a share of the square."""
    n = size * SS
    img = Image.new("RGBA", (n, n), background or (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = n * mark_height / H
    ox, oy = (n - W * k) / 2, (n - H * k) / 2

    def disc(x, y, r, color):
        x, y, r = ox + x * k, oy + y * k, r * k
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    for line in LINES:
        d.line([(ox + x * k, oy + y * k) for x, y in line], fill=colors[0], width=round(STROKE * k))
        for x, y in line:  # round ends and corners
            disc(x, y, STROKE / 2, colors[0])
    for x, y, r in DOTS:
        disc(x, y, r, colors[1])
    out = img.resize((size, size), Image.LANCZOS)
    return out.convert("RGB") if background else out  # the store refuses an icon with transparency


def write_json(path, data):
    path.write_text(json.dumps({**data, "info": {"author": "xcode", "version": 1}}, indent=2) + "\n")


def appearance(value):
    return {"appearances": [{"appearance": "luminosity", "value": value}]}


def ios_icon():
    out = ASSETS / "AppIcon.appiconset"
    for old in out.glob("*.png"):
        old.unlink()
    share = 6 * H / 1024  # as in agora-app-icon.svg
    draw(1024, share, DUSK, BACKGROUND).save(out / "AppIcon.png", optimize=True)
    draw(1024, share, DUSK).save(out / "AppIcon-dark.png", optimize=True)
    draw(1024, share, ("#ffffff", "#b8b8b8"), "#000000").convert("L").save(out / "AppIcon-tinted.png", optimize=True)
    one = {"idiom": "universal", "platform": "ios", "size": "1024x1024"}
    write_json(out / "Contents.json", {"images": [
        {**one, "filename": "AppIcon.png"},
        {**one, **appearance("dark"), "filename": "AppIcon-dark.png"},
        {**one, **appearance("tinted"), "filename": "AppIcon-tinted.png"}]})


def ios_launch():
    out = ASSETS / "LaunchMark.imageset"
    out.mkdir(exist_ok=True)
    images = []
    for name, colors, extra in (("LaunchMark", LIGHT, {}), ("LaunchMark-dark", DUSK, appearance("dark"))):
        for scale in (1, 2, 3):
            file = f"{name}@{scale}x.png"
            draw(112 * scale, 1, colors).save(out / file, optimize=True)
            images.append({"idiom": "universal", "scale": f"{scale}x", "filename": file, **extra})
    write_json(out / "Contents.json", {"images": images})


def vector(name, dp, mark_dp, colors, comment):
    """An Android vector drawable of the mark, centred on a dp x dp square."""
    k = mark_dp / H
    parts = [f'    <path android:pathData="{p}" android:strokeColor="{colors[0]}" android:strokeWidth="{STROKE:g}"\n'
             '      android:strokeLineCap="round" android:strokeLineJoin="round"/>' for p in PATHS]
    for x, y, r in DOTS:
        ring = f"M{x - r:g},{y:g}a{r:g},{r:g} 0 1,0 {2 * r:g},0a{r:g},{r:g} 0 1,0 {-2 * r:g},0z"
        parts.append(f'    <path android:pathData="{ring}" android:fillColor="{colors[1]}"/>')
    (RES / "drawable" / name).write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<!-- AGORA: {comment} Made by tools/agora-icons.py. -->
<vector xmlns:android="http://schemas.android.com/apk/res/android"
  android:width="{dp}dp" android:height="{dp}dp" android:viewportWidth="{dp}" android:viewportHeight="{dp}">
  <group android:scaleX="{k:.4f}" android:scaleY="{k:.4f}"
    android:translateX="{(dp - W * k) / 2:.3f}" android:translateY="{(dp - H * k) / 2:.3f}">
""" + "\n".join(parts) + "\n  </group>\n</vector>\n")


def android():
    vector("ic_launcher_foreground.xml", 108, 48, DUSK, "launcher icon, inside the part every icon shape shows.")
    vector("ic_launcher_monochrome.xml", 108, 48, ("#ffffff", "#ffffff"), "launcher icon for themed icons.")
    for density, px in (("mdpi", 24), ("hdpi", 36), ("xhdpi", 48), ("xxhdpi", 72), ("xxxhdpi", 96)):
        # Notification icons are white on nothing; the system colours them.
        draw(px, 22 / 24, ("#ffffff", "#ffffff")).save(
            RES / f"drawable-{density}/zulip_notification.webp", lossless=True)


if __name__ == "__main__":
    ios_icon()
    ios_launch()
    android()
