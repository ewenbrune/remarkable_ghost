"""Connexion SSH à la tablette."""
import os
import subprocess


class ErreurTablette(Exception):
    pass


def commande_ssh() -> list[str]:
    """Commande SSH, réglable par REMARKABLE_CLE et REMARKABLE_HOTE."""
    return ["ssh", "-i", os.environ.get("REMARKABLE_CLE", "~/.ssh/remarkable_zk"),
            # Connexion partagée : 50 ms par commande au lieu de 330.
            "-o", "ControlMaster=auto", "-o", "ControlPath=~/.ssh/ghost-%C", "-o", "ControlPersist=120",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2",
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=8",
            os.environ.get("REMARKABLE_HOTE", "root@10.11.99.1")]


def executer(commande: str) -> bytes:
    r = subprocess.run(commande_ssh() + [commande], stdin=subprocess.DEVNULL, capture_output=True)
    if r.returncode:
        raise ErreurTablette(f"échec SSH (code {r.returncode}) : {r.stderr.decode(errors='replace').strip()}")
    return r.stdout
