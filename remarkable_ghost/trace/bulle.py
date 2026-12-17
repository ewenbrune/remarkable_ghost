"""Dessiner une bulle : un cadre blanc et son texte, en niveaux de gris."""
import math
from typing import NamedTuple

from .alphabet import largeur, texte
from .mise_en_page import couper

LARGEUR_BULLE, HAUTEUR_MAX = 690, 300       # ce que la tablette redessine en fermant le menu des calques
BORD, MARGE = 4, 24
TAILLES = [(40, 64, 4), (32, 52, 4), (26, 42, 3)]     # (hauteur des majuscules, interligne, épaisseur du trait)


class Bulle(NamedTuple):
    gris: bytes
    largeur: int
    hauteur: int


def composer(message) -> Bulle:
    """Bulle de largeur fixe, aussi haute que son texte."""
    for corps, interligne, epaisseur in TAILLES:
        lignes = couper(message, corps, LARGEUR_BULLE - 2 * MARGE)
        hauteur = 2 * MARGE + corps + (len(lignes) - 1) * interligne + corps // 3
        if hauteur <= HAUTEUR_MAX:
            break
    else:
        raise ValueError(f"message trop long pour une bulle : {len(lignes)} lignes, 6 au plus d'environ 33 caractères")
    blanche = b"\0" * BORD + b"\xff" * (LARGEUR_BULLE - 2 * BORD) + b"\0" * BORD
    noire = b"\0" * LARGEUR_BULLE
    g = bytearray(noire * BORD + blanche * (hauteur - 2 * BORD) + noire * BORD)
    for k, ligne in enumerate(lignes):
        x = (LARGEUR_BULLE - largeur(ligne, corps)) / 2 if len(lignes) == 1 else MARGE
        for trait in texte(ligne, x, MARGE + corps + k * interligne, corps):
            _tracer(g, trait, epaisseur)
    return Bulle(bytes(g), LARGEUR_BULLE, hauteur)


def _tracer(g, trait, epaisseur):
    for (ax, ay), (bx, by) in zip(trait, trait[1:] or trait):
        pas = int(math.dist((ax, ay), (bx, by))) + 1
        for k in range(pas + 1):
            x, y = round(ax + (bx - ax) * k / pas) - epaisseur // 2, round(ay + (by - ay) * k / pas) - epaisseur // 2
            for i in range(epaisseur):
                debut = (y + i) * LARGEUR_BULLE + x
                g[debut:debut + epaisseur] = bytes(epaisseur)
