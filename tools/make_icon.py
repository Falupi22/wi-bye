"""Draws the Wi-Bye icon (assets/app_icon.png + .ico). Run: python tools/make_icon.py"""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def gradient(size, top, bottom):
    img = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(img)
    for y in range(size):
        t = y / (size - 1)
        draw.line([(0, y), (size, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    return img


def draw_icon() -> Image.Image:
    s = SIZE
    # Rounded-square tile, blue gradient matching the app accent (#2563eb).
    tile = gradient(s, (59, 130, 246), (29, 78, 216))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40, 40, s - 40, s - 40], radius=230, fill=255)
    icon = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    icon.paste(tile, (0, 0), mask)

    draw = ImageDraw.Draw(icon)
    cx, cy = s * 0.44, s * 0.70  # Wi-Fi source point
    white = (255, 255, 255, 255)
    width = 70
    for radius in (150, 285, 420):
        draw.arc([cx - radius, cy - radius, cx + radius, cy + radius], start=225, end=315, fill=white, width=width)
    draw.ellipse([cx - 55, cy - 55, cx + 55, cy + 55], fill=white)

    # Green badge with a circular "reconnect" arrow, bottom-right.
    bx, by, br = s * 0.73, s * 0.72, 175
    draw.ellipse([bx - br - 22, by - br - 22, bx + br + 22, by + br + 22], fill=(29, 78, 216, 255))
    draw.ellipse([bx - br, by - br, bx + br, by + br], fill=(22, 163, 74, 255))
    # Circular "reconnect" arrow: a 3/4 ring ending at the top, with the head pointing clockwise.
    r = 95
    draw.arc([bx - r, by - r, bx + r, by + r], start=0, end=270, fill=white, width=36)
    tip_y = by - r
    draw.polygon([(bx + 62, tip_y), (bx - 8, tip_y - 52), (bx - 8, tip_y + 52)], fill=white)
    return icon


if __name__ == "__main__":
    icon = draw_icon()
    icon.resize((512, 512), Image.LANCZOS).save(ASSETS / "app_icon.png")
    icon.save(ASSETS / "app_icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", ASSETS / "app_icon.png", "and app_icon.ico")
