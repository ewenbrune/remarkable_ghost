"""Le programme Go des bulles, et la façon dont le PC l'appelle."""
import gzip
import shutil
import subprocess
import unittest
from unittest.mock import patch

from remarkable_ghost.appareil import bulle, ecran, programme, vue
from remarkable_ghost.appareil.connexion import ErreurTablette
from remarkable_ghost.trace.bulle import composer


class ProgrammeGo(unittest.TestCase):
    @unittest.skipUnless(shutil.which("go"), "Go n'est pas installé")
    def test_gestes_et_mesures(self):
        r = subprocess.run(["go", "test", "bulle.go", "bulle_test.go"], cwd=programme.SOURCE.parent, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Appel(unittest.TestCase):
    def redessiner(self, script):
        dessin = composer("Oui")
        with patch.object(bulle, "commande_ssh", lambda: ["sh", "-c", script]), patch.object(ecran, "adresse", lambda: 1):
            return bulle._redessiner("programme", "afficher", dessin, (0, 0, dessin.largeur, dessin.hauteur))

    def test_renvoie_la_reponse(self):
        self.assertEqual(self.redessiner("sleep 0.1; echo fait 0"), "fait 0")

    def test_refus_ou_panne(self):
        for script, message in (("echo stylet trop actif", "trop actif"), ("exit 1", "sans réponse")):
            with self.assertRaisesRegex(ErreurTablette, message):
                self.redessiner(script)


class PetitDefilement(unittest.TestCase):
    def test_jamais_de_geste_trop_court(self):
        for distance in (1, -1, 59, -60, 119, 120, 1430, -1430, 3000):
            gestes = []
            with patch.object(vue, "_geste", lambda t: gestes.append(t[0][0][1] - t[0][1][1])):
                vue.defiler(distance)
            self.assertEqual(sum(gestes), distance)
            self.assertGreaterEqual(min(map(abs, gestes)), vue.MINIMUM, gestes)
