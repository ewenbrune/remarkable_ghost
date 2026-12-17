"""Formes simples -> traits de stylet. Coordonnées en pixels de l'image renvoyée (écran réduit de moitié)."""
import math

from . import HAUTEUR, LARGEUR
from .alphabet import lisser, texte

ECHELLE = 2                         # image -> écran
BOUTON = 90                         # coin en haut à gauche : le bouton du menu, à ne pas toucher
LONGUEUR_MAX = 40000                # pixels d'écran, soit environ 20 secondes de tracé
MINIMUM = {"ligne": 2, "fleche": 2, "rectangle": 2, "ellipse": 2, "courbe": 3, "texte": 1}


def _segments(points):
    """Un trait par segment : la tablette arrondit les coins d'un trait continu."""
    return [[a, b] for a, b in zip(points, points[1:])]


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
        return [lisser(points, 16)]
    if genre in ("rectangle", "ellipse"):
        (ax, ay), (bx, by) = points[:2]
        if genre == "rectangle":
            return _segments([(ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay)])
        cx, cy, rx, ry = (ax + bx) / 2, (ay + by) / 2, abs(bx - ax) / 2, abs(by - ay) / 2
        return [[(cx + rx * math.cos(a), cy + ry * math.sin(a))
                 for a in (2 * math.pi * k / 48 - math.pi / 2 for k in range(50))]]
    traits = _segments(points)
    if genre == "fleche":
        (ax, ay), (bx, by) = points[-2:]
        angle, pointe = math.atan2(by - ay, bx - ax), min(36, math.hypot(bx - ax, by - ay) / 2)
        traits += [[(bx, by), (bx - pointe * math.cos(angle + e), by - pointe * math.sin(angle + e))]
                   for e in (-0.5, 0.5)]
    return traits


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
    if sum(math.dist(a, b) for t in traits for a, b in zip(t, t[1:])) > LONGUEUR_MAX:
        raise ValueError("dessin trop long : le découper en plusieurs appels")
    return traits
