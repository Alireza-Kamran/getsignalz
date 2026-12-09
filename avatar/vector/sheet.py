"""Render each vector mark and build the review sheet.

The silhouette row is the gate: a mark that needs two colours to be legible is
not a mark. The 40px column is the second gate -- it is where an avatar lives.
"""
import os, pathlib
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw, ImageFont
import marks

HERE = pathlib.Path(__file__).parent
OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
SIZE = 1024
F = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", s)


def shoot():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox", "--force-color-profile=srgb"])
        pg = b.new_page(viewport={"width": SIZE, "height": SIZE}, device_scale_factor=1)
        for k in marks.NAMES:
            for suffix in ("", "-mono"):
                f = HERE / f"{k}{suffix}.html"
                pg.goto(f.as_uri()); pg.wait_for_timeout(180)
                pg.screenshot(path=str(OUT / f"{k}{suffix}.png"))
        b.close()
    print("  rendered", len(marks.NAMES) * 2)


def circ(im):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse([0, 0, im.size[0]-1, im.size[1]-1], fill=255)
    o = Image.new("RGBA", im.size, (0, 0, 0, 0)); o.paste(im.convert("RGB"), (0, 0), m)
    return o


def sheet():
    sizes = [200, 96, 64, 40]
    ROW, W = 250, 1180
    keys = list(marks.NAMES)
    sh = Image.new("RGB", (W, ROW * len(keys) + 20), (22, 24, 28))
    d = ImageDraw.Draw(sh)
    for r, k in enumerate(keys):
        y = r * ROW + 14
        if r % 2:
            d.rectangle([0, y - 14, W, y + ROW - 14], fill=(28, 30, 35))
        d.text((22, y + 10), k, font=F(30), fill=(236, 240, 246))
        d.text((22, y + 48), marks.NAMES[k], font=F(15), fill=(140, 150, 162))
        col = Image.open(OUT / f"{k}.png")
        mono = Image.open(OUT / f"{k}-mono.png")
        x = 150
        for s in sizes:
            im = circ(col.resize((s, s), Image.LANCZOS))
            sh.paste(im, (x, y + 12), im)
            d.text((x, y + 218), f"{s}px", font=F(13), fill=(120, 128, 138))
            x += max(s, 62) + 34
        # the acceptance gate: same mark, one colour
        d.rectangle([x + 10, y + 6, x + 226, y + 222], fill=(244, 246, 249))
        for s, dx in ((110, 20), (56, 146)):
            im = circ(mono.resize((s, s), Image.LANCZOS))
            sh.paste(im, (x + 10 + dx, y + 14 + (110 - s) // 2), im)
        d.text((x + 20, y + 200), "one colour", font=F(13), fill=(90, 98, 108))
    sh.save(OUT / "sheet.png")
    print("  sheet ->", OUT / "sheet.png", sh.size)


if __name__ == "__main__":
    shoot(); sheet()
