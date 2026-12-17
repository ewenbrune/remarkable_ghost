"""Afficher une bulle par-dessus la page, sans rien écrire dans le document.

L'écran à encre ne redessine que les zones que l'interface lui signale. On ouvre donc l'aperçu des pages,
puis on revient, ce qui redessine toute la page, pendant qu'un petit programme recopie la bulle en boucle dans
l'image : l'écran la prend pour la page. Elle reste jusqu'à ce que l'interface redessine cet endroit.

L'image réellement affichée est aussi en mémoire : on la lit pour contrôler, et recommencer s'il manque un bout.
"""
import gzip
import hashlib
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from ..geometrie import HAUTEUR, LARGEUR
from ..image.encre import NOIR
from . import ecran, stylet
from .barre import BarreOuverte, actif
from .connexion import CACHE, ErreurTablette, commande_ssh, executer

SOURCE = Path(__file__).parent.parent / "tablette" / "bulle.go"
APERCU, RETOUR = (56, 1480), (100, 56)      # quatre carrés dans la barre ; « Back » dans l'aperçu
TITRE = 110                                 # ligne sous le titre de l'aperçu
# Image affichée : 2 octets par pixel, le premier allant de 0 (noir) à 30 (blanc), tournée d'un quart de tour.
PAS, OCTETS_AFFICHES, MILIEU = 1880, 1404 * 1880 * 2, 15
DUREES = 1500, 3000, 3000                   # ms de recopie à chaque essai : une page de PDF est lente à dessiner
PARFAIT, PASSABLE = 0.001, 0.01             # parts de pixels faux
_affichee = None                            # adresse de l'image affichée


def montrer(bulle, coin) -> tuple:
    """Affiche la bulle, son coin en haut à gauche à `coin` ; renvoie sa zone (x0, y0, x1, y1) en pixels d'écran."""
    programme = _installer()
    zone = *coin, coin[0] + bulle.largeur, coin[1] + bulle.hauteur
    with BarreOuverte() as barre:
        _trouver_affichage(programme, barre.gris)
        for essai, duree in enumerate(DUREES, 1):
            with _page_redessinee(barre), _recopie(programme, bulle, zone, duree):
                stylet.appuyer(*RETOUR)
            if part_fausse(bulle, zone) <= (PARFAIT if essai < len(DUREES) else PASSABLE):
                return zone
    effacer()
    raise ErreurTablette("la bulle ne s'affiche pas entièrement : elle a été effacée. Utiliser repondre")


def effacer() -> None:
    """Fait redessiner la page à la place de la bulle."""
    with BarreOuverte() as barre, _page_redessinee(barre):
        stylet.appuyer(*RETOUR)


@contextmanager
def _page_redessinee(barre):
    """Ouvre l'aperçu des pages. Le bloc doit toucher RETOUR : la tablette redessine alors toute la page."""
    x, y = APERCU
    encre = sum(barre.gris[v * LARGEUR + u] < NOIR for v in range(y - 30, y + 31) for u in range(x - 30, x + 31))
    if not 450 < encre < 750:               # 596 pixels : les quatre carrés
        raise ErreurTablette("bouton de l'aperçu des pages introuvable dans la barre d'outils. Rien n'a été fait")
    stylet.appuyer(*APERCU)
    if not _attendre_apercu(True):
        raise ErreurTablette("l'aperçu des pages ne s'ouvre pas : regarder l'écran avec lire_page")
    try:
        yield
    finally:
        if not _attendre_apercu(False):     # l'appui s'est perdu, ou le bloc a échoué avant
            stylet.appuyer(*RETOUR)
            if not _attendre_apercu(False):
                raise ErreurTablette("l'aperçu des pages est resté ouvert : demander à l'utilisateur de toucher « Back »")
        barre.gris = ecran.capturer()


def _attendre_apercu(ouvert) -> bool:
    for _ in range(12):
        if apercu_ouvert(ecran.capturer()) == ouvert:
            return True
        time.sleep(0.1)
    return False


def apercu_ouvert(gris) -> bool:
    """L'aperçu a un titre souligné sur toute la largeur, et pas de barre d'outils."""
    ligne = gris[TITRE * LARGEUR:(TITRE + 1) * LARGEUR]
    return sum(v < NOIR for v in ligne) > 0.95 * LARGEUR and actif(gris) is None


def presente(gris, bulle, zone) -> bool:
    """Vrai si la bulle est encore dans cette capture, même si l'utilisateur a écrit un peu dessus."""
    x0, y0, x1, y1 = zone
    faux = sum((a < NOIR) != (b < NOIR) for y in range(y0, y1, 2)
               for a, b in zip(gris[y * LARGEUR + x0:y * LARGEUR + x1], bulle.gris[(y - y0) * bulle.largeur:]))
    return faux < 0.05 * len(range(y0, y1, 2)) * bulle.largeur


