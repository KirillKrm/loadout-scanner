"""Draws assets/icon.ico. Every size is drawn on its own pixel grid (whole-pixel strokes and
positions), so the small ones stay sharp instead of being a blurred copy of the big one.
Run:  .venv\\Scripts\\python.exe launcher\\make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 64, 256)   # incl. taskbar sizes at 100-200% scaling
K = 8                                            # drawn K times larger, then reduced: smooth edges
TOP, BOTTOM = (62, 80, 152), (27, 35, 84)        # background, top to bottom
WHITE, GOLD = (255, 255, 255, 255), (255, 201, 77, 255)


def draw(n):
    big = n * K
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    # background: rounded square with a vertical gradient
    grad = Image.new("RGBA", (1, big))
    for y in range(big):
        t = y / (big - 1)
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=round(n * 0.2) * K, fill=255)
    img.paste(grad.resize((big, big)), (0, 0), mask)
    d = ImageDraw.Draw(img)

    # frame corners: whole-pixel stroke, inset and arm length
    w = max(2, round(n / 12)) if n >= 20 else 2
    inset = max(2, round(n * 0.15))
    arm = max(w + 2, round(n * 0.25))
    r = (w * K) // 2 if n >= 48 else 0            # rounded ends only where there are pixels for them
    a, b = inset, n - inset
    for x0, x1, y0, y1 in ((a, a + arm, a, a + w), (a, a + w, a, a + arm),          # top left
                           (b - arm, b, a, a + w), (b - w, b, a, a + arm),          # top right
                           (a, a + arm, b - w, b), (a, a + w, b - arm, b),          # bottom left
                           (b - arm, b, b - w, b), (b - w, b, b - arm, b)):         # bottom right
        d.rounded_rectangle((x0 * K, y0 * K, x1 * K - 1, y1 * K - 1), radius=r, fill=WHITE)

    # four-pointed star in the middle; fatter at small sizes so it does not turn into a cross
    c = big / 2
    outer = round(n * (0.30 if n <= 24 else 0.27)) * K
    inner = outer * (0.42 if n <= 24 else 0.30)
    pts = []
    for i, (dx, dy) in enumerate(((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))):
        rad = outer if i % 2 == 0 else inner * 0.7071
        pts.append((c + dx * rad, c + dy * rad))
    d.polygon(pts, fill=GOLD)
    return img.resize((n, n), Image.BOX)        # plain averaging: no dark fringes around the white


def main():
    images = [draw(n) for n in SIZES]
    out = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
    images[-1].save(out, format="ICO", append_images=images[:-1], sizes=[(n, n) for n in SIZES])
    print(out)


if __name__ == "__main__":
    main()
