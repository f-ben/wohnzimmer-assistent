"""Kleiner QR-Code-Erzeuger (nur Standardbibliothek) für das Koppeln der Handy-App.

Byte-Modus, Fehlerkorrektur M, Versionen 1–9 (bis 180 Bytes) – reicht für Adresse und Kopplungscode.
Aufbau nach ISO/IEC 18004; Ablauf wie in Project Nayukis „QR Code generator“ (MIT).
"""
from __future__ import annotations

# Version → (Fehlerkorrektur-Bytes je Block, [(Anzahl Blöcke, Daten-Bytes je Block), …]) für Stufe M
_BLOECKE_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
}
_AUSRICHTUNG = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
                7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46]}
_STUFE_M = 0   # Formatbits der Fehlerkorrekturstufe M


def _daten_bytes(version: int) -> int:
    return sum(n * k for n, k in _BLOECKE_M[version][1])


# ---------------------------------------------------------------- Reed-Solomon über GF(256)

def _mal(x: int, y: int) -> int:
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _teiler(grad: int) -> list[int]:
    ergebnis = [0] * (grad - 1) + [1]
    wurzel = 1
    for _ in range(grad):
        for j in range(grad):
            ergebnis[j] = _mal(ergebnis[j], wurzel)
            if j + 1 < grad:
                ergebnis[j] ^= ergebnis[j + 1]
        wurzel = _mal(wurzel, 0x02)
    return ergebnis


def _rest(daten: list[int], teiler: list[int]) -> list[int]:
    ergebnis = [0] * len(teiler)
    for b in daten:
        faktor = b ^ ergebnis.pop(0)
        ergebnis.append(0)
        for i, k in enumerate(teiler):
            ergebnis[i] ^= _mal(k, faktor)
    return ergebnis


# ---------------------------------------------------------------- Kodieren

def _codewoerter(daten: bytes, version: int) -> list[int]:
    bits: list[int] = []

    def anhaengen(wert: int, laenge: int):
        bits.extend((wert >> i) & 1 for i in reversed(range(laenge)))

    anhaengen(0b0100, 4)          # Byte-Modus
    anhaengen(len(daten), 8)      # Längenfeld: 8 Bit bis Version 9
    for b in daten:
        anhaengen(b, 8)
    kapazitaet = _daten_bytes(version) * 8
    anhaengen(0, min(4, kapazitaet - len(bits)))   # Abschluss
    anhaengen(0, -len(bits) % 8)
    fuell = 0xEC
    while len(bits) < kapazitaet:
        anhaengen(fuell, 8)
        fuell ^= 0xEC ^ 0x11
    woerter = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

    ec, gruppen = _BLOECKE_M[version]
    teiler = _teiler(ec)
    bloecke, pos = [], 0
    for anzahl, laenge in gruppen:
        for _ in range(anzahl):
            stueck = woerter[pos:pos + laenge]
            pos += laenge
            bloecke.append((stueck, _rest(stueck, teiler)))
    aus = []
    for i in range(max(len(d) for d, _ in bloecke)):
        aus.extend(d[i] for d, _ in bloecke if i < len(d))
    for i in range(ec):
        aus.extend(e[i] for _, e in bloecke)
    return aus


def _bch(wert: int, laenge: int, poly: int, grad: int) -> int:
    rest = wert
    for _ in range(laenge):
        rest = (rest << 1) ^ ((rest >> (grad - 1)) * poly)
    return wert << laenge | rest


_MASKEN = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


