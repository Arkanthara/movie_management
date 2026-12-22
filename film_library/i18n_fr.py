"""French translation of the graphical interface (the programs themselves speak English).

Keys are the English texts used in the code (see i18n.py); placeholders such as {count} must be kept as they are.
"""

FRENCH = {
    # --- steps, window, general
    "STEPS": "ÉTAPES", "to do": "à faire", "running": "en cours", "done": "terminé", "preview done": "aperçu fait", "error": "erreur",
    "Inventory": "Inventaire", "List or update the files": "Lister ou mettre à jour les fichiers",
    "IMDb ID": "IMDb ID", "Identify each film": "Identifier chaque film",
    "Rename": "Renommer", "Apply the standard name": "Appliquer le nom standard",
    "Duplicates": "Doublons", "Sort the extra copies": "Trier les copies en trop",
    "Organize": "Classer", "By studio, genre or TV movie": "Par studio, genre ou téléfilm",
    "Go back": "Revenir en arrière", "Undo an operation": "Annuler une opération",
    "inventory  >  IMDb  >  renaming  >  duplicates  >  organizing": "inventaire  >  IMDb  >  renommage  >  doublons  >  classement",
    "Films folder": "Dossier des films", "Inventory CSV": "CSV d'inventaire", "IMDb datasets folder": "Dossier des datasets IMDb",
    "films": "films", "sure IDs": "IDs sûrs", "to check": "à vérifier", "not searched": "non cherchés", "duplicate films": "films en double", "organized films": "films classés",
    "Ready.": "Prêt.", "clear": "vider", "Starting…": "Démarrage…", "Stop": "Arrêter", "Quit": "Quitter", "Language": "Langue",
    "Welcome. Fill in the 3 fields at the top, then follow the steps from top to bottom.": "Bienvenue. Renseignez les 3 champs du haut, puis suivez les étapes de haut en bas.",
    "A step is running. Interrupt it and quit?": "Une étape est en cours. L'interrompre et quitter ?",
    "Wait for the running step to finish before changing the language.": "Attendez la fin de l'étape en cours avant de changer de langue.",
    "Stop the running step?\n\nIf files were being moved, run a preview again to see where things stand.": "Arrêter l'étape en cours ?\n\nSi des fichiers étaient en cours de déplacement, relancez un aperçu pour voir où l'on en est.",
    "Cannot open": "Ouverture impossible", "CSV files": "Fichiers CSV", "All files": "Tous les fichiers",
    "To fix": "À corriger", "To fix before running": "À corriger avant de lancer", "Confirm": "Confirmer", "No preview": "Pas d'aperçu",
    "CANCEL": "ANNULER", "SAVE": "ENREGISTRER", "OK": "OK", "ADD…": "AJOUTER…", "EDIT…": "MODIFIER…", "REMOVE": "SUPPRIMER", "UP": "HAUT", "DOWN": "BAS",
    "Could not start: {error}": "Échec du lancement : {error}",
    "Interrupted after {duration}.": "Interrompu après {duration}.", "— interrupted after {duration} —": "— interrompu après {duration} —",
    "Preview finished in {duration}: nothing was modified.": "Aperçu terminé en {duration} : rien n'a été modifié.", "Finished in {duration}.": "Terminé en {duration}.",
    "— finished in {duration} —": "— terminé en {duration} —", "Failed (code {code}) after {duration}. Read the console.": "Échec (code {code}) après {duration}. Lisez la console.",
    "— failed (code {code}) —": "— échec (code {code}) —",
    "Enter the inventory CSV (field at the top).": "Indiquez le CSV d'inventaire (champ du haut).",
    "The inventory CSV does not exist yet:\n{path}\n\nRun step 1 (Inventory) first.": "Le CSV d'inventaire n'existe pas encore :\n{path}\n\nLancez d'abord l'étape 1 (Inventaire).",
    "Enter the films folder (field at the top): it must exist.": "Indiquez le dossier des films (champ du haut) : il doit exister.",
    "You have not done a preview for this step yet.\nI would start there. Apply anyway?": "Vous n'avez pas encore fait d'aperçu pour cette étape.\nÀ votre place, je commencerais par là. Appliquer quand même ?",
    "This operation will {verb} files on disk (a history lets you go back).\n\nContinue?": "Cette opération va {verb} des fichiers sur le disque (un historique permet de revenir en arrière).\n\nContinuer ?",
    "rename": "renommer", "move": "déplacer", "put back": "remettre en place", "put back to their old place": "remettre à leur ancien emplacement",
    # --- step 1
    "1 · Inventory": "1 · Inventaire",
    "Scans the films folder (sub-folders included) and notes, for each video, the embedded audio languages and subtitles (with ffprobe). Only films are listed. If the CSV already exists it is UPDATED without losing your work: films you deleted are removed, new ones are added (only they are analysed), and a film you moved by hand keeps its IMDb ID.":
        "Parcourt le dossier des films (sous-dossiers compris) et note, pour chaque vidéo, les langues audio et les sous-titres intégrés (avec ffprobe). Seuls les films sont listés. Si le CSV existe déjà, il est MIS À JOUR sans rien perdre de votre travail : les films supprimés sont retirés, les nouveaux sont ajoutés (seuls eux sont analysés), et un film déplacé à la main garde son IMDb ID.",
    "CREATE / UPDATE THE INVENTORY": "CRÉER / METTRE À JOUR L'INVENTAIRE", "CLEAN THE CSV (KEEP ONLY FILMS)": "NETTOYER LE CSV (GARDER SEULEMENT LES FILMS)", "REBUILD FROM SCRATCH…": "TOUT RECRÉER DE ZÉRO…",
    "Analysing files": "Analyse des fichiers", "Rebuild everything?": "Tout recréer ?",
    "The existing CSV will be replaced: the IMDb IDs, fixes and studios already found will be LOST.\n\nTo keep your work, use \"Create / update the inventory\" instead.\n\nRebuild anyway?":
        "Le CSV existant sera remplacé : les IMDb ID, corrections et studios déjà trouvés seront PERDUS.\n\nPour garder votre travail, utilisez plutôt « Créer / mettre à jour l'inventaire ».\n\nTout recréer quand même ?",
    "ffprobe was not found. Install FFmpeg (see the README) then try again.": "ffprobe est introuvable. Installez FFmpeg (voir le README) puis recommencez.",
    # --- step 2
    "2 · Find the IMDb IDs": "2 · Trouver les IMDb ID",
    "Links each film to its IMDb ID, French and English titles, year, genres, rating and studio. Doubtful cases are marked \"to check\": open the CSV, fix imdb_id (or write \"ok\" in imdb_status), save, close Excel, then run this step again. Reading title.akas takes several minutes: that is normal.":
        "Associe chaque film à son IMDb ID, ses titres français et anglais, son année, ses genres, sa note et son studio. Les cas douteux sont marqués « to check » : ouvrez le CSV, corrigez imdb_id (ou écrivez « ok » dans imdb_status), enregistrez, fermez Excel puis relancez cette étape. La lecture de title.akas prend plusieurs minutes : c'est normal.",
    "IMDb datasets:": "Datasets IMDb :", "DOWNLOAD / UPDATE": "TÉLÉCHARGER / METTRE À JOUR",
    "Fallback search: look for the title inside the file name": "Recherche de secours : chercher le titre à l'intérieur du nom de fichier",
    "Unticked = faster. Ticked, the films not found by the strict search are tested with every word sequence of their name. Proposals always stay \"to check\".":
        "Décochée = plus rapide. Cochée, les films introuvables en recherche stricte sont testés avec toutes les suites de mots de leur nom. Les propositions restent toujours « to check ».",
    "Search again the films \"to check\" that I did not touch": "Retenter les films « to check » que je n'ai pas touchés",
    "Use it after fixing a file name or changing the fallback search.": "À utiliser après avoir corrigé un nom de fichier ou changé la recherche de secours.",
    "Look up the production company (Wikidata, needs Internet)": "Chercher le studio de production (Wikidata, nécessite Internet)",
    "Asked once per film then kept in studios_cache.json. To enter one by hand: local_studios.csv (imdb_id;studio).":
        "Demandé une seule fois par film puis gardé dans studios_cache.json. Pour en saisir un à la main : local_studios.csv (imdb_id;studio).",
    "RUN THE SEARCH": "LANCER LA RECHERCHE", "OPEN THE CSV (manual check)": "OUVRIR LE CSV (contrôle manuel)",
    "missing: {names}": "manquant : {names}", "{count} files present (oldest: {days} day(s))": "{count} fichiers présents (le plus ancien : {days} jour(s))",
    "IMDb datasets missing": "Datasets IMDb manquants", "The IMDb files are not (all) in:\n{folder}\n\nDownload them now (about 1 GB)?": "Les fichiers IMDb ne sont pas (tous) dans :\n{folder}\n\nLes télécharger maintenant (environ 1 Go) ?",
    "Download the IMDb datasets": "Télécharger les datasets IMDb",
    "Missing files, or files older than {days} days, will be downloaded from datasets.imdbws.com (up to about 1 GB) into:\n{folder}\n\nContinue?":
        "Les fichiers manquants, ou vieux de plus de {days} jours, seront téléchargés depuis datasets.imdbws.com (jusqu'à environ 1 Go) dans :\n{folder}\n\nContinuer ?",
    "Enter the folder where the IMDb datasets are saved (field \"IMDb datasets folder\").": "Indiquez le dossier où enregistrer les datasets IMDb (champ « Dossier des datasets IMDb »).",
    "Downloading: {done} / {total} MB": "Téléchargement : {done} / {total} Mo", "Phase {phase} / {total}: {activity}": "Phase {phase} / {total} : {activity}",
    "Reading {file}: {rows} rows scanned": "Lecture de {file} : {rows} lignes parcourues",
    "Reading IMDb data: {file}": "Lecture des données IMDb : {file}",
    "Stopping…": "Arrêt en cours…",
    "Stopping the running step...": "Arrêt de l'étape en cours...",
    "Could not stop: {error}": "Impossible d'arrêter : {error}",
    "Time spent": "Temps écoulé", "Time remaining": "Temps restant",
    "Starting IMDb lookup": "Début de la recherche IMDb",
    "Still running: {activity} (no output for {seconds} s)": "Toujours en cours : {activity} (aucun retour depuis {seconds} s)",
    # --- step 3, 4
    "3 · Rename the films": "3 · Renommer les films",
    "Renames each film to \"French title - English title (year) [audio] [SUB subtitles]\". Only films whose ID is \"automatic\" or \"verified\" are concerned. The preview writes nothing; \"apply\" renames and keeps a history.":
        "Choisissez les titres IMDb à inclure et leur ordre. Le choix s'applique à tous les films, quelles que soient leurs pistes audio. Les titres absents d'IMDb sont ignorés.",
    "Title languages": "Langues des titres", "ADD →": "AJOUTER →", "← REMOVE": "← RETIRER", "Include year": "Inclure l'année",
    "Choose at least one title language.": "Choisissez au moins une langue de titre.",
    "PREVIEW": "APERÇU", "APPLY": "APPLIQUER",
    "4 · Sort the duplicates": "4 · Trier les doublons",
    "Two files are duplicates when they have the same IMDb ID (languages and subtitles do not matter). Three moves: gather the copies in _Duplicates, delete by hand the ones you no longer want, then put the kept versions back in place.":
        "Deux fichiers sont des doublons s'ils ont le même IMDb ID (langues et sous-titres ne comptent pas). Trois temps : rassembler les copies dans _Duplicates, supprimer à la main celles dont vous ne voulez plus, puis remettre les versions gardées à leur place.",
    "1 · Gather the duplicates": "1 · Rassembler les doublons", "GATHER": "RASSEMBLER", "2 · You delete the extra versions": "2 · Vous supprimez les versions en trop",
    "OPEN THE _Duplicates FOLDER": "OUVRIR LE DOSSIER _Duplicates", "3 · Put the kept versions back": "3 · Remettre les versions conservées", "RESTORE": "REMETTRE",
    "Put back under the original name (without renaming to the standard format)": "Remettre sous le nom d'origine (sans renommer au format standard)",
    "When gathering: remove the original folders left empty": "Au rassemblement : supprimer les dossiers d'origine devenus vides",
    "The folder {folder} does not exist yet.\nRun \"Gather\" first (with apply).": "Le dossier {folder} n'existe pas encore.\nLancez d'abord « Rassembler » (avec appliquer).",
    # --- step 5
    "5 · Organize the films": "5 · Classer les films",
    "Puts your films into folders. Choose a mode, then do a PREVIEW (nothing is moved) before you APPLY. Leave the source folder empty to classify all films; choose a folder to create its genre or studio subfolders inside it, using separate saved rules.":
        "Range vos films dans des dossiers. Laissez le dossier source vide pour classer tous les films ; choisissez un dossier pour créer ses sous-dossiers de genres ou de studios à l'intérieur, avec des règles distinctes.",
    "Standard: by studio and/or by genre": "Standard : par studio et/ou par genre", "TV movies: Hallmark, Reel One...": "Téléfilms : Hallmark, Reel One...",
    "By studio": "Par studio", "By genre": "Par genre", "CHOOSE STUDIOS…": "CHOISIR LES STUDIOS…", "CHOOSE CATEGORIES…": "CHOISIR LES CATÉGORIES…", "AMBIGUOUS FILMS…": "FILMS AMBIGUS…",
    "Keep TV movies apart (Hallmark, Reel One...)": "Ranger les téléfilms à part (Hallmark, Reel One...)",
    "TV movies folder": "Dossier des téléfilms", "Productions": "Productions", "CHOOSE PRODUCTIONS…": "CHOISIR LES PRODUCTIONS…", "Hallmark list": "Liste Hallmark",
    "DOWNLOAD FROM WIKIPEDIA": "TÉLÉCHARGER DEPUIS WIKIPÉDIA", "CHOOSE A FILE…": "CHOISIR UN FICHIER…", "SMALL SERIES…": "PETITES SÉRIES…",
    "Other films go to folder": "Les autres films vont dans le dossier", "(empty = they stay where they are)": "(vide = ils restent où ils sont)",
    "Destination folder": "Dossier de destination", "Empty = the films folder.": "Vide = le dossier des films.",
    "Classify only this folder": "Classifier seulement ce dossier", "Empty = all films. A separate classification.json is used for this folder.":
        "Vide = tous les films. Un fichier classification.json distinct est utilisé pour ce dossier.",
    "Choose an existing folder inside the films folder.": "Choisissez un dossier existant dans le dossier des films.",
    "Remove the folders left empty after the move": "Supprimer les dossiers devenus vides après le déplacement", "Remove the folders left empty after the undo": "Supprimer les dossiers devenus vides après l'annulation",
    "{count} group(s)": "{count} groupe(s)", "no group": "aucun groupe", "{count} category(ies)": "{count} catégorie(s)", "none": "aucune", "{count} exception(s)": "{count} exception(s)", "no exception": "aucune exception",
    "{count} category(ies) · {films} film(s)": "{count} catégorie(s) · {films} film(s)",
    "{count} movies · {name} · updated {days} day(s) ago": "{count} films · {name} · mise à jour il y a {days} jour(s)", "none: Hallmark films will be sorted by genre": "aucune : les films Hallmark seront classés par genre",
    "Wikipedia pages": "Pages Wikipédia", "No Hallmark list": "Pas de liste Hallmark",
    "There is no Hallmark list yet. With it, Hallmark films are sorted by seasonal programming and series.\n\nYes: download it from Wikipedia now.\nNo: sort Hallmark films by genre.":
        "Il n'y a pas encore de liste Hallmark. Avec elle, les films Hallmark sont classés par programmation saisonnière et par série.\n\nOui : la télécharger depuis Wikipédia maintenant.\nNon : classer les films Hallmark par genre.",
    "classification.json needs fixing": "classification.json à corriger", "Fix the file (or delete it to start again). Until then, the classification settings are not saved.":
        "Corrigez le fichier (ou supprimez-le pour repartir de zéro). En attendant, les réglages du classement ne seront pas enregistrés.",
    "Warning: classification settings not saved ({error})": "Avertissement : réglages du classement non enregistrés ({error})",
    "classification.json is unreadable: fix it (or delete it), then switch to another CSV or restart the interface.": "classification.json est illisible : corrigez-le (ou supprimez-le), puis changez de CSV ou relancez l'interface.",
    "Cannot read the inventory:\n{error}": "Impossible de lire l'inventaire :\n{error}",
    "The inventory does not have the genres and studio columns yet: run step 2 (IMDb ID) first.": "L'inventaire n'a pas encore les colonnes genres et studio : lancez d'abord l'étape 2 (IMDb ID).",
    "Download the Hallmark list first (button \"Download from Wikipedia\").": "Téléchargez d'abord la liste Hallmark (bouton « Télécharger depuis Wikipédia »).",
    "No Hallmark series film found in your inventory.\n\nCheck that step 2 is done, that the films are \"automatic\" or \"verified\", and that the Hallmark list is downloaded.":
        "Aucun film de série Hallmark trouvé dans votre inventaire.\n\nVérifiez que l'étape 2 est faite, que les films sont « automatic » ou « verified », et que la liste Hallmark est téléchargée.",
    "Ambiguous films": "Films ambigus",
    "{count} film(s) match several categories of equal priority and will NOT be moved until you choose (button \"Ambiguous films…\").\n\nApply anyway for all the others?":
        "{count} film(s) correspondent à plusieurs catégories de même priorité et ne seront PAS déplacés tant que vous n'aurez pas choisi (bouton « Films ambigus… »).\n\nAppliquer quand même pour tous les autres ?",
    "{count} film(s) match several categories of equal priority.\n\nSettle them now?": "{count} film(s) correspondent à plusieurs catégories de même priorité.\n\nLes trancher maintenant ?",
    "No ambiguous film with your current settings.": "Aucun film ambigu avec vos réglages actuels.",
    "Choices saved in {name}. Run the preview again to see the result.": "Choix enregistrés dans {name}. Relancez l'aperçu pour voir le résultat.",
    "Genre \"Classic\" updated in the inventory.": "Genre « Classic » mis à jour dans l'inventaire.",
    # --- undo
    "↩ Go back": "↩ Revenir en arrière",
    "Undoes a rename, an organization or a duplicates sort from its history CSV: every file goes back to its old place and the inventory is updated. Histories are those of the folder of the inventory CSV. An undo writes its own history, so it can be undone too.":
        "Annule un renommage, un classement ou un tri de doublons à partir de son CSV d'historique : chaque fichier retourne à son ancien emplacement et l'inventaire est mis à jour. Les historiques sont ceux du dossier du CSV d'inventaire. Une annulation écrit elle-même un historique : on peut donc aussi l'annuler.",
    "UNDO PREVIEW": "APERÇU DE L'ANNULATION", "UNDO THIS OPERATION": "ANNULER CETTE OPÉRATION", "REFRESH": "ACTUALISER", "OTHER FILE…": "AUTRE FICHIER…",
    "Renaming": "Renommage", "Organizing": "Classement", "Duplicates restore": "Remise des doublons", "Duplicates gather": "Rassemblement des doublons", "Undo": "Annulation", "Chosen file": "Fichier choisi",
    "{count} line(s)": "{count} ligne(s)", "unreadable": "illisible", "No history found next to the inventory CSV.": "Aucun historique trouvé à côté du CSV d'inventaire.",
    "History file": "Fichier d'historique", "First choose a history in the list.": "Choisissez d'abord un historique dans la liste.",
    # --- dialogs: groups
    "Studio groups": "Groupes de studios", "Gather studios under one folder name (e.g. Walt Disney Pictures + Pixar → \"Disney\"). Studios you do not list are not given a folder of their own: choose below what happens to their films.":
        "Regroupez des studios sous un même nom de dossier (ex. Walt Disney Pictures + Pixar → « Disney »). Les studios que vous ne listez pas n'ont pas de dossier propre : choisissez ci-dessous ce que deviennent leurs films.",
    "Films of the other studios (or with no known studio)": "Films des autres studios (ou sans studio connu)", "stay where they are": "restent où ils sont",
    "no studio folder (by genre only)": "sans dossier studio (par genre seulement)", "in the folder:": "dans le dossier :",
    "TV movie productions": "Productions de téléfilms",
    "Companies whose films are TV movies (Hallmark, Reel One Entertainment, Johnson Production Group...). Each production gets its own folder. Films are recognised through the studio column (Wikidata); Hallmark films are also recognised through the Hallmark list.":
        "Sociétés dont les films sont des téléfilms (Hallmark, Reel One Entertainment, Johnson Production Group...). Chaque production a son dossier. Les films sont reconnus grâce à la colonne studio (Wikidata) ; les films Hallmark le sont aussi grâce à la liste Hallmark.",
    "Groups (the order is the priority)": "Groupes (l'ordre est la priorité)", "Group": "Groupe", "Group name": "Nom du groupe", "Only studios with at least": "Seulement les studios d'au moins",
    "Name the group, then select the studios it gathers (Ctrl or Shift to select several). A film belongs to the group when one of its studios contains one of these names as whole words.":
        "Nommez le groupe, puis sélectionnez les studios qu'il regroupe (Ctrl ou Maj pour en choisir plusieurs). Un film appartient au groupe quand l'un de ses studios contient l'un de ces noms en mots entiers.",
    
    # --- dialogs: categories
    "Genre categories": "Catégories de genres", "My categories": "Mes catégories", "Folder": "Dossier", "Genres": "Genres", "Match": "Correspondance", "Priority": "Priorité", "all of": "tous", "any of": "l'un des",
    "A film goes to the matching category of strongest priority (1 = strongest). If several categories share it, the film is ambiguous and you choose. The list order only matters when you ask to take the first category in case of ambiguity. On the right: the genres of YOUR inventory (double-click to make a category).":
        "Un film va dans la catégorie correspondante de plus forte priorité (1 = la plus forte). Si plusieurs catégories la partagent, le film est ambigu et vous choisissez. L'ordre de la liste ne compte que si vous demandez de prendre la première catégorie en cas d'ambiguïté. À droite : les genres de VOTRE inventaire (double-clic pour en faire une catégorie).",
    "If a film matches several categories of equal priority": "Si un film correspond à plusieurs catégories de même priorité", "ask me": "me demander", "take the first one of my list": "prendre la première de ma liste",
    "Great classics (many votes AND a high rating)": "Grands classiques (beaucoup de votes ET une bonne note)", "at least": "au moins", "votes   and rating ≥": "votes   et note ≥",
    "→ {count} film(s) in your inventory": "→ {count} film(s) dans votre inventaire",
    "0 votes = off. When you save, the genre \"Classic\" is added to the genres of these films in your inventory (and removed from the others): use it like any genre in your categories.":
        "0 votes = désactivé. À l'enregistrement, le genre « Classic » est ajouté aux genres de ces films dans votre inventaire (et retiré des autres) : utilisez-le comme n'importe quel genre dans vos catégories.",
    "Folder names": "Noms des dossiers", "Films": "Films", "TV shows": "Séries TV", "No category": "Aucune catégorie", "Genres of your inventory": "Genres de votre inventaire",
    "Only those with at least": "Seulement ceux d'au moins", "ADD SELECTION": "AJOUTER LA SÉLECTION",
    "Category": "Catégorie", "Select the genres of the category. Priority: 1 is the strongest. When a film matches several categories, the one with the lowest number wins; if several share it, you decide (ambiguous film).":
        "Sélectionnez les genres de la catégorie. Priorité : 1 est la plus forte. Quand un film correspond à plusieurs catégories, celle au plus petit numéro l'emporte ; si plusieurs le partagent, vous décidez (film ambigu).",
    "Folder name": "Nom du dossier", "Only genres with at least": "Seulement les genres d'au moins", "Any of these genres": "L'un de ces genres", "All of these genres (combination)": "Tous ces genres (combinaison)",
    "1 = strongest": "1 = la plus forte", "The priority must be a whole number, 1 or more.": "La priorité doit être un nombre entier, 1 ou plus.", "Give the category a name and select at least one genre.": "Donnez un nom à la catégorie et sélectionnez au moins un genre.",
    # --- dialogs: ambiguous, small series
    "These films match several categories of equal priority. They are grouped by genre combination: one choice settles the whole group (and is remembered for future films with the same combination). Click \"show films\" to make an exception film by film.":
        "Ces films correspondent à plusieurs catégories de même priorité. Ils sont regroupés par combinaison de genres : un seul choix règle tout le groupe (et sera retenu pour les futurs films de même combinaison). Cliquez sur « voir les films » pour faire une exception film par film.",
    "{films} ambiguous film(s) · {groups} genre combination(s)": "{films} film(s) ambigu(s) · {groups} combinaison(s) de genres", "{count} film(s)   → for all:": "{count} film(s)   → pour tous :",
    "show films ▸": "voir les films ▸", "hide ▾": "masquer ▾", "(to choose)": "(à choisir)", "(like the group)": "(comme le groupe)",
    "Small series: Series/ or programming?": "Petites séries : Series/ ou programmation ?",
    "Series present in YOUR inventory. Tick those whose films must go into the folder of their seasonal programming (like stand-alone films). Unticked series stay in Series/<series name>/.":
        "Séries présentes dans VOTRE inventaire. Cochez celles dont les films doivent aller dans le dossier de leur programmation saisonnière (comme des films isolés). Les séries décochées restent dans Series/<nom de la série>/.",
    "Series of": "Séries de", "films or fewer (in total)": "films ou moins (au total)", "TICK ALL": "TOUT COCHER", "UNTICK ALL": "TOUT DÉCOCHER", "no programming: would stay in Series/": "aucune programmation : resterait dans Series/",
    "{name}   ({owned} in your library · {total} in total)": "{name}   ({owned} chez vous · {total} au total)", "{shown} shown out of {total} series of your inventory": "{shown} affichée(s) sur {total} série(s) de votre inventaire",
    # --- Disney Channel list, channel websites, major studios
    "CHECK THE WEBSITES": "VÉRIFIER LES SITES", "Channel websites": "Sites des chaînes", "Check the channel websites": "Vérifier les sites des chaînes", "Choose a file": "Choisir un fichier",
    "Disney Channel list": "Liste Disney Channel", "Films looked up": "Films vérifiés", "Give the group a name.": "Donnez un nom au groupe.", "MAJOR STUDIOS…": "GRANDS STUDIOS…", "Major studios": "Grands studios",
    "Films of these studios are never looked up on the channel websites (they are not TV movies of the productions above). Select the studios to treat as major ones.":
        "Les films de ces studios ne sont jamais cherchés sur les sites des chaînes (ce ne sont pas des téléfilms des productions ci-dessus). Sélectionnez les studios à traiter comme de grands studios.",
    "Name the group, then select the studios it gathers (Ctrl or Shift to select several). A film belongs to the group when one of its studios contains one of these names as whole words. The name of the group counts as a keyword too, so a group can even be left without any studio.":
        "Nommez le groupe, puis sélectionnez les studios qu'il regroupe (Ctrl ou Maj pour en choisir plusieurs). Un film appartient au groupe quand l'un de ses studios contient l'un de ces noms en mots entiers. Le nom du groupe compte aussi comme mot-clé : un groupe peut donc rester sans aucun studio.",
    "Nothing to look up: every candidate film has already been checked.": "Rien à vérifier : tous les films candidats ont déjà été vérifiés.", "Series": "Séries",
    "These lists are not downloaded yet: {names}.\n\nWithout them, Hallmark films cannot be sorted by seasonal programming and series, and Disney Channel Original Movies cannot be told apart from other Disney films.\n\nYes: download them from Wikipedia now.\nNo: go on without.":
        "Ces listes ne sont pas encore téléchargées : {names}.\n\nSans elles, les films Hallmark ne peuvent pas être classés par programmation saisonnière et par série, et les Disney Channel Original Movies ne peuvent pas être distingués des autres films Disney.\n\nOui : les télécharger depuis Wikipédia maintenant.\nNon : continuer sans.",
    "Wikipedia lists (tell which films are Hallmark or Disney Channel movies)": "Listes Wikipédia (indiquent quels films sont des films Hallmark ou Disney Channel)", "Wikipedia lists missing": "Listes Wikipédia manquantes",
    "not downloaded": "non téléchargée", "{count} film(s) identified": "{count} film(s) identifié(s)",
    "{count} film(s) may be Hallmark or Reel One TV movies. They will be looked up on {sites}, one request every 2 seconds (about {minutes} minute(s) in total; at most 300 requests per run, so run it again if needed). Each answer is remembered: a film is never asked twice.\n\nContinue?":
        "{count} film(s) pourraient être des téléfilms Hallmark ou Reel One. Ils seront cherchés sur {sites}, une requête toutes les 2 secondes (environ {minutes} minute(s) au total ; 300 requêtes au maximum par lancement, relancez au besoin). Chaque réponse est mémorisée : un film n'est jamais demandé deux fois.\n\nContinuer ?",
    # --- genres
    "Action": "Action", "Adult": "Adulte", "Adventure": "Aventure", "Animation": "Animation", "Biography": "Biographie", "Comedy": "Comédie", "Crime": "Policier", "Documentary": "Documentaire",
    "Drama": "Drame", "Family": "Famille", "Fantasy": "Fantastique", "Film-Noir": "Film noir", "Game-Show": "Jeu télévisé", "History": "Histoire", "Horror": "Horreur", "Music": "Musique",
    "Musical": "Comédie musicale", "Mystery": "Mystère", "News": "Actualités", "Reality-TV": "Téléréalité", "Romance": "Romance", "Sci-Fi": "Science-fiction", "Short": "Court métrage",
    "Sport": "Sport", "Talk-Show": "Talk-show", "Thriller": "Thriller", "War": "Guerre", "Western": "Western", "Classic": "Classique",
}
