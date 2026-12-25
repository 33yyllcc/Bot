"""صورة العد التنازلي: طالب بجنطته يصعد جبل، ويوصل القمة بيوم الموعد.

كل ما يگرب الموعد: الطالب يصعد على الدرب، والليل يصير فجر، والشمس تطلع من وراء الجبل.
وبيوم الموعد: على القمة ويه ألعاب نارية.
الرسم كله بالكود (Pillow): ماكو صور جاهزة، ونفس الأرقام تطلع نفس الصورة.
"""

import io
import math
import random
import re
from functools import lru_cache
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from bot.texts import BRAND

FONTS = Path(__file__).parent / "fonts"
LOOK = 1  # يزيد من يتغير الرسم، فالصور القديمة تنرسم من جديد
W, H = 1080, 1350
K = 2  # نرسم بضعف الحجم ونصغر: الحواف تطلع ناعمة

# السما حسب شگد مشينا: (النسبة، فوگ، النص، الأفق)
SKY = ((0.0, (7, 10, 36), (24, 24, 74), (66, 48, 122)),
       (0.35, (15, 18, 66), (62, 40, 122), (170, 82, 132)),
       (0.7, (28, 42, 112), (140, 72, 142), (255, 146, 104)),
       (1.0, (30, 84, 168), (242, 140, 110), (255, 220, 148)))
GOLD, CREAM = (255, 205, 92), (255, 246, 224)
PATH = ((60, 1262), (330, 1236), (690, 1204), (915, 1150), (760, 1096), (470, 1060), (372, 1012), (560, 968), (812, 934),
        (846, 892), (690, 858), (560, 828), (600, 792), (716, 768), (742, 734), (690, 706), (668, 676))
PEAK = PATH[-1]


def mix(one, two, part: float) -> tuple[int, ...]:
    return tuple(round(a + (b - a) * part) for a, b in zip(one, two, strict=True))


def sky_at(part: float) -> list[tuple[int, ...]]:
    for (low, *first), (high, *second) in zip(SKY, SKY[1:], strict=False):
        if part <= high:
            return [mix(a, b, (part - low) / (high - low)) for a, b in zip(first, second, strict=True)]
    return list(SKY[-1][1:])


# ---------------------------------------------------------------- الكتابة

@lru_cache(maxsize=32)
def font(name: str, size: int, weight: int = 0) -> ImageFont.FreeTypeFont:
    made = ImageFont.truetype(FONTS / name, size * K, layout_engine=ImageFont.Layout.BASIC)
    if weight:
        made.set_variation_by_axes([weight])
    return made


def kufi(size: int, weight: int = 700) -> ImageFont.FreeTypeFont:
    return font("NotoKufiArabic-VF.ttf", size, weight)


def shaped(text: str) -> str:
    """الحروف موصولة ومن اليمين، بدون ما السيرفر يحتاج مكتبة نظام. والإيموجي تنشال: الخط ما بيه رسمها."""
    plain = re.sub(r"[^\w\s\u0600-\u06ff!-~«»،؛؟…·-]", "", text)
    return get_display(arabic_reshaper.reshape(" ".join(plain.split())), base_dir="R")


def write(art: Image.Image, place, text: str, face, fill=CREAM, shade: int = 150) -> None:
    """كلام بنص الصورة وياه ظل ناعم، حتى ينقرا فوگ أي سما."""
    x, y = place[0] * K, place[1] * K
    layer = Image.new("L", art.size, 0)
    ImageDraw.Draw(layer).text((x, y + 5 * K), text, font=face, fill=shade, anchor="mm")
    art.paste((8, 8, 32), mask=layer.filter(ImageFilter.GaussianBlur(9 * K)))
    ImageDraw.Draw(art).text((x, y), text, font=face, fill=fill, anchor="mm")


def title_lines(title: str) -> tuple[list[str], int]:
    """الاسم بسطر أو سطرين، والحجم حسب طوله."""
    words = title.split()
    for size in (64, 54, 48, 42, 36, 30):
        face = kufi(size)
        lines, line = [], ""
        for word in words:
            longer = f"{line} {word}".strip()
            if line and face.getlength(shaped(longer)) > (W - 170) * K:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
        if len(lines) <= (1 if size > 50 else 2) and all(face.getlength(shaped(one)) <= (W - 120) * K for one in lines):
            return lines, size
    return [title[:34] + "…"], 38


