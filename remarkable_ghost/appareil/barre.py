"""Barre d'outils de la tablette : lue sur la capture d'écran, touchée avec le stylet simulé.

Positions en pixels d'écran, relevées dans un carnet avec la version 3.29, barre à gauche. Dans un PDF,
le bouton « texte » manque et tout ce qui le suit remonte : `decalage` le dit. L'élément choisi est sur
fond noir : chaque appui est contrôlé ainsi, et rien n'est touché si la barre n'est pas reconnue.
"""
import math
import time
from contextlib import contextmanager

from ..geometrie import LARGEUR
from ..image.encre import NOIR
from . import ecran, stylet
from .connexion import ErreurTablette

CERCLE = (56, 56)                           # ouvre et ferme la barre
BOUTONS = {"stylo": (56, 168), "stylo 2": (56, 280), "texte": (56, 392), "gomme": (56, 504), "selection": (56, 616)}
CALQUES = (56, 728)
ANNULER = (56, 840)
SANS_TEXTE = -112                           # ce qui suit « texte », quand il manque
MODES_GOMME = [(200, 584), (312, 584)]      # simple, lasso ; plus bas, « Erase all strokes » : ne jamais y toucher


def grille(*lignes):
    return [(x, y) for y in lignes for x in (200, 312, 424)]


CASES_TYPES = grille(248, 360, 472)


def _noire(gris, case):
    x, y = case
    return sum(gris[(y + d) * LARGEUR + x - 46] < NOIR for d in range(-40, 41)) > 70


def choisie(gris, cases):
    """Indice de la seule case sur fond noir, ou None."""
    noires = [i for i, case in enumerate(cases) if _noire(gris, case)]
    return noires[0] if len(noires) == 1 else None


def decalage(gris):
    """0 dans un carnet, SANS_TEXTE dans un PDF, barre ouverte.

    Les confondre ferait toucher « annuler » au lieu des calques. L'icône des calques a environ 550 pixels
    d'encre, celle d'« annuler » 230 ; menu des calques ouvert, elle est en blanc sur noir.
    """
    x, y = CALQUES
    encre = sum(gris[v * LARGEUR + u] < NOIR for v in range(y - 30, y + 31) for u in range(x - 30, x + 31))
    return 0 if min(encre, 61 * 61 - encre) > 380 else SANS_TEXTE


def boutons(gris):
    """{nom: position} des boutons présents."""
    d = decalage(gris)
    return {nom: (x, y if nom.startswith("stylo") else y + d) for nom, (x, y) in BOUTONS.items() if not d or nom != "texte"}


def modes_gomme(gris):
    return [(x, y + decalage(gris)) for x, y in MODES_GOMME]


def actif(gris):
    """Nom du bouton actif, ou None si la barre est fermée."""
    presents = boutons(gris)
    i = choisie(gris, presents.values())
    return None if i is None else list(presents)[i]


def _icone_lasso(gris):
    """Le bouton actif « gomme » montre un cadre pointillé en mode lasso."""
    milieu = boutons(gris)["gomme"][1]
    return any(max(gris[y * LARGEUR + 34:y * LARGEUR + 41]) > 128 for y in range(milieu - 24, milieu - 3))


def cercle_present(gris):
    """Le cercle est là où on l'attend : sinon, un appui laisserait un point sur la page."""
    x, y = CERCLE
    vus = sum(any(gris[round(y + r * math.sin(a)) * LARGEUR + round(x + r * math.cos(a))] < NOIR for r in range(14, 24))
              for a in (math.pi * k / 8 for k in range(16)))
    return vus >= 15


class BarreOuverte:
    """Ouvre la barre si besoin, puis la laisse comme elle était."""

    def __enter__(self):
        self.gris = ecran.capturer()
        self.fermee = actif(self.gris) is None
        if self.fermee:
            if not cercle_present(self.gris):
                raise ErreurTablette("barre d'outils introuvable en haut à gauche de l'écran : rien n'a été touché")
            self.toucher(CERCLE, lambda g: actif(g) is not None)
        return self

    def __exit__(self, genre_erreur, *_):
        try:
            self.fermer_menu()
            if self.fermee and actif(self.gris) is not None:
                self.toucher(CERCLE, lambda g: actif(g) is None)
        except ErreurTablette:
            if genre_erreur is None:
                raise

    def toucher(self, position, obtenu, essais=5):
        """Un seul appui, car un second pourrait tout défaire, puis contrôle à l'écran."""
        stylet.appuyer(*position)
        for _ in range(essais):
            time.sleep(0.25)
            self.gris = ecran.capturer()
            if obtenu(self.gris):
                return
        raise ErreurTablette("la barre d'outils n'a pas réagi comme prévu : regarder l'écran avec lire_page")

    def bouton(self, nom):
        if actif(self.gris) != nom:
            self.fermer_menu()
            if nom not in (presents := boutons(self.gris)):
                raise ErreurTablette(f"pas de bouton « {nom} » dans ce document")
            self.toucher(presents[nom], lambda g: actif(g) == nom)

    def menu(self):
        """Ouvre le menu du stylo, déjà actif ; renvoie l'indice du type choisi."""
        if choisie(self.gris, CASES_TYPES) is None:
            self.toucher(BOUTONS["stylo"], lambda g: choisie(g, CASES_TYPES) is not None)
        return choisie(self.gris, CASES_TYPES)

    def fermer_menu(self):
        if actif(self.gris) == "stylo" and choisie(self.gris, CASES_TYPES) is not None:
            self.toucher(BOUTONS["stylo"], lambda g: choisie(g, CASES_TYPES) is None)

    def case(self, cases, i):
        if choisie(self.gris, cases) != i:
            self.toucher(cases[i], lambda g: choisie(g, cases) == i)

    @contextmanager
    def lasso(self):
        """Prend la gomme en mode lasso, puis remet le mode et l'outil de départ."""
        depart, simple = actif(self.gris), False
        self.bouton("gomme")
        try:
            simple = not _icone_lasso(self.gris)
            if simple:
                self._mode_gomme(1)
            yield
        finally:
            self.gris = ecran.capturer()
            if simple:
                self._mode_gomme(0)
            self.bouton(depart)

    def _mode_gomme(self, mode):
        bouton, modes = boutons(self.gris)["gomme"], modes_gomme(self.gris)
        self.toucher(bouton, lambda g: choisie(g, modes) is not None)
        self.case(modes, mode)
        self.toucher(bouton, lambda g: choisie(g, modes) is None)

    def annuler(self, fois):
        """Appuie `fois` fois sur « annuler »."""
        x, y = ANNULER
        stylet.appuyer(x, y + decalage(self.gris), fois)
        time.sleep(0.6)
        self.gris = ecran.capturer()
