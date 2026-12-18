"""Afficher une bulle par-dessus la page, sans rien écrire dans le document.

L'écran à encre ne redessine que les zones que l'interface lui signale. Un petit programme, sur la tablette, fait donc
glisser la page d'un rien puis la ramène, ce qui la redessine en entier, pendant qu'il recopie la bulle en boucle dans
l'image : l'écran la prend pour la page. Elle reste jusqu'à ce que l'interface redessine cet endroit. Piloter ces
gestes depuis le PC prenait dix fois plus de temps.

L'image réellement affichée est aussi en mémoire : on la lit pour contrôler, et recommencer s'il manque un bout.
"""
import gzip
import subprocess
import time
from contextlib import suppress

from ..geometrie import HAUTEUR, LARGEUR
from ..image.encre import NOIR
from . import ecran, vue
from .connexion import ErreurTablette, commande_ssh, executer
from .programme import installer

# Image affichée : 2 octets par pixel, le premier allant de 0 (noir) à 30 (blanc), tournée d'un quart de tour.
PAS, OCTETS_AFFICHES, MILIEU = 1880, 1404 * 1880 * 2, 15
ESSAIS = 3
PARFAIT, PASSABLE = 0.001, 0.01             # parts de pixels faux
_affichee = None                            # adresse de l'image affichée


def montrer(bulle, coin, precedente=None, couvrir=False) -> tuple:
    """Affiche la bulle, son coin en haut à gauche à `coin` ; renvoie sa zone (x0, y0, x1, y1) en pixels d'écran.

    `precedente` est la zone d'une bulle encore affichée, que celle-ci remplace. Avec `couvrir`, le stylet
    n'écrit qu'une fois l'affichage fini, 4 secondes : sinon les premiers traits faits sur la bulle seraient cachés.
    """
    programme = installer()
    zone = *coin, coin[0] + bulle.largeur, coin[1] + bulle.hauteur
    if _affichee is None:
        _trouver_affichage(programme, ecran.capturer())
    try:
        for essai in range(1, ESSAIS + 1):      # une grande bulle garde souvent quelques points du quadrillage
            _redessiner(programme, "couvrir" if couvrir else "afficher", bulle, zone, precedente or ())
            if part_fausse(bulle, zone) <= (PARFAIT if essai < ESSAIS and not couvrir else PASSABLE):
                return zone
            _trouver_affichage(programme, ecran.capturer())     # elle change si l'interface a redémarré
        raise ErreurTablette("la bulle ne s'affiche pas entièrement : elle a été effacée. Utiliser repondre")
    except ErreurTablette:
        _redessiner(programme, "forcer", bulle, zone)
        raise


def effacer(bulle, zone, forcer=False) -> bool:
    """Fait redessiner la page, si cette bulle y est encore ou si `forcer` ; dit si c'est fait."""
    if _redessiner(installer(), "forcer" if forcer else "effacer", bulle, zone) == "absente":
        return False
    time.sleep(vue.INDICATEURS)
    return True


def presente(gris, bulle, zone) -> bool:
    """Vrai si la bulle est encore dans cette capture, même si l'utilisateur a écrit un peu dessus."""
    x0, y0, x1, y1 = zone
    faux = sum((a < NOIR) != (b < NOIR) for y in range(y0, y1, 2)
               for a, b in zip(gris[y * LARGEUR + x0:y * LARGEUR + x1], bulle.gris[(y - y0) * bulle.largeur:]))
    return faux < 0.05 * len(range(y0, y1, 2)) * bulle.largeur


def part_fausse(bulle, zone) -> float:
    """Part des pixels de la bulle qui ne sont pas affichés comme prévu."""
    noirs = _noirs_affiches(zone)
    return sum(a != (b < 128) for a, b in zip(noirs, bulle.gris)) / len(bulle.gris)


# --- Programme de la tablette

def _redessiner(programme, ordre, bulle, zone, precedente=()) -> str:
    """Lance `ordre` sur la tablette et attend la fin ; renvoie sa réponse, « fait … » ou « absente »."""
    nombres = ecran.adresse(), ecran.OCTETS, *zone[:2], bulle.largeur, bulle.hauteur, *precedente
    commande = f"{programme} {ordre} $(pidof xochitl | cut -d' ' -f1) {' '.join(map(str, nombres))}"
    p = subprocess.Popen(commande_ssh() + [commande], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        p.stdin.write(gzip.compress(bulle.gris))
        p.stdin.flush()                     # sans fermer : le programme arrêterait sa recopie
        reponse = p.stdout.read().decode(errors="replace").strip()
    except BrokenPipeError:
        reponse = p.stdout.read().decode(errors="replace").strip()
    finally:
        with suppress(BrokenPipeError):
            p.stdin.close()
        p.stdout.close()
        p.wait()
    if not reponse.startswith(("fait", "absente")):
        raise ErreurTablette(f"la tablette n'a pas pu redessiner la page ({reponse or 'sans réponse'}). Utiliser repondre")
    return reponse


# --- Image réellement affichée

def _trouver_affichage(programme, gris) -> None:
    """Retient l'adresse de l'image affichée. Refuse s'il n'y en a pas une seule qui ressemble à la page."""
    global _affichee
    if _affichee is not None and _ressemble(_affichee, gris):
        return
    adresses = executer(f"{programme} chercher $(pidof xochitl | cut -d' ' -f1) {OCTETS_AFFICHES}").split()
    bonnes = [a for a in map(int, adresses) if _ressemble(a, gris)]
    if len(bonnes) != 1:
        _affichee = None
        raise ErreurTablette("image affichée introuvable dans la mémoire de la tablette : les bulles ne sont pas prises en "
                             "charge par cette version de son logiciel. Utiliser repondre")
    _affichee = bonnes[0]


def _ressemble(adresse, gris) -> bool:
    """Vrai si cette image montre la même chose que la capture ; le cercle de la barre, au moins, y est toujours."""
    zone = 0, 0, 200, HAUTEUR
    noirs = _noirs_affiches(zone, adresse)
    vus = b"".join(gris[y * LARGEUR + zone[0]:y * LARGEUR + zone[2]] for y in range(zone[1], zone[3]))
    return any(noirs) and sum(a != (b < 128) for a, b in zip(noirs, vus)) < 0.02 * len(vus)


def _noirs_affiches(zone, adresse=None) -> list[bool]:
    """Pour chaque pixel de la zone, ligne par ligne : est-il affiché en noir ?"""
    x0, y0, x1, y1 = zone
    debut = (_affichee if adresse is None else adresse) + 8 + (LARGEUR - x1) * PAS * 2
    page = debut // ecran.PAGE * ecran.PAGE
    octets = ecran.memoire(page, debut - page + (x1 - x0) * PAS * 2)[debut - page::2]
    if len(octets) < (x1 - x0) * PAS:
        return []
    return [octets[(x1 - 1 - x) * PAS + HAUTEUR - 1 - y] < MILIEU for y in range(y0, y1) for x in range(x0, x1)]
