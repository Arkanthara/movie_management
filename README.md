# Gestion de bibliothèque de films

Une chaîne de scripts Python pour inventorier une bibliothèque de films, retrouver l'IMDb ID de chaque film, renommer les fichiers selon un format standard, trier les doublons, puis les ranger : les films Hallmark par « seasonal programming » et par série, les autres par studio et par catégorie (ex. `Disney/Movies/Animation/`).

Format des noms :

```
titre français - titre anglais (année) [langues audio] [ST sous-titres].ext
```

Exemple : `Le Parrain - The Godfather (1972) [fr+en] [ST fr+de].mkv` (audio français et anglais, sous-titres français et allemands).

## Interface graphique (le plus simple)

Placez `lancer_gui.py` dans le même dossier que les scripts, puis lancez-le : **double-clic sur `Lancer_GUI.bat`** (Windows) ou `python3 lancer_gui.py` (macOS / Linux). Rien à installer de plus (tkinter est fourni avec Python).

1. Renseignez les 4 champs du haut (dossier des films, CSV d'inventaire, dossier des datasets IMDb, CSV Hallmark).
2. Suivez les étapes de gauche à droite. Les étapes 3, 4 et 5b ont un bouton **Aperçu** (ne modifie rien) et un bouton **Appliquer** (avec confirmation).
3. Suivez l'avancement : pastille de couleur par étape, barre de progression, chronomètre, compteurs (vidéos, IDs sûrs, à vérifier, doublons...) et console.

À l'étape 2, la case **Recherche de secours** active ou non la recherche d'un titre à l'intérieur du nom de fichier (équivalent de l'option `--sans-recherche-dans-nom` quand elle est décochée).

### Nouveautés de l'interface

