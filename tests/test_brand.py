#!/usr/bin/env python3
"""Official RemotelyDEX logo, theme variants, and PWA asset verification."""
import json
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import struct

def png_dimensions(path: pathlib.Path) -> tuple[int, int]:
    """Read PNG dimensions from IHDR without adding an imaging dependency to CI."""
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Invalid PNG file: {path}")
    return struct.unpack(">II", header[16:24])


ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "web"
BRAND = WEB / "assets" / "brand"


def run_brand_checks():
    MANIFEST = json.loads((WEB / "manifest.webmanifest").read_text())
    INDEX = (WEB / "index.html").read_text()
    APPJS = (WEB / "assets" / "app.js").read_text()
    APPCSS = (WEB / "assets" / "app.css").read_text()

    passed = failed = 0

    def check(name, ok):
        nonlocal passed, failed
        if ok:
            passed += 1
            print("  PASS ", name)
        else:
            failed += 1
            print("  FAIL ", name)

    for v in ("light", "dark"):
        f = BRAND / f"brand-{v}.svg"
        check(f"{v} brand SVG exists", f.exists())
        if f.exists():
            root = ET.parse(f).getroot()
            check(f"{v} brand SVG viewBox is 0 0 64 64", root.get("viewBox") == "0 0 64 64")
            check(f"{v} brand SVG width/height 64", root.get("width") == "64" and root.get("height") == "64")
            check(f"{v} brand SVG root fill none", root.get("fill") == "none")
            colors = set()
            for el in root.iter():
                for a in ("fill", "stroke"):
                    val = el.get(a)
                    if val and val != "none":
                        colors.add(val.upper())
            expected = "#000000" if v == "light" else "#FFFFFF"
            check(f"{v} brand SVG uses only {expected}", colors == {expected})

    check("light and dark brand SVGs differ only by color",
          (BRAND / "brand-dark.svg").read_text().replace("#FFFFFF", "#000000") == (BRAND / "brand-light.svg").read_text())
    check("no CSS filter recolouring on .brand", not re.search(r"\.brand[^}]*\{[^}]*filter:", APPCSS.replace("\n", " ")))
    check(".lgo container has transparent background (no white box)", re.search(r"\.lgo\{[^}]*background:transparent", APPCSS) is not None and "background:var(--tx)" not in APPCSS.split(".lgo{")[1].split("}")[0])
    check("app.js renders <img> brand referencing brand-light/dark SVGs", "<img class=\"${cls}\"" in APPJS and "assets/brand/brand-${eff() === 'lt' ? 'light' : 'dark'}.svg" in APPJS)
    check("app.js default theme is Auto", "t: 'au'" in APPJS)
    check("brand markup present in app.js", "brandImg()" in APPJS and "img.brand" in APPJS)

    icons = MANIFEST["icons"]
    check("manifest has light and dark icons", any("light" in i["src"] for i in icons) and any("dark" in i["src"] for i in icons))
    check("manifest has maskable 512 icons", any(i.get("purpose") == "maskable" and "maskable-512" in i["src"] for i in icons))
    for i in icons:
        p = WEB / i["src"]
        check(f"manifest asset exists: {i['src']}", p.exists())
        if p.exists():
            actual = png_dimensions(p)
            expect = tuple(int(x) for x in i["sizes"].split("x"))
            check(f"{i['src']} size == {i['sizes']}", actual == expect)

    for v in ("light", "dark"):
        for sz in (16, 32, 48, 180, 192, 512):
            check(f"icon-{v}-{sz}.png exists", (BRAND / f"icon-{v}-{sz}.png").exists())

    check("index links brand SVGs", "assets/brand/brand-light.svg" in INDEX and "assets/brand/brand-dark.svg" in INDEX)
    check("index links apple-touch-icons", "assets/brand/icon-light-180.png" in INDEX and "assets/brand/icon-dark-180.png" in INDEX)
    check("index has favicon 16/32", "icon-light-16.png" in INDEX and "icon-light-32.png" in INDEX)
    check("index has viewport-fit=cover", "viewport-fit=cover" in INDEX)

    print(f"\n{passed} passed, {failed} failed")
    return failed == 0


def test_brand_assets():
    assert run_brand_checks()


if __name__ == "__main__":
    sys.exit(0 if run_brand_checks() else 1)
