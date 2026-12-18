"""Faire défiler la page, zoomer, et revenir à la vue normale.

Zoomée ou réduite, la page porte une étiquette en haut au milieu (« 2.0x »). La toucher ramène à 1.0x.
"""
import time

from ..geometrie import HAUTEUR, LARGEUR
from ..image.encre import descente_entre, identiques, petite_descente
from . import doigts, ecran
from .connexion import ErreurTablette

ETIQUETTE = (590, 0, 815, 115)              # zone à laisser libre quand la page est zoomée
BOUTON = (660, 56)
MAXIMUM = 1400                              # pixels par glissement, pour que les doigts restent à l'écran
ECART = 900                                 # entre les doigts à la fin d'un zoom
PETIT = 60                                  # glissement qui suffit à faire redessiner toute la page
REPOS = 1                                   # seconde ; sans elle, le glissement de retour se perd parfois
INDICATEURS = 2.8                           # secondes avant que la barre de défilement disparaisse

_HAUTEURS_SOMBRES, _HAUTEURS_CLAIRES = (37, 45, 51, 59, 67), (32, 41, 48, 63)


def zoomee(gris) -> bool:
    """Vrai si l'étiquette est là : une flèche horizontale entre deux pointillés verticaux."""
    sombre = lambda x, y: gris[y * LARGEUR + x] < 128
    return any(all(sombre(x + c, y) for c in (1, 39) for y in _HAUTEURS_SOMBRES)
               and all(sombre(x + c, 55) for c in (10, 15, 20, 25, 30))
               and not any(sombre(x + c, y) for c in (1, 39) for y in _HAUTEURS_CLAIRES)
               for x in range(615, 675))


def defiler(distance) -> None:
    """Descend dans la page de `distance` pixels, ou remonte si elle est négative."""
    while distance:
        pas = max(-MAXIMUM, min(MAXIMUM, distance))
        depart, arrivee = (HAUTEUR + pas) / 2, (HAUTEUR - pas) / 2
        _geste([((x, depart), (x, arrivee)) for x in (560, 840)])
        distance -= pas


def glisser(distance) -> None:
    """Petit défilement rapide et exact, sans attendre que la barre de défilement disparaisse."""
    trajets = [((x, 1000), (x, 1000 - distance)) for x in (502, 902)]
    doigts.envoyer(doigts.images_geste(trajets, 0.35, 0.1))
    time.sleep(0.3)


def ecarter(page) -> int:
    """Déplace un peu la page, dont `page` est une capture ; renvoie le glissement qui la remettra en place."""
    glisser(PETIT)
    fait = petite_descente(page, ecran.capturer(), PETIT)
    time.sleep(REPOS)
    if fait is None:                        # pas assez d'encre pour mesurer
        return -PETIT
    if fait >= PETIT // 2:
        return -fait
    glisser(-PETIT)                         # elle a buté en bas : passer par l'autre côté
    time.sleep(REPOS)
    return PETIT - fait


def remettre(page) -> None:
    """Contrôle que la page est revenue comme sur cette capture, et rattrape un petit glissement perdu."""
    for _ in range(2):
        descente = descente_entre(page, ecran.capturer())
        if not descente or abs(descente) > 2 * PETIT:       # en place, ou l'utilisateur a changé de page
            return
        time.sleep(REPOS)
        glisser(-descente)


def zoomer(facteur, centre) -> None:
    """Grossit la page en amenant `centre` au milieu de l'écran, autant que les bords le permettent."""
    milieu = (LARGEUR / 2, HAUTEUR / 2)
    trajets = []
    for sens in (-1, 1):
        fin, debut = (sens * e * 0.5 ** 1.5 for e in (ECART, ECART / facteur))     # doigts en diagonale
        bord = abs(debut) + 1
        x, y = (min(max(c, bord), limite - 1 - bord) for c, limite in zip(centre, (LARGEUR, HAUTEUR)))
        trajets.append(((x + debut, y + debut), (milieu[0] + fin, milieu[1] + fin)))
    _geste(trajets)
    if not zoomee(ecran.capturer()):
        raise ErreurTablette("la page ne s'est pas zoomée : un menu est peut-être ouvert. Regarder avec lire_page")


def dezoomer() -> None:
    """Ramène à 1.0x. La page peut alors être un peu plus haut ou plus bas qu'avant le zoom."""
    doigts.envoyer(doigts.images_appui(*BOUTON))
    for _ in range(6):
        time.sleep(0.5)
        if not zoomee(ecran.capturer()):
            time.sleep(0.7)                 # l'écran finit de se redessiner
            return
    raise ErreurTablette("la page est restée zoomée : demander à l'utilisateur de toucher l'étiquette en haut de l'écran")


def revenir_en_haut() -> None:
    """Vue normale : 1.0x, haut de la page."""
    gris = ecran.capturer()
    if zoomee(gris):
        dezoomer()
        gris = ecran.capturer()
    for _ in range(10):                     # rien ne dit où l'on est : remonter jusqu'à ce que la page ne bouge plus
        avant = gris
        defiler(-MAXIMUM)
        gris = ecran.capturer()
        if identiques(avant, gris):
            return


def _geste(trajets):
    doigts.envoyer(doigts.images_geste(trajets))
    time.sleep(INDICATEURS)
