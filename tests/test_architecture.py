"""Les couches ne s'importent que de haut en bas."""
import ast
import unittest
from pathlib import Path

RACINE = Path(__file__).parent.parent / "remarkable_ghost"
# Couche -> ce qu'elle peut importer dans le paquet, en plus d'elle-même.
PERMIS = {"trace": {"geometrie", "image"}, "image": {"geometrie"}, "appareil": {"geometrie", "image"}, "geometrie": set()}


def imports(fichier):
    """Premier nom, dans remarkable_ghost, de chaque import relatif."""
    paquet = fichier.relative_to(RACINE).parts[:-1]
    for n in ast.walk(ast.parse(fichier.read_text(encoding="utf-8"))):
        if isinstance(n, ast.ImportFrom) and n.level:
            chemin = [*paquet[:len(paquet) - n.level + 1], *(n.module or "").split(".")]
            chemin = [c for c in chemin if c]
            yield from [chemin[0]] if chemin else [a.name for a in n.names]


class Architecture(unittest.TestCase):
    def test_couches(self):
        for fichier in sorted(RACINE.rglob("*.py")):
            couche = fichier.relative_to(RACINE).parts[0].removesuffix(".py")
            if couche in PERMIS:
                with self.subTest(fichier.name):
                    self.assertLessEqual(set(imports(fichier)), PERMIS[couche] | {couche})
