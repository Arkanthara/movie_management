# Gestion de bibliothèque de films

Une chaîne de scripts Python pour inventorier une bibliothèque de films, retrouver l'IMDb ID de chaque film, renommer les fichiers selon un format standard, trier les doublons, puis les ranger : par studio (`Disney/Movies/Animation/`), par genre, ou à la façon Hallmark (programmation saisonnière et série).

Format des noms :

```
titre français - titre anglais (année) [langues audio] [ST sous-titres].ext
```

Exemple : `Le Parrain - The Godfather (1972) [fr+en] [ST fr+de].mkv` (audio français et anglais, sous-titres français et allemands).

## Interface graphique (le plus simple)

Lancez `lancer_gui.py` : **double-clic sur `Lancer_GUI.bat`** (Windows) ou `python3 lancer_gui.py` (macOS / Linux). Rien à installer de plus (tkinter est fourni avec Python). Les scripts, `gui_widgets.py` et `gui_dialogues.py` doivent rester dans le même dossier.

1. Renseignez les 3 champs du haut : dossier des films, CSV d'inventaire, dossier des datasets IMDb.
2. Suivez les étapes de gauche à droite : **1 Inventaire, 2 IMDb ID, 3 Renommer, 4 Doublons, 5 Classer**. Les étapes qui déplacent ou renomment ont un bouton **Aperçu** (ne modifie rien) et un bouton **Appliquer** (avec confirmation et historique).
3. Suivez l'avancement : pastille de couleur par étape, barre de progression, chronomètre, compteurs (vidéos, IDs sûrs, à vérifier, doublons, classés...) et console.

Ce qui est pratique à savoir :

- **Inventaire** : le même bouton crée le CSV ou le met à jour (films supprimés retirés, nouveaux ajoutés, travail IMDb conservé).
- **IMDb** : le bouton « Télécharger / mettre à jour » récupère les 3 datasets nécessaires (voir Prérequis).
- **Classer** : un seul panneau, deux modes (normal ou Hallmark). La préparation du CSV Hallmark n'est plus une étape : c'est un bouton de ce panneau.
- **Corbeilles ignorées** : `$RECYCLE.BIN`, `System Volume Information`, `.Trash*`, `#recycle`, `@Recycle`... ne sont jamais scannées, et les films qui s'y trouvent ne sont jamais renommés ni déplacés.
- **Revenir en arrière** (↩) : annule un renommage, un classement, une remise ou un rassemblement de doublons à partir de son CSV d'historique (aperçu, puis annulation). L'annulation écrit elle-même un historique, donc on peut aussi l'annuler.

## Contenu