- **Thème** pastel sombre (Catppuccin Macchiato, tons rose et violet).
- **Destination Hallmark** (étape 5b) : choisissez où créer les dossiers Hallmark. Vide = dans le dossier des films (comportement d'avant).
- **Films non Hallmark** (étape 5b) : un dossier où déplacer les films absents du CSV Hallmark. Vide = ils restent en place.
- **Supprimer les dossiers devenus vides** après un déplacement (classement, rassemblement des doublons, annulation). Jamais le dossier des films ni les destinations.
- **Corbeilles ignorées** : `$RECYCLE.BIN`, `System Volume Information`, `.Trash*`, `#recycle`, `@Recycle`... ne sont jamais scannées, et les films qui s'y trouvent ne sont jamais renommés ni déplacés.
- **Revenir en arrière** : l'entrée ↩ de la liste annule un renommage, un classement Hallmark, une remise ou un rassemblement de doublons à partir de son CSV d'historique (aperçu, puis annulation). L'annulation écrit elle-même un historique, donc on peut aussi l'annuler. Les films supprimés à la main pendant le tri des doublons ne peuvent évidemment pas revenir.

## Contenu

| Fichier | Rôle |
|---|---|
| `inventaire_films.py` | Étape 1 : crée l'inventaire (CSV) de tous les dossiers et fichiers, avec les langues audio et les sous-titres. |
| `trouver_imdb_id.py` | Étape 2 : ajoute à chaque film son IMDb ID, ses titres français et anglais, son année, ses genres et son studio de production. |
| `renommer_films.py` | Étape 3 : renomme les films et met l'inventaire à jour. |
| `gerer_doublons.py` | Étape 4 (facultative) : réunit les doublons dans un dossier pour choisir lesquels garder, puis remet les versions conservées à leur place. |
| `classer_hallmark.py` | Étape 5 (facultative) : range les films Hallmark dans des sous-dossiers selon leur seasonal programming et leur série. |
| `classer_studios.py` | Étape 6 (facultative) : range les films non Hallmark dans `Studio/Movies/Catégorie/`, selon un fichier de configuration (groupes de studios et catégories de genres de votre choix). |
| `enrichir_hallmark_v3.py` | Préparation (une seule fois) : ajoute la colonne `imdb_id` au CSV Hallmark. Script fourni tel quel, non modifié. |
| `annuler_historique.py` | Revenir en arrière : annule un renommage ou un déplacement d'après son CSV d'historique. |
| `lancer_gui.py` | Interface graphique (voir plus haut). |
| `studios.py` | Recherche du studio via Wikidata (cache local). Utilisé par l'étape 2, pas à lancer. |
| `commun.py` | Code partagé. Il n'est pas à lancer, mais doit rester dans le même dossier que les scripts. |

Les étapes 1 à 4 travaillent sur **le même CSV d'inventaire**, qui s'enrichit au fil des étapes. Chaque script qui déplace ou renomme des fichiers met ce CSV à jour.

## Prérequis

- **Python 3.10 ou plus récent.** Aucune bibliothèque externe n'est nécessaire.
- **FFmpeg** (qui fournit `ffprobe`), utilisé par l'étape 1 uniquement :
  - Linux (Debian/Ubuntu) : `sudo apt install ffmpeg`
  - macOS : `brew install ffmpeg`
  - Windows : `winget install ffmpeg`
- **Les datasets IMDb**, utilisés par l'étape 2 (et par la préparation Hallmark). Téléchargez ces fichiers depuis <https://datasets.imdbws.com/>, **sans les décompresser**, et placez-les dans un même dossier (par exemple `imdb/`) :
  - `title.basics.tsv.gz`
  - `title.akas.tsv.gz`
  - `title.ratings.tsv.gz` (étape 2 seulement)

  Ces datasets sont proposés par IMDb pour un usage personnel et non commercial.
- **Le CSV Hallmark**, pour l'étape 5 uniquement (voir plus bas).

## Utilisation

### Étape 1 : créer l'inventaire

```
python inventaire_films.py "/chemin/vers/mes_films" -o films.csv
```

Le script parcourt le dossier et tous ses sous-dossiers. Il écrit une ligne par dossier ou fichier, et interroge `ffprobe` pour chaque fichier vidéo. Si `films.csv` existe déjà, il refuse de l'écraser (pour ne pas perdre un travail en cours) : choisissez un autre nom avec `-o`, ou ajoutez `--ecraser`.

### Étape 2 : trouver les IMDb ID

```
python trouver_imdb_id.py films.csv --imdb-dir ./imdb
```

Le script complète `films.csv` sur place. Comptez quelques minutes de traitement, et plusieurs centaines de Mo de mémoire.

**Comment il cherche.** Le titre et l'année sont extraits du nom de fichier (les mentions techniques comme `1080p`, `BluRay` ou `MULTi` sont ignorées). La recherche porte sur le titre original et sur tous les titres alternatifs d'IMDb, sans tenir compte des accents, des majuscules ni de la ponctuation. Un titre français est donc trouvé même si IMDb a un titre principal anglais. Le fichier `title.ratings` sert à départager les films qui portent le même titre (le plus voté est proposé).

Les noms de fichiers du type `titre français - titre anglais - programme TV (année) [fr+en]` sont compris : le titre français et le titre anglais sont essayés, le nom du programme TV est ignoré.

**Noms venant de sites de replay ou de YouTube.** Tout ce qui suit un séparateur ` _ `, ` # ` ou ` | ` est ignoré, ainsi que les hashtags (`#romance`) et les mentions comme `Film complet`, `en Français`, `HD`, `TF1+`. Ces noms sont donc reconnus :

| Nom de fichier | Titre cherché |
|---|---|
| `Coup de Cœur en Campagne _ TF1+.mp4` | Coup de Cœur en Campagne |
| `COUP DE FOUDRE AU RESTAURANT # Film complet en Français HD # ROMANCE.mp4` | COUP DE FOUDRE AU RESTAURANT |
| `Romance par Accident # Film complet.mp4` | Romance par Accident |

Les ligatures (« Cœur » / « coeur ») et les accents n'empêchent plus la correspondance.

**Titre noyé dans le nom (recherche de secours).** Si la recherche stricte ne trouve rien (par exemple `Inception_blabla_h34..lkjf.mp4`), le script teste toutes les suites de mots du nom, les plus longues d'abord, et propose le film dont le titre y figure. Ces propositions sont **toujours « à vérifier »** : un titre trouvé dans une partie du nom peut être un autre film (`Mission Impossible 4` contient « Mission Impossible », le film de 1996). La colonne `raison` indique quel titre a été retrouvé. Pour qu'une suite de mots ne ramène pas n'importe quoi :
- un titre d'un seul mot n'est accepté qu'en **début de nom**, et doit faire au moins 4 lettres ;
- seuls les 20 premiers mots du nom sont examinés, pour des titres de 8 mots au plus ;
- les mots du vocabulaire des sites (`film`, `complet`, `HD`, `romance`...) ne forment jamais un titre à eux seuls.

**Épisodes de séries.** Un nom contenant un numéro d'épisode (`S01 E04`, `S01E04`, `1x04`) est cherché parmi les **séries** d'IMDb, jamais parmi les films : `Le cœur a ses raisons - S01 E04 - Le choix du silence - Partie 2 _ TF1+.mp4` cherche la série « Le cœur a ses raisons ». L'ID proposé est celui **de la série** (pas celui de l'épisode), et le film reste toujours « à vérifier » : confirmez avec `ok` dans `statut_imdb`. Le numéro d'épisode (`S01E04`) est conservé dans la colonne `episode` et ajouté au nom de fichier au renommage, pour que tous les épisodes aient un nom différent.

