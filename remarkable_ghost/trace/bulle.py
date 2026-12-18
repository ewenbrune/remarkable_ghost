"""Dessiner une bulle, un cadre blanc et son texte en niveaux de gris, et lui choisir une place."""
import math
from typing import NamedTuple

from ..geometrie import HAUTEUR, LARGEUR
from .alphabet import largeur, texte
from .mise_en_page import couper

LARGEURS, HAUTEUR_MAX = (690, 1200), 400    # la large tient dans la marge du haut ou du bas d'un livre
GAUCHE, DROITE = 130, 1330                  # à droite de la barre d'outils, à gauche de la barre de défilement (x = 1348)
HAUT, BAS = 120, 1860                       # sous les boutons du haut
ECART = 40                                  # sous le dernier message
BORD, MARGE = 4, 24
CROIX, AUTOUR = 64, 20                      # case de la croix, en haut à droite, et tolérance pour viser un bouton du doigt
BOUTON = 150, 80                            # boutons « V » et « X » d'une question
FEUILLE, ENTETE = (DROITE - GAUCHE, BAS - HAUT), 128     # feuille de questions, et sa bande du haut avec les boutons
TAILLES = [(40, 64, 4), (32, 52, 4), (26, 42, 3)]     # (hauteur des majuscules, interligne, épaisseur du trait)
# Un carreau de 12 pixels caché coûte autant que 100 pixels d'éloignement, une taille plus petite autant que 300.
CARREAU, PRIX_CACHE, PRIX_TAILLE = 12, 100, 300


class Bulle(NamedTuple):
    gris: bytes
    largeur: int
    hauteur: int
    cibles: dict                            # nom du bouton -> (x0, y0, x1, y1) dans la bulle


def composer(message, largeur_bulle=LARGEURS[0], tailles=TAILLES, question=False) -> Bulle:
    """Bulle aussi haute que son texte, dans la plus grande taille qui convient.

    Elle a une croix pour la fermer ou, pour une question, deux boutons sous le texte.
    """
    place = largeur_bulle - 2 * MARGE - (0 if question else CROIX)      # le texte reste à gauche de la croix
    pied = BOUTON[1] + MARGE if question else 0
    for corps, interligne, epaisseur in tailles:
        lignes = couper(message, corps, place)
        hauteur = 2 * MARGE + corps + (len(lignes) - 1) * interligne + corps // 3 + pied
        if hauteur <= HAUTEUR_MAX:
            break
    else:
        raise ValueError(f"message trop long pour une bulle : {len(lignes)} lignes, {5 if question else 8} au plus "
                         "d'environ 30 caractères")
    blanche = b"\0" * BORD + b"\xff" * (largeur_bulle - 2 * BORD) + b"\0" * BORD
    noire = b"\0" * largeur_bulle
    g = bytearray(noire * BORD + blanche * (hauteur - 2 * BORD) + noire * BORD)
    for k, ligne in enumerate(lignes):
        x = MARGE + ((place - largeur(ligne, corps)) / 2 if len(lignes) == 1 else 0)
        for trait in texte(ligne, x, MARGE + corps + k * interligne, corps):
            _tracer(g, largeur_bulle, trait, epaisseur)
    cibles = _boutons(largeur_bulle, hauteur) if question else {"fermer": (largeur_bulle - CROIX, 2, largeur_bulle - 2, CROIX)}
    _dessiner_boutons(g, largeur_bulle, cibles, 6 if question else 4)
    return Bulle(bytes(g), largeur_bulle, hauteur, cibles)


def feuille(titre) -> tuple[Bulle, tuple[int, int]]:
    """(bulle, coin) : une feuille blanche sur presque tout l'écran, où l'utilisateur écrit une question.

    Ses boutons sont en haut, loin de la main qui écrit.
    """
    l, h = FEUILLE
    blanche, noire = b"\0" * BORD + b"\xff" * (l - 2 * BORD) + b"\0" * BORD, b"\0" * l
    g = bytearray(noire * BORD + blanche * (h - 2 * BORD) + noire * BORD)
    g[ENTETE * l:(ENTETE + BORD) * l] = noire * BORD
    corps, _, epaisseur = TAILLES[0]
    for trait in texte(titre, MARGE, (ENTETE + corps) // 2, corps):
        _tracer(g, l, trait, epaisseur)
    x1, y0 = l - MARGE, (ENTETE - BOUTON[1]) // 2
    cibles = {nom: (x1 - d - BOUTON[0], y0, x1 - d, y0 + BOUTON[1]) for nom, d in (("oui", BOUTON[0] + 80), ("non", 0))}
    _dessiner_boutons(g, l, cibles, 6)
    return Bulle(bytes(g), l, h, cibles), (GAUCHE, HAUT)


def entete(feuille, zone) -> tuple[Bulle, tuple[int, int, int, int]]:
    """Bande du haut de la feuille et sa zone : l'utilisateur n'y écrit pas, elle dit si la feuille est encore affichée."""
    return feuille._replace(gris=feuille.gris[:ENTETE * feuille.largeur], hauteur=ENTETE), (*zone[:3], zone[1] + ENTETE)


def _dessiner_boutons(g, largeur_bulle, cibles, epaisseur):
    for nom, (x0, y0, x1, y1) in cibles.items():
        _tracer(g, largeur_bulle, [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], 4)
        x, y, t = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) / 5
        coche = [[(x - 1.4 * t, y), (x - 0.4 * t, y + t), (x + 1.4 * t, y - 1.2 * t)]]
        croix = [[(x - t, y - t), (x + t, y + t)], [(x - t, y + t), (x + t, y - t)]]
        for trait in coche if nom == "oui" else croix:
            _tracer(g, largeur_bulle, trait, epaisseur)


def _boutons(largeur_bulle, hauteur) -> dict:
    """Écartés l'un de l'autre et des bords, pour que le doigt ne touche que le bon."""
    l, h = BOUTON
    y = hauteur - MARGE - h
    return {nom: (x, y, x + l, y + h) for nom, x in (("oui", largeur_bulle // 2 - l - 60), ("non", largeur_bulle // 2 + 60))}


def cibles_a_l_ecran(bulle, coin) -> dict:
    """Zone à toucher pour chaque bouton de la bulle, dont voici le coin en haut à gauche."""
    x, y = coin
    return {nom: (x + x0 - AUTOUR, y + y0 - AUTOUR, x + x1 + AUTOUR, y + y1 + AUTOUR)
            for nom, (x0, y0, x1, y1) in bulle.cibles.items()}


def choisir(message, gris, bas=None, question=False) -> tuple[Bulle, tuple[int, int]]:
    """(bulle, coin en haut à gauche) : la forme et l'endroit qui cachent le moins, au plus près sous le dernier message."""
    cumul, choix = _encre_cumulee(gris), []
    for rang, taille in enumerate(TAILLES):
        for large in LARGEURS:
            try:
                bulle = composer(message, large, [taille], question)
            except ValueError:
                continue
            prix, coin = _placer(cumul, bulle, bas)
            choix.append((prix + rang * PRIX_TAILLE, len(choix), bulle, coin))
    if not choix:
        composer(message, question=question)        # trop long : le dit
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
