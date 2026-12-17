"""Décodage des pages .rm (version 6) et rendu en PNG, sans dépendance."""
import math
import struct
import zlib
from pathlib import Path

from . import HAUTEUR, LARGEUR

ENTETE = b"reMarkable .lines file, version=6"
TAILLE_ENTETE = 43
BLOC_TRAIT = 5
GOMMES = {6, 8}


class _Lecteur:
    def __init__(self, donnees: bytes, position: int):
        self.b, self.p = donnees, position

    def varuint(self) -> int:
        r = s = 0
        while True:
            o = self.b[self.p]
            self.p += 1
            r |= (o & 0x7F) << s
            if o < 128:
                return r
            s += 7

    def prendre(self, fmt: str):
        v = struct.unpack_from(fmt, self.b, self.p)[0]
        self.p += struct.calcsize(fmt)
        return v

    def champ(self):
        """Renvoie (numéro, type, valeur) ; pour un sous-bloc, la valeur est sa longueur."""
        etiquette = self.varuint()
        genre = etiquette & 0xF
        if genre == 0xF:
            self.p += 1
            v = self.varuint()
        elif genre in (0xC, 0x4):
            v = self.prendre("<I")
        elif genre == 0x8:
            v = self.prendre("<d")
        elif genre == 0x1:
            v = self.prendre("<B")
        else:
            raise ValueError(f"type de champ inconnu {genre} en {self.p}")
        return etiquette >> 4, genre, v


def lire_traits(b: bytes) -> tuple[list[tuple[int, list]], int]:
    """Renvoie ([(outil, points)], nombre de blocs illisibles).

    Repère des points : x centré sur 0 (de -702 à 702), y vers le bas.
    """
    if not b.startswith(ENTETE):
        raise ValueError("format non pris en charge (il faut un fichier .rm version 6)")
    traits, illisibles, pos = [], 0, TAILLE_ENTETE
    while pos + 8 <= len(b):
        longueur, _, _, version, genre = struct.unpack_from("<IBBBB", b, pos)
        lecteur, fin = _Lecteur(b, pos + 8), pos + 8 + longueur
        pos = fin
        if genre != BLOC_TRAIT:
            continue
        try:
            while lecteur.p < fin:
                numero, type_champ, _ = lecteur.champ()
                if (numero, type_champ) != (6, 0xC):
                    continue                # un trait effacé n'a pas de champ 6
                lecteur.p += 1
                outil = lecteur.champ()[2]
                for _ in range(3):          # couleur, épaisseur, longueur de départ
                    lecteur.champ()
                octets = lecteur.champ()[2]
                taille = 14 if version >= 2 else 24
                traits.append((outil, [struct.unpack_from("<ff", b, lecteur.p + i)
                                       for i in range(0, octets, taille)]))
                break
        except (ValueError, IndexError, struct.error):
            illisibles += 1
    return traits, illisibles


def png_gris(image: bytes, w: int, h: int) -> bytes:
    """Encode une image en niveaux de gris, un octet par pixel."""
    def bloc(nom: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + nom + d + struct.pack(">I", zlib.crc32(nom + d))

    lignes = b"".join(b"\0" + image[y * w:(y + 1) * w] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b""))


def png(traits, echelle: float = 0.6, epaisseur: float = 3.5) -> tuple[bytes, int, int]:
    """Dessine les traits : (image PNG, largeur, hauteur).

    L'image s'agrandit si la page dépasse l'écran.
    """
    points = [p for _, t in traits for p in t]
    x0 = min([-LARGEUR / 2] + [p[0] for p in points])
    x1 = max([LARGEUR / 2] + [p[0] for p in points])
    y0 = min([0.0] + [p[1] for p in points])
    y1 = max([float(HAUTEUR)] + [p[1] for p in points])
    w, h = int((x1 - x0) * echelle) + 1, int((y1 - y0) * echelle) + 1
    image = bytearray(b"\xff") * (w * h)
    rayon = epaisseur * echelle / 2
    marge = rayon + 1
    for outil, trait in traits:
        if outil in GOMMES:
            continue
        q = [((x - x0) * echelle, (y - y0) * echelle) for x, y in trait]
        for (ax, ay), (bx, by) in zip(q, q[1:] or q):
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            for y in range(max(0, int(min(ay, by) - marge)), min(h, int(max(ay, by) + marge) + 1)):
                for x in range(max(0, int(min(ax, bx) - marge)), min(w, int(max(ax, bx) + marge) + 1)):
                    k = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2)) if l2 else 0.0
                    couvert = rayon + 0.5 - math.hypot(x - ax - k * dx, y - ay - k * dy)
                    if couvert > 0:
                        gris = int(255 * (1 - min(1.0, couvert)))
                        image[y * w + x] = min(image[y * w + x], gris)

    return png_gris(bytes(image), w, h), w, h


def ecrire_png(chemin: Path, traits, **options) -> tuple[int, int]:
    image, w, h = png(traits, **options)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(image)
    return w, h
