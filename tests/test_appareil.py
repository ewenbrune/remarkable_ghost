"""Documents, stylet, écoute, capture et choix d'outil, sans la tablette."""
import gzip
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost.appareil import connexion, documents, doigts, ecoute, ecran, selection, stylet, vue
from remarkable_ghost.appareil.connexion import ErreurTablette
from remarkable_ghost.appareil.programme import SansProgramme
from remarkable_ghost.appareil.stylet import images_trait
from remarkable_ghost.geometrie import HAUTEUR, LARGEUR

from .simulateur import ecrire, page_avec, glisser_a, toucher


class Documents(unittest.TestCase):
    DOCS = [{"id": "a", "visibleName": "Autre", "lastOpened": "20"},
            {"id": "b", "visibleName": "Test", "lastOpened": "10"}]

    def test_suit_le_carnet_affiche(self):
        for etat, attendu in [(documents.Affichage(True, "b"), "b"), (documents.Affichage(True), "a"),
                              (documents.Affichage(False), "a")]:
            with patch.object(documents, "documents", return_value=self.DOCS), \
                    patch.object(documents, "affichage", return_value=etat):
                self.assertEqual(documents.trouver()["id"], attendu)

    def test_refuse_si_rien_n_est_ouvert(self):
        with patch.object(documents, "documents", return_value=self.DOCS), \
                patch.object(documents, "affichage", return_value=documents.Affichage(True)), \
                self.assertRaises(ErreurTablette):
            documents.exiger_affiche(self.DOCS[0])

    def test_journal(self):
        a, b, p, q = (c * 8 + "-0000-0000-0000-" + c * 12 for c in "abcd")
        ouvre = "{} rm xochitl[1]: rm.documentlockmanager Opening document in unlocked mode: {} (x)"
        ferme = "{} rm xochitl[1]: rm.docworker  -> worker on {} now exiting (x)"
        page = "{} rm xochitl[1]: rm.docworker loaded pageId={}, version=6 (x)"
        lignes = [ouvre.format("10.5", a), page.format("10.6", p), page.format("10.7", q)]
        lire = lambda l: documents.analyser_journal("\n".join(l))
        self.assertEqual(lire([]), (False, None, 0, None))
        self.assertEqual(lire(lignes), (True, a, 10.5, p))
        self.assertEqual(lire(lignes + [ouvre.format("20", b), ferme.format("21", a)]).ident, b)
        self.assertEqual(lire(lignes + [ferme.format("21", a)]), (True, None, 0, None))


class Stylet(unittest.TestCase):
    def test_commence_et_finit_stylet_leve(self):
        images = images_trait([(0, 0), (40, 0)], pas=4)
        etats = [struct.unpack_from("<i", i, 16 + 12)[0] for i in images]   # contact
        self.assertEqual(etats, [0] * 3 + [1] * 11 + [0] * 2)

    def test_refuse_un_point_hors_ecran(self):
        with self.assertRaises(ValueError):
            images_trait([(LARGEUR + 1, 0)])


def glisser(suivi, y0, y1):
    for e in [(3, 47, 0), (3, 57, 5), (3, 53, 700), (3, 54, y0), (0, 0, 0), (3, 54, y1), (0, 0, 0), (3, 57, -1), (0, 0, 0)]:
        suivi.doigt(*e)


