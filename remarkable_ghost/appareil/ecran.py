"""Capture de l'écran de la reMarkable 2, lue dans la mémoire de l'interface (xochitl).

L'image (32 bits par pixel) est dans la zone qui suit la projection de /dev/fb0. Chaque bloc y
commence par l'en-tête de l'allocateur : on les parcourt jusqu'à celui qui a la taille d'un écran.
Cette disposition peut changer avec une mise à jour de la tablette.
"""
import gzip
import struct

from ..geometrie import HAUTEUR, LARGEUR
from .connexion import ErreurTablette, executer
from .programme import SansProgramme, installer

PAGE = 4096
OCTETS = LARGEUR * HAUTEUR * 4
_adresse = None
_programme = None                           # chemin du programme de la tablette ; « » s'il ne peut pas servir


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
        if gris := _capturer_vite():
            return gris
        donnees = memoire(_adresse, OCTETS + 8)
        if _est_un_ecran(_taille_bloc(donnees)) and len(donnees) >= OCTETS + 8:
            return _gris(donnees[8:OCTETS + 8])     # après l'en-tête de 8 octets
        _adresse = None                             # l'interface a redémarré ou déplacé son image
    raise ErreurTablette("capture de l'écran impossible")


def _capturer_vite() -> bytes | None:
    """Capture réduite en gris par le programme de la tablette : 0,28 s au lieu de 0,66. None s'il n'a pas réussi."""
    global _programme
    try:
        if _programme is None:
            _programme = installer()
        if _programme:
            gris = gzip.decompress(executer(f"{_programme} capturer $(pidof xochitl | cut -d' ' -f1) {_adresse} {OCTETS}"))
            return gris if len(gris) == LARGEUR * HAUTEUR else None
    except SansProgramme:
        _programme = ""
    except (ErreurTablette, OSError, EOFError):
        _programme = None                   # la tablette a pu redémarrer, ce qui vide /tmp : réinstaller la prochaine fois
    return None


def adresse() -> int:
    """Adresse du bloc de l'image, en-tête compris, vérifiée en relisant cet en-tête."""
    if _adresse is None or not _est_un_ecran(_taille_bloc(memoire(_adresse, PAGE))):
        capturer()                          # la cherche à nouveau
    return _adresse


def _gris(pixels: bytes) -> bytes:
    """Composante la plus sombre de chaque pixel : le jaune, par exemple, ne se voit que dans le bleu."""
    bleu, vert, rouge = pixels[::4], pixels[1::4], pixels[2::4]
    return vert if bleu == vert == rouge else bytes(map(min, bleu, vert, rouge))
