"""Installer sur la tablette le petit programme Go qui capture l'écran et affiche les bulles, bien plus vite que le PC."""
import gzip
import hashlib
import os
import subprocess
from pathlib import Path

from .connexion import CACHE, ErreurTablette, commande_ssh, executer

SOURCE = Path(__file__).parent.parent / "tablette" / "bulle.go"


class SansProgramme(ErreurTablette):
    """Impossible de compiler : inutile de réessayer."""


def installer() -> str:
    """Compile le programme si besoin, le copie dans /tmp, vidé à chaque redémarrage ; renvoie son chemin."""
    empreinte = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]
    local, distant = CACHE.parent / f"bulle-{empreinte}", f"/tmp/ghost-bulle-{empreinte}"
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        provisoire = local.with_suffix(".tmp")
        try:
            r = subprocess.run(["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(provisoire), str(SOURCE)],
                               env={**os.environ, "GOOS": "linux", "GOARCH": "arm", "GOARM": "7", "CGO_ENABLED": "0"},
                               stdin=subprocess.DEVNULL, capture_output=True)
        except FileNotFoundError:
            raise SansProgramme("les bulles demandent Go sur le PC, pour compiler leur petit programme. "
                                "Utiliser repondre") from None
        if r.returncode:
            raise SansProgramme(f"programme des bulles impossible à compiler : {r.stderr.decode(errors='replace')[-300:]}")
        provisoire.replace(local)
    if executer(f"[ -x {distant} ] && echo oui; true").strip() != b"oui":
        copie = f"gunzip > {distant}.tmp && chmod 700 {distant}.tmp && mv {distant}.tmp {distant}"
        r = subprocess.run(commande_ssh() + [copie], input=gzip.compress(local.read_bytes()), capture_output=True)
        if r.returncode:
            raise ErreurTablette("impossible de copier le programme des bulles sur la tablette. Utiliser repondre")
    return distant
