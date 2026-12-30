"""
Draw assets/scenes/*.png: the pictures the Work and Reading sections show when a
title has no cover of its own.

    coding.png    Azreen at a laptop, at night
    reading.png   Azreen in an armchair with an open book

Pixel art on an 80x80 grid, scaled up, in the style of a handheld RPG's trainer
sprites: dark outlines and two or three flat tones per colour.

Statuses link to them on GitHub (see app/media.py), so commit and push changes
before Discord can show them.

Needs Pillow: pip install pillow
Usage: python tools/make_scenes.py [output dir]   (default: assets/scenes/)
"""
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRID, SCALE = 80, 10

INK = "#241A38"
SKIN, SKIN_DARK, SKIN_LIGHT = "#E3A57C", "#B9754F", "#F6C9A0"
HAIR, HAIR_MID, HAIR_LIGHT = "#1B1B29", "#343A54", "#5A6588"


def body(d, main, shade, light):
    """Neck-down figure, shoulders to the bottom edge, centred under the head."""
    d.polygon([(31, 48), (49, 48), (61, 53), (66, 60), (69, 79), (11, 79), (14, 60), (19, 53)],
              fill=main, outline=INK)
    d.line([(20, 63), (18, 79)], fill=shade)  # where the arms meet the body
    d.line([(60, 63), (62, 79)], fill=shade)
    d.line([(21, 54), (30, 50)], fill=light)
    d.line([(50, 50), (59, 54)], fill=light)


def head(img, looking_down=False):
    """Swept-back black hair and rectangular glasses, drawn on its own 35x38 grid."""
    h = Image.new("RGBA", (35, 38), (0, 0, 0, 0))
    d = ImageDraw.Draw(h)
    # Neck, in the chin's shadow
    d.rectangle((13, 29, 21, 37), fill=SKIN_DARK)
    d.polygon([(14, 38), (20, 38), (17, 39)], fill=SKIN_DARK)
    d.line((12, 29, 12, 35), fill=INK)
    d.line((22, 29, 22, 35), fill=INK)
    # Ears
    for x in (3, 28):
        d.rounded_rectangle((x, 17, x + 3, 23), 1, fill=SKIN, outline=INK)
    # Face
    d.polygon([(5, 10), (29, 10), (29, 23), (27, 28), (21, 33), (13, 33), (7, 28), (5, 23)],
              fill=SKIN, outline=INK)
    d.polygon([(28, 14), (28, 23), (26, 28), (21, 32), (15, 32), (21, 29), (25, 24), (26, 14)], fill=SKIN_DARK)
    d.polygon([(11, 11), (19, 11), (16, 14), (10, 14)], fill=SKIN_LIGHT)
    d.line((8, 25, 10, 25), fill=SKIN_LIGHT)
    # Hair: sides, then the top swept up and over to one side
    d.polygon([(4, 9), (9, 9), (8, 14), (6, 19), (4, 18)], fill=HAIR)
    d.polygon([(30, 9), (25, 9), (26, 14), (28, 19), (30, 18)], fill=HAIR)
    d.polygon([(3, 14), (3, 8), (6, 4), (9, 3), (11, 1), (15, 1), (18, 0), (23, 1), (26, 3), (29, 5), (31, 9),
               (31, 14), (28, 14), (26, 11), (23, 9), (20, 11), (18, 9), (14, 12), (13, 10), (9, 14), (6, 15)],
              fill=HAIR)
    d.polygon([(7, 7), (12, 4), (19, 3), (14, 6), (9, 10), (6, 12)], fill=HAIR_MID)
    d.polygon([(18, 7), (22, 4), (26, 6), (28, 10), (24, 7)], fill=HAIR_MID)
    d.line([(9, 7), (12, 5), (15, 4)], fill=HAIR_LIGHT)
    d.line([(21, 5), (24, 5)], fill=HAIR_LIGHT)
    # Eyebrows
    d.line([(8, 16), (13, 16)], fill=HAIR)
    d.line([(21, 16), (26, 16)], fill=HAIR)
    # Glasses, with the eyes behind them
    for x in (7, 19):
        d.rectangle((x, 18, x + 8, 24), fill="#F4EEF2", outline=HAIR)
        if looking_down:
            d.rectangle((x + 1, 19, x + 7, 21), fill=SKIN)
            d.line((x + 2, 22, x + 6, 22), fill=INK)
            d.line((x + 1, 23, x + 7, 23), fill=SKIN)
            d.line((x + 3, 23, x + 5, 23), fill="#5B3A2E")
        else:
            d.line((x + 1, 19, x + 7, 19), fill=SKIN)
            d.line((x + 1, 20, x + 7, 20), fill=INK)  # upper lid
            for side in (x + 1, x + 7):
                d.line((side, 21, side, 23), fill=SKIN)
            d.rectangle((x + 3, 21, x + 5, 23), fill=INK)
            d.point((x + 4, 23), fill="#8A5A3C")
    d.line((16, 20, 18, 20), fill=HAIR)
    d.line((5, 19, 6, 19), fill=HAIR)
    d.line((28, 19, 29, 19), fill=HAIR)
    # Nose and a small smile
    d.line([(17, 25), (18, 26)], fill=SKIN_DARK)
    d.line((15, 29, 19, 29), fill="#7A3B35")
    d.point((20, 28), fill="#7A3B35")
    img.alpha_composite(h, (23, 13))


