"""Décodage des pages .rm (version 6) et rendu en PNG, sans dépendance."""
import math
import struct
from pathlib import Path
from typing import NamedTuple

from ..geometrie import HAUTEUR, LARGEUR
from .png import encoder

ENTETE = b"reMarkable .lines file, version=6"
TAILLE_ENTETE = 43
BLOC_ARBRE, BLOC_NOEUD, BLOC_GROUPE, BLOC_TRAIT = 1, 2, 4, 5
RACINE = (0, 1)                             # identifiant du nœud qui porte les calques
GOMMES = {6, 8}
PINCEAU = 12


class _Lecteur:
    def __init__(self, donnees: bytes, position: int):
        self.b, self.p = donnees, position

    def varuint(self) -> int:
        r = s = 0
        while True:
            o = self.b[self.p]
            self.p += 1
            r |= (o & 0x7F) << s
            if o < 128:
                return r
            s += 7

    def prendre(self, fmt: str):
        v = struct.unpack_from(fmt, self.b, self.p)[0]
        self.p += struct.calcsize(fmt)
        return v

    def champ(self):
        """Renvoie (numéro, type, valeur) ; pour un sous-bloc, la valeur est sa longueur."""
        etiquette = self.varuint()
        genre = etiquette & 0xF
        if genre == 0xF:
            auteur = self.prendre("<B")
            v = auteur, self.varuint()     # identifiant
        elif genre in (0xC, 0x4):
            v = self.prendre("<I")
        elif genre == 0x8:
            v = self.prendre("<d")
        elif genre == 0x1:
            v = self.prendre("<B")
        else:
            raise ValueError(f"type de champ inconnu {genre} en {self.p}")
        return etiquette >> 4, genre, v


def _blocs(b: bytes):
    """Pour chaque bloc : (genre, version, lecteur, fin)."""
    if not b.startswith(ENTETE):
        raise ValueError("format non pris en charge (il faut un fichier .rm version 6)")
    pos = TAILLE_ENTETE
    while pos + 8 <= len(b):
        longueur, _, _, version, genre = struct.unpack_from("<IBBBB", b, pos)
        yield genre, version, _Lecteur(b, pos + 8), pos + 8 + longueur
        pos += 8 + longueur


def _lire_trait(lecteur, version, fin):
    """(calque, outil, points, pressions), ou None pour un trait effacé, qui n'a pas de champ 6."""
    calque = lecteur.champ()[2]
    while lecteur.p < fin:
        numero, type_champ, _ = lecteur.champ()
        if (numero, type_champ) == (6, 0xC):
            lecteur.p += 1
            outil = lecteur.champ()[2]
            for _ in range(3):              # couleur, épaisseur, longueur de départ
                lecteur.champ()
            octets = lecteur.champ()[2]
            taille = 14 if version >= 2 else 24
            debuts = range(lecteur.p, lecteur.p + octets, taille)
            return (calque, outil, [struct.unpack_from("<ff", lecteur.b, i) for i in debuts],
                    [lecteur.b[i + 13] for i in debuts] if version >= 2 else [])
    return None


def lire_traits(b: bytes) -> tuple[list[tuple[int, list]], int]:
    """Renvoie ([(outil, points)], nombre de blocs illisibles).

    Repère des points : x centré sur 0 (de -702 à 702), y vers le bas.
    """
    traits, illisibles = [], 0
    for genre, version, lecteur, fin in _blocs(b):
        if genre == BLOC_TRAIT:
            try:
                if trait := _lire_trait(lecteur, version, fin):
                    traits.append(trait[1:3])
            except (ValueError, IndexError, struct.error):
                illisibles += 1
    return traits, illisibles


class Calque(NamedTuple):
    visible: bool
    traits: list                            # points de chaque trait
    de_nous: bool                           # uniquement des traits simulés


