"""Protocole MCP."""
import io
import json
import unittest
from unittest.mock import patch

from remarkable_ghost import dialogue, mcp
from remarkable_ghost.appareil.connexion import ErreurTablette


class Mcp(unittest.TestCase):
    def demander(self, methode, **params):
        sortie = io.StringIO()
        fil = mcp.Serveur(sortie).traiter({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})
        if fil:
            fil.join(5)
        return json.loads(sortie.getvalue())

    def test_poignee_de_main_et_outils(self):
        r = self.demander("initialize", protocolVersion="2025-03-26")
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        noms = [o["name"] for o in self.demander("tools/list")["result"]["tools"]]
        self.assertEqual(noms, ["lire_page", "attendre_message", "repondre", "bulle", "demander", "dessiner", "gommer", "annuler", "choisir_outil",
                                "deplacer_vue"])
        self.assertIn("error", self.demander("inconnue"))

    def test_resultat_et_erreur(self):
        with patch.object(dialogue.Dialogue, "lire", return_value=("Test", b"png")):
            types = [c["type"] for c in self.demander("tools/call", name="lire_page")["result"]["content"]]
            self.assertEqual(types, ["text", "image"])
        with patch.object(dialogue.Dialogue, "lire", side_effect=ErreurTablette("non")):
            self.assertTrue(self.demander("tools/call", name="lire_page")["result"]["isError"])

    def test_ferme_la_bulle_entre_deux_outils(self):
        serveur, appels = mcp.Serveur(io.StringIO()), []
        with patch.object(serveur.dialogue, "basculer_si_demande", lambda: appels.append(serveur.verrou_tablette.locked())), \
                patch.object(mcp.time, "sleep", side_effect=[None, None, SystemExit]), self.assertRaises(SystemExit):
            serveur.veiller()
        self.assertEqual((appels, serveur.verrou_tablette.locked()), ([True, True], False))

    def test_arguments_et_schemas(self):
        with patch.object(dialogue.Dialogue, "repondre", return_value=("T", "dessous")) as repondre, \
                patch.object(dialogue.Dialogue, "attendre", return_value=None) as attendre:
            r = self.demander("tools/call", name="repondre", arguments={"message": "Oui", "attendre": 30})
        texte = r["result"]["content"][0]["text"]
        self.assertTrue(texte.startswith("Réponse écrite dans « T ». Mode assistant en veille"), texte)
        repondre.assert_called_once_with("Oui", None, False)
        attendre.assert_called_once_with(30, 2.5)
        for fonction, definition in mcp.OUTILS.values():
            parametres = fonction.__code__.co_varnames[1:fonction.__code__.co_argcount]
            self.assertEqual(set(parametres), set(definition["inputSchema"]["properties"]), definition["name"])