**Contrôle manuel.** La colonne `statut_imdb` indique la confiance du script :

| Statut | Signification |
|---|---|
| `automatique` | Un seul film correspond au titre et à l'année (avec 1 an de tolérance). L'ID est considéré comme sûr. |
| `à vérifier` | Le script hésite. `imdb_id` contient sa meilleure proposition (le film le plus voté), ou reste vide s'il n'a rien trouvé. Les colonnes `raison` et `autres_candidats` aident à trancher. |
| `vérifié` | L'ID a été contrôlé ou corrigé à la main. |

Pour traiter les films « à vérifier », ouvrez `films.csv` (dans Excel, par exemple) :

- **pour corriger** : modifiez la colonne `imdb_id` (un ID comme `tt0068646`, ou une URL IMDb complète) ;
- **pour confirmer la proposition telle quelle** : écrivez `ok` dans la colonne `statut_imdb`.

Enregistrez, puis **relancez la même commande**. Le script prend en compte vos corrections et met à jour les titres. Il ne refait pas la recherche pour les films déjà traités. Pour forcer une nouvelle recherche sur un film, videz `imdb_id` et `statut_imdb` sur sa ligne.

**Retenter les films non trouvés.** Après une amélioration du script ou une correction du nom de fichier, l'option `--reessayer` relance la recherche de tous les films restés « à vérifier » **sans que vous y ayez touché** (ID inchangé depuis la proposition du script). Ceux que vous avez corrigés ou confirmés ne sont jamais retraités :

```
python trouver_imdb_id.py films.csv --imdb-dir ./imdb --reessayer
```

**Genres et studio de production.** Deux colonnes sont ajoutées à chaque film :

- `genres` (ex. `Animation, Aventure, Comédie`) vient de `title.basics` : tout est local. Les noms sont traduits en français (`GENRES_FR` dans `trouver_imdb_id.py` ; mettre `TRADUIRE_GENRES = False` pour garder l'anglais d'IMDb).
- `studio` (ex. `Pixar, Walt Disney Pictures`) : **IMDb ne fournit pas les studios dans ses datasets**, ils sont donc demandés à Wikidata à partir de l'IMDb ID (société de production ; à défaut le distributeur, signalé par `(distrib.)`). Cela demande Internet, mais **une seule fois par film** : chaque réponse est gardée dans `cache_studios.json` (à côté du CSV), même quand Wikidata ne connaît pas le film. Si Wikidata est injoignable, le reste de l'étape fonctionne et les studios manquants sont retentés à la prochaine exécution.
- **Travailler hors ligne / corriger un studio** : créez à côté du CSV un fichier `studios_locaux.csv` (séparateur `;`, colonnes `imdb_id;studio`). Il est prioritaire sur Wikidata. Exemple : `tt0114709;Pixar`.
- `--sans-studio` désactive la recherche des studios ; `--refaire-studios` redemande à Wikidata ceux pour lesquels rien n'avait été trouvé.
- Un inventaire créé avant cette version est complété au prochain lancement de l'étape 2 (les titres ne sont pas modifiés).
- Limite : les studios sont ceux de Wikidata (`Walt Disney Pictures`, `DreamWorks Animation`...), pas toujours regroupés par grande marque, et certains films peu connus n'en ont pas.

