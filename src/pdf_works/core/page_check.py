"""Worker-only search for pages that may need tidying: blank, turned, repeated.

It only suggests. Nothing is deleted or turned here, and an unclear page is
left out rather than reported. Pages are compared as they are displayed,
without fine tilt or page geometry.
"""
from __future__ import annotations

import math

LONG_SIDE = 1000        # pixels; about 2.7 per mm on B4
CELL = 24               # pixels; about 9 mm on B4
MARK_PIXELS = 10        # dark pixels in one cell that count as writing, not dust
MARK_CONTRAST = 14      # grey levels below the paper; faint pencil still counts
SMALL = 100             # long side for comparing layouts
SAME_CELL = 1.5         # grey levels; a single written digit differs by more
MAX_PAGES = 500


def _picture(page):
    import numpy as np
    import pymupdf
    scale = LONG_SIDE / max(page.rect.width, page.rect.height, 1.0)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False,
                          colorspace=pymupdf.csGRAY)
    rows = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)
    return rows[:, :pix.width].copy()


def _cells(picture, size):
    """Sums over size x size blocks, the last ones padded with zeros."""
    import numpy as np
    h, w = picture.shape
    padded = np.zeros((-(-h // size) * size, -(-w // size) * size), np.float32)
    padded[:h, :w] = picture
    return padded.reshape(padded.shape[0] // size, size, -1, size).sum(axis=(1, 3))


def is_blank(picture):
    """True when no cell holds more than dust. The outer 3% may be scanner edge."""
    import numpy as np
    h, w = picture.shape
    inner = picture[int(h * .03):h - int(h * .03), int(w * .03):w - int(w * .03)]
    marks = inner < float(np.median(inner)) - MARK_CONTRAST
    # Blocks shifted by half a cell catch writing that lies on a cell border.
    return all(_cells(marks[d:, d:], CELL).max() < MARK_PIXELS for d in (0, CELL // 2))


def _layout(picture):
    """Small, smooth picture of the darkness, for comparing printed forms."""
    import numpy as np
    size = max(1, round(max(picture.shape) / SMALL))
    small = _cells(255 - picture.astype(np.float32), size) / size ** 2
    small = np.pad(small, 1, mode="edge")
    small = sum(small[1 + dy:small.shape[0] - 1 + dy, 1 + dx:small.shape[1] - 1 + dx]
                for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    small = small - small.mean()
    return small / (np.linalg.norm(small) or 1.0)


def text_turn(page, rotation):
    """Clockwise degrees that make most of the text level, or None if unclear."""
    counts = {}
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", ()):
            if line["wmode"]:
                continue  # vertical writing
            dx, dy = line["dir"]
            angle = math.degrees(math.atan2(-dy, dx)) - rotation
            turn = round(angle / 90) * 90
            if abs(angle - turn) <= 10:
                letters = sum(len(span["text"].strip()) for span in line["spans"])
                counts[turn % 360] = counts.get(turn % 360, 0) + letters
    total = sum(counts.values())
    if total < 20:
        return None
    turn, most = max(counts.items(), key=lambda item: item[1])
    return turn if most >= .8 * total else None


def upside_down(layouts):
    """Indices that match the other pages only when turned by 180 degrees."""
    import numpy as np
    if len(layouts) < 3:
        return []
    pages = np.stack(layouts)
    turned = pages[:, ::-1, ::-1]
    reference, flips = pages[0], None
    for _ in range(6):
        plain = (pages * reference).sum(axis=(1, 2))
        other = (turned * reference).sum(axis=(1, 2))
        new = other > plain
        if flips is not None and (new == flips).all():
            break
        flips = new
        reference = np.where(flips[:, None, None], turned, pages).mean(axis=0)
        reference = reference / (np.linalg.norm(reference) or 1.0)
    if 2 * flips.sum() == len(flips):
        return []  # as many one way as the other: nothing says which is right
    if 2 * flips.sum() > len(flips):
        flips = ~flips
    # Score each page against the others only: with few pages, its own share in
    # the average would make any page look like a match.
    upright = np.where(flips[:, None, None], turned, pages)
    total, found = upright.sum(axis=0), []
    for i in np.nonzero(flips)[0]:
        others = total - upright[i]
        others = others / (np.linalg.norm(others) or 1.0)
        match = float((turned[i] * others).sum())
        if match > .5 and match > float((pages[i] * others).sum()) + .2:
            found.append(int(i))
    return found


def _same(a, b):
    import numpy as np
    difference = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return _cells(difference, CELL).max() / CELL ** 2 < SAME_CELL


def _preview(picture, *, stretch=False):
    import numpy as np
    size = max(1, math.ceil(max(picture.shape) / 360))
    if stretch:  # make faint pencil visible to the person who decides
        soft = np.pad(picture, 1, mode="edge").astype(np.float32)
        soft = sum(soft[dy:dy + picture.shape[0], dx:dx + picture.shape[1]]
                   for dy in range(3) for dx in range(3)) / 9
        paper = float(np.median(soft))
        picture = np.clip(255 - np.maximum(paper - 4 - soft, 0) * 12, 0, 255)
    h, w = (n // size * size for n in picture.shape)
    blocks = picture[:h, :w].reshape(h // size, size, w // size, size)
    small = (blocks.min(axis=(1, 3)) if stretch else blocks.mean(axis=(1, 3))).astype(np.uint8)
    return {"width": small.shape[1], "height": small.shape[0], "samples": small.tobytes()}


def find_pages(registry, pages, turnable):
    """Suggestions in page order. turnable: rows whose rotation may be changed.

    Each is {"row", "kind", "preview"}, with "turn" (clockwise degrees) for
    "turned" and "same_as" (an earlier row) for "repeated".
    """
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("この機能に必要な部品（NumPy）がありません") from exc
    import pymupdf
    if not 0 < len(pages) <= MAX_PAGES or len(turnable) != len(pages):
        raise ValueError(f"一度に調べられるのは{MAX_PAGES}ページまでです")
    entries = [(registry.locate(index), delta) for index, delta in pages]
    used = {source for (source, _), _ in entries}
    for source in used:
        source.verify()
    opened, found, groups, seen = {}, [], {}, {}

    def draw(row):
        (source, local), delta = entries[row]
        if source not in opened:
            opened[source] = pymupdf.open(source.path)
        page = opened[source][local]
        rotation = (source.rotations[local] + delta) % 360
        page.set_rotation(rotation)
        return page, rotation, _picture(page)

    try:
        for row, ((source, _), _) in enumerate(entries):
            if source.path is None:
                blank = np.full((LONG_SIDE, LONG_SIDE), 255, np.uint8)
                found.append({"row": row, "kind": "blank", "preview": _preview(blank)})
                continue
            page, rotation, picture = draw(row)
            if is_blank(picture):
                found.append({"row": row, "kind": "blank",
                              "preview": _preview(picture, stretch=True)})
                continue
            layout = _layout(picture)
            # Pictures are not kept: 500 pages would take too much memory. A cell
            # whose average differs already rules a page out, so few are drawn again.
            average = _cells(picture, CELL) / CELL ** 2
            same = next((other for other, earlier in seen.get(picture.shape, ())
                         if np.abs(earlier - average).max() < SAME_CELL
                         and _same(draw(other)[2], picture)), None)
            if same is not None:
                found.append({"row": row, "kind": "repeated", "same_as": same,
                              "preview": _preview(picture)})
                continue
            seen.setdefault(picture.shape, []).append((row, average))
            if not turnable[row]:
                continue
            turn = text_turn(page, rotation)
            if turn:
                found.append({"row": row, "kind": "turned", "turn": turn,
                              "preview": _preview(picture)})
            elif turn is None:
                groups.setdefault(picture.shape, []).append((row, layout))
        for group in groups.values():
            for i in upside_down([layout for _, layout in group]):
                row = group[i][0]
                found.append({"row": row, "kind": "turned", "turn": 180,
                              "preview": _preview(draw(row)[2])})
        for source in used:
            source.verify()
    finally:
        for document in opened.values():
            document.close()
    return sorted(found, key=lambda item: item["row"])
