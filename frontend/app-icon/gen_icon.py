"""Generate the agent-apprentice app icon (1024x1024, supersampled 4x).

Original artwork: deep indigo night rounded square + silver-purple four-point
sparkle + amethyst accent star. Colors follow the app palette (oklch hue ~295).
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 4096  # supersample canvas, downscaled to 1024
OUT = Path(__file__).resolve().parent.parent / "app-icon.png"


def oklch(L: float, C: float, h_deg: float) -> tuple[int, int, int]:
    """oklch -> sRGB (0-255), per Bjorn Ottosson's reference implementation."""
    h = math.radians(h_deg)
    a, b = C * math.cos(h), C * math.sin(h)
    l = L + 0.3963377774 * a + 0.2158037573 * b
    m = L - 0.1055613458 * a - 0.0638541728 * b
    s = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l**3, m**3, s**3
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bl = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s

    def enc(x: float) -> int:
        x = min(max(x, 0.0), 1.0)
        return round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055))

    return enc(r), enc(g), enc(bl)


def gradient_image(size: int, top_left: tuple, bottom_right: tuple) -> Image.Image:
    """Smooth diagonal 2-stop gradient via 2x2 bilinear upscale."""
    img = Image.new("RGB", (2, 2))
    img.putpixel((0, 0), top_left)
    img.putpixel((1, 1), bottom_right)
    img.putpixel((0, 1), top_left)
    img.putpixel((1, 0), bottom_right)
    return img.resize((size, size), Image.BILINEAR)


def sparkle_points(cx: float, cy: float, rx: float, ry: float, n: int = 1440):
    """Four-cusped hypocycloid (astroid): the classic concave sparkle."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        pts.append((cx + rx * math.cos(t) ** 3, cy + ry * math.sin(t) ** 3))
    return pts


def main() -> None:
    # ---- background: rounded square, deep indigo night gradient ----
    bg_tl = oklch(0.32, 0.075, 296)
    bg_br = oklch(0.165, 0.05, 288)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, SIZE - 1, SIZE - 1), radius=int(SIZE * 0.225), fill=255
    )
    bg = gradient_image(SIZE, bg_tl, bg_br).convert("RGBA")
    canvas.paste(bg, (0, 0), mask)

    # ---- subtle radial glow behind the main sparkle ----
    glow_src = Image.radial_gradient("L").resize((SIZE, SIZE), Image.BILINEAR)
    glow_alpha = glow_src.point(lambda v: int(max(0.0, 1.0 - v / 255.0 * 1.55) ** 1.7 * 135))
    glow_color = Image.new("RGBA", (SIZE, SIZE), oklch(0.62, 0.14, 300) + (255,))
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    glow.paste(glow_color, (0, 0), glow_alpha)
    canvas.alpha_composite(glow, (0, 0))

    # ---- main sparkle: silver-purple, vertical gradient ----
    cx, cy = SIZE * 0.5, SIZE * 0.505
    big = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    star_mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(star_mask).polygon(
        sparkle_points(cx, cy, SIZE * 0.28, SIZE * 0.34), fill=255
    )
    star_fill = gradient_image(
        SIZE,
        oklch(0.93, 0.028, 300),
        oklch(0.66, 0.105, 292),
    ).convert("RGBA")
    big.paste(star_fill, (0, 0), star_mask)
    canvas.alpha_composite(big)

    # ---- accent star: amethyst, upper right ----
    small = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    sm_mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(sm_mask).polygon(
        sparkle_points(SIZE * 0.795, SIZE * 0.20, SIZE * 0.085, SIZE * 0.105), fill=255
    )
    sm_fill = gradient_image(
        SIZE, oklch(0.80, 0.13, 305), oklch(0.62, 0.17, 305)
    ).convert("RGBA")
    small.paste(sm_fill, (0, 0), sm_mask)
    canvas.alpha_composite(small)

    # ---- tiny companion star: lower left, dim silver ----
    tiny = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    t_mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(t_mask).polygon(
        sparkle_points(SIZE * 0.225, SIZE * 0.775, SIZE * 0.052, SIZE * 0.064), fill=255
    )
    t_fill = Image.new("RGBA", (SIZE, SIZE), oklch(0.72, 0.06, 298) + (255,))
    tiny.paste(t_fill, (0, 0), t_mask)
    canvas.alpha_composite(tiny)

    # ---- finish: soften 1px, downsample ----
    canvas = canvas.filter(ImageFilter.GaussianBlur(1.2))
    out = canvas.resize((1024, 1024), Image.LANCZOS)
    out.save(OUT)
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
