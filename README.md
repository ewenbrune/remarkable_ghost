# remarkable_ghost

Lire et annoter un carnet **reMarkable 2** depuis un PC, par SSH.

- **Lire** : récupère la dernière page modifiée d'un carnet et la convertit en PNG, même si elle dépasse l'écran.
- **Tracer** : écrit du texte, des coches et des soulignements sur la page affichée, en simulant le stylet. Les traits s'effacent à la gomme, comme les autres.
- **Discuter** : un serveur MCP permet à Claude de lire ce que vous écrivez et de répondre en dessous.

Pour Linux, avec Python 3.10 ou plus récent et `ssh`, sans autre dépendance. Essayé sous WSL2 (Ubuntu 24.04) avec une reMarkable 2 branchée en USB et des pages au format `.rm` version 6.

L'idée d'écrire sur la page vient de [ghostwriter](https://github.com/awwaiid/ghostwriter).

## Avant de commencer

1. **Sauvegardez vos carnets.** L'outil a un accès `root` à la tablette.
2. Créez une clé SSH et installez-la sur la tablette. Le mot de passe se trouve dans les réglages de la tablette, vers Aide → « Copyrights and licenses ».

   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/remarkable_zk
   ssh root@10.11.99.1 'mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys' < ~/.ssh/remarkable_zk.pub
   ```

   Sous WSL, lancez ces commandes dans Linux et gardez la clé dans votre dossier personnel Linux : `ssh` refuse une clé placée sous `/mnt/c`, car ses droits y sont trop ouverts.

Une clé sans phrase de passe donne accès à toute la tablette à quiconque peut la lire.

## Utilisation

```sh
# Lire la dernière page modifiée d'un carnet
python3 -m remarkable_ghost lire --carnet "Mon carnet" --sortie sorties/page.png

# Voir le résultat sur le PC, sans toucher à la tablette
python3 -m remarkable_ghost tracer exemples/essai.json --apercu sorties/essai.png

# Tracer sur la page affichée
python3 -m remarkable_ghost tracer exemples/essai.json --carnet "Mon carnet"
```

### Discuter avec Claude (MCP)

Le serveur fournit sept outils :

- `lire_page`, `attendre_message` et `repondre` pour discuter ;
- `dessiner` : lignes, flèches, rectangles, ellipses, courbes, texte à une position donnée ;
- `gommer` : efface au lasso un rectangle ou une zone de forme libre, puis remet votre outil ;
- `annuler` : retire la dernière action de Claude, jamais les vôtres ;
- `choisir_outil` : type de stylo, épaisseur et couleur ; votre outil est remis ensuite. Exemple de `.mcp.json` sous Linux :

```json
{
  "mcpServers": {
    "remarkable": {
      "command": "python3",
      "args": ["-m", "remarkable_ghost.mcp"],
      "env": { "PYTHONPATH": "/chemin/vers/remarkable_ghost" }
    }
  }
}
```

Si Claude tourne sous Windows et l'outil dans WSL, la commande devient `wsl.exe`, avec les arguments `--cd /chemin/linux/remarkable_ghost -e python3 -m remarkable_ghost.mcp`.

Demandez ensuite à Claude : « discutons sur la tablette ». Claude suit le carnet ouvert à l'écran. Laissez-le ouvert et levez le stylet après chaque message. Le stylet est écouté en direct : un message est lu environ 3 secondes après le dernier trait. Une flèche dans la marge montre alors que Claude l'a lu et prépare sa réponse.

Claude voit l'écran tel qu'il est, texte imprimé d'un livre compris. La réponse va dans une zone vide, si possible sous votre message, en plus petit s'il le faut ; si la place manque, rien n'est écrit.

La capture lit la mémoire de l'interface de la tablette, sans la modifier.

Contrairement à `repondre`, `dessiner` peut passer sur ce qui est écrit, pour entourer ou souligner. Il refuse de tracer si la page a bougé depuis la dernière image.

Si la gomme est sélectionnée, les traits simulés effaceraient. L'outil essaie donc d'abord un trait dans une zone vide ; s'il n'apparaît pas, il sélectionne le stylo dans la barre d'outils et recommence.

La barre d'outils doit être à gauche. Ses boutons sont reconnus sur la capture d'écran, d'après la version 3.29 ; si elle a changé, rien n'est touché.

Essayée avec la version 3.29, la capture peut cesser de marcher après une mise à jour.

### Annotations

Une liste JSON. Les positions sont en pixels d'écran : 1404 × 1872, origine en haut à gauche.

| Annotation | Effet |
|---|---|
| `{"texte": "7w + 8", "x": 600, "y": 1290, "hauteur": 50}` | Texte ; `y` est la ligne de base, `hauteur` est facultative |
| `{"coche": [500, 1290]}` | ✓ |
| `{"souligne": [600, 1010, 1320]}` | Trait horizontal de x = 600 à 1010, à y = 1320 |
| `{"trait": [[100, 100], [200, 150]]}` | Ligne brisée libre |

L'alphabet couvre les chiffres, les lettres latines, les accents français et quelques symboles mathématiques. Il se complète dans `remarkable_ghost/alphabet.py`.

### Configuration

| Variable | Valeur par défaut |
|---|---|
| `REMARKABLE_HOTE` | `root@10.11.99.1` |
| `REMARKABLE_CLE` | `~/.ssh/remarkable_zk` |

## Limites

- **Les traits vont sur ce qui est affiché.** Si la tablette montre la liste des documents ou un menu, le stylet simulé peut y toucher quelque chose. L'outil lit le journal de la tablette et refuse d'écrire si le carnet n'est pas ouvert, mais il ne sait pas toujours quelle page est affichée. Si le journal ne dit rien, il vérifie seulement que c'est le dernier carnet ouvert. Restez sur la bonne page, stylet levé.
- **Pas de défilement ni de zoom** avec la commande `tracer` : les positions seraient décalées. L'outil MCP `repondre`, lui, regarde l'écran.
- La lecture donne la dernière version enregistrée par la tablette, qui peut avoir un peu de retard.
- Le rendu PNG ignore les couleurs, l'épaisseur des traits et le texte tapé au clavier.
- Les autres modèles ne sont pas pris en charge : le capteur et l'écran y sont différents.

## Tests

```sh
python3 -m unittest
```

Les tests n'utilisent pas la tablette.