**Aller plus vite.** `--sans-recherche-dans-nom` désactive la recherche de secours décrite ci-dessus : les films introuvables en recherche stricte restent « à vérifier » sans proposition.

### Étape 3 : renommer

```
python renommer_films.py films.csv              # aperçu : rien n'est modifié
python renommer_films.py films.csv --appliquer  # renomme réellement
```

Sans `--appliquer`, le script affiche seulement « ancien nom → nouveau nom ». Seuls les films `automatique` ou `vérifié` sont renommés. Après un renommage réel :

- l'inventaire est mis à jour (colonnes `chemin_complet` et `nom`) ;
- un historique `historique_renommage_<date>.csv` est écrit, avec l'ancien et le nouveau chemin de chaque fichier ;
- relancer le script ne trouve plus rien à renommer.

**Doublons.** Si deux films de même IMDb ID aboutissent au même nom dans un même dossier, aucun n'est ignoré : le premier garde le nom standard et les suivants reçoivent un numéro, comme dans l'Explorateur de fichiers.

```
Le Parrain - The Godfather (1972) [fr+en].mkv
Le Parrain - The Godfather (1972) [fr+en] (2).mkv
```

Le script indique à la fin combien de films existent en plusieurs exemplaires. Si les copies en trop sont supprimées ensuite (voir l'étape 4), relancer le renommage retire le numéro du film restant.

### Préparation Hallmark : ajouter l'imdb_id au CSV Hallmark (une seule fois)

Le CSV Hallmark d'origine (`hallmark_channel_original_movies.csv`) n'a pas de colonne `imdb_id`. L'étape 5 en a besoin. Elle s'ajoute avec `enrichir_hallmark_v3.py`, qui accepte directement les fichiers `.tsv.gz` d'IMDb :

```
python enrichir_hallmark_v3.py hallmark_channel_original_movies.csv imdb/title.akas.tsv.gz --basics imdb/title.basics.tsv.gz
```

Cela produit `hallmark_channel_original_movies_enrichi.csv` (avec `titre_francais`, `imdb_id` et `imdb_match_status`), et, s'il reste des cas ambigus, `..._a_corriger.csv`. Corrigez uniquement la colonne `imdb_id` de ce dernier, puis fusionnez :

```
python enrichir_hallmark_v3.py fusionner hallmark_channel_original_movies_enrichi.csv hallmark_channel_original_movies_a_corriger.csv --akas imdb/title.akas.tsv.gz
```

Le résultat est `hallmark_channel_original_movies_final.csv`, à utiliser à l'étape 5. (Le texte d'aide de ce script mentionne `enrichir_hallmark.py` : utilisez le vrai nom du fichier, `enrichir_hallmark_v3.py`.)

### Étape 4 : trier les doublons

À lancer après les étapes 2 et 3 (il faut les IMDb ID, et les noms standard aident à choisir).

**Qu'est-ce qu'un doublon ?** Deux fichiers qui ont le même IMDb ID. Les langues et les sous-titres ne comptent pas : un film en `[fr]` et le même film en `[fr+en]`, ou la même version avec d'autres sous-titres, sont des doublons. Pour une série, le numéro d'épisode compte aussi : `S01E04` et `S01E05` ne sont pas des doublons. Seuls les films dont le statut est `automatique` ou `vérifié` sont concernés, car un ID encore « à vérifier » n'est pas assez fiable pour déclarer un doublon.

Cela se fait en trois temps :

**1. Rassembler.**

```
python gerer_doublons.py rassembler films.csv --racine "/chemin/vers/mes_films"              # aperçu
python gerer_doublons.py rassembler films.csv --racine "/chemin/vers/mes_films" --appliquer  # déplace
```

Chaque film en double est placé dans un sous-dossier à son nom, avec toutes ses versions côte à côte :

```
mes_films/_Doublons/
├── A Storm in Summer (2000) [tt1000001]/
│   ├── A Storm in Summer (2000) [fr+en] [ST fr+de].mkv
│   ├── A Storm in Summer (2000) [fr].mkv
│   └── A Storm in Summer (2000) [fr] (2).mkv
└── Le cœur a ses raisons (2021) S01E04 [tt2000105]/
    ├── Le cœur a ses raisons (2021) S01E04 [fr+en] [ST fr+de].mp4
    └── Le cœur a ses raisons (2021) S01E04 [fr].mp4
```