# ---------------------------------------------------------------- الطبيعة

def ridge(seed: int, left: float, right: float, rough: float, steps: int = 7) -> list[tuple[float, float]]:
    """خط جبال بعيدة، متعرج مثل الطبيعي."""
    dice = random.Random(seed)
    line = [left, right]
    for _ in range(steps):
        line = [value for a, b in zip(line, line[1:], strict=False)
                for value in (a, (a + b) / 2 + dice.uniform(-rough, rough))] + [line[-1]]
        rough *= 0.55
    return [(W * n / (len(line) - 1), y) for n, y in enumerate(line)]


def jagged(seed: int, one, two, rough: float, steps: int = 5) -> list[tuple[float, float]]:
    """حافة صخرية بين نقطتين."""
    dice = random.Random(seed)
    line = [one, two]
    for _ in range(steps):
        fresh = []
        for a, b in zip(line, line[1:], strict=False):
            fresh += [a, ((a[0] + b[0]) / 2 + dice.uniform(-rough, rough), (a[1] + b[1]) / 2 + dice.uniform(-rough, rough))]
        line = [*fresh, line[-1]]
        rough *= 0.52
    return line


def big(points) -> list[tuple[float, float]]:
    return [(x * K, y * K) for x, y in points]


@lru_cache(maxsize=1)
def trail() -> tuple[list[tuple[float, float]], list[float]]:
    """الدرب ناعم، ووياه طول كل نقطة من بدايته."""
    points = [PATH[0], *PATH, PATH[-1]]
    line = []
    for a, b, c, d in zip(points, points[1:], points[2:], points[3:], strict=False):
        for n in range(24):
            t = n / 24
            line.append(tuple(0.5 * (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t * t
                                     + (3 * q - p - 3 * r + s) * t ** 3) for p, q, r, s in zip(a, b, c, d, strict=True)))
    line.append(PEAK)
    far = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        far.append(far[-1] + math.dist(a, b))
    return line, far


def on_trail(part: float) -> tuple[int, tuple[float, float]]:
    line, far = trail()
    index = next(n for n, done in enumerate(far) if done >= part * far[-1])
    return index, line[index]


def depth(y: float) -> float:
    """1 بالگاع، وتصغر كل ما نصعد: الدرب والطالب يصغرون ويه البعد."""
    return 0.42 + 0.58 * max(0.0, min(1.0, (y - PEAK[1]) / (PATH[0][1] - PEAK[1])))