def part_fausse(bulle, zone) -> float:
    """Part des pixels de la bulle qui ne sont pas affichés comme prévu."""
    noirs = _noirs_affiches(zone)
    return sum(a != (b < 128) for a, b in zip(noirs, bulle.gris)) / len(bulle.gris)


# --- Programme de la tablette

def _installer() -> str:
    """Compile le programme si besoin, le copie dans /tmp, vidé à chaque redémarrage ; renvoie son chemin."""
    empreinte = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]
    local, distant = CACHE.parent / f"bulle-{empreinte}", f"/tmp/ghost-bulle-{empreinte}"
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        provisoire = local.with_suffix(".tmp")
        try:
            r = subprocess.run(["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(provisoire), str(SOURCE)],
                               env={**os.environ, "GOOS": "linux", "GOARCH": "arm", "GOARM": "7", "CGO_ENABLED": "0"},
                               stdin=subprocess.DEVNULL, capture_output=True)
        except FileNotFoundError:
            raise ErreurTablette("les bulles demandent Go sur le PC, pour compiler leur petit programme. "
                                 "Utiliser repondre") from None
        if r.returncode:
            raise ErreurTablette(f"programme des bulles impossible à compiler : {r.stderr.decode(errors='replace')[-300:]}")
        provisoire.replace(local)
    if executer(f"[ -x {distant} ] && echo oui; true").strip() != b"oui":
        copie = f"gunzip > {distant}.tmp && chmod 700 {distant}.tmp && mv {distant}.tmp {distant}"
        r = subprocess.run(commande_ssh() + [copie], input=gzip.compress(local.read_bytes()), capture_output=True)
        if r.returncode:
            raise ErreurTablette("impossible de copier le programme des bulles sur la tablette. Utiliser repondre")
    return distant


@contextmanager
def _recopie(programme, bulle, zone, duree):
    """Recopie la bulle en boucle dans l'image de l'interface pendant `duree` millisecondes, bloc compris."""
    x0, y0, _, _ = zone
    debut = 8 + (y0 * LARGEUR + x0) * 4     # après l'en-tête de 8 octets
    p = subprocess.Popen(commande_ssh() + [
        f"gunzip | {programme} recopier $(pidof xochitl | cut -d' ' -f1) {ecran.adresse()} {ecran.OCTETS} "
        f"{debut} {LARGEUR * 4} {bulle.largeur * 4} {duree}"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        p.stdin.write(gzip.compress(b"".join(bytes((v, v, v, 255)) for v in bulle.gris), 1))
        p.stdin.close()
        if (reponse := p.stdout.readline().strip()) != b"pret":
            raise ErreurTablette(f"bulle refusée par la tablette ({reponse.decode(errors='replace')}). Utiliser repondre")
        yield
    finally:
        p.stdout.read()
        p.stdout.close()
        p.wait()


# --- Image réellement affichée

def _trouver_affichage(programme, gris) -> None:
    """Retient l'adresse de l'image affichée. Refuse s'il n'y en a pas une seule qui ressemble à la page."""
    global _affichee
    if _affichee is not None and _ressemble(_affichee, gris):
        return
    adresses = executer(f"{programme} chercher $(pidof xochitl | cut -d' ' -f1) {OCTETS_AFFICHES}").split()
    bonnes = [a for a in map(int, adresses) if _ressemble(a, gris)]
    if len(bonnes) != 1:
        _affichee = None
        raise ErreurTablette("image affichée introuvable dans la mémoire de la tablette : les bulles ne sont pas prises en "
                             "charge par cette version de son logiciel. Utiliser repondre")
    _affichee = bonnes[0]


def _ressemble(adresse, gris) -> bool:
    """Vrai si cette image montre la même chose que la capture : le bouton noir de la barre ouverte, et la page."""
    zone = 0, 112, 200, HAUTEUR
    noirs = _noirs_affiches(zone, adresse)
    vus = b"".join(gris[y * LARGEUR + zone[0]:y * LARGEUR + zone[2]] for y in range(zone[1], zone[3]))
    return any(noirs) and sum(a != (b < 128) for a, b in zip(noirs, vus)) < 0.02 * len(vus)


def _noirs_affiches(zone, adresse=None) -> list[bool]:
    """Pour chaque pixel de la zone, ligne par ligne : est-il affiché en noir ?"""
    x0, y0, x1, y1 = zone
    debut = (_affichee if adresse is None else adresse) + 8 + (LARGEUR - x1) * PAS * 2
    page = debut // ecran.PAGE * ecran.PAGE
    octets = ecran.memoire(page, debut - page + (x1 - x0) * PAS * 2)[debut - page::2]
    if len(octets) < (x1 - x0) * PAS:
        return []
    return [octets[(x1 - 1 - x) * PAS + HAUTEUR - 1 - y] < MILIEU for y in range(y0, y1) for x in range(x0, x1)]
