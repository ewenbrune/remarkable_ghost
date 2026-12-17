"""Simulation du stylet : les traits arrivent sur ce qui est affiché à l'écran."""
import math
import struct
import subprocess
import time

from . import HAUTEUR, LARGEUR
from .tablette import ErreurTablette, commande_ssh

PERIPHERIQUE = "/dev/input/event1"          # reMarkable 2
CAPTEUR_X, CAPTEUR_Y = 20966, 15725         # étendue du capteur, tourné de 90 degrés
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
# Survol nécessaire pour que la tablette voie le passage stylet <-> gomme ; sinon la gomme écrit.
CHANGEMENT = 125                            # environ 0,5 s


def image_stylet(x: float, y: float, proche: int, contact: int, pression: int,
                 gomme: bool = False) -> bytes:
    """Un état du stylet, au format « struct input_event » 32 bits."""
    if not (0 <= x <= LARGEUR and 0 <= y <= HAUTEUR):
        raise ValueError(f"point hors de l'écran : {x:.0f}, {y:.0f}")
    evenements = [(EV_KEY, 321 if gomme else 320, proche), (EV_KEY, 330, contact),
                  (EV_ABS, 0, round((HAUTEUR - y) / HAUTEUR * CAPTEUR_X)),
                  (EV_ABS, 1, round(x / LARGEUR * CAPTEUR_Y)),
                  (EV_ABS, 24, pression if contact else 0),
                  (EV_ABS, 25, 0 if contact else 60), (EV_SYN, 0, 0)]
    return b"".join(struct.pack("<IIHHi", 0, 0, *e) for e in evenements)


def survol(x: float, y: float, gomme: bool = False) -> list[bytes]:
    """Approche sans contact. La position varie : Linux ignore les états répétés à l'identique."""
    return [image_stylet(min(x + k % 2 * 3, LARGEUR), y, 1, 0, 0, gomme) for k in range(CHANGEMENT)]


def images_trait(trait, pas: float = 4, pression: int = 2000, gomme: bool = False) -> list[bytes]:
    """Approche, contact, déplacement par pas réguliers, puis lever du stylet."""
    (px, py), *suite = trait
    images = (survol(px, py, gomme) if gomme else []) + [image_stylet(px, py, 1, 0, pression, gomme)] * 3 + [image_stylet(px, py, 1, 1, pression, gomme)]
    for x, y in suite:
        n = max(1, math.ceil(math.hypot(x - px, y - py) / pas))
        images += [image_stylet(px + (x - px) * k / n, py + (y - py) * k / n, 1, 1, pression, gomme)
                   for k in range(1, n + 1)]
        px, py = x, y
    return images + [image_stylet(px, py, 1, 0, pression, gomme), image_stylet(px, py, 0, 0, pression, gomme)]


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
        raise ErreurTablette(f"échec SSH pendant le tracé (code {code})")