class _Raster:
    def __init__(self, version: int):
        self.v = version
        self.n = 17 + 4 * version
        self.m = [[False] * self.n for _ in range(self.n)]
        self.fest = [[False] * self.n for _ in range(self.n)]

    def setzen(self, x: int, y: int, dunkel: bool):
        self.m[y][x] = dunkel
        self.fest[y][x] = True

    def muster(self):
        n = self.n
        for i in range(n):          # Taktlinien
            self.setzen(6, i, i % 2 == 0)
            self.setzen(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):   # Suchmuster samt Rand
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.setzen(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = _AUSRICHTUNG[self.v]
        letzte = len(pos) - 1
        for i, a in enumerate(pos):
            for j, b in enumerate(pos):
                if (i, j) in ((0, 0), (0, letzte), (letzte, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.setzen(a + dx, b + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)
        if self.v >= 7:
            bits = _bch(self.v, 12, 0x1F25, 12)
            for i in range(18):
                dunkel = (bits >> i) & 1 == 1
                a, b = n - 11 + i % 3, i // 3
                self.setzen(a, b, dunkel)
                self.setzen(b, a, dunkel)

    def format(self, maske: int):
        n = self.n
        bits = _bch(_STUFE_M << 3 | maske, 10, 0x537, 10) ^ 0x5412

        def bit(i):
            return (bits >> i) & 1 == 1

        for i in range(6):
            self.setzen(8, i, bit(i))
        self.setzen(8, 7, bit(6))
        self.setzen(8, 8, bit(7))
        self.setzen(7, 8, bit(8))
        for i in range(9, 15):
            self.setzen(14 - i, 8, bit(i))
        for i in range(8):
            self.setzen(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.setzen(8, n - 15 + i, bit(i))
        self.setzen(8, n - 8, True)   # immer dunkles Modul

    def daten(self, woerter: list[int]):
        n, i, rechts = self.n, 0, self.n - 1
        while rechts >= 1:
            if rechts == 6:
                rechts = 5
            for senk in range(n):
                for j in range(2):
                    x = rechts - j
                    y = n - 1 - senk if (rechts + 1) & 2 == 0 else senk
                    if not self.fest[y][x] and i < len(woerter) * 8:
                        self.m[y][x] = (woerter[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            rechts -= 2

    def maskieren(self, maske: int):
        f = _MASKEN[maske]
        for y in range(self.n):
            for x in range(self.n):
                if not self.fest[y][x] and f(x, y):
                    self.m[y][x] = not self.m[y][x]


def _strafpunkte(m: list[list[bool]]) -> int:
    n, punkte = len(m), 0
    zeilen = ["".join("1" if v else "0" for v in z) for z in m]
    spalten = ["".join(z[x] for z in zeilen) for x in range(n)]
    for linie in zeilen + spalten:
        lauf = 1
        for i in range(1, n + 1):
            if i < n and linie[i] == linie[i - 1]:
                lauf += 1
                continue
            if lauf >= 5:
                punkte += lauf - 2
            lauf = 1
        for muster in ("10111010000", "00001011101"):
            punkte += 40 * sum(1 for i in range(n - 10) if linie[i:i + 11] == muster)
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                punkte += 3
    dunkel = sum(z.count("1") for z in zeilen)
    punkte += 10 * (abs(dunkel * 20 - n * n * 10) // (n * n))
    return punkte


def matrix(text: str, maske: int | None = None) -> list[list[bool]]:
    """QR-Code als Zeilen von Modulen (True = dunkel), ohne Ruhezone."""
    daten = text.encode("utf-8")
    version = next((v for v in _BLOECKE_M if 4 + 8 + 8 * len(daten) <= _daten_bytes(v) * 8), None)
    if version is None:
        raise ValueError(f"Text zu lang für den QR-Code ({len(daten)} Bytes, höchstens 180)")
    woerter = _codewoerter(daten, version)
    besten = None
    for mk in ([maske] if maske is not None else range(8)):
        r = _Raster(version)
        r.muster()
        r.daten(woerter)
        r.maskieren(mk)
        r.format(mk)
        p = _strafpunkte(r.m)
        if besten is None or p < besten[0]:
            besten = (p, r.m)
    return besten[1]


def svg(text: str, rand: int = 4) -> str:
    """QR-Code als SVG mit Ruhezone; skaliert mit der Größe des umgebenden Elements."""
    m = matrix(text)
    groesse = len(m) + 2 * rand
    wege = "".join(f"M{x + rand} {y + rand}h1v1h-1z" for y, zeile in enumerate(m) for x, d in enumerate(zeile) if d)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {groesse} {groesse}" shape-rendering="crispEdges">'
            f'<rect width="{groesse}" height="{groesse}" fill="#fff"/><path d="{wege}" fill="#000"/></svg>')
