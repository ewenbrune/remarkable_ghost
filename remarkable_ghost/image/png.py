"""Captures et rendus en PNG, sans dépendance."""
import struct
import zlib

from ..geometrie import HAUTEUR, LARGEUR


def encoder(image: bytes, w: int, h: int) -> bytes:
    """Encode une image en niveaux de gris, un octet par pixel."""
    def bloc(nom: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + nom + d + struct.pack(">I", zlib.crc32(nom + d))

    lignes = b"".join(b"\0" + image[y * w:(y + 1) * w] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b""))


def reduire(gris: bytes) -> tuple[bytes, int, int]:
    """Moitié de la taille, en gardant le pixel le plus sombre pour ne pas perdre les traits fins."""
    lignes = []
    for y in range(0, HAUTEUR, 2):
        a, b = gris[y * LARGEUR:(y + 1) * LARGEUR], gris[(y + 1) * LARGEUR:(y + 2) * LARGEUR]
        lignes.append(bytes(map(min, a[::2], a[1::2], b[::2], b[1::2])))
    return b"".join(lignes), LARGEUR // 2, HAUTEUR // 2


def miniature(gris: bytes) -> bytes:
    """PNG d'une capture, à l'échelle montrée à Claude."""
    return encoder(*reduire(gris))
