"""Simulation du stylet : les traits arrivent sur ce qui est affiché à l'écran."""
import math
import struct
import subprocess
import time

from ..geometrie import HAUTEUR, LARGEUR, PAS
from .connexion import ErreurTablette, commande_ssh, oublier_hote

PERIPHERIQUE = "/dev/input/event1"          # reMarkable 2
CAPTEUR_X, CAPTEUR_Y = 20966, 15725         # étendue du capteur, tourné de 90 degrés
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
POINTE, GOMME = 320, 321                    # les deux bouts du Marker Plus
PRESSION = 2000                             # constante : c'est ce qui distingue nos traits


def image_stylet(x: float, y: float, proche: int, contact: int, pression: int, bout: int = POINTE) -> bytes:
    """Un état du stylet, au format « struct input_event » 32 bits."""
    if not (0 <= x <= LARGEUR and 0 <= y <= HAUTEUR):
        raise ValueError(f"point hors de l'écran : {x:.0f}, {y:.0f}")
    evenements = [(EV_KEY, bout, proche), (EV_KEY, 330, contact),
                  (EV_ABS, 0, round((HAUTEUR - y) / HAUTEUR * CAPTEUR_X)),
                  (EV_ABS, 1, round(x / LARGEUR * CAPTEUR_Y)),
                  (EV_ABS, 24, pression if contact else 0),
                  (EV_ABS, 25, 0 if contact else 60), (EV_SYN, 0, 0)]
    return b"".join(struct.pack("<IIHHi", 0, 0, *e) for e in evenements)


def survol(x: float, y: float, images: int = 40, bout: int = POINTE) -> list[bytes]:
    """Approche sans contact. La position varie : Linux ignore les états répétés à l'identique."""
    return [image_stylet(min(x + k % 2 * 3, LARGEUR), y, 1, 0, 0, bout) for k in range(images)]


def images_appui(x: float, y: float) -> list[bytes]:
    """Appui bref sur un bouton."""
    return (survol(x, y, 20) + [image_stylet(x + k % 2, y, 1, 1, PRESSION) for k in range(15)]
            + [image_stylet(x, y, 1, 0, 0), image_stylet(x, y, 0, 0, 0)])


def images_trait(trait, pas: float = 4, pression: int = PRESSION, bout: int = POINTE) -> list[bytes]:
    """Approche, contact, déplacement par pas réguliers, puis lever du stylet."""
    (px, py), *suite = trait
    images = [image_stylet(px, py, 1, 0, pression, bout)] * 3 + [image_stylet(px, py, 1, 1, pression, bout)]
    for x, y in suite:
        n = max(1, math.ceil(math.hypot(x - px, y - py) / pas))
        images += [image_stylet(px + (x - px) * k / n, py + (y - py) * k / n, 1, 1, pression, bout)
                   for k in range(1, n + 1)]
        px, py = x, y
    return images + [image_stylet(px, py, 1, 0, pression, bout), image_stylet(px, py, 0, 0, pression, bout)]


def envoyer(images: list[bytes], delai: float = 0.004) -> None:
    p = subprocess.Popen(commande_ssh() + [f"cat > {PERIPHERIQUE}"], stdin=subprocess.PIPE)
    try:
        for image in images:
            p.stdin.write(image)
            p.stdin.flush()
            time.sleep(delai)
    except OSError:
        pass                                # connexion perdue : signalée par le code de retour
    finally:
        try:                                # relever le stylet même après une interruption
            p.stdin.write(images[-1])
            p.stdin.close()
        except OSError:
            pass
        code = p.wait()
    if code:
        oublier_hote()
        raise ErreurTablette(f"échec SSH pendant le tracé (code {code})")


def tracer(traits) -> None:
    """Trace à la vitesse d'écriture."""
    envoyer(survol(*traits[0][0]) + [i for t in traits for i in images_trait(t, PAS)], 0.002)


def appuyer(x: float, y: float, fois: int = 1) -> None:
    """Appuie brièvement sur un bouton."""
    envoyer(images_appui(x, y) * fois)


def gommer(trait) -> None:
    """Efface le long du trait avec le bout gomme, quel que soit l'outil choisi.

    L'approche dure 0,5 s : plus courte, la tablette ne reconnaît pas ce bout et écrit.
    """
    envoyer(survol(*trait[0], 125, GOMME) + images_trait(trait, PAS, bout=GOMME), 0.004)
