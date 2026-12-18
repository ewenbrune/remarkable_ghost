# remarkable_ghost

Lire et annoter un carnet **reMarkable 2** depuis un PC, par SSH.

- **Lire** : récupère la dernière page modifiée d'un carnet et la convertit en PNG, même si elle dépasse l'écran.
- **Tracer** : écrit du texte, des coches et des soulignements sur la page affichée, en simulant le stylet. Les traits s'effacent à la gomme, comme les autres.
- **Discuter** : un serveur MCP permet à Claude de lire ce que vous écrivez et de répondre en dessous.

Pour Linux, avec Python 3.10 ou plus récent et `ssh`, sans autre dépendance. Les bulles demandent aussi Go, pour compiler un petit programme au premier usage. Essayé sous WSL2 (Ubuntu 24.04) avec une reMarkable 2 branchée en USB et des pages au format `.rm` version 6.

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

Exemple de `.mcp.json` sous Linux :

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

Demandez ensuite à Claude : « discutons sur la tablette ». Il se met en veille : il ne répond pas à ce que vous écrivez.

**Mode assistant** : glissez trois doigts ensemble vers le haut ou sur le côté, stylet éloigné. Une bulle demande de confirmer, avec V ou X. Claude répond alors à ce que vous écrivez, jusqu'à ce que vous refassiez le même geste. Ce que vous avez écrit avant l'activation n'est pas lu comme un message, mais reste visible à l'écran. La conversation doit rester ouverte, et Claude repart en veille au redémarrage de son client.

**Feuille de questions** : glissez trois doigts vers le bas. Une feuille blanche couvre la page en une dizaine de secondes : écrivez-y une question ou une suggestion, puis touchez V du doigt pour l'envoyer, ou X pour abandonner. Votre carnet ne change pas : ce que vous écrivez va sur un calque temporaire, supprimé aussitôt. Cela marche aussi quand l'assistant est en veille. Ne tournez pas la page avant d'avoir touché un bouton : la feuille disparaîtrait, et le calque resterait dans le carnet.

Une fois le mode activé, laissez le carnet ouvert et levez le stylet après chaque message. Un message est lu environ 3 secondes après le dernier trait ; une flèche dans la marge montre alors que Claude prépare sa réponse.

| Outil | Effet |
|---|---|
| `lire_page` | Montre l'écran à Claude, texte imprimé d'un livre compris |
| `attendre_message` | Attend que vous ayez fini d'écrire |
| `repondre` | Écrit dans une zone vide, si possible sous votre message, en plus petit s'il le faut |
| `bulle` | Affiche un court message par-dessus la page, sans rien écrire dans le document |
| `demander` | Pose une question dans une bulle, avec deux boutons, et renvoie la réponse |
| `dessiner` | Lignes, flèches, rectangles, ellipses, courbes, texte à une position donnée |
| `gommer` | Efface un rectangle ou une zone de forme libre : au bout gomme pour une petite zone isolée, au lasso sinon |
| `annuler` | Retire la dernière action de Claude, jamais les vôtres |
| `deplacer_vue` | Fait défiler la page, zoome sur un endroit, ou revient en haut à la taille normale |
| `choisir_outil` | Type de stylo, épaisseur et couleur |

**Calques** : `repondre`, `dessiner` et `gommer` peuvent travailler sur un calque réservé à Claude. Demandez par exemple « annote sur ton calque ». Vos traits ne risquent rien, et vous masquez ou supprimez ses notes depuis le menu des calques. Claude revient toujours au vôtre, ce qui ajoute environ 10 secondes ; pour discuter, il écrit donc sur votre calque.

