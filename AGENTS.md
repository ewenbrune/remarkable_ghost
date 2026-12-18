# Consignes pour les agents

Lire et annoter une reMarkable 2 par SSH, et discuter avec Claude à l'écran par un serveur MCP. Le mode d'emploi est dans `README.md`.

## Commandes

```sh
python3 -m unittest                          # tous les tests, sans tablette, quelques secondes
python3 -m unittest tests.test_dialogue      # un seul fichier
python3 -m remarkable_ghost tracer exemples/essai.json --apercu sorties/essai.png
python3 -m remarkable_ghost.mcp              # serveur MCP sur stdio
```

- Python 3.10 ou plus récent, **bibliothèque standard seulement**. Seule exception : `tablette/bulle.go`, compilé à la demande, car recopier des pixels depuis le PC est trop lent. Pas de binaire dans le dépôt.
- Tout tourne sous Linux. Depuis Windows, passer par WSL (`wsl.exe -e python3 …`), jamais par `ssh.exe` ni PowerShell.
- Un serveur MCP déjà lancé garde l'ancien code : relancer le client après une modification.

## Architecture

Les imports vont seulement de haut en bas ; `tests/test_architecture.py` le vérifie.

| Couche | Contenu |
|---|---|
| `mcp.py`, `cli.py` | Entrées : protocole MCP, ligne de commande |
| `outils.py` | Outils MCP : description, schéma et appel de chacun, au même endroit |
| `dialogue.py`, `historique.py` | Conversation : enchaîne vérification, action et contrôle ; annulation |
| `appareil/` | Seule couche qui parle à la tablette : `connexion` (SSH), `documents`, `stylet`, `ecoute`, `ecran` (capture), `barre` (boutons), `selection` (choix du stylo), `calques`, `doigts` (gestes), `programme` (installe celui de `tablette/`), `vue` (défilement et zoom), `bulle` (message par-dessus la page) |
| `trace/` | Calcul pur, texte et formes vers des traits : `alphabet`, `formes`, `mise_en_page`, `bulle` |
| `image/` | Calcul pur : `encre` (analyse des captures), `page_rm` (fichiers `.rm`), `png` |
| `tablette/` | Programme Go qui tourne sur la tablette, pour les captures et les bulles |
| `geometrie.py` | Dimensions et zones de l'écran |

- **Trait** : liste de points `(x, y)` en pixels d'écran, 1404 × 1872. Seuls les arguments de `dessiner` et `gommer` sont en pixels de l'image réduite de moitié ; `trace/formes.py` convertit.
- **Capture** : `bytes` de 1404 × 1872 gris, 255 = blanc.
- **Ajouter un outil MCP** : une méthode dans `Dialogue`, puis une fonction `@outil(...)` dans `outils.py`, dont les paramètres portent les noms du schéma.

## Règles de sécurité

La tablette contient les vrais carnets de quelqu'un.

1. Avant d'écrire : `Dialogue._preparer` (bon document à l'écran, stylet levé), puis `_page_inchangee` si les positions viennent d'une image.
2. Après : contrôler à l'écran. Avec la gomme sélectionnée, un trait simulé **efface** ; d'où le premier trait dans une zone vide.
3. Dans la barre d'outils, un seul appui puis un contrôle. Ne jamais toucher « Erase all strokes ».
4. N'annuler que nos propres traits, et rendre à l'utilisateur l'outil et le calque qu'il avait.
   Dans le menu des calques, ne toucher que les noms : chaque ligne a une corbeille. Seule exception, acceptée par l'utilisateur : `calques.jeter`, pour le calque temporaire de la feuille de questions.
5. Pour un essai réel, prévenir l'utilisateur, vérifier que la page est vide, puis la remettre en état.
6. En mémoire, n'écrire que des pixels, dans l'image dont on vient de vérifier l'en-tête. Ne pas injecter de code dans `xochitl`.
7. Dépôt public : ne jamais y mettre carnet, capture, sauvegarde, clé, nom de document ou chemin personnel. Les essais vont dans `sorties/`, ignoré par Git.

## Ce que la tablette nous a appris

Mesuré avec la version 3.29 ; à revérifier après une mise à jour.