Le rapport `doublons_a_trier.csv` donne, pour chaque version, la taille, les langues, les sous-titres et le dossier d'origine. L'emplacement d'origine est aussi mémorisé dans l'inventaire (colonne `emplacement_origine`).

**2. Vous triez.** Ouvrez `_Doublons` et **supprimez les versions dont vous ne voulez plus**. Ne renommez ni ne déplacez rien : tout ce qui reste est conservé.

**3. Remettre.**

```
python gerer_doublons.py remettre films.csv              # aperçu
python gerer_doublons.py remettre films.csv --appliquer  # remet les fichiers
```

Les versions conservées retournent **dans leur dossier d'origine**, sous le nom standard : le numéro `(2)` d'un doublon disparaît s'il est devenu inutile (avec `--sans-renommage`, chaque fichier garde son nom d'origine). Les fichiers supprimés sont retirés de l'inventaire, les dossiers de tri vides sont supprimés et un historique `historique_doublons_<date>.csv` est écrit. L'aperçu signale en particulier un film dont **aucune version** n'a été conservée.

Tant qu'un film est en cours de tri, `renommer_films.py` et `classer_hallmark.py` le laissent tranquille (ils indiquent combien de films sont concernés).

### Étape 5 : ranger les films Hallmark

À lancer après l'étape 2 (il faut les IMDb ID), avant ou après l'étape 3. Il vaut mieux trier les doublons (étape 4) d'abord : les copies en trop ne sont alors pas rangées pour rien.

```
python classer_hallmark.py films.csv --hallmark hallmark_channel_original_movies_final.csv --racine "/chemin/vers/mes_films"              # aperçu
python classer_hallmark.py films.csv --hallmark hallmark_channel_original_movies_final.csv --racine "/chemin/vers/mes_films" --appliquer  # déplace
```

`--racine` est le dossier dans lequel les sous-dossiers sont créés (en général le dossier de la bibliothèque). Le script croise l'`imdb_id` de chaque film avec le CSV Hallmark et range le film ainsi :

| Cas | Dossier | Exemple |
|---|---|---|
| Film isolé | `<seasonal programming>/` | `Countdown to Christmas/`, `Summer Nights/`, `Winter/` |
| Film de série (quelle que soit la taille de la série) | `Série/<nom de la série>/` | `Série/Garage Sale Mysteries/`, `Série/Sherlock Holmes/` |

- **Petites séries au choix** : `--suivre-programmation "Nom de la série"` (option répétable) range les films de cette série selon leur seasonal programming, comme des films isolés, au lieu de `Série/<nom>/`. Un film sans seasonal programming reste dans `Série/<nom>/`. Dans l'interface graphique, le bouton « Choisir les petites séries… » (étape 5b) liste les séries **présentes dans votre inventaire** de 5 films ou moins au total (seuil modifiable ; nombre de films possédés et total affichés) avec une case à cocher par série ; les choix sont mémorisés.
- **Destinations** : `--racine` est le dossier de destination Hallmark (créé au besoin, ce peut être un autre disque). `--dossier-non-hallmark` déplace les films absents du CSV Hallmark dans un dossier à part. `--supprimer-dossiers-vides` supprime les dossiers d'origine devenus vides (en remontant, jamais au-dessus de `--bibliotheque` ni dans les destinations).
- **Un sous-dossier par série**, même pour une série de 2 ou 3 films : une série se retrouve ainsi d'un seul coup d'œil. Un film qui appartient à une série est rangé dans `Série/`, et non dans son seasonal programming.
- Le nom du dossier des séries se change en haut de `classer_hallmark.py` (constante `DOSSIER_SERIES`).
- **Les films laissés en place** : ceux absents du CSV Hallmark, ceux dont le statut est encore « à vérifier », et ceux sans seasonal programming ni série dans le CSV Hallmark (signalés dans la console).
- **Après `--appliquer`**, l'inventaire est mis à jour (colonnes `chemin_complet` et `dossier`, plus `seasonal_programming`, `serie` et `dossier_cible`) et un historique `historique_classement_<date>.csv` est écrit. Les anciens dossiers devenus vides ne sont pas supprimés.
- Les caractères interdits dans un nom de dossier sont retirés (`Murder, She Baked / Hannah Swensen Mysteries` devient `Murder, She Baked Hannah Swensen Mysteries`).
- Les films non Hallmark sont rangés par l'**étape 6** (studio et catégorie).

