"""Formes simples -> traits de stylet. Coordonnées en pixels de l'image renvoyée (écran réduit de moitié)."""
import math

from . import HAUTEUR, LARGEUR
from .alphabet import lisser, texte

ECHELLE = 2                         # image -> écran
BOUTON = 90                         # coin en haut à gauche : le bouton du menu, à ne pas toucher
LIBRE = 120                         # à gauche, la barre d'outils peut être ouverte
RAYON_GOMME = 24                    # mesuré : environ 29 pixels, marge comprise
PAS_MAX = 5                         # pixels entre deux positions du stylet, comme dans dialogue.PAS
POSITIONS_MAX = 10000               # soit environ 20 secondes de tracé
MINIMUM = {"ligne": 2, "fleche": 2, "rectangle": 2, "ellipse": 2, "courbe": 3, "texte": 1}


def _droites(points):
    """Ligne brisée en un seul trait, qui ralentit près des coins : sinon la tablette les déforme."""
    trait = [points[0]]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        longueur, fait = math.hypot(bx - ax, by - ay), 0.0
        while longueur - fait > 0.5:
            fait += min(PAS_MAX, max(0.3, min(fait, longueur - fait) / 10))
            trait.append((ax + (bx - ax) * fait / longueur, ay + (by - ay) * fait / longueur))
        trait.append((bx, by))
    return trait


def _lentement(points, pas=1.5):
    """Positions rapprochées, donc stylet lent : les courbes restent régulières."""
    trait = [points[0]]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        n = max(1, math.ceil(math.hypot(bx - ax, by - ay) / pas))
        trait += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(1, n + 1)]
    return trait


def tracer_forme(f):
    genre = f.get("forme")
    if genre not in MINIMUM:
        raise ValueError(f"forme inconnue : {genre!r}")
    points = [(float(x) * ECHELLE, float(y) * ECHELLE) for x, y in f.get("points", [])]
    if len(points) < MINIMUM[genre]:
        raise ValueError(f"« {genre} » demande au moins {MINIMUM[genre]} point(s)")
    if genre == "texte":
        return texte(f.get("texte", ""), *points[0], float(f.get("hauteur", 20)) * ECHELLE)
    if genre == "courbe":
        return [_lentement(lisser(points, 16))]
    if genre in ("rectangle", "ellipse"):
        (ax, ay), (bx, by) = points[:2]
        if genre == "rectangle":
            return [_droites([(ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay)])]
        cx, cy, rx, ry = (ax + bx) / 2, (ay + by) / 2, abs(bx - ax) / 2, abs(by - ay) / 2
        return [_lentement([(cx + rx * math.cos(a), cy + ry * math.sin(a))
                            for a in (2 * math.pi * k / 90 - math.pi / 2 for k in range(92))])]
    traits = [_droites(points)]
    if genre == "fleche":
        (ax, ay), (bx, by) = points[-2:]
        angle, pointe = math.atan2(by - ay, bx - ax), min(36, math.hypot(bx - ax, by - ay) / 2)
        gauche, droite = ((bx - pointe * math.cos(angle + e), by - pointe * math.sin(angle + e)) for e in (-0.5, 0.5))
        traits.append(_droites([gauche, (bx, by), droite]))
    return traits


def balayer(zone):
    """Trait en zigzag qui gomme un rectangle [x0, y0, x1, y1] sans trop déborder."""
    x0, y0, x1, y1 = (float(v) * ECHELLE for v in zone)
    (x0, x1), (y0, y1) = sorted((x0, x1)), sorted((y0, y1))
    if not (LIBRE <= x0 and x1 <= LARGEUR and 0 <= y0 and y1 <= HAUTEUR):
        raise ValueError(f"zone hors de la page : {zone} (x de {LIBRE // ECHELLE} à {LARGEUR // ECHELLE})")
    dx, dy = min(RAYON_GOMME, (x1 - x0) / 2), min(RAYON_GOMME, (y1 - y0) / 2)
    x0, x1, y0, y1 = x0 + dx, x1 - dx, y0 + dy, y1 - dy
    n = math.ceil((y1 - y0) / RAYON_GOMME)
    trait = []
    for k in range(n + 1):
        y = y0 + (y1 - y0) * k / max(1, n)
        trait += [(x0, y), (x1, y)] if k % 2 == 0 else [(x1, y), (x0, y)]
    return trait


def tracer_formes(formes):
    """Traits de toutes les formes, vérifiés avant le moindre envoi."""
    traits = [t for f in formes for t in tracer_forme(f)]
    if not traits:
        raise ValueError("rien à dessiner")
    for x, y in (p for t in traits for p in t):
        if not (0 <= x <= LARGEUR and 0 <= y <= HAUTEUR):
            raise ValueError(f"point hors de l'écran : {x / ECHELLE:.0f}, {y / ECHELLE:.0f}")
        if x < BOUTON and y < BOUTON:
            raise ValueError("le coin en haut à gauche est réservé au bouton du menu")
    if sum(math.ceil(math.dist(a, b) / PAS_MAX) for t in traits for a, b in zip(t, t[1:])) > POSITIONS_MAX:
        raise ValueError("dessin trop long : le découper en plusieurs appels")
    return traits
