"""Dessiner une bulle, un cadre blanc et son texte en niveaux de gris, et lui choisir une place."""
import math
from typing import NamedTuple

from ..geometrie import HAUTEUR, LARGEUR
from .alphabet import largeur, texte
from .mise_en_page import couper

LARGEURS, HAUTEUR_MAX = (690, 1254), 400    # la large tient dans la marge du haut ou du bas d'un livre
GAUCHE, DROITE = 130, 1384                  # à droite de la barre d'outils
HAUT, BAS = 120, 1860                       # sous les boutons du haut
ECART = 40                                  # sous le dernier message
BORD, MARGE = 4, 24
CROIX, AUTOUR = 64, 12                      # case de la croix, en haut à droite, et tolérance pour la viser
TAILLES = [(40, 64, 4), (32, 52, 4), (26, 42, 3)]     # (hauteur des majuscules, interligne, épaisseur du trait)
# Un carreau de 12 pixels caché coûte autant que 100 pixels d'éloignement, une taille plus petite autant que 300.
CARREAU, PRIX_CACHE, PRIX_TAILLE = 12, 100, 300


class Bulle(NamedTuple):
    gris: bytes
    largeur: int
    hauteur: int


def composer(message, largeur_bulle=LARGEURS[0], tailles=TAILLES) -> Bulle:
    """Bulle aussi haute que son texte, dans la plus grande taille qui convient."""
    place = largeur_bulle - CROIX - 2 * MARGE           # le texte reste à gauche de la croix
    for corps, interligne, epaisseur in tailles:
        lignes = couper(message, corps, place)
        hauteur = 2 * MARGE + corps + (len(lignes) - 1) * interligne + corps // 3
        if hauteur <= HAUTEUR_MAX:
            break
    else:
        raise ValueError(f"message trop long pour une bulle : {len(lignes)} lignes, 8 au plus d'environ 30 caractères")
    blanche = b"\0" * BORD + b"\xff" * (largeur_bulle - 2 * BORD) + b"\0" * BORD
    noire = b"\0" * largeur_bulle
    g = bytearray(noire * BORD + blanche * (hauteur - 2 * BORD) + noire * BORD)
    for k, ligne in enumerate(lignes):
        x = MARGE + ((place - largeur(ligne, corps)) / 2 if len(lignes) == 1 else 0)
        for trait in texte(ligne, x, MARGE + corps + k * interligne, corps):
            _tracer(g, largeur_bulle, trait, epaisseur)
    bord, droite, haut, bas = largeur_bulle - CROIX, largeur_bulle - 20, 20, CROIX - 20
    gauche = bord + 20
    for trait in ([(gauche, haut), (droite, bas)], [(gauche, bas), (droite, haut)],
                  [(bord, 2), (bord, CROIX), (largeur_bulle - 2, CROIX)]):
        _tracer(g, largeur_bulle, trait, 4)
    return Bulle(bytes(g), largeur_bulle, hauteur)


def zone_croix(bulle, coin) -> tuple[int, int, int, int]:
    """Zone à survoler pour fermer la bulle dont voici le coin en haut à gauche."""
    droite, y = coin[0] + bulle.largeur, coin[1]
    return droite - CROIX - AUTOUR, y - AUTOUR, droite + AUTOUR, y + CROIX + AUTOUR


def choisir(message, gris, bas=None) -> tuple[Bulle, tuple[int, int]]:
    """(bulle, coin en haut à gauche) : la forme et l'endroit qui cachent le moins, au plus près sous le dernier message."""
    cumul, choix = _encre_cumulee(gris), []
    for rang, taille in enumerate(TAILLES):
        for large in LARGEURS:
            try:
                bulle = composer(message, large, [taille])
            except ValueError:
                continue
            prix, coin = _placer(cumul, bulle, bas)
            choix.append((prix + rang * PRIX_TAILLE, len(choix), bulle, coin))
    if not choix:
        composer(message)                   # trop long : le dit
    return min(choix)[2:]


def _encre_cumulee(gris) -> list[list[int]]:
    """cumul[j][i] : nombre de carreaux où il y a de l'encre, au-dessus de la ligne j et à gauche de la colonne i."""
    cumul = [[0] * (LARGEUR // CARREAU + 1)]
    for y in range(0, HAUTEUR - CARREAU + 1, CARREAU):
        lignes = [gris[(y + d) * LARGEUR:(y + d + 1) * LARGEUR] for d in range(0, CARREAU, 3)]
        rangee, total = [0], 0
        for x in range(0, LARGEUR - CARREAU + 1, CARREAU):
            total += any(min(ligne[x:x + CARREAU]) < 128 for ligne in lignes)
            rangee.append(total + cumul[-1][len(rangee)])
        cumul.append(rangee)
    return cumul


def _placer(cumul, bulle, bas) -> tuple[int, tuple[int, int]]:
    """(prix, coin) du meilleur endroit pour cette bulle."""
    souhait = HAUT if bas is None else bas + ECART
    choix = []
    for rang, x in enumerate(sorted({GAUCHE, (GAUCHE + DROITE - bulle.largeur) // 2, DROITE - bulle.largeur})):
        i0, i1 = x // CARREAU, -(-(x + bulle.largeur) // CARREAU)
        for y in range(HAUT, BAS - bulle.hauteur + 1, 10):
            j0, j1 = y // CARREAU, min(len(cumul) - 1, -(-(y + bulle.hauteur) // CARREAU))
            caches = cumul[j1][i1] - cumul[j0][i1] - cumul[j1][i0] + cumul[j0][i0]
            choix.append((caches * PRIX_CACHE + abs(y - souhait), rang, (x, y)))
    prix, _, coin = min(choix)
    return round(prix), coin


def autour(centre, bulle) -> tuple[int, int]:
    """Coin en haut à gauche de la bulle centrée sur ce point, sans sortir de la zone permise."""
    x, y = centre[0] - bulle.largeur / 2, centre[1] - bulle.hauteur / 2
    return round(min(max(x, GAUCHE), DROITE - bulle.largeur)), round(min(max(y, HAUT), BAS - bulle.hauteur))


def _tracer(g, largeur_bulle, trait, epaisseur):
    for (ax, ay), (bx, by) in zip(trait, trait[1:] or trait):
        pas = int(math.dist((ax, ay), (bx, by))) + 1
        for k in range(pas + 1):
            x, y = round(ax + (bx - ax) * k / pas) - epaisseur // 2, round(ay + (by - ay) * k / pas) - epaisseur // 2
            for i in range(epaisseur):
                debut = (y + i) * largeur_bulle + x
                g[debut:debut + epaisseur] = bytes(epaisseur)