Exemple d'arborescence obtenue :

```
mes_films/
├── Countdown to Christmas/
│   └── Christmas Song (2012) [en] [ST fr].mkv
├── Summer/
│   └── A Storm in Summer (2000) [en] [ST fr].mkv
└── Série/
    ├── Garage Sale Mysteries/
    │   └── Garage Sale Mystery (2013) [en] [ST fr].mkv
    └── Sherlock Holmes/
        └── The Hound of the Baskervilles (2000) [en] [ST fr].mkv
```

### Étape 6 : ranger par studio et par catégorie (films non Hallmark)

À lancer après l'étape 2 (colonnes `genres` et `studio`). Elle range les films en `<Studio>/<Movies>/<Catégorie>/`, par exemple `Disney/Movies/Animation/Toy Story (1995) [fr+en].mkv`. **Vous décidez** des groupes de studios et des catégories, dans un fichier `classement_studios.json` placé à côté du CSV d'inventaire. Dans l'interface graphique, le bouton **« Studios et catégories… »** ouvre une fenêtre pour les saisir (avec, à droite, les studios et les genres réellement présents dans votre inventaire) ; en ligne de commande, on édite le fichier.

```
python classer_studios.py modele classement_studios.json        # crée un fichier d'exemple à modifier
python classer_studios.py lister films.csv                       # studios et genres de VOTRE inventaire, et où chacun irait
python classer_studios.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark_final.csv              # aperçu
python classer_studios.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark_final.csv --appliquer  # déplace
```

**Groupes de studios** (`"studios"`). Une entrée = un dossier de premier niveau et la liste des noms qu'il regroupe :

```json
"studios": {
  "Disney": ["Disney", "Pixar", "Marvel Studios", "Lucasfilm"],
  "DreamWorks": ["DreamWorks"]
}
```

Un film va dans le premier groupe (de haut en bas) dont un nom apparaît, en mots entiers et sans tenir compte des accents ni des majuscules, dans l'un de ses studios : `Disney` reconnaît `Walt Disney Pictures`, `DreamWorks` reconnaît `DreamWorks Animation`. Le nom du groupe compte aussi. **Seuls les studios listés sont rangés** : un film d'un autre studio reste où il est, sauf si vous renseignez `"dossier_autres_studios"` (ex. `"Autres studios"`) ; de même `"dossier_studio_inconnu"` pour les films sans studio.

**Catégories** (`"categories"`). Chaque entrée est un dossier et les genres IMDb qu'il regroupe, en anglais ou en français :

```json
"categories": {
  "Animation": ["Animation"],
  "Action & Adventure": ["Action", "Adventure"],
  "Family": ["Family"],
  "Comedy": ["Comedy"]
}
```

`"priorite_categories"` décide quoi faire d'un film qui a plusieurs genres : `"ordre_des_categories"` (par défaut : la première catégorie de la liste qui convient l'emporte, donc mettez Animation avant Comedy pour qu'un dessin animé drôle aille dans Animation) ou `"premier_genre_du_film"` (le premier genre du film qui appartient à une catégorie décide). Un film dont aucun genre n'est dans vos catégories va dans `"categorie_par_defaut"` (`Autres`).

**Autres réglages.** `"dossier_films"` (`Movies`) et `"dossier_series"` (`Series`) : nom du niveau « type » (un épisode `S01E04` va dans `Series`) ; vide = niveau supprimé. `"structure"` : ordre des niveaux, par défaut `["studio", "type", "categorie"]` (`["studio", "categorie"]` donne `Disney/Animation/`). `"inclure_distributeurs"` : accepter ou non un studio marqué `(distrib.)`.

**Films Hallmark.** Ils ne sont jamais déplacés : ceux déjà rangés par l'étape 5b (colonne `dossier_cible` remplie) et, avec `--hallmark`, tous ceux du CSV Hallmark.

