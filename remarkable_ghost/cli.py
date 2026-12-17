"""Ligne de commande : lire, tracer."""
import argparse
import json
import sys
from pathlib import Path

from .appareil import documents, stylet
from .appareil.connexion import ErreurTablette
from .geometrie import LARGEUR
from .image.page_rm import ecrire_png, lire_traits
from .trace.alphabet import annotations


def lire(a) -> None:
    chemin, _, age = documents.page_recente(documents.trouver(a.carnet))
    if not chemin:
        raise ErreurTablette(f"« {a.carnet} » ne contient aucune page écrite")
    traits, illisibles = lire_traits(documents.contenu(chemin))
    w, h = ecrire_png(a.sortie, traits)
    print(f"{a.sortie} : {len(traits)} traits, {w}x{h}, page enregistrée il y a {age} s")
    if illisibles:
        print(f"attention : {illisibles} bloc(s) illisible(s)", file=sys.stderr)


def tracer(a) -> None:
    traits = annotations(json.loads(a.notes.read_text(encoding="utf-8")))
    if not traits:
        raise ValueError("aucune annotation à tracer")
    images = [i for t in traits for i in stylet.images_trait(t, a.pas, a.pression)]
    if a.apercu:
        ecrire_png(a.apercu, [(17, [(x - LARGEUR / 2, y) for x, y in t]) for t in traits])
        print(f"{a.apercu} : aperçu de {len(traits)} traits, rien n'a été envoyé à la tablette")
        return
    documents.exiger_affiche(documents.trouver(a.carnet))
    stylet.envoyer(images, a.delai)
    print(f"tracé dans « {a.carnet} » : {len(traits)} traits")


def analyseur() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="remarkable-ghost", description="Lire et annoter un carnet reMarkable 2")
    sp = ap.add_subparsers(required=True, metavar="commande")
    p = sp.add_parser("lire", help="dernière page modifiée d'un carnet, en PNG (lecture seule)")
    p.add_argument("--carnet", required=True, help="nom exact du carnet")
    p.add_argument("--sortie", type=Path, default=Path("sorties/page.png"))
    p.set_defaults(action=lire)
    p = sp.add_parser("tracer", help="trace des annotations sur la page affichée")
    p.add_argument("notes", type=Path, help="fichier JSON d'annotations")
    cible = p.add_mutually_exclusive_group(required=True)
    cible.add_argument("--carnet", help="nom exact du carnet ouvert sur la tablette")
    cible.add_argument("--apercu", type=Path, help="dessine dans un PNG sans toucher à la tablette")
    p.add_argument("--pas", type=float, default=4, help="pixels entre deux points")
    p.add_argument("--delai", type=float, default=0.004, help="secondes entre deux points")
    p.add_argument("--pression", type=int, default=2000, help="de 0 à 4095")
    p.set_defaults(action=tracer)
    return ap


def main(argv=None) -> None:
    a = analyseur().parse_args(argv)
    try:
        a.action(a)
    except (ErreurTablette, ValueError, OSError) as e:
        sys.exit(f"erreur : {e}")