**Bulles** : pratiques dans un PDF, où la place manque. Demandez par exemple « réponds dans une bulle ». Elle se place là où elle cache le moins, au besoin dans une marge : on voit la page bouger un peu, puis revenir. Pour la fermer, touchez sa croix du doigt, stylet éloigné de l'écran ; cela marche tant que le client de Claude est ouvert. Elle disparaît aussi quand vous tournez la page, quand Claude agit sur la page, ou quand vous faites glisser la page à deux doigts. Pour l'afficher, l'outil copie un petit programme ([`bulle.go`](remarkable_ghost/tablette/bulle.go)) dans `/tmp` sur la tablette, vidé à chaque redémarrage, et modifie un instant l'image de l'écran en mémoire. Il contrôle ensuite ce qui est affiché. Si la version du logiciel n'est pas reconnue, il refuse.

**Questions** : Claude peut aussi vous poser une question dans une bulle, avec deux boutons en bas, V pour valider et X pour refuser. Touchez l'un d'eux du doigt, stylet éloigné de l'écran. Vous pouvez aussi écrire votre réponse. Sans réponse, la question s'efface au bout de deux minutes.

Ce que l'outil vérifie :

- **La place** : si elle manque sous votre message, `repondre` fait défiler la page dans un carnet. Dans un PDF, il cherche plus haut ; s'il n'y a rien, il n'écrit pas. `dessiner`, lui, peut passer sur ce qui est écrit, pour entourer ou souligner.
- **La page** : si elle a bougé depuis la dernière image, il refuse de dessiner ou de gommer.
- **Votre outil** : si la gomme est restée sélectionnée, il repasse au stylo. S'il change d'outil pour écrire ou gommer, il remet le vôtre ensuite.

La barre d'outils de la tablette doit être à gauche. La capture d'écran et les boutons ont été relevés avec la version 3.29 : une mise à jour peut les casser. Si la barre n'est pas reconnue, rien n'est touché. La capture lit la mémoire de l'interface, sans la modifier ; seules les bulles y écrivent.

### Annotations

Une liste JSON. Les positions sont en pixels d'écran : 1404 × 1872, origine en haut à gauche.

| Annotation | Effet |
|---|---|
| `{"texte": "7w + 8", "x": 600, "y": 1290, "hauteur": 50}` | Texte ; `y` est la ligne de base, `hauteur` est facultative |
| `{"coche": [500, 1290]}` | ✓ |
| `{"souligne": [600, 1010, 1320]}` | Trait horizontal de x = 600 à 1010, à y = 1320 |
| `{"trait": [[100, 100], [200, 150]]}` | Ligne brisée libre |

L'alphabet couvre les chiffres, les lettres latines, les accents français et quelques symboles mathématiques. Il se complète dans `remarkable_ghost/trace/alphabet.py`.

### Wi-Fi

L'outil essaie l'USB, puis le Wi-Fi. La tablette refuse SSH par le Wi-Fi tant que vous ne l'avez pas autorisé, une fois, par USB :

```sh
ssh -i ~/.ssh/remarkable_zk root@10.11.99.1 rm-ssh-over-wlan on     # « off » pour refuser de nouveau
```

Utilisez ensuite l'outil une première fois par USB : il note l'adresse Wi-Fi de la tablette. Si votre box la change, rebranchez le câble un instant, ou réservez une adresse fixe dans la box. La tablette doit être réveillée : en veille, son Wi-Fi est coupé.

Une fois l'accès autorisé, toute machine du même réseau peut tenter de se connecter à la tablette, sur tous les Wi-Fi qu'elle rejoint. Le mot de passe la protège ; désactivez l'accès avant d'utiliser un réseau public. L'outil, lui, n'accepte qu'une tablette dont il a déjà vu la clé par USB.

### Configuration

| Variable | Valeur par défaut |
|---|---|
| `REMARKABLE_HOTE` | Choix automatique : `root@10.11.99.1` (USB), sinon le Wi-Fi |
| `REMARKABLE_WIFI` | Dernière adresse Wi-Fi vue pendant une connexion USB |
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

Les tests n'utilisent pas la tablette : une tablette simulée la remplace. L'architecture et les règles du code sont décrites dans [AGENTS.md](AGENTS.md).