def hand(d, x, y, flip=False):
    """Four fingers wrapped round an edge from behind."""
    for i in range(4):
        top = y + i * 3
        d.rectangle((x, top, x + 5, top + 3), fill=SKIN, outline=INK)
        d.point((x + (1 if flip else 4), top + 1), fill=SKIN_LIGHT)


def coding():
    img = Image.new("RGBA", (GRID, GRID), "#43307F")
    d = ImageDraw.Draw(img)
    # Night window
    d.rectangle((57, 5, 76, 31), fill="#0D0820", outline="#B471B0")
    d.ellipse((66, 9, 72, 15), fill="#FFF3C4")
    d.ellipse((64, 8, 70, 14), fill="#0D0820")
    for x, y in ((60, 9), (62, 18), (73, 20), (60, 26), (70, 27)):
        d.point((x, y), fill="#FFFFFF")
    d.line((67, 5, 67, 31), fill="#B471B0")
    d.line((57, 21, 76, 21), fill="#B471B0")
    # Second monitor, full of code
    d.rectangle((1, 9, 22, 36), fill="#F7C948", outline=INK)
    d.rectangle((3, 11, 20, 34), fill="#0D0820")
    pink, cyan, gold, green = "#FF6FF2", "#6DE0F6", "#F7C948", "#7CE38B"
    code = [(0, [(4, pink), (7, cyan)]), (2, [(3, gold), (6, green)]), (2, [(6, cyan)]),
            (4, [(3, pink), (4, gold)]), (4, [(8, green)]), (2, [(3, pink)]), (0, [(5, cyan), (3, gold)])]
    for row, (indent, words) in enumerate(code):
        x = 4 + indent
        for length, colour in words:
            d.line((x, 13 + row * 3, x + length - 1, 13 + row * 3), fill=colour)
            x += length + 1
    d.rectangle((9, 37, 14, 73), fill="#2A1D57", outline=INK)

    body(d, "#8A5BD6", "#6238A8", "#B08CF0")
    head(img)
    # Hood round the neck, and its strings
    d.line([(30, 47), (34, 51), (40, 53), (46, 51), (50, 47)], fill=INK)
    d.line([(29, 48), (34, 52), (40, 54), (46, 52), (51, 48)], fill="#B08CF0")
    d.line((36, 54, 36, 58), fill="#FFFFFF")
    d.line((44, 54, 44, 58), fill="#FFFFFF")
    # Desk
    d.rectangle((0, 73, 79, 79), fill="#8A4F7D", outline=INK)
    d.line((0, 74, 79, 74), fill="#DB8ED6")
    # Forearms reaching in to the keyboard
    d.polygon([(11, 69), (15, 63), (25, 67), (25, 74), (13, 75)], fill="#8A5BD6", outline=INK)
    d.polygon([(69, 69), (65, 63), (55, 67), (55, 74), (67, 75)], fill="#8A5BD6", outline=INK)
    d.rectangle((20, 67, 26, 74), fill=SKIN, outline=INK)
    d.rectangle((54, 67, 60, 74), fill=SKIN, outline=INK)
    for y in (69, 71):
        d.line((21, y, 24, y), fill=SKIN_DARK)
        d.line((56, y, 59, y), fill=SKIN_DARK)
    # Laptop, its lid towards us
    d.rectangle((23, 57, 57, 75), fill="#C9C4E0", outline=INK)
    d.line((24, 58, 56, 58), fill="#FFFFFF")
    d.rectangle((20, 75, 60, 77), fill="#8F89B3", outline=INK)
    for points in ([(34, 62), (30, 66), (34, 70)], [(42, 61), (38, 71)], [(46, 62), (50, 66), (46, 70)]):
        d.line(points, fill="#D6249F", width=2)
    # Mug
    d.rectangle((69, 67, 75, 75), fill=cyan, outline=INK)
    d.rectangle((75, 69, 77, 73), outline=cyan)
    d.line([(71, 64), (72, 63), (71, 62), (72, 61)], fill="#C5EAFC")
    return img


