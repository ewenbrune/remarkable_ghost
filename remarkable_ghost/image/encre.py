"""Trouver l'encre sur une capture, et comparer deux captures.

La barre d'outils peut s'ouvrir ou se fermer entre deux captures : sa zone est ignorée.
"""
from ..geometrie import COIN, HAUTEUR, LARGEUR, LARGEUR_BARRE

NOIR = 60       # en dessous : encre ou texte ; le quadrillage est plus clair
ENCRE_CLAIRE = 140  # encre grise ou surligneur ; un peu de quadrillage passe aussi
ECART = 20      # éclaircissement d'un pixel dont l'encre est partie
BRUIT = 24      # pixels de quadrillage que la tablette peut redessiner autrement après un effacement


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


PAGE = (0, 0, LARGEUR, HAUTEUR)


def boite(trait, marge=0):
    """Rectangle (x0, y0, x1, y1) autour du trait, limité à l'écran, bornes x1 et y1 exclues."""
    xs, ys = zip(*trait)
    return (max(0, int(min(xs)) - marge), max(0, int(min(ys)) - marge),
            min(LARGEUR, int(max(xs)) + marge + 1), min(HAUTEUR, int(max(ys)) + marge + 1))


def pixels_effaces(avant, apres, zone, sauf=()):
    """Positions des pixels dont l'encre a disparu dans une boîte, en dehors des boîtes `sauf`."""
    x0, y0, x1, y1 = zone
    effaces = []
    for y in range(y0, y1):
        i, j = y * LARGEUR + x0, y * LARGEUR + x1
        if avant[i:j] != apres[i:j]:
            effaces += [k for k in range(i, j) if apres[k] - avant[k] > ECART and not any(_dans(k % LARGEUR, y, s) for s in sauf)]
    return effaces if len(effaces) > BRUIT else []


def aplat_efface(avant, apres, zone):
    """Vrai si de l'encre, même claire, a disparu : des taches pleines, pas les lignes fines du quadrillage redessiné."""
    effaces = set(pixels_effaces(avant, apres, zone))
    return sum(i + 2 in effaces and i + 2 * LARGEUR in effaces and i + 2 * LARGEUR + 2 in effaces for i in effaces) > 8


def encre_autour(gris, dedans, dehors):
    """Vrai s'il y a de l'encre foncée dans la boîte `dehors` mais pas dans `dedans`."""
    x0, y0, x1, y1 = dehors
    return any(gris[y * LARGEUR + x] < NOIR and not _dans(x, y, dedans)
               for y in range(y0, y1) if occupee(gris, y, x0, x1) for x in range(x0, x1))


def traits_visibles(gris, traits, pdf=False):
    """Vrai si ces traits d'un fichier .rm sont bien à l'écran : c'est donc la page affichée, même défilée.

    Dans un PDF, la page est réduite pour tenir à l'écran, mais ses traits sont notés à la taille d'origine :
    l'échelle dépend du format (0,71 pour une page A4), donc on la cherche.
    """
    if pdf:
        return any(_posees(gris, _a_l_ecran(traits, 1.0015 ** k), 0, 0.95, 40) for k in range(-600, 400))
    points = _a_l_ecran(traits)
    if not points:
        return False
    return (_posees(gris, points, 0, 0.9, 1)
            or any(_posees(gris, points, d, 0.95, 30) for d in range(4, max(y for _, y in points), 4)))


def _a_l_ecran(traits, echelle=1.0):
    """Au plus 800 points de ces traits, en pixels d'écran. Dans un fichier .rm, x part du milieu de la page."""
    pas = max(1, sum(map(len, traits)) // 400)
    points = [p for t in traits for p in t][::pas]
    points = [(int(x * echelle + LARGEUR / 2), int(y * echelle)) for x, y in points]
    return [(x, y) for x, y in points if 2 <= x < LARGEUR - 2]


def descente_entre(avant, apres):
    """De combien de pixels la page est descendue entre deux captures ; None si l'encre ne le dit pas."""
    points = _echantillon(avant)
    descentes = sorted(range(-HAUTEUR, HAUTEUR, 4), key=abs)
    proche = next((d for d in descentes if _posees(apres, points, d, 0.95, 30)), None)
    if proche is None:
        return None
    # La recherche tolère quelques pixels : garder le décalage où le plus de points tombent juste.
    return max(range(proche - 6, proche + 7), key=lambda d: (sum(
        0 <= y - d < HAUTEUR and apres[(y - d) * LARGEUR + x] < NOIR for x, y in points), -abs(d)))


def petite_descente(avant, apres, maximum):
    """Comme descente_entre, pour une descente de 0 à `maximum` : les compare toutes. Dans le doute, la plus grande."""
    points = _echantillon(avant)
    juste = lambda d: sum(y < d or apres[(y - d) * LARGEUR + x] < NOIR for x, y in points)
    mieux = max(range(maximum, -1, -1), key=juste)
    return mieux if len(points) >= 30 and juste(mieux) > 0.9 * len(points) else None


def _echantillon(gris):
    """Environ 400 points d'encre, hors de la barre d'outils et des boutons du haut."""
    points = [(i % LARGEUR, i // LARGEUR) for i in range(COIN * LARGEUR, len(gris), 7)
              if gris[i] < NOIR and LARGEUR_BARRE <= i % LARGEUR < LARGEUR - 2]
    return points[::max(1, len(points) // 400)]


def _posees(gris, points, descente, part, minimum):
    """Vrai si les points encore à l'écran après cette descente y sont sur de l'encre."""
    vus = [(x, y - descente) for x, y in points if 2 <= y - descente < HAUTEUR - 2]
    if len(vus) < minimum:
        return False
    rates = (1 - part) * len(vus)
    for x, y in vus:
        if min(min(gris[(y + d) * LARGEUR + x - 2:(y + d) * LARGEUR + x + 3]) for d in (-2, 0, 2)) >= ENCRE_CLAIRE:
            rates -= 1
            if rates < 0:
                return False
    return True


def _dans(x, y, zone):
    return zone[0] <= x < zone[2] and zone[1] <= y < zone[3]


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


def bas_du_contenu(gris, x0, x1, haut, bas):
    """Dernière ligne encrée entre `haut` et `bas`, ou `haut`."""
    return next((y for y in range(bas, haut, -1) if occupee(gris, y, x0, x1)), haut)


def occupee(gris, y, x0, x1):
    """Vrai s'il y a de l'encre sur la ligne y, entre x0 et x1."""
    return min(gris[y * LARGEUR + x0:y * LARGEUR + x1]) < NOIR