class EcouteDirecte(unittest.TestCase):
    def test_suit_les_traits_et_ignore_les_notres(self):
        s = ecoute.Suivi()
        ecrire(s, [(100, 200), (150, 260)], heure=10)
        ecrire(s, [(100, 900), (150, 900)], pression=stylet.PRESSION, heure=11)
        self.assertAlmostEqual(s.bas, 260, delta=1)
        self.assertFalse(s.message_fini(2, 11))
        self.assertTrue(s.message_fini(2, 12))
        s.nouveau = False
        self.assertFalse(s.message_fini(2, 99))

    def test_defilement(self):
        s = ecoute.Suivi()
        ecrire(s, [(100, 1500), (150, 1500)])
        glisser(s, 900, 920)
        self.assertIsNotNone(s.bas)
        glisser(s, 1200, 300)
        self.assertIsNone(s.bas)
        ecrire(s, [(100, 700), (150, 700)])
        self.assertAlmostEqual(s.bas, 700, delta=1)

    def test_bouton_touche_du_doigt(self):
        s = ecoute.Suivi()
        s.cibles = {"oui": (200, 300, 400, 400), "non": (600, 300, 800, 400)}
        toucher(s, 100, 350)                                    # à côté
        toucher(s, 300, 350, duree=2)                           # main posée
        toucher(s, 300, 350, doigts_poses=2)                    # défilement
        toucher(s, 300, 350, vers=(700, 350))                   # glissement
        s.stylet(1, 320, 1, 0)
        toucher(s, 300, 350)                                    # paume de la main qui écrit
        self.assertIsNone(s.bouton)
        s.stylet(1, 320, 0, 0)
        toucher(s, 650, 350)
        self.assertEqual(s.bouton, "non")

    def test_glissement_a_trois_doigts(self):
        s = ecoute.Suivi()
        for geste in ((1, 400, 0), (2, 0, 400), (4, 400, 0), (3, 50, 0), (3, 400, 0, 5)):
            glisser_a(s, *geste)
            self.assertFalse(s.geste, geste)
        for sens, nom in (((400, 30), "autre"), ((-400, 0), "autre"), ((0, 400), "bas"), ((30, -400), "autre")):
            s.geste = None
            glisser_a(s, 3, *sens)
            self.assertEqual(s.geste, nom, sens)


class Ecran(unittest.TestCase):
    def test_capture_et_adresse_retrouvee(self):
        octets = LARGEUR * HAUTEUR * 4
        entete = lambda n: struct.pack("<II", 0, n | 2)
        petit = (entete(8192) + bytes(8184))
        image = entete(octets + 4096) + b"\x01\x02\x03\x04" * (LARGEUR * HAUTEUR) + bytes(4088)
        memoire = petit + image
        with patch.object(ecran, "_adresse", None), patch.object(ecran, "_programme", ""), \
                patch.object(ecran, "executer", return_value=b"10000-20000 rw-s 0 /dev/fb0\n20000-2000000 rw-p 0\n"), \
                patch.object(ecran, "memoire", lambda a, n: memoire[a - 0x20000:a - 0x20000 + n]):
            self.assertEqual(ecran.capturer(), b"\x01" * (LARGEUR * HAUTEUR))

    def test_capture_rapide_et_secours(self):
        gris, lente = b"\x07" * (LARGEUR * HAUTEUR), struct.pack("<II", 0, ecran.OCTETS + 4096 | 2) + bytes(ecran.OCTETS)
        with patch.object(ecran, "_adresse", 1), patch.object(ecran, "_programme", None), \
                patch.object(ecran, "memoire", lambda a, n: lente), patch.object(ecran, "installer") as installer, \
                patch.object(ecran, "executer", return_value=gzip.compress(gris)) as executer:
            installer.return_value = "programme"
            self.assertEqual(ecran.capturer(), gris)
            executer.side_effect = ErreurTablette("tablette redémarrée")
            self.assertEqual(ecran.capturer()[:3], bytes(3))
            self.assertIsNone(ecran._programme)                 # sera réinstallé
            installer.side_effect = SansProgramme("Go absent")
            for _ in range(2):
                self.assertEqual(ecran.capturer()[:3], bytes(3))
            self.assertEqual(installer.call_count, 2)           # n'insiste pas


class ChoixDOutil(unittest.TestCase):
    def test_refuse_un_choix_impossible(self):
        for choix in (("plume",), ("surligneur", "fin"), ("bille", None, "rose"), ("bille", None, "blanc"), ("gomme", "fin")):
            with self.assertRaises(ValueError):
                selection.verifier(*choix)

    def test_ne_touche_a_rien_sans_la_barre(self):
        with patch.object(ecran, "capturer", return_value=page_avec((600, 700))), \
                patch.object(stylet, "envoyer") as envoyer, self.assertRaises(ErreurTablette):
            selection.Selection().choisir("bille")
        envoyer.assert_not_called()


