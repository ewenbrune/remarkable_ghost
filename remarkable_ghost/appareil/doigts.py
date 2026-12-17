"""Simulation des doigts : faire défiler la page et zoomer, à deux doigts.

Un seul doigt ne fait rien sur une page, et les doigts n'écrivent jamais.
"""
import struct
import subprocess
import time

from ..geometrie import HAUTEUR, LARGEUR
from .connexion import ErreurTablette, commande_ssh, oublier_hote

PERIPHERIQUE = "/dev/input/event2"          # reMarkable 2
EV_SYN, EV_ABS = 0, 3
DOIGT, X, Y, NUMERO, PRESSION = 47, 53, 54, 57, 58      # codes ABS_MT_*
NOS_NUMEROS = range(60000, 65000)           # numéros de contact réservés : l'écoute reconnaît ainsi nos gestes
PERIODE = 0.012                             # entre deux états, comme le vrai capteur
DUREE, ARRET = 0.8, 0.3                     # l'arrêt avant de lever évite que la page continue sur sa lancée
_numero = 0


def _evenements(*liste) -> bytes:
    return b"".join(struct.pack("<IIHHi", 0, 0, *e) for e in (*liste, (EV_SYN, 0, 0)))


def images_geste(trajets, duree=DUREE, arret=ARRET) -> list[bytes]:
    """États successifs de l'écran pour des doigts allant chacun de `depart` à `arrivee`, en pixels d'écran."""
    global _numero
    for x, y in (p for trajet in trajets for p in trajet):
        if not (0 <= x < LARGEUR and 0 <= y < HAUTEUR):
            raise ValueError(f"doigt hors de l'écran : {x:.0f}, {y:.0f}")
    images, pas = [], round(duree / PERIODE)
    for k in range(pas + round(arret / PERIODE) + 1):
        t = min(1, k / pas)
        t = t * t * (3 - 2 * t)             # départ et arrivée en douceur
        etat = []
        for doigt, ((x0, y0), (x1, y1)) in enumerate(trajets):
            etat.append((EV_ABS, DOIGT, doigt))
            if k == 0:
                _numero = (_numero + 1) % len(NOS_NUMEROS)
                etat.append((EV_ABS, NUMERO, NOS_NUMEROS[_numero]))
            etat += [(EV_ABS, X, round(x0 + (x1 - x0) * t)), (EV_ABS, Y, HAUTEUR - 1 - round(y0 + (y1 - y0) * t)),
                     (EV_ABS, PRESSION, 60 + k % 3)]
        images.append(_evenements(*etat))
    leves = [e for doigt in range(len(trajets)) for e in ((EV_ABS, DOIGT, doigt), (EV_ABS, NUMERO, -1))]
    return images + [_evenements(*leves)]


def images_appui(x, y) -> list[bytes]:
    return images_geste([((x, y), (x + 2, y))], duree=0.05, arret=0.03)


def envoyer(images) -> None:
    p = subprocess.Popen(commande_ssh() + [f"cat > {PERIPHERIQUE}"], stdin=subprocess.PIPE)
    try:
        for image in images:
            p.stdin.write(image)
            p.stdin.flush()
            time.sleep(PERIODE)
        p.stdin.close()
    except OSError:
        pass                                # connexion perdue : signalée par le code de retour
    if p.wait():
        oublier_hote()
        raise ErreurTablette("connexion à la tablette perdue pendant un geste")
