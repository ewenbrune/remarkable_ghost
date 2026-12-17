"""Trouver l'encre sur une capture, et comparer deux captures.

La barre d'outils peut s'ouvrir ou se fermer entre deux captures : sa zone est ignorée.
"""
from ..geometrie import COIN, HAUTEUR, LARGEUR, LARGEUR_BARRE

NOIR = 60       # en dessous : encre ou texte ; le quadrillage est plus clair
ECART = 20      # éclaircissement d'un pixel dont l'encre est partie


def page_changee(avant, apres, pas=7):
    """Vrai si l'encre vue avant n'est plus en place : page tournée, défilée ou zoomée.

    Des traits ajoutés depuis ne comptent pas.
    """
    encre = [i for i in range(COIN * LARGEUR, len(avant), pas)
             if avant[i] < NOIR and i % LARGEUR >= LARGEUR_BARRE]        # la barre peut s'ouvrir ou se fermer
    return sum(apres[i] >= NOIR for i in encre) > 0.2 * len(encre)


def identiques(a, b, tolerance=60):
    """Même page, barre d'outils mise à part ; le quadrillage peut être redessiné avec de petits écarts."""
    ecarts = 0
    for y in range(COIN, HAUTEUR):
        la, lb = (g[y * LARGEUR + LARGEUR_BARRE:(y + 1) * LARGEUR] for g in (a, b))
        if la != lb:
            ecarts += sum(abs(p - q) > 8 for p, q in zip(la, lb))
            if ecarts > tolerance:
                return False
    return True


def pixels_effaces(avant, apres, trait):
    """Positions des pixels dont l'encre a disparu, dans le rectangle qui contient le trait."""
    x0, x1 = (int(f(x for x, _ in trait)) for f in (min, max))
    y0, y1 = (int(f(y for _, y in trait)) for f in (min, max))
    effaces = []
    for y in range(y0, min(HAUTEUR, y1 + 1)):
        i, j = y * LARGEUR + x0, y * LARGEUR + min(LARGEUR, x1 + 1)
        if avant[i:j] != apres[i:j]:
            effaces += [k for k in range(i, j) if apres[k] - avant[k] > ECART]
    return effaces if len(effaces) > 12 else []


def _voisinage(trait, rayon):
    """Morceaux de lignes (début, fin) de l'image autour du trait."""
    for (ax, ay), (bx, by) in zip(trait, trait[1:]):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) / 4))
        for k in range(n + 1):
            x, y = int(ax + (bx - ax) * k / n), int(ay + (by - ay) * k / n)
            x0, x1 = max(0, x - rayon), min(LARGEUR, x + rayon + 1)
            for ligne in range(max(0, y - rayon), min(HAUTEUR, y + rayon + 1)):
                yield ligne * LARGEUR + x0, ligne * LARGEUR + x1


def assombri(avant, apres, trait, rayon=4):
    """Vrai si un trait est apparu là, même clair (surligneur, couleurs)."""
    return any(sum(q < p - 8 for p, q in zip(avant[i:j], apres[i:j])) >= 2 for i, j in _voisinage(trait, rayon))


def touche_encre(gris, trait, rayon=4):
    """Vrai s'il y a de l'encre sur le trait ou tout près."""
    return any(min(gris[i:j]) < NOIR for i, j in _voisinage(trait, rayon))


def occupee(gris, y, x0, x1):
    """Vrai s'il y a de l'encre sur la ligne y, entre x0 et x1."""
    return min(gris[y * LARGEUR + x0:y * LARGEUR + x1]) < NOIR
