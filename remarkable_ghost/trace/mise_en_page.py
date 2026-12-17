"""Placer une réponse dans une zone vide de l'écran."""
from typing import NamedTuple

from ..geometrie import HAUTEUR, LARGEUR
from ..image.encre import bas_du_contenu, occupee
from .alphabet import largeur, texte

GAUCHE, DROITE, HAUT, BAS = 180, 1340, 60, 1845
TAILLES = [(45, 95), (32, 64)]          # (hauteur des majuscules, interligne)
MARGE = 22                              # vide exigé autour du texte
SIGNE, GAUCHE_SIGNE = "→", 112          # « message lu », dans la marge, devant la future réponse
RAPPEL = 450                            # après défilement, le bas du texte déjà écrit arrive à cette hauteur
REPONSE_TYPE = "une réponse de longueur moyenne"


class Place(NamedTuple):
    lignes: list[str]
    y: int                              # ligne de base de la première ligne
    corps: int
    interligne: int

    @property
    def bas(self) -> float:
        return self.y + (len(self.lignes) - 1) * self.interligne + self.corps * 0.3

    def traits(self) -> list:
        return [t for i, ligne in enumerate(self.lignes)
                for t in texte(ligne, GAUCHE, self.y + i * self.interligne, self.corps)]


def verifier(message):
    """Refuse un message impossible à écrire, avant de toucher à la tablette."""
    couper(message, TAILLES[0][0])


def chercher_place(gris, message, bas=None, partout=False) -> Place | None:
    """Place sous le dernier message, qui finit à `bas`, quitte à écrire plus petit.

    Si `bas` n'est pas connu, part de sous tout ce qui est à l'écran. `partout` : sinon, la première zone
    vide de l'écran. None si rien ne convient.
    """
    if bas is None:
        bas = bas_du_contenu(gris, GAUCHE - MARGE, DROITE, HAUT, BAS)
    for depart in (bas, HAUT) if partout else (bas,):
        for corps, interligne in TAILLES:
            lignes = couper(message, corps)
            x1 = min(LARGEUR, int(GAUCHE + max(largeur(ligne, corps) for ligne in lignes)) + MARGE)
            hauteur = int(corps + (len(lignes) - 1) * interligne + corps * 0.3) + 2 * MARGE
            vides = 0
            for y in range(max(0, int(depart)), min(BAS, HAUTEUR)):
                vides = 0 if occupee(gris, y, GAUCHE - MARGE, x1) else vides + 1
                if vides == hauteur:
                    return Place(lignes, y - hauteur + 1 + MARGE + corps, corps, interligne)
    return None


def descente_utile(gris) -> int:
    """De combien faire défiler une page pleine pour garder en haut la fin du texte."""
    return max(0, bas_du_contenu(gris, GAUCHE - MARGE, DROITE, HAUT, BAS) - RAPPEL)


def fleche(gris, bas=None) -> list:
    """Traits de la flèche devant l'endroit où la réponse commencera ; vide si la marge est prise."""
    place = chercher_place(gris, REPONSE_TYPE, bas, partout=True)
    if place is None or any(occupee(gris, y, GAUCHE_SIGNE - 10, GAUCHE - MARGE)
                            for y in range(place.y - place.corps, place.y)):
        return []
    return texte(SIGNE, GAUCHE_SIGNE, place.y, place.corps)


def couper(message, corps, place=DROITE - GAUCHE):
    """Découpe en lignes de `place` pixels au plus ; par défaut, la largeur de l'écran."""
    lignes = []
    for paragraphe in message.strip().splitlines():
        ligne = ""
        for mot in paragraphe.split():
            essai = f"{ligne} {mot}".strip()
            if ligne and largeur(essai, corps) > place:
                lignes.append(ligne)
                essai = mot
            if largeur(essai, corps) > place:
                raise ValueError(f"mot trop long pour une ligne : {mot}")
            ligne = essai
        if ligne:
            lignes.append(ligne)
    if not lignes:
        raise ValueError("message vide")
    return lignes
