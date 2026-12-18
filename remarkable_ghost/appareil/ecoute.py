"""Écoute du stylet et des doigts en direct, sans attendre que la tablette enregistre la page."""
import struct
import subprocess
import threading
import time

from ..geometrie import HAUTEUR, LARGEUR
from . import doigts
from .stylet import CAPTEUR_X, CAPTEUR_Y, EV_ABS, EV_KEY, EV_SYN, PERIPHERIQUE, PRESSION
from .connexion import ErreurTablette, commande_ssh, oublier_hote

GLISSEMENT = 60         # au-delà, un doigt a sans doute fait défiler ou tourné la page

SURVOL = 1.0            # secondes au-dessus de la croix d'une bulle pour la fermer


class Suivi:
    """Sait si l'utilisateur a écrit, quand il s'est arrêté et jusqu'où va son texte à l'écran.

    Nos propres traits se reconnaissent à leur pression constante et sont ignorés.
    """

    def __init__(self):
        self.nouveau = False        # des traits n'ont pas encore été lus
        self.traits = 0             # nombre de gestes de l'utilisateur au stylet
        self.bas = None             # bas du texte à l'écran ; None si la page a pu bouger
        self.proche = self.gomme = self.contact = False
        self.dernier = 0.0
        self.cible = None           # zone de la croix d'une bulle
        self._entree = None         # heure à laquelle le stylet est arrivé sur la cible
        self._x = self._y = self._pression = 0
        self._trait, self._pressions = [], set()
        self._case, self._positions, self._departs = 0, {}, {}

    def stylet(self, genre, code, valeur, heure):
        if genre == EV_SYN:
            self._survoler(heure)
        if genre == EV_KEY and code in (320, 321):
            self.proche = bool(valeur)
            if valeur:
                self.gomme = code == 321
        elif genre == EV_KEY and code == 330:
            self.contact = bool(valeur)
        elif genre == EV_ABS and code == 0:
            self._y = (1 - valeur / CAPTEUR_X) * HAUTEUR
        elif genre == EV_ABS and code == 1:
            self._x = valeur / CAPTEUR_Y * LARGEUR
        elif genre == EV_ABS and code == 24:
            self._pression = valeur
        elif genre == EV_SYN and self.contact:
            self._trait.append(self._y)
            self._pressions.add(self._pression)
        elif genre == EV_SYN and self._trait:
            trait, pressions = self._trait, self._pressions
            self._trait, self._pressions = [], set()
            if pressions != {PRESSION}:
                self.dernier = heure
                self.traits += 1
                if not self.gomme:
                    self.nouveau = True
                    self.bas = max([self.bas or 0] + trait)

    def _survoler(self, heure):
        x0, y0, x1, y1 = self.cible or (0, 0, 0, 0)
        if not (self.proche and x0 <= self._x < x1 and y0 <= self._y < y1):
            self._entree = None
        elif self._entree is None:
            self._entree = heure

    def cible_survolee(self, heure):
        """Vrai si le stylet est sur la cible depuis assez longtemps. Immobile, il n'envoie rien : d'où l'heure."""
        return self._entree is not None and not self.contact and heure - self._entree >= SURVOL

    def doigt(self, genre, code, valeur):
        if genre != EV_ABS:
            if genre == EV_SYN:
                for case, depart in self._departs.items():
                    if depart is None:
                        self._departs[case] = tuple(self._positions.get(case, (0, 0)))
            return
        if code == 47:
            self._case = valeur
        elif code == 57 and valeur >= 0:
            # Stylet proche, c'est la paume de la main qui écrit ; les autres numéros sont nos propres gestes.
            if not self.proche and valeur not in doigts.NOS_NUMEROS:
                self._departs[self._case] = None
        elif code == 57:
            depart = self._departs.pop(self._case, None)
            arrivee = self._positions.get(self._case, (0, 0))
            if depart and max(abs(a - b) for a, b in zip(depart, arrivee)) > GLISSEMENT:
                self.bas = None
        elif code in (53, 54):
            self._positions.setdefault(self._case, [0, 0])[code - 53] = valeur

    def message_fini(self, silence, heure):
        if not self.nouveau or self.contact:
            return False
        calme = heure - self.dernier
        return calme >= silence * 2 or (calme >= silence and not self.proche)


class Ecoute:
    """Deux flux SSH permanents, relus par des fils d'exécution. Le verrou protège `suivi`."""

    def __init__(self):
        self.suivi, self.verrou, self.flux = Suivi(), threading.Lock(), []

    def demarrer(self):
        if self.flux and all(p.poll() is None for p in self.flux):
            return
        if self.flux:                       # un flux est tombé : câble débranché, ou tablette en veille
            oublier_hote()
        self.arreter()
        with self.verrou:
            cible, self.suivi = self.suivi.cible, Suivi()
            self.suivi.cible = cible
        for peripherique, traiter in ((PERIPHERIQUE, self._stylet), (doigts.PERIPHERIQUE, self._doigt)):
            p = subprocess.Popen(commande_ssh() + [f"echo pret; exec cat {peripherique}"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.flux.append(p)
            if p.stdout.readline() != b"pret\n":
                self.arreter()
                oublier_hote()
                raise ErreurTablette("connexion à la tablette refusée ou perdue : est-elle allumée et déverrouillée ?")
            threading.Thread(target=self._lire, args=(p, traiter, self.suivi), daemon=True).start()

    def arreter(self):
        for p in self.flux:
            p.terminate()
        self.flux = []

    @property
    def bas(self):
        """Bas du dernier texte à l'écran, ou None si la page a pu bouger."""
        with self.verrou:
            return self.suivi.bas

    @bas.setter
    def bas(self, valeur):
        with self.verrou:
            self.suivi.bas = valeur

    def viser(self, zone):
        """Zone (x0, y0, x1, y1) dont on veut savoir si le stylet la survole, ou None."""
        with self.verrou:
            self.suivi.cible, self.suivi._entree = zone, None

    def cible_survolee(self):
        with self.verrou:
            return self.suivi.cible_survolee(time.monotonic())

    @property
    def stylet_proche(self):
        with self.verrou:
            return self.suivi.proche

    def gestes(self):
        """Valeur qui change dès que l'utilisateur fait un geste au stylet."""
        with self.verrou:
            return id(self.suivi), self.suivi.traits

    def prendre_message(self, silence):
        """Vrai une seule fois par message, quand l'utilisateur a fini de l'écrire."""
        with self.verrou:
            fini = self.suivi.message_fini(silence, time.monotonic())
            if fini:
                self.suivi.nouveau = False
            return fini

    def attendre_stylet_leve(self, limite=15):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            if not self.stylet_proche:
                return
            time.sleep(0.2)
        raise ErreurTablette("le stylet est toujours près de l'écran : demander de le lever")

    def _lire(self, p, traiter, suivi):
        while len(bloc := p.stdout.read(16)) == 16:
            with self.verrou:
                traiter(suivi, *struct.unpack_from("<HHi", bloc, 8))

    @staticmethod
    def _stylet(suivi, genre, code, valeur):
        suivi.stylet(genre, code, valeur, time.monotonic())

    @staticmethod
    def _doigt(suivi, genre, code, valeur):
        suivi.doigt(genre, code, valeur)