**Le reste fonctionne comme l'étape 5b.** Aperçu par défaut, seuls les films « automatique » ou « vérifié » sont concernés, un fichier du même nom déjà présent à destination est signalé et ignoré, `--supprimer-dossiers-vides` nettoie les dossiers d'origine, l'inventaire est mis à jour (colonnes `studio_groupe`, `categorie`, `dossier_studio`) et un historique `historique_classement_studios_<date>.csv` est écrit. Dans l'interface, la destination se règle dans « Destination studios » (vide = le dossier « Films non Hallmark » de l'étape 5b s'il existe, sinon le dossier des films).

### Revenir en arrière

```
python annuler_historique.py historique_classement_<date>.csv --inventaire films.csv              # aperçu
python annuler_historique.py historique_classement_<date>.csv --inventaire films.csv --appliquer  # annule
```

Compris : `historique_renommage_*`, `historique_classement_*` (Hallmark ou studios), `historique_doublons_*`, `doublons_a_trier.csv` et `historique_annulation_*`. Un fichier qui n'est plus où l'historique le dit, ou dont l'ancien emplacement est déjà pris, est ignoré et signalé. Options : `--supprimer-dossiers-vides` et `--bibliotheque`.

## Format du nom

`titre français - titre anglais (année) [audio] [ST sous-titres].extension`

- **Titres et année** : issus d'IMDb. Si les deux titres sont identiques, il n'est écrit qu'une fois. Sans titre français trouvé, seul le titre anglais est utilisé.
- **`[fr+en]`** : langues des pistes audio.
- **`[ST fr+de]`** : langues des sous-titres intégrés au fichier.
- **`S01E04`** : pour un épisode de série, le numéro est ajouté après l'année (`Le cœur a ses raisons (2021) S01E04 [fr].mkv`).
- Seules les langues suivies sont indiquées : `fr`, `en` et `de`. Une partie entre crochets est omise quand aucune de ces langues n'est présente. Pour en suivre une autre, ajoutez une ligne au dictionnaire `LANGUES_CONNUES` de `commun.py`.
- Les caractères interdits dans un nom de fichier sont retirés (`Mission: Impossible` devient `Mission Impossible`). Les crochets et les « - » à l'intérieur d'un titre sont aussi retirés ou remplacés par un espace, car ils servent de séparateurs.

## Colonnes de l'inventaire

| Colonne | Ajoutée par | Contenu |
|---|---|---|
| `type`, `dossier`, `nom`, `chemin_complet`, `taille_mo` | étape 1 | Identification du dossier ou du fichier. |
| `langues_audio`, `autres_langues_audio` | étape 1 | Langues audio suivies, puis autres langues (`indéterminée` pour une piste sans étiquette). |
| `sous_titres`, `autres_sous_titres` | étape 1 | Même principe pour les sous-titres. |
| `imdb_id`, `statut_imdb` | étape 2 | L'ID (modifiable) et son statut. |
| `titre_fr`, `titre_en`, `annee` | étape 2 | Titres et année d'après IMDb. |
| `imdb_id_precedent` | étape 2 | Dernier ID connu du script, qui lui sert à détecter vos corrections. **À ne pas modifier.** |
| `raison`, `autres_candidats` | étape 2 | Aide au contrôle des films « à vérifier ». |
| `episode` | étape 2 | Numéro d'épisode (`S01E04`) pour un fichier d'épisode de série, vide pour un film. |
| `genres` | étape 2 | Genres IMDb en français, séparés par des virgules (`Policier, Drame`). |
| `studio` | étape 2 | Société(s) de production d'après Wikidata (`Pixar, Walt Disney Pictures`). |
| `emplacement_origine` | étape 4 | Chemin d'origine d'un film en cours de tri des doublons, vide sinon. **À ne pas modifier.** |
| `seasonal_programming`, `serie` | étape 5 | Valeurs du CSV Hallmark pour ce film. |
| `dossier_cible` | étape 5 | Sous-dossier dans lequel le film est (ou sera) rangé. |
| `studio_groupe`, `categorie`, `dossier_studio` | étape 6 | Groupe de studios, catégorie et sous-dossier (`Disney/Movies/Animation`) du film. |

Le CSV utilise le séparateur `;` et l'encodage UTF-8 avec BOM, pour s'ouvrir correctement dans Excel en version française. Les scripts relisent aussi un CSV ré-enregistré par Excel (séparateur `;` ou `,`, encodage UTF-8 ou Windows).

