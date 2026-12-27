"""Generate the GloryDial Studio Windows application icon using Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "glorydial.ico"
SIZE = 1024


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def vertical_gradient(size, top, bottom):
    image = Image.new("RGBA", (size, size))
    pixels = image.load()
    for y in range(size):
        color = lerp(top, bottom, y / max(1, size - 1))
        for x in range(size):
            pixels[x, y] = color
    return image


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    im = vertical_gradient(SIZE, (7, 25, 55, 255), (1, 7, 20, 255))
    d = ImageDraw.Draw(im, "RGBA")

    # Rounded app tile and subtle inner rim.
    d.rounded_rectangle((18, 18, 1006, 1006), radius=220, fill=(4, 17, 39, 255),
                        outline=(31, 83, 125, 255), width=18)

    # Watch strap behind the case.
    d.rounded_rectangle((365, 35, 659, 989), radius=105, fill=(8, 24, 48, 255),
                        outline=(36, 61, 91, 255), width=18)
    for y in list(range(75, 235, 25)) + list(range(790, 950, 25)):
        d.line((395, y, 629, y), fill=(31, 58, 88, 150), width=5)

    # Crown.
    d.rounded_rectangle((865, 425, 963, 595), radius=35, fill=(174, 118, 38, 255),
                        outline=(255, 218, 132, 255), width=12)
    for y in range(450, 580, 22):
        d.line((887, y, 943, y), fill=(255, 229, 163, 210), width=7)

    # Metallic watch bezel.
    d.ellipse((91, 91, 933, 933), fill=(7, 13, 27, 255),
              outline=(247, 202, 112, 255), width=34)
    d.ellipse((119, 119, 905, 905), outline=(222, 231, 244, 255), width=9)
    d.ellipse((139, 139, 885, 885), fill=(3, 20, 46, 255),
              outline=(22, 111, 164, 255), width=12)

    # Face radial-like rings.
    d.ellipse((177, 177, 847, 847), outline=(10, 78, 130, 255), width=10)
    d.ellipse((255, 255, 769, 769), outline=(14, 53, 91, 255), width=5)

    # Hour marks.
    cx = cy = SIZE // 2
    import math
    for i in range(60):
        angle = math.radians(i * 6 - 90)
        outer = 354
        inner = 326 if i % 5 == 0 else 340
        x1, y1 = cx + math.cos(angle) * inner, cy + math.sin(angle) * inner
        x2, y2 = cx + math.cos(angle) * outer, cy + math.sin(angle) * outer
        major = i % 5 == 0
        color = (72, 246, 255, 255) if major else (21, 166, 218, 220)
        d.line((x1, y1, x2, y2), fill=color, width=12 if major else 6)
        if major:
            d.ellipse((x2 - 7, y2 - 7, x2 + 7, y2 + 7), fill=(155, 255, 255, 255))

    # Signature golden G, built from a thick open arc and crossbar.
    d.arc((315, 315, 709, 709), start=38, end=322, fill=(255, 203, 104, 255), width=48)
    d.line((512, 512, 705, 512), fill=(255, 203, 104, 255), width=48)
    d.line((512, 512, 512, 512), fill=(255, 240, 190, 255), width=1)

    # Watch hands.
    d.line((512, 512, 340, 405), fill=(255, 224, 153, 255), width=24)
    d.line((512, 512, 713, 370), fill=(255, 224, 153, 255), width=19)
    d.ellipse((479, 479, 545, 545), fill=(5, 20, 42, 255),
              outline=(255, 211, 121, 255), width=14)
    d.ellipse((500, 500, 524, 524), fill=(89, 234, 255, 255))

    # Soft highlight on the upper bezel.
    d.arc((111, 111, 913, 913), start=205, end=330, fill=(255, 255, 255, 115), width=7)

    # Windows ICO with standard multi-resolution frames.
    im.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print(f"Created {OUT}")


if __name__ == "__main__":
    main()