def _simule(outil, pressions) -> bool:
    """Vrai si ce trait est le nôtre : sa pression, constante, monte puis ne redescend jamais.

    Le pinceau la module selon la vitesse, mais elle reste alors sous le plafond jusqu'au bout.
    """
    if not pressions:
        return False
    if outil == PINCEAU:
        return max(pressions) <= 124 and pressions[-1] >= 110
    return all(b >= a - 2 for a, b in zip(pressions, pressions[1:]))


def _tous_simules(traits) -> bool:
    """Au moins un trait assez long pour être sûr, avec sa pression en plateau, et aucun trait humain."""
    return (any(len(p) >= 5 and p[-1] - p[len(p) // 2] <= 3 for *_, p in traits)
            and all(_simule(outil, p) for _, outil, _, p in traits))


def lire_calques(b: bytes) -> list[Calque]:
    """Calques d'une page, de haut en bas comme dans le menu de la tablette.

    Un calque dont la création est annulée reste dans le fichier, détaché de la racine.
    """
    rattaches, visibles, ordre, traits = {}, {}, [], {}
    for genre, version, lecteur, fin in _blocs(b):
        if genre == BLOC_ARBRE:             # création d'un nœud, ou déplacement du nœud `deplace`
            noeud, deplace, _, _, parent = (lecteur.champ()[2] for _ in range(5))
            rattaches[noeud if deplace == (0, 0) else deplace] = parent == RACINE
        elif genre == BLOC_NOEUD:
            visibles[lecteur.champ()[2]] = lecteur.b[fin - 1] == 1
        elif genre == BLOC_GROUPE:          # suite ordonnée : chaque élément dit qui est à sa gauche
            parent, element, gauche, _, efface = (lecteur.champ()[2] for _ in range(5))
            if parent == RACINE:
                noeud = None
                if not efface and lecteur.p < fin:
                    lecteur.champ()
                    lecteur.p += 1
                    noeud = lecteur.champ()[2]
                rang = next((i + 1 for i, (e, _) in enumerate(ordre) if e == gauche), 0)
                ordre.insert(rang, (element, noeud))
        elif genre == BLOC_TRAIT and (trait := _lire_trait(lecteur, version, fin)):
            traits.setdefault(trait[0], []).append(trait)
    return [Calque(visibles.get(n, True), [t[2] for t in traits.get(n, [])], _tous_simules(traits.get(n, [])))
            for _, n in reversed(ordre) if rattaches.get(n)]


def dessiner(traits, echelle: float = 0.6, epaisseur: float = 3.5) -> tuple[bytes, int, int]:
    """Dessine les traits : (image PNG, largeur, hauteur).

    L'image s'agrandit si la page dépasse l'écran.
    """
    points = [p for _, t in traits for p in t]
    x0 = min([-LARGEUR / 2] + [p[0] for p in points])
    x1 = max([LARGEUR / 2] + [p[0] for p in points])
    y0 = min([0.0] + [p[1] for p in points])
    y1 = max([float(HAUTEUR)] + [p[1] for p in points])
    w, h = int((x1 - x0) * echelle) + 1, int((y1 - y0) * echelle) + 1
    image = bytearray(b"\xff") * (w * h)
    rayon = epaisseur * echelle / 2
    marge = rayon + 1
    for outil, trait in traits:
        if outil in GOMMES:
            continue
        q = [((x - x0) * echelle, (y - y0) * echelle) for x, y in trait]
        for (ax, ay), (bx, by) in zip(q, q[1:] or q):
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            for y in range(max(0, int(min(ay, by) - marge)), min(h, int(max(ay, by) + marge) + 1)):
                for x in range(max(0, int(min(ax, bx) - marge)), min(w, int(max(ax, bx) + marge) + 1)):
                    k = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2)) if l2 else 0.0
                    couvert = rayon + 0.5 - math.hypot(x - ax - k * dx, y - ay - k * dy)
                    if couvert > 0:
                        gris = int(255 * (1 - min(1.0, couvert)))
                        image[y * w + x] = min(image[y * w + x], gris)

    return encoder(bytes(image), w, h), w, h


def ecrire_png(chemin: Path, traits, **options) -> tuple[int, int]:
    image, w, h = dessiner(traits, **options)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(image)
    return w, h