## Limites connues

- **Sous-titres externes** : seuls les sous-titres intégrés au fichier vidéo sont détectés. Les fichiers `.srt` placés à côté du film ne sont ni détectés, ni renommés, ni déplacés avec lui.
- **Nom de fichier uniquement** : le titre est lu dans le nom du fichier, pas dans celui du dossier parent.
- **Recherche de secours** : elle ne trouve pas un titre d'un seul mot situé au milieu du nom (`blabla_Inception_blabla.mp4`), car trop de titres courants (« Love », « Home »...) donneraient de fausses propositions. Ce film reste « à vérifier » sans proposition.
- **Pas de correspondance approximative** : une faute de frappe dans le nom ou un titre très différent de ceux d'IMDb donne un film « à vérifier » sans proposition.
- **Types IMDb** : les films et téléfilms sont cherchés pour les fichiers ordinaires, les séries uniquement pour les fichiers d'épisodes (constantes `TYPES_FILMS` et `TYPES_SERIES` dans `trouver_imdb_id.py`).
- **Épisodes** : l'ID retenu est celui de la série, pas celui de l'épisode, et le titre de l'épisode (par exemple « Le choix du silence ») n'est pas conservé dans le nouveau nom, seulement le numéro `S01E04`. L'ancien nom reste dans l'historique de renommage.
- **Langues** : elles viennent des étiquettes inscrites dans les fichiers. Une piste sans étiquette n'est comptée dans aucune langue.
- **Doublons** : un film conservé en deux versions volontairement (par exemple une `[fr]` et une `[fr+en]`) est signalé de nouveau à chaque `rassembler`. Un fichier introuvable dans `_Doublons` au moment de `remettre` est considéré comme supprimé, même s'il a été déplacé ailleurs à la main : il est alors retiré de l'inventaire.
- **Fichiers déjà renommés** : relancer l'étape 3 renomme à nouveau un film dont le nom ne correspond plus au format courant (par exemple après l'ajout d'une langue ou de sous-titres dans l'inventaire).
- **Hallmark** : la qualité du classement dépend de celle des `imdb_id` du CSV Hallmark. Un ID erroné classe le film dans le mauvais dossier. L'aperçu permet de le repérer avant de déplacer.

## Dépannage

| Message | Cause et solution |
|---|---|
| `ffprobe est introuvable` | FFmpeg n'est pas installé, ou pas dans le `PATH`. |
| `title.*.tsv.gz introuvable` | Vérifiez le dossier passé à `--imdb-dir` et les noms des fichiers. |
| `existe déjà` (étape 1) | Protection contre l'écrasement : utilisez un autre nom avec `-o`, ou `--ecraser`. |
| `impossible d'écrire ... Est-il ouvert dans Excel ?` | Fermez le CSV dans Excel et relancez. |
| `colonnes absentes` (étapes 3 à 5) | Lancez d'abord les étapes précédentes. |
| `n'a pas de colonne imdb_id` (étape 5) | Le CSV Hallmark n'a pas été enrichi : voir « Préparation Hallmark ». |
| Un film (surtout TF1+ / YouTube) n'est pas trouvé | Relancez l'étape 2 avec `--reessayer`. Sinon, corrigez `imdb_id` à la main (voir « Contrôle manuel »). |
| Un nom se termine par `(2)` | C'est un doublon (même IMDb ID, mêmes langues, même dossier). Triez-le avec `gerer_doublons.py`. |
| `n films en cours de tri` | Des films sont dans `_Doublons` : terminez avec `gerer_doublons.py remettre`. |
| `colonnes absentes : ... genres, studio` (étape 6) | Relancez l'étape 2 : elle ajoute ces colonnes aux films déjà traités. |
| `configuration introuvable` (étape 6) | Créez-la avec `classer_studios.py modele` ou avec le bouton « Studios et catégories… ». |
| Un film d'un studio connu n'est pas rangé (étape 6) | Son studio n'est dans aucun de vos groupes : lancez `classer_studios.py lister films.csv` pour voir les noms exacts, ou renseignez `dossier_autres_studios`. |
| Un film est « ignoré : existe déjà » (étape 5) | Un fichier du même nom est déjà dans le dossier de destination. Vérifiez les deux fichiers. |
