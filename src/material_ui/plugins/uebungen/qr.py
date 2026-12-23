"""QR-Codes ohne Netz und ohne Fremdbibliothek, als SVG für Arbeitsblätter.

Python-Fassung von core/qr.js der Mathe-Engine (mathe-apps-container engines/grundschule; CC0; Verfahren nach ISO/IEC 18004, Aufbau angelehnt
an Project Nayuki „QR Code generator“, MIT): Byte-Modus, Versionen 1–40, Fehlerkorrektur L/M/Q/H, Maske
nach Strafpunkten. Beide Fassungen erzeugen Modul für Modul dasselbe Bild (Test gegen die JS-Fassung).

    python -m material_ui.plugins.uebungen.qr "https://…/" assets/qr/nr-5.svg
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ECL = {
    "L": (1, [-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
          [-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25]),
    "M": (0, [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28],
          [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49]),
    "Q": (3, [-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
          [-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68]),
    "H": (2, [-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
          [-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81]),
}


def _raw_modules(v):
    r = (16 * v + 128) * v + 64
    if v >= 2:
        n = v // 7 + 2
        r -= (25 * n - 10) * n - 55
        if v >= 7:
            r -= 36
    return r


def _data_codewords(v, e):
    return _raw_modules(v) // 8 - ECL[e][1][v] * ECL[e][2][v]


def _bit(x, i):
    return (x >> i) & 1 != 0


def _gmul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = ((z << 1) ^ ((z >> 7) * 0x11D)) & 0x1FF
        z ^= ((y >> i) & 1) * x
    return z & 0xFF


def _rs_divisor(degree):
    r = [0] * degree
    r[-1] = 1
    root = 1
    for _ in range(degree):
        for j in range(len(r)):
            r[j] = _gmul(r[j], root)
            if j + 1 < len(r):
                r[j] ^= r[j + 1]
        root = _gmul(root, 0x02)
    return r


def _rs_remainder(data, div):
    r = [0] * len(div)
    for b in data:
        f = b ^ r.pop(0)
        r.append(0)
        for i, c in enumerate(div):
            r[i] ^= _gmul(c, f)
    return r


_MASKS = [
    lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


def encode(text: str, ecl: str = "M", force_mask: int | None = None) -> list[list[bool]]:
    """Matrix der Module (True = dunkel), Zeile für Zeile."""
    ecl = ecl if ecl in ECL else "M"
    data_bytes = list(str(text).encode("utf-8"))
    ver = next((v for v in range(1, 41) if 4 + (8 if v <= 9 else 16) + 8 * len(data_bytes) <= _data_codewords(v, ecl) * 8), None)
    if ver is None:
        raise ValueError("Text zu lang für einen QR-Code")
    bits = []

    def put(val, length):
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    put(4, 4)
    put(len(data_bytes), 8 if ver <= 9 else 16)
    for b in data_bytes:
        put(b, 8)
    cap = _data_codewords(ver, ecl) * 8
    put(0, min(4, cap - len(bits)))
    put(0, (8 - len(bits) % 8) % 8)
    pad = 0xEC
    while len(bits) < cap:
        put(pad, 8)
        pad ^= 0xEC ^ 0x11
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

    n_blocks, ecc_len, raw = ECL[ecl][2][ver], ECL[ecl][1][ver], _raw_modules(ver) // 8
    n_short, short_len, div = n_blocks - raw % n_blocks, raw // n_blocks, _rs_divisor(ecc_len)
    blocks, k = [], 0
    for i in range(n_blocks):
        dat = data[k:k + short_len - ecc_len + (0 if i < n_short else 1)]
        k += len(dat)
        ecc = _rs_remainder(dat, div)
        if i < n_short:
            dat = dat + [0]
        blocks.append(dat + ecc)
    code = [b[i] for i in range(len(blocks[0])) for j, b in enumerate(blocks) if i != short_len - ecc_len or j >= n_short]

    size = ver * 4 + 17
    mod = [[False] * size for _ in range(size)]
    fun = [[False] * size for _ in range(size)]

    def set_f(x, y, d):
        mod[y][x] = d
        fun[y][x] = True

    for i in range(size):
        set_f(6, i, i % 2 == 0)
        set_f(i, 6, i % 2 == 0)

    def finder(x, y):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                d, xx, yy = max(abs(dx), abs(dy)), x + dx, y + dy
                if 0 <= xx < size and 0 <= yy < size:
                    set_f(xx, yy, d not in (2, 4))

    finder(3, 3)
    finder(size - 4, 3)
    finder(3, size - 4)
    if ver > 1:
        n = ver // 7 + 2
        step = 26 if ver == 32 else math.ceil((ver * 4 + 4) / (n * 2 - 2)) * 2
        pos = [6]
        p = size - 7
        while len(pos) < n:
            pos.insert(1, p)
            p -= step
        for i in range(n):
            for j in range(n):
                if (i, j) in ((0, 0), (0, n - 1), (n - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        set_f(pos[i] + dx, pos[j] + dy, max(abs(dx), abs(dy)) != 1)

    def fmt(mask):
        d = ECL[ecl][0] << 3 | mask
        r = d
        for _ in range(10):
            r = (r << 1) ^ ((r >> 9) * 0x537)
        b = (d << 10 | r) ^ 0x5412
        for i in range(6):
            set_f(8, i, _bit(b, i))
        set_f(8, 7, _bit(b, 6))
        set_f(8, 8, _bit(b, 7))
        set_f(7, 8, _bit(b, 8))
        for i in range(9, 15):
            set_f(14 - i, 8, _bit(b, i))
        for i in range(8):
            set_f(size - 1 - i, 8, _bit(b, i))
        for i in range(8, 15):
            set_f(8, size - 15 + i, _bit(b, i))
        set_f(8, size - 8, True)

    fmt(0)
    if ver >= 7:
        r = ver
        for _ in range(12):
            r = (r << 1) ^ ((r >> 11) * 0x1F25)
        b = ver << 12 | r
        for i in range(18):
            a, c = size - 11 + i % 3, i // 3
            set_f(a, c, _bit(b, i))
            set_f(c, a, _bit(b, i))

    i = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for v in range(size):
            for j in range(2):
                x = right - j
                up = ((right + 1) & 2) == 0
                y = size - 1 - v if up else v
                if not fun[y][x] and i < len(code) * 8:
                    mod[y][x] = _bit(code[i >> 3], 7 - (i & 7))
                    i += 1
        right -= 2

    def apply_mask(m):
        for y in range(size):
            for x in range(size):
                if not fun[y][x] and _MASKS[m](x, y):
                    mod[y][x] = not mod[y][x]

    def add_hist(length, h):
        if h[0] == 0:
            length += size
        h.pop()
        h.insert(0, length)

    def count_pat(h):
        n = h[1]
        core = n > 0 and h[2] == n and h[3] == n * 3 and h[4] == n and h[5] == n
        return (1 if core and h[0] >= n * 4 and h[6] >= n else 0) + (1 if core and h[6] >= n * 4 and h[0] >= n else 0)

    def term_count(color, length, h):
        if color:
            add_hist(length, h)
            length = 0
        length += size
        add_hist(length, h)
        return count_pat(h)

    def penalty():
        r = 0
        for vertical in (False, True):
            for a in range(size):
                color, run, h = False, 0, [0] * 7
                for b in range(size):
                    c = mod[b][a] if vertical else mod[a][b]
                    if c == color:
                        run += 1
                        if run == 5:
                            r += 3
                        elif run > 5:
                            r += 1
                    else:
                        add_hist(run, h)
                        if not color:
                            r += count_pat(h) * 40
                        color, run = c, 1
                r += term_count(color, run, h) * 40
        for y in range(size - 1):
            for x in range(size - 1):
                c = mod[y][x]
                if c == mod[y][x + 1] == mod[y + 1][x] == mod[y + 1][x + 1]:
                    r += 3
        dark = sum(c for row in mod for c in row)
        total = size * size
        return r + (math.ceil(abs(dark * 20 - total * 10) / total) - 1) * 10

    mask = force_mask
    if mask is None:
        best = math.inf
        for m in range(8):
            apply_mask(m)
            fmt(m)
            p = penalty()
            if p < best:
                best, mask = p, m
            apply_mask(m)
    apply_mask(mask)
    fmt(mask)
    return mod


def svg(text: str, ecl: str = "M", quiet: int = 4) -> str:
    """SVG mit Ruhezone; skaliert frei (viewBox), scharfe Kanten."""
    mod = encode(text, ecl)
    size = len(mod)
    n = size + 2 * quiet
    path = "".join(f"M{x + quiet} {y + quiet}h1v1h-1z" for y in range(size) for x in range(size) if mod[y][x])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/><path fill="#000" d="{path}"/></svg>\n')


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    target = Path(argv[1])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg(argv[0]), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
