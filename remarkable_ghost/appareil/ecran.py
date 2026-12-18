"""Capture de l'écran de la reMarkable 2, lue dans la mémoire de l'interface (xochitl).

L'image (32 bits par pixel) est dans la zone qui suit la projection de /dev/fb0. Chaque bloc y
commence par l'en-tête de l'allocateur : on les parcourt jusqu'à celui qui a la taille d'un écran.
Cette disposition peut changer avec une mise à jour de la tablette.
"""
import gzip
import struct

from ..geometrie import HAUTEUR, LARGEUR
from .connexion import ErreurTablette, executer

PAGE = 4096
OCTETS = LARGEUR * HAUTEUR * 4
_adresse = None


def memoire(adresse: int, octets: int) -> bytes:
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
            taille = _taille_bloc(memoire(adresse, PAGE))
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
        donnees = memoire(_adresse, OCTETS + 8)
        if _est_un_ecran(_taille_bloc(donnees)) and len(donnees) >= OCTETS + 8:
            return _gris(donnees[8:OCTETS + 8])     # après l'en-tête de 8 octets
        _adresse = None                             # l'interface a redémarré ou déplacé son image
    raise ErreurTablette("capture de l'écran impossible")


def adresse() -> int:
    """Adresse du bloc de l'image, en-tête compris, vérifiée en relisant cet en-tête."""
    if _adresse is None or not _est_un_ecran(_taille_bloc(memoire(_adresse, PAGE))):
        capturer()                          # la cherche à nouveau
    return _adresse


def _gris(pixels: bytes) -> bytes:
    """Composante la plus sombre de chaque pixel : le jaune, par exemple, ne se voit que dans le bleu."""
    bleu, vert, rouge = pixels[::4], pixels[1::4], pixels[2::4]
    return vert if bleu == vert == rouge else bytes(map(min, bleu, vert, rouge))