- **Stylet** : Linux ignore un évènement identique au précédent, donc la position doit bouger un peu, même au survol.
- **Nos traits** ont une pression constante (`stylet.PRESSION`) : c'est ainsi que `ecoute.Suivi` les distingue de ceux de l'utilisateur. Ne pas la faire varier.
- **Coins** : à pleine vitesse, la tablette les déforme. `trace/formes.py` ralentit près d'eux.
- **Fichiers `.rm`** : enregistrés toutes les 10 secondes environ, trop lent pour discuter. D'où la capture et l'écoute directe.
- **Capture** : lue dans la mémoire de `xochitl`, dans la zone qui suit `/dev/fb0`. Elle contient de vraies couleurs ; on garde la composante la plus sombre, sinon le jaune est invisible. Le programme Go la réduit en gris avant de la compresser : 0,28 seconde au lieu de 0,66. Sans Go sur le PC, l'ancienne méthode sert de secours.
- **Barre d'outils** : le bouton actif est sur fond noir. Les positions sont dans `barre.py` et `selection.py`.
- **Bout gomme** (`stylet.GOMME`) : efface sur environ 29 pixels de chaque côté, davantage pour un trait large comme le surligneur ; d'où le contrôle de toute la page. Marche sans ouvrir la barre et quel que soit le réglage de la gomme. Il n'est reconnu qu'après 0,5 s de survol. Le lasso, lui, passe par la barre.
- **Boutons latéraux** du stylet (331, 332) : ignorés. Aucun moyen connu de changer de stylo sans la barre.
- **Annuler** retire un trait à la fois, ou une zone de lasso entière : une réponse de onze lignes prenait 98 secondes. Une longue action est donc effacée d'un coup de lasso quand sa zone était vide avant (`Action.effacable`).
- **Calques** : la gomme, le lasso et l'écriture n'agissent que sur le calque actif. Changer de calque ou en créer un compte pour une annulation. Un aller-retour prend environ 10 secondes.
- **Notre calque** se reconnaît dans le fichier `.rm` : tous ses traits ont une pression qui monte puis plafonne sans redescendre (le pinceau a son propre critère). La page affichée se reconnaît en comparant les traits du fichier à l'écran, même défilée. Zoomée, on ne la reconnaît pas : l'outil refuse alors d'utiliser notre calque.
- **Calque annulé** : il reste dans le fichier, détaché de la racine.
- **Doigts** : un seul ne fait rien sur une page, deux la font défiler ou zoomer, exactement de la distance ou du rapport demandé. Nos gestes portent un numéro de contact réservé (`doigts.NOS_NUMEROS`), que l'écoute ignore.
- **Zoom** : de 0,5 à 5 environ. Tant que la page n'est pas à 1.0x, une étiquette reste en haut au milieu ; la toucher ramène à 1.0x, mais pas toujours à la même hauteur : on compare les images pour s'y remettre (`encre.descente_entre`). Après un geste, la barre de défilement reste affichée 2,6 secondes et fausserait les captures. L'épaisseur d'un trait suit le zoom : écrire zoomé ne l'affine pas.
- **Carnet** : la page descend jusqu'à environ 1500 pixels sous son contenu.
- **PDF** : la page ne s'agrandit pas, il n'y a que ses marges. La barre n'a pas de bouton « texte » : tout ce qui le suit est 112 pixels plus haut, menus compris (`barre.decalage`). Viser les calques comme dans un carnet touche « annuler ». Les traits du fichier `.rm` sont à la taille d'origine de la page, réduite à l'écran (0,705 pour un PDF A4).
- **Wi-Fi** : `rm-ssh-over-wlan on` (commande officielle) ouvre SSH sur `wlan0`. `connexion.py` choisit l'USB puis le Wi-Fi, et exige dans les deux cas la même clé d'hôte (`HostKeyAlias`). Mesuré : 62 ms par commande contre 48 en USB, 484 ms par capture contre 473. Ne jamais activer ce réglage sans l'accord de l'utilisateur.
- **Affichage** : l'écran à encre ne redessine que les zones signalées par l'interface. Écrire dans l'image capturée ne suffit donc pas. L'image réellement affichée est dans un autre bloc de mémoire (`bulle._noirs_affiches`) : 1880 × 1404, tournée, 2 octets par pixel, de 0 (noir) à 30 (blanc).
- **Bulle** : faire glisser la page de 60 pixels puis la ramener la redessine en entier ; en y recopiant la bulle en boucle, l'écran la prend pour la page. `tablette/bulle.go` fait tout sur place : la bulle est visible en 0,5 seconde et la page revient en 1,5 seconde, contre 5 et 7 quand le PC pilotait les gestes, à cause des captures. Réglages mesurés : 400 ms entre deux gestes (à 150 ms, le second se perd parfois) ; 2 ms entre deux recopies (sans ce répit, l'interface perd des gestes) ; recopier jusqu'à ce que la barre de défilement disparaisse, car elle redessine alors la page (2,7 secondes après le dernier geste, 3,5 en bas de page). En bas, la page rebondit comme un élastique : attendre qu'elle soit immobile avant de mesurer. Un geste peut se perdre : `allerRetour` mesure et rattrape, testé dans `bulle_test.go`. Autres façons essayées, plus lentes : menu des calques, aperçu des pages puis « Back » (15 secondes), zoom.
- **Petits gestes** : à deux doigts, un glissement bref de 30 pixels est pris pour un appui à deux doigts, donc « annuler », et touche à l'encre de l'utilisateur. Un glissement de 60 pixels à vitesse constante est ignoré : il doit accélérer en douceur. Ne jamais faire moins de 60 pixels (`petit`) depuis la tablette, ni de 120 (`vue.MINIMUM`) depuis le PC.
- **Piloter l'écran directement** : écarté. `xochitl` fabrique lui-même les impulsions de la dalle, par `/dev/fb0`. Aucun déclencheur externe connu ; `rm2fb` injecte du code, et remplacer le pilote (`waved`, `swtcon`) risquerait d'abîmer la dalle.
- **Stylet proche** : l'interface ignore alors les doigts, donc aussi nos glissements. Pour qu'un stylet qui s'approche ne gêne pas une bulle, `bulle.go` annonce que le stylet est parti puis réserve le périphérique (`EVIOCGRAB`, 0,05 seconde, puis presque une seconde avant que les doigts répondent ; rendu dès la fin des gestes, ou si le programme s'arrête). Après un survol simulé, toujours envoyer un état « stylet parti ».
- **Boutons des bulles** : l'interface ne sait pas qu'ils existent. `ecoute.Suivi` reconnaît un appui bref d'un seul doigt, stylet éloigné ; sinon c'est la paume. Un premier essai, avec un survol du stylet d'une seconde, marchait mais était moins naturel.
- **Barre de défilement** : vers x = 1348. Les bulles s'arrêtent avant (`trace.bulle.DROITE`), sinon son redessin les abîme.
- **Feuille de questions** : une bulle presque aussi grande que l'écran (`Dialogue.ouvrir_feuille`). Son encre va sur un calque temporaire, jeté par sa corbeille : sans confirmation, moins d'une seconde. La recopie d'une si grande image perd la course contre l'affichage, par carreaux ; à deux fils (`morceau`), il reste 0,03 à 0,3 % de pixels faux. Le stylet n'est rendu qu'à la fin de la recopie, qui cacherait sinon les premiers traits. Si la feuille n'est plus affichée, ne rien supprimer : c'est peut-être une autre page.
- **Trois doigts** : glisser trois doigts, dans les quatre sens, ne fait rien dans l'interface. Vers le bas, c'est notre geste pour la feuille de questions ; dans les autres sens, pour le mode assistant (`Dialogue.assistant`), en veille au départ : `attendre` ignore alors ce que l'utilisateur écrit.
- **BusyBox** : pas de `head -n` ; utiliser `sed -n 1p` ou `tail -n`.

## Style

- Code, commentaires, messages et commits en français. Lignes de 125 caractères au plus, sauf descriptions d'outils.
- Commentaires pour le **pourquoi** et les mesures, pas pour répéter le code.
- Un message d'erreur est lu par Claude : dire ce qui s'est passé, si quelque chose a été écrit, et quoi faire.
- Une valeur mesurée n'est définie qu'à un seul endroit.
- Tout changement de comportement vient avec un test. `tests/simulateur.py` simule la tablette : page, barre, gomme, calques, doigts, annulation.