| Fichier | Rôle |
|---|---|
| `inventaire_films.py` | Étape 1 : crée ou met à jour l'inventaire (CSV), avec les langues audio et les sous-titres. |
| `telecharger_imdb.py` | Télécharge (ou met à jour) les 3 datasets IMDb nécessaires. |
| `trouver_imdb_id.py` | Étape 2 : IMDb ID, titres, année, genres, note, votes et studio de chaque film. Sert aussi à préparer le CSV Hallmark. |
| `renommer_films.py` | Étape 3 : renomme les films et met l'inventaire à jour. |
| `gerer_doublons.py` | Étape 4 : rassemble, puis remet en place les doublons. |
| `classer.py` | Étape 5 : range les films (par studio, par genre ou à la façon Hallmark). |
| `annuler_historique.py` | Annule une opération à partir de son historique. |
| `lancer_gui.py` | Interface graphique (`gui_widgets.py` : composants ; `gui_dialogues.py` : fenêtres de choix). |
| `classement.py` | Règles du classement (configuration, studios, genres, plan). Pas à lancer. |
| `imdb_donnees.py`, `analyse_noms.py`, `studios.py`, `commun.py` | Code partagé (lecture d'IMDb, analyse des noms de fichiers, Wikidata, utilitaires). Pas à lancer, mais doivent rester dans le même dossier. |

Les étapes 1 à 5 travaillent sur **le même CSV d'inventaire**, qui s'enrichit au fil des étapes. Chaque script qui déplace ou renomme des fichiers met ce CSV à jour.

## Prérequis

- **Python 3.10 ou plus récent.** Aucune bibliothèque externe n'est nécessaire.
- **FFmpeg** (qui fournit `ffprobe`), utilisé par l'étape 1 uniquement :
  - Linux (Debian/Ubuntu) : `sudo apt install ffmpeg`
  - macOS : `brew install ffmpeg`
  - Windows : `winget install ffmpeg`
- **Les datasets IMDb** (étape 2 et préparation Hallmark). Trois fichiers suffisent, environ 1 Go : `title.basics.tsv.gz` (titres, années, genres), `title.akas.tsv.gz` (titres français et anglais) et `title.ratings.tsv.gz` (notes et votes). Les quatre autres de <https://datasets.imdbws.com/> (`name.basics`, `title.crew`, `title.episode`, `title.principals`) ne servent à rien ici. Pour les récupérer : bouton **« Télécharger / mettre à jour »** de l'étape 2, ou

  ```
  python telecharger_imdb.py ./imdb              # télécharge ce qui manque
  python telecharger_imdb.py ./imdb --age-max 30 # re-télécharge aussi ce qui a plus de 30 jours
  ```

  Les fichiers restent compressés (`.tsv.gz`). IMDb les propose pour un usage personnel et non commercial ; une mise à jour toutes les quelques semaines suffit.
- **Un CSV Hallmark**, si vous classez des films Hallmark (voir étape 5).

## Utilisation

### Étape 1 : créer ou mettre à jour l'inventaire

```
python inventaire_films.py "/chemin/vers/mes_films" -o films.csv                    # création
python inventaire_films.py "/chemin/vers/mes_films" -o films.csv --mettre-a-jour    # mise à jour
```

Le script parcourt le dossier et tous ses sous-dossiers, écrit une ligne par dossier ou fichier, et interroge `ffprobe` pour chaque fichier vidéo. Si `films.csv` existe déjà, il refuse de l'écraser (pour ne pas perdre un travail en cours) : utilisez `--mettre-a-jour`, ou `--ecraser` pour tout recréer de zéro.

**Mise à jour.** Après avoir supprimé ou ajouté des films, `--mettre-a-jour` met l'inventaire à niveau **sans rien perdre** : les films disparus sont retirés (la liste s'affiche), les nouveaux fichiers sont ajoutés (seuls eux passent par `ffprobe`, donc c'est rapide), un fichier que vous avez déplacé à la main (même nom, même taille) garde son IMDb ID, et tout le reste (IMDb ID, corrections, studio...) est conservé. Si le dossier est introuvable ou vide (disque débranché ?), rien n'est modifié. Relancez ensuite l'étape 2 : elle ne traite que les nouveaux films.

### Étape 2 : trouver les IMDb ID

```
python trouver_imdb_id.py films.csv --imdb-dir ./imdb
```

Le script complète `films.csv` sur place. Il traite aussi un **CSV Hallmark** (il suffit d'une colonne `title`) : voir l'étape 5. Comptez quelques minutes de traitement, et plusieurs centaines de Mo de mémoire.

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

**Genres, note et studio de production.** `genres`, `note`, `votes` et `studio` sont ajoutés à chaque film (`note` et `votes` servent à repérer les grands classiques à l'étape 5) :

- `genres` (ex. `Animation, Aventure, Comédie`) vient de `title.basics` : tout est local. Les noms sont traduits en français (`GENRES_FR` dans `commun.py` ; mettre `TRADUIRE_GENRES = False` dans `imdb_donnees.py` pour garder l'anglais d'IMDb).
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

Tant qu'un film est en cours de tri, `renommer_films.py` et `classer.py` le laissent tranquille (ils indiquent combien de films sont concernés).

### Étape 5 : classer les films

Range les films dans des dossiers. À lancer après l'étape 2, de préférence après le tri des doublons (étape 4). Tous les réglages sont dans **`classement.json`**, à côté du CSV d'inventaire ; l'interface graphique le remplit pour vous (fenêtres « Choisir les studios… » et « Choisir les catégories… »), mais on peut aussi l'éditer à la main.

```
python classer.py modele classement.json                 # écrit une configuration d'exemple
python classer.py lister films.csv --min-films 10        # studios, genres et combinaisons de VOTRE inventaire
python classer.py classer films.csv --racine "/chemin/mes_films" [--hallmark hallmark.csv]              # aperçu
python classer.py classer films.csv --racine "/chemin/mes_films" [--hallmark hallmark.csv] --appliquer  # déplace
```

Comme pour les autres étapes : aperçu par défaut, seuls les films « automatique » ou « vérifié » sont concernés, un fichier du même nom déjà présent à destination est signalé et ignoré, `--supprimer-dossiers-vides` nettoie les dossiers d'origine (jamais au-dessus de `--bibliotheque` ni dans les destinations), l'inventaire est mis à jour (colonnes `chemin_complet`, `dossier`, `dossier_classement`) et un historique `historique_classement_<date>.csv` permet d'annuler. Les caractères interdits dans un nom de dossier sont retirés.

#### Mode normal : par studio et/ou par genre

Résultat : `<Studio>/<Movies ou Series>/<Catégorie>/`, par exemple `Disney/Movies/Animation/`. Les deux niveaux sont **indépendants** : cochez seulement « par genre » (`Movies/Comédie/`), seulement « par studio » (`Disney/Movies/`), ou les deux.

**Studios** (`"studios"`). Une entrée = un dossier et les noms qu'il regroupe :

```json
"studios": { "Disney": ["Disney", "Pixar", "Marvel Studios"], "DreamWorks": ["DreamWorks"] }
```

Un film va dans le premier groupe (de haut en bas) dont un nom apparaît, en mots entiers et sans tenir compte des accents ni des majuscules, dans l'un de ses studios (`Disney` reconnaît `Walt Disney Pictures`). **Vous n'êtes pas obligé de tout regrouper** : seuls les groupes listés existent. Pour les films des autres studios (ou sans studio connu), `"autres_studios"` choisit : `"laisser"` (ils restent en place), `"sans_dossier"` (rangés par genre seulement, sans dossier studio) ou `"dossier"` (dans le dossier `"dossier_autres_studios"`). Dans l'interface, la fenêtre « Choisir les studios » liste les studios de votre inventaire ayant au moins N films : sélectionnez-en plusieurs, donnez un nom, « Regrouper ».

**Catégories de genres** (`"categories"`). Chaque entrée est un dossier et une règle sur les genres IMDb (anglais ou français) :

```json
"categories": {
  "Animation": ["Animation"],
  "Action-Aventure": ["Action + Adventure"],
  "Comédie romantique": ["Comedy + Romance"],
  "Famille": ["Family", "Animation"]
}
```

- `A + B` : le film doit avoir **les deux** genres (une combinaison). `A, B` (deux éléments de la liste) : **l'un ou l'autre**.
- Une combinaison est plus précise qu'un genre seul et **l'emporte** : un film Action + Aventure va dans « Action-Aventure », pas dans « Action ».
- Dans l'interface, la fenêtre « Choisir les catégories » propose les genres et combinaisons de votre inventaire concernant **au moins N films** (seuil réglable) : double-clic pour en faire un dossier.
- Un film qui ne correspond à aucune catégorie va dans `"categorie_par_defaut"` (`Autres`).

**Films ambigus.** Si plusieurs catégories de même précision conviennent (un film `Animation, Aventure, Comédie` avec les catégories Animation, Aventure et Comédie), le film est **ambigu**. Avec `"si_ambigu": "demander"` (par défaut), il n'est pas déplacé et l'interface vous propose de trancher (bouton « Films ambigus… », ou automatiquement après un aperçu). Les films sont **regroupés par combinaison de genres** : un seul choix règle tout le groupe (et vaut pour les futurs films de même combinaison), avec possibilité d'exceptions film par film. Vos réponses sont gardées dans `choix_classement.json`. Avec `"si_ambigu": "premiere"`, la première catégorie de la liste est prise sans rien demander.

**Grands classiques** (`"classiques"`). Un film est un grand classique s'il a au moins `votes_min` votes **et** une note d'au moins `note_min` (données IMDb ; `votes_min` à 0 désactive la fonction). Deux usages : donner un `dossier` à part (`Disney/Movies/Grands classiques/`), ou, sans dossier, utiliser « Classique » comme un genre dans vos règles (`"Classiques Disney": ["Classique + Animation"]`).

**Autres réglages.** `"dossier_films"` (`Movies`) et `"dossier_series"` (`Series`) : nom du niveau « type » (un épisode `S01E04` va dans `Series`) ; vide = niveau supprimé.

**Films Hallmark à part.** Avec `"hallmark": {"a_part": true}`, les films du CSV Hallmark sont rangés à la façon Hallmark (voir ci-dessous) dans le dossier `Hallmark/`, et seuls les autres suivent les règles studio/genre. Sans cette option, ils sont traités comme les autres films.

#### Mode Hallmark : par programmation saisonnière et par série

Résultat : `Hallmark/<seasonal programming>/` pour un film isolé, `Hallmark/Série/<nom de la série>/` pour un film de série (le nom du dossier `Hallmark` se change dans la configuration, vide pour ranger directement à la racine). Les films absents du CSV Hallmark restent en place, ou vont dans le dossier `"non_hallmark"` s'il est renseigné.

- **Petites séries au choix** : `"series_par_programmation": ["Nom de la série"]` range les films de cette série selon leur seasonal programming, comme des films isolés. Dans l'interface, « Petites séries… » liste les séries **présentes dans votre inventaire** de N films ou moins au total, avec une case à cocher par série.
- **Un sous-dossier par série**, même pour une série de 2 ou 3 films. Un film sans seasonal programming ni série reste en place (signalé dans la console).

**Le CSV Hallmark.** Il suffit d'un fichier avec une colonne **`title`** ; `year`, `also_known_as` (titres alternatifs séparés par `;`), `original_airdate`, `series` et `seasonal_programming` sont utilisés s'ils existent (les autres colonnes sont conservées). Le bouton **« Préparer le CSV »** du panneau Classer (ou `python trouver_imdb_id.py hallmark.csv --imdb-dir ./imdb`) y ajoute `imdb_id` et `statut_imdb` **exactement comme pour l'inventaire** : mêmes statuts, même contrôle manuel (corrigez `imdb_id`, ou écrivez `ok` dans `statut_imdb`, puis relancez). Votre fichier d'origine est copié en `<nom>_original.csv`. Un film du CSV encore « à vérifier » n'est pas utilisé pour déplacer des fichiers.

Exemple d'arborescence en mode normal avec studio + genre + Hallmark à part :

```
mes_films/
├── Disney/Movies/Animation/Toy Story (1995) [fr+en].mkv
├── Disney/Movies/Grands classiques/Le Roi Lion - The Lion King (1994) [fr+en].mkv
├── Movies/Comédie romantique/Quatre mariages et un enterrement (1994) [fr+en].mkv
└── Hallmark/
    ├── Countdown to Christmas/Christmas Song (2012) [en] [ST fr].mkv
    └── Série/Garage Sale Mysteries/Garage Sale Mystery (2013) [en] [ST fr].mkv
```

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
| `note`, `votes` | étape 2 | Note IMDb (ex. `8.3`) et nombre de votes : servent à repérer les grands classiques. |
| `studio` | étape 2 | Société(s) de production d'après Wikidata (`Pixar, Walt Disney Pictures`). |
| `emplacement_origine` | étape 4 | Chemin d'origine d'un film en cours de tri des doublons, vide sinon. **À ne pas modifier.** |
| `dossier_classement` | étape 5 | Sous-dossier dans lequel le film est (ou sera) rangé (`Disney/Movies/Animation`). |

Le CSV utilise le séparateur `;` et l'encodage UTF-8 avec BOM, pour s'ouvrir correctement dans Excel en version française. Les scripts relisent aussi un CSV ré-enregistré par Excel (séparateur `;` ou `,`, encodage UTF-8 ou Windows).

## Limites connues

- **Sous-titres externes** : seuls les sous-titres intégrés au fichier vidéo sont détectés. Les fichiers `.srt` placés à côté du film ne sont ni détectés, ni renommés, ni déplacés avec lui.
- **Nom de fichier uniquement** : le titre est lu dans le nom du fichier, pas dans celui du dossier parent.
- **Recherche de secours** : elle ne trouve pas un titre d'un seul mot situé au milieu du nom (`blabla_Inception_blabla.mp4`), car trop de titres courants (« Love », « Home »...) donneraient de fausses propositions. Ce film reste « à vérifier » sans proposition.
- **Pas de correspondance approximative** : une faute de frappe dans le nom ou un titre très différent de ceux d'IMDb donne un film « à vérifier » sans proposition.
- **Types IMDb** : les films et téléfilms sont cherchés en premier, puis, s'il n'y a rien, les sorties vidéo et émissions spéciales (suites Disney sorties en vidéo...) ; pour les fichiers ordinaires, les séries uniquement pour les fichiers d'épisodes (constantes `TYPES_FILMS` et `TYPES_SERIES` dans `imdb_donnees.py`).
- **Épisodes** : l'ID retenu est celui de la série, pas celui de l'épisode, et le titre de l'épisode (par exemple « Le choix du silence ») n'est pas conservé dans le nouveau nom, seulement le numéro `S01E04`. L'ancien nom reste dans l'historique de renommage.
- **Langues** : elles viennent des étiquettes inscrites dans les fichiers. Une piste sans étiquette n'est comptée dans aucune langue.
- **Doublons** : un film conservé en deux versions volontairement (par exemple une `[fr]` et une `[fr+en]`) est signalé de nouveau à chaque `rassembler`. Un fichier introuvable dans `_Doublons` au moment de `remettre` est considéré comme supprimé, même s'il a été déplacé ailleurs à la main : il est alors retiré de l'inventaire.
- **Fichiers déjà renommés** : relancer l'étape 3 renomme à nouveau un film dont le nom ne correspond plus au format courant (par exemple après l'ajout d'une langue ou de sous-titres dans l'inventaire).
- **Classement** : il dépend de la qualité des `imdb_id` (de l'inventaire et du CSV Hallmark) et des données IMDb/Wikidata (genres, studio). Un ID erroné classe le film dans le mauvais dossier ; l'aperçu permet de le repérer.

## Dépannage

| Message | Cause et solution |
|---|---|
| `ffprobe est introuvable` | FFmpeg n'est pas installé, ou pas dans le `PATH`. |
| `existe déjà` (étape 1) | Protection contre l'écrasement : utilisez `--mettre-a-jour` (garde votre travail) ou `--ecraser`. |
| `impossible d'écrire ... Est-il ouvert dans Excel ?` | Fermez le CSV dans Excel et relancez. |
| `colonnes absentes` (étapes 3 à 5) | Lancez d'abord les étapes précédentes. |
| `Colonne « imdb_id » absente` (étape 5) | Le CSV Hallmark n'a pas été préparé : bouton « Préparer le CSV » du panneau Classer. |
| Un film (surtout TF1+ / YouTube) n'est pas trouvé | Relancez l'étape 2 avec `--reessayer`. Sinon, corrigez `imdb_id` à la main (voir « Contrôle manuel »). |
| Un nom se termine par `(2)` | C'est un doublon (même IMDb ID, mêmes langues, même dossier). Triez-le avec `gerer_doublons.py`. |
| `n films en cours de tri` | Des films sont dans `_Doublons` : terminez avec `gerer_doublons.py remettre`. |
| `colonnes absentes : ... genres, studio` (étape 5) | Relancez l'étape 2 : elle ajoute ces colonnes aux films déjà traités. |
| `classement.json n'est pas un JSON valide` | Une virgule ou un guillemet manque dans le fichier. Corrigez-le, ou supprimez-le pour repartir de la configuration par défaut. |
| Un film d'un studio connu n'est pas rangé (étape 5) | Son studio n'est dans aucun de vos groupes : `python classer.py lister films.csv` montre les noms exacts, ou choisissez où vont « les autres studios ». |
| Des films ne sont pas déplacés : « ambigus » (étape 5) | Ils correspondent à plusieurs catégories : tranchez-les (bouton « Films ambigus… ») ou mettez `"si_ambigu": "premiere"`. |
| `fichiers IMDb introuvables` | Bouton « Télécharger / mettre à jour » de l'étape 2, ou `telecharger_imdb.py`. |
| Un film est « ignoré : existe déjà » (étape 5) | Un fichier du même nom est déjà dans le dossier de destination. Vérifiez les deux fichiers. |
