"""Capture de l'écran de la reMarkable 2, lue dans la mémoire de l'interface (xochitl).

L'image (32 bits par pixel) est dans la zone qui suit la projection de /dev/fb0. Chaque bloc y
commence par l'en-tête de l'allocateur : on les parcourt jusqu'à celui qui a la taille d'un écran.
Cette disposition peut changer avec une mise à jour de la tablette.
"""
import gzip
import struct

from . import HAUTEUR, LARGEUR
from .tablette import ErreurTablette, executer

PAGE = 4096
OCTETS = LARGEUR * HAUTEUR * 4
_adresse = None


def _memoire(adresse: int, octets: int) -> bytes:
    return gzip.decompress(executer(
        "P=$(pidof xochitl | cut -d' ' -f1); "
        f"dd if=/proc/$P/mem bs={PAGE} skip={adresse // PAGE} count={-(-octets // PAGE)} 2>/dev/null | gzip -1"))


def _taille_bloc(donnees: bytes) -> int:
    return struct.unpack_from("<I", donnees, 4)[0] & ~7 if len(donnees) >= 8 else 0


def _est_un_ecran(taille: int) -> bool:
    return OCTETS < taille <= OCTETS + 2 * PAGE


def _chercher() -> int:
    zones = executer("cat /proc/$(pidof xochitl | cut -d' ' -f1)/maps").decode().splitlines()
    apres = max((i for i, z in enumerate(zones) if "/dev/fb0" in z), default=len(zones)) + 1
    if apres < len(zones):
        adresse, fin = (int(v, 16) for v in zones[apres].split()[0].split("-"))
        while adresse < fin:
            taille = _taille_bloc(_memoire(adresse, PAGE))
            if _est_un_ecran(taille):
                return adresse
            if taille < PAGE:
                break
            adresse += -(-taille // PAGE) * PAGE
    raise ErreurTablette("image de l'écran introuvable : version du logiciel de la tablette non prise en charge")


def capturer() -> bytes:
    """L'écran en niveaux de gris : LARGEUR × HAUTEUR octets, 255 = blanc."""
    global _adresse
    for _ in range(2):
        if _adresse is None:
            _adresse = _chercher()
        donnees = _memoire(_adresse, OCTETS + 8)
        if _est_un_ecran(_taille_bloc(donnees)) and len(donnees) >= OCTETS + 8:
            return _gris(donnees[8:OCTETS + 8])     # après l'en-tête de 8 octets
        _adresse = None                             # l'interface a redémarré ou déplacé son image
    raise ErreurTablette("capture de l'écran impossible")


def _gris(pixels: bytes) -> bytes:
    """Composante la plus sombre de chaque pixel : le jaune, par exemple, ne se voit que dans le bleu."""
    bleu, vert, rouge = pixels[::4], pixels[1::4], pixels[2::4]
    return vert if bleu == vert == rouge else bytes(map(min, bleu, vert, rouge))


def reduire(gris: bytes) -> tuple[bytes, int, int]:
    """Moitié de la taille, en gardant le pixel le plus sombre pour ne pas perdre les traits fins."""
    lignes = []
    for y in range(0, HAUTEUR, 2):
        a, b = gris[y * LARGEUR:(y + 1) * LARGEUR], gris[(y + 1) * LARGEUR:(y + 2) * LARGEUR]
        lignes.append(bytes(map(min, a[::2], a[1::2], b[::2], b[1::2])))
    return b"".join(lignes), LARGEUR // 2, HAUTEUR // 2
