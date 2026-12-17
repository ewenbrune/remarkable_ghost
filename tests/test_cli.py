"""Ligne de commande."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from remarkable_ghost import cli
from remarkable_ghost.appareil import documents, stylet


class Tracer(unittest.TestCase):
    DOCS = [{"id": "a", "visibleName": "Autre", "lastOpened": "20"},
            {"id": "b", "visibleName": "Test", "lastOpened": "10"}]

    def test_ne_trace_pas_dans_un_autre_carnet(self):
        with tempfile.TemporaryDirectory() as d:
            notes = Path(d) / "n.json"
            notes.write_text(json.dumps([{"coche": [100, 100]}]), encoding="utf-8")
            with patch.object(documents, "documents", return_value=self.DOCS), \
                    patch.object(documents, "affichage", return_value=documents.Affichage(False)), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(stylet, "envoyer") as envoyer:
                with self.assertRaises(SystemExit):
                    cli.main(["tracer", str(notes), "--carnet", "Test"])
                envoyer.assert_not_called()
                cli.main(["tracer", str(notes), "--carnet", "Autre"])
                envoyer.assert_called_once()