class Doigts(unittest.TestCase):
    def lire(self, image):
        return [struct.unpack_from("<HHi", image, k + 8) for k in range(0, len(image), 16)]

    def test_geste_a_deux_doigts(self):
        images = doigts.images_geste([((560, 1600), (560, 200)), ((840, 1600), (840, 200))])
        premiere, derniere = self.lire(images[0]), self.lire(images[-1])
        self.assertIn((3, 54, HAUTEUR - 1 - 1600), premiere)                    # origine du capteur en bas
        self.assertIn((3, 54, HAUTEUR - 1 - 200), self.lire(images[-2]))
        self.assertEqual([v for _, c, v in derniere if c == 57], [-1, -1])
        self.assertTrue(all(v in doigts.NOS_NUMEROS for _, c, v in premiere if c == 57))
        with self.assertRaises(ValueError):
            doigts.images_geste([((0, 0), (0, HAUTEUR))])

    def test_l_ecoute_ignore_nos_gestes(self):
        for numero, attendu in ((doigts.NOS_NUMEROS[5], 300), (12, None)):
            s = ecoute.Suivi()
            s.bas = 300
            for image in doigts.images_geste([((560, 1600), (560, 200))]):
                for genre, code, valeur in self.lire(image):
                    s.doigt(genre, code, numero if code == 57 and valeur >= 0 else valeur)
            self.assertEqual(s.bas, attendu)

    def test_les_doigts_restent_a_l_ecran(self):
        with patch.object(doigts, "envoyer") as envoyer, patch.object(vue, "INDICATEURS", 0), \
                patch.object(ecran, "capturer", lambda: b""), patch.object(vue, "zoomee", lambda g: True):
            vue.defiler(3000)
            self.assertEqual(envoyer.call_count, 3)
            for centre in ((0, 0), (LARGEUR, HAUTEUR)):
                for facteur in (1.5, 5):
                    vue.zoomer(facteur, centre)                 # lèverait ValueError


class Connexion(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.joignables, self.lances = set(), []
        for p in (patch.object(connexion, "CACHE", Path(dossier.name) / "ghost" / "wifi"), patch.object(connexion, "_hote", None),
                  patch.object(connexion, "_joignable", lambda adresse, delai: adresse in self.joignables),
                  patch.object(subprocess, "run", self.lancer), patch.dict(os.environ)):
            p.start()
            self.addCleanup(p.stop)
        for variable in ("REMARKABLE_HOTE", "REMARKABLE_WIFI"):
            os.environ.pop(variable, None)

    def lancer(self, commande, **_):
        hote = commande[-2].split("@")[1]
        self.lances.append(hote)
        sortie = b"    inet 192.0.2.7/24 brd 192.0.2.255 scope global wlan0" if "wlan0" in commande[-1] else b"ok"
        return subprocess.CompletedProcess(commande, 0 if hote in self.joignables else 255, sortie, b"perdu")

    def test_usb_puis_wifi_quand_le_cable_est_debranche(self):
        self.joignables = {connexion.USB, "192.0.2.7"}
        self.assertEqual(connexion.executer("true"), b"ok")
        self.assertEqual(self.lances, [connexion.USB, connexion.USB])           # l'adresse Wi-Fi est notée au passage
        self.joignables = {"192.0.2.7"}
        self.assertEqual(connexion.executer("true"), b"ok")
        self.assertEqual(self.lances[2:], [connexion.USB, "192.0.2.7"])
        self.assertIn(f"HostKeyAlias={connexion.USB}", connexion.commande_ssh())

    def test_injoignable(self):
        with self.assertRaisesRegex(ErreurTablette, "première fois"):
            connexion.executer("true")
        os.environ["REMARKABLE_WIFI"] = "192.0.2.9"
        with self.assertRaisesRegex(ErreurTablette, "192.0.2.9"):
            connexion.executer("true")

    def test_hote_impose(self):
        os.environ["REMARKABLE_HOTE"] = "root@tablette"
        self.assertEqual(connexion.commande_ssh()[-1], "root@tablette")