def reading():
    img = Image.new("RGBA", (GRID, GRID), "#3B2618")
    d = ImageDraw.Draw(img)
    # Bookcase
    spines = ["#8FC27A", "#C8553D", "#E3C799", "#4E7CA1", "#B471B0", "#D99A3D", "#6B8F5A", "#EFE3C8"]
    widths, heights = (4, 3, 5, 3, 4), (15, 13, 16, 12, 14, 16, 13)
    for shelf, floor in enumerate((19, 39, 59)):
        x, i = 1, shelf * 3
        while x < GRID - 2:
            w, h = widths[i % len(widths)], heights[i % len(heights)]
            d.rectangle((x, floor - h, x + w, floor), fill=spines[i % len(spines)], outline="#1F150E")
            d.point((x + w // 2, floor - h + 3), fill="#FFF9EC")
            x += w + 1
            i += 1
        d.rectangle((0, floor, 79, floor + 2), fill="#7A4A2A", outline="#1F150E")
    # Keep the shelves behind him
    img.alpha_composite(Image.new("RGBA", img.size, (31, 21, 14, 120)))
    # Armchair
    d.rounded_rectangle((9, 26, 71, 90), 10, fill="#3F7A5A", outline=INK)
    d.rounded_rectangle((12, 29, 68, 90), 8, outline="#5FA37C")

    body(d, "#E8D3A8", "#BFA577", "#FFF3D6")
    head(img, looking_down=True)
    d.line([(30, 47), (34, 51), (40, 53), (46, 51), (50, 47)], fill=INK)
    d.line([(29, 48), (34, 52), (40, 54), (46, 52), (51, 48)], fill="#C8553D")
    d.line([(29, 49), (34, 53), (40, 55), (46, 53), (51, 49)], fill="#C8553D")
    # Chair arms
    for box in ((1, 63, 13, 90), (66, 63, 78, 90)):
        d.rounded_rectangle(box, 4, fill="#4C8F6A", outline=INK)
        d.line((box[0] + 3, 65, box[2] - 3, 65), fill="#7CC29A")
    # Open book, its covers towards us: page edges, then the two covers and the spine
    d.polygon([(19, 54), (38, 57), (42, 57), (61, 54), (61, 58), (19, 58)], fill="#FFF9EC", outline=INK)
    d.polygon([(17, 56), (38, 59), (38, 78), (17, 75)], fill="#C8553D", outline=INK)
    d.polygon([(63, 56), (42, 59), (42, 78), (63, 75)], fill="#C8553D", outline=INK)
    d.rectangle((38, 59, 42, 78), fill="#963A28", outline=INK)
    d.line((40, 62, 40, 75), fill="#F7C948")
    d.line([(20, 59), (35, 61), (35, 75), (20, 73), (20, 59)], fill="#F7C948")
    d.line([(60, 59), (45, 61), (45, 75), (60, 73), (60, 59)], fill="#F7C948")
    d.polygon([(52, 63), (55, 67), (52, 71), (49, 67)], fill="#F7C948")  # emblem on the front
    hand(d, 14, 61)
    hand(d, 61, 61, flip=True)
    return img


SCENES = {"coding": coding, "reading": reading}


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "assets", "scenes")
    os.makedirs(out, exist_ok=True)
    for name, draw in SCENES.items():
        picture = draw().convert("RGB").resize((GRID * SCALE,) * 2, Image.NEAREST)
        picture.save(os.path.join(out, f"{name}.png"), optimize=True)
    print(f"Wrote {len(SCENES)} scenes to {out}")


if __name__ == "__main__":
    main()