def glow(art: Image.Image, place, radius: float, colour, strength: int) -> None:
    layer = Image.new("L", (W // 4, H // 4), 0)
    x, y, r = place[0] / 4, place[1] / 4, radius / 4
    ImageDraw.Draw(layer).ellipse((x - r, y - r, x + r, y + r), fill=strength)
    art.paste(colour, mask=layer.filter(ImageFilter.GaussianBlur(r * 0.55)).resize(art.size, Image.Resampling.BICUBIC))


def heavens(part: float) -> Image.Image:
    top, middle, low = sky_at(part)
    strip = Image.new("RGB", (1, H))
    for y in range(H):
        share = y / 1000
        strip.putpixel((0, y), mix(top, middle, min(share / 0.55, 1)) if share < 0.55
                       else mix(middle, low, min((share - 0.55) / 0.4, 1)))
    art = strip.resize((W * K, H * K))
    pen, dice = ImageDraw.Draw(art), random.Random(7)
    dark = max(0.0, 1 - part * 1.25)
    for _ in range(170):
        x, y, size = dice.uniform(0, W), dice.uniform(0, 760), dice.choice((1.1, 1.4, 1.8, 2.6))
        shine = dark * dice.uniform(0.35, 1)
        if shine > 0.05:
            here = art.getpixel((int(x * K), int(y * K)))
            pen.ellipse((x * K - size * K, y * K - size * K, x * K + size * K, y * K + size * K),
                        fill=mix(here, (255, 255, 255), shine))
    if dark > 0.15:  # الهلال
        glow(art, (150, 300), 90, (190, 200, 255), int(70 * dark))
        moon = Image.new("L", art.size, 0)
        crescent = ImageDraw.Draw(moon)
        crescent.ellipse((112 * K, 262 * K, 188 * K, 338 * K), fill=int(245 * min(dark * 1.4, 1)))
        crescent.ellipse((132 * K, 248 * K, 208 * K, 324 * K), fill=0)
        art.paste(CREAM, mask=moon)
    rise = (560 - 40 * part, 1010 - 350 * part)  # الشمس من وراء الجبل
    glow(art, rise, 420, mix((255, 120, 90), (255, 214, 130), part), int(60 + 150 * part))
    glow(art, rise, 190, (255, 232, 170), int(40 + 190 * part))
    pen.ellipse(big([(rise[0] - 74, rise[1] - 74), (rise[0] + 74, rise[1] + 74)])[0]
                + big([(rise[0] + 74, rise[1] + 74)])[0], fill=mix((255, 170, 110), (255, 246, 208), part))
    return art


def mountains(art: Image.Image, part: float) -> None:
    pen = ImageDraw.Draw(art)
    _, middle, low = sky_at(part)
    for seed, left, right, rough, share in ((3, 890, 850, 120, 0.72), (11, 980, 930, 110, 0.5)):
        colour = mix((20, 20, 58), mix(middle, low, 0.5), share)
        pen.polygon(big([*ridge(seed, left, right, rough), (W, H), (0, H)]), fill=colour)
    mist = Image.new("L", (1, H), 0)
    for y in range(840, 1120):
        mist.putpixel((0, y), int(95 * math.sin((y - 840) / 280 * math.pi)))
    art.paste(low, mask=mist.resize(art.size))
    # الجبل الكبير: وجه مضوّي ووجه بالظل
    west = jagged(5, (-60, 1250), PEAK, 34)
    east = jagged(9, PEAK, (1140, 1130), 34)
    body, lit = mix((30, 30, 74), (74, 66, 118), part), mix((52, 48, 104), (214, 128, 116), part)
    pen.polygon(big([*west, *east, (1140, H), (-60, H)]), fill=body)
    spine = jagged(21, PEAK, (610, 1300), 46)
    pen.polygon(big([*west, *spine, (-60, 1300)]), fill=lit)
    for seed, start, end, wide in ((31, (560, 905), (250, 1190), 60), (32, (430, 1010), (120, 1250), 44),
                                   (33, (770, 800), (960, 1130), 60), (34, (700, 860), (780, 1230), 40)):
        fold = jagged(seed, start, end, 18)
        shade = mix(body, lit, 0.55) if end[0] < 610 else mix(body, (12, 12, 40), 0.35)
        pen.polygon(big([*fold, (end[0] + wide, end[1] + 20)]), fill=shade)
    snow = mix((150, 156, 214), (255, 246, 236), part)
    cap = [PEAK, *[point for point in west[::-1] if point[1] < 800], (582, 790), (606, 826), (630, 782), (654, 838),
           (676, 790), (700, 846), (722, 794), (748, 814), *[point for point in east[::-1] if point[1] < 790]]
    pen.polygon(big(cap), fill=snow)
    shadow = [PEAK, (654, 838), (676, 790), (700, 846), (722, 794), (748, 814),
              *[point for point in east[::-1] if point[1] < 790]]
    pen.polygon(big(shadow), fill=mix(snow, body, 0.38))


def road(art: Image.Image, part: float) -> None:
    """اللي انمشى: خط ذهبي مضوّي. والباقي: نقاط بيضة."""
    line, _ = trail()
    here, _ = on_trail(part)
    if here:
        shine = Image.new("L", (W // 2, H // 2), 0)
        ImageDraw.Draw(shine).line([(x / 2, y / 2) for x, y in line[:here + 1]], fill=210, width=9, joint="curve")
        art.paste((255, 168, 64), mask=shine.filter(ImageFilter.GaussianBlur(7)).resize(art.size, Image.Resampling.BICUBIC))
    pen = ImageDraw.Draw(art)
    for (x, y) in line[:here + 1]:
        size = 6.4 * depth(y) * K
        pen.ellipse((x * K - size, y * K - size, x * K + size, y * K + size), fill=GOLD)
    gone = 0.0
    for a, b in zip(line[here:], line[here + 1:], strict=False):
        gone += math.dist(a, b)
        if gone > 24 * depth(b[1]):
            gone, size = 0.0, 4.6 * depth(b[1]) * K
            pen.ellipse((b[0] * K - size, b[1] * K - size, b[0] * K + size, b[1] * K + size), fill=(226, 226, 250))
    for quarter in (0.25, 0.5, 0.75):  # محطات
        x, y = on_trail(quarter)[1]
        size, done = 11 * depth(y) * K, part >= quarter
        pen.ellipse((x * K - size, y * K - size, x * K + size, y * K + size), fill=GOLD if done else (34, 34, 80),
                    outline=CREAM, width=round(3 * K * depth(y)))


def flag(art: Image.Image) -> None:
    pen, (x, y) = ImageDraw.Draw(art), PEAK
    pen.line(big([(x + 16, y + 6), (x + 16, y - 92)]), fill=CREAM, width=5 * K)
    wave = [(x + 16 + n * 3.6, y - 90 + 7 * math.sin(n / 3.4)) for n in range(21)]
    pen.polygon(big([*wave, *[(a, b + 42) for a, b in wave[::-1]]]), fill=(236, 74, 82))
    pen.ellipse(big([(x + 44, y - 78)])[0] + big([(x + 62, y - 60)])[0], fill=CREAM)


def student(art: Image.Image, part: float) -> None:
    """الطالب: جنطة برتقالية على ظهره، ووجهه لجهة الدرب. وبالقمة رافع إيديه."""
    index, (x, y) = on_trail(part)
    line, top = trail()[0], part >= 1
    ahead = line[min(index + 8, len(line) - 1)]
    face = 1 if top or ahead[0] >= x else -1
    size = 1.55 * (0.62 + 0.38 * depth(y))
    pen = ImageDraw.Draw(art)
    if top:
        x -= 26
    glow(art, (x, y - 60 * size), 85 * size, (255, 214, 130), 95)

    def at(a: float, b: float) -> tuple[float, float]:
        return (x + a * size * face) * K, (y + b * size) * K

    def limb(points, colour, wide: float) -> None:
        spots = [at(*point) for point in points]
        width = round(wide * size * K)
        pen.line(spots, fill=colour, width=width, joint="curve")
        for a, b in spots:
            pen.ellipse((a - width / 2, b - width / 2, a + width / 2, b + width / 2), fill=colour)

    trousers, shirt, skin, hair = (36, 44, 92), (250, 250, 255), (236, 178, 138), (38, 26, 34)
    limb([(-1, -34), (-8, -18), (-15, -3)], trousers, 9)
    limb([(1, -34), (11, -21), (9, -3)], (48, 58, 116), 9)
    limb([(-17, -2), (-11, -2)], (28, 24, 40), 6)
    limb([(7, -2), (14, -2)], (28, 24, 40), 6)
    limb([(0, -38), (3, -60)], shirt, 17)
    pen.rounded_rectangle(_box(at(-27, -70), at(-7, -36)), radius=round(7 * size * K), fill=(255, 140, 46))
    pen.rounded_rectangle(_box(at(-26, -54), at(-14, -40)), radius=round(4 * size * K), fill=(224, 104, 24))
    limb([(-10, -68), (-1, -56), (-7, -44)], (190, 84, 18), 3.4)
    if top:
        limb([(3, -62), (16, -78), (20, -96)], shirt, 7)
        limb([(0, -62), (-14, -80), (-16, -98)], shirt, 7)
        for hand in ((20, -98), (-16, -100)):
            limb([hand, hand], skin, 7)
    else:
        limb([(4, -60), (15, -49), (23, -56)], shirt, 7)
        limb([(24, -57), (24, -57)], skin, 7)
        limb([(26, -66), (18, -2)], (146, 98, 60), 2.8)
    limb([(4, -78), (4, -78)], skin, 21)
    pen.pieslice(_box(at(-8, -91), at(16, -67)), 180 if face > 0 else 170, 370 if face > 0 else 360, fill=hair)
    limb([(-5, -80), (-5, -76)], hair, 5)


def _box(one, two) -> tuple[float, float, float, float]:
    return min(one[0], two[0]), min(one[1], two[1]), max(one[0], two[0]), max(one[1], two[1])


def ground(art: Image.Image, part: float) -> None:
    """أول الصورة: گاع غامقة وأشجار، وعليها تنكتب النسبة."""
    pen, dark = ImageDraw.Draw(art), mix((9, 9, 30), (40, 24, 58), part)
    pen.polygon(big([(0, 1262), (200, 1282), (480, 1268), (760, 1278), (W, 1240), (W, H), (0, H)]), fill=dark)
    dice = random.Random(4)
    for _ in range(26):
        x = dice.choice((dice.uniform(-10, 90), dice.uniform(860, 1090)))
        tall, foot = dice.uniform(70, 150), dice.uniform(1268, 1300)
        for n in range(4):
            wide, high = tall * (0.12 + n * 0.055), foot - tall + n * tall * 0.24
            pen.polygon(big([(x, high), (x - wide, high + tall * 0.34), (x + wide, high + tall * 0.34)]), fill=dark)


def fireworks(art: Image.Image) -> None:
    pen, dice = ImageDraw.Draw(art), random.Random(12)
    colours = (GOLD, (255, 120, 130), (150, 230, 255), (255, 255, 255), (190, 255, 170))
    for x, y, r in ((170, 330, 120), (930, 300, 130), (300, 640, 90), (905, 620, 95), (120, 700, 70)):
        colour = dice.choice(colours)
        glow(art, (x, y), r * 0.9, colour, 70)
        for n in range(22):
            angle, far = n * math.tau / 22, r * dice.uniform(0.75, 1)
            for m in range(5, 13):
                share, size = m / 12, (1.2 + 2.4 * m / 12) * K
                a, b = (x + math.cos(angle) * far * share) * K, (y + math.sin(angle) * far * share + 14 * share ** 2) * K
                pen.ellipse((a - size, b - size, a + size, b + size), fill=colour)
    for _ in range(90):
        a, b, size = dice.uniform(0, W) * K, dice.uniform(0, 1200) * K, dice.uniform(4, 8) * K
        pen.regular_polygon((a, b, size), 4, rotation=dice.uniform(0, 90), fill=dice.choice(colours))


# ---------------------------------------------------------------- الصورة كاملة

def draw(title: str, number: str, unit: str, part: float) -> bytes:
    """number: الرقم الكبير (أو كلمة بيوم الموعد، وساعتها unit فارغ). part: شگد مشينا (0 لـ 1)."""
    part = max(0.0, min(1.0, part))
    over = part >= 1
    art = heavens(part)
    mountains(art, part)
    if over:
        fireworks(art)
    road(art, part)
    flag(art)
    ground(art, part)
    student(art, part)
    lines, size = title_lines(title)
    y = 118 if len(lines) == 1 else 84
    for line in lines:
        write(art, (W / 2, y), shaped(line), kufi(size))
        y += size * 1.45
    accent = GOLD if part < 0.55 else (255, 255, 255)  # الذهبي يضيع فوگ سما الشروق
    if number.isdigit():
        spot, small = (236, 38) if len(lines) == 1 else (244, 32)
        write(art, (W / 2, spot), shaped("متبقي"), kufi(small, 600), accent)
        digits = font("Lalezar-Regular.ttf", 300 if len(number) < 4 else 240)
        write(art, (W / 2, 402), number, digits, (255, 255, 255), 200)
        write(art, (W / 2, 546), shaped(unit), kufi(64, 800), accent, 210)
    else:
        write(art, (W / 2, 330), shaped(number), kufi(112, 900), accent, 220)
        if unit:
            write(art, (W / 2, 470), shaped(unit), kufi(46, 700), accent, 210)
    done = "وصلنا القمة!" if over else f"قطعنا {int(part * 100)}% من الطريق"
    write(art, (W / 2, 1296), shaped(done), kufi(34, 600))
    write(art, (W / 2, 1332), shaped(BRAND), kufi(19, 500), (190, 190, 226), 0)
    out = io.BytesIO()
    art.resize((W, H), Image.Resampling.LANCZOS).save(out, "JPEG", quality=90, optimize=True, progressive=True)
    return out.getvalue()
