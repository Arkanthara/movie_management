#!/usr/bin/env python3
"""
Ajoute les colonnes `titre_francais` et `imdb_id` au CSV des films Hallmark,
à partir du fichier IMDb title.akas (TSV ou CSV, éventuellement .gz).

Limite importante : title.akas ne contient NI l'année NI le type du titre.
Sans autre fichier, la correspondance se fait donc uniquement sur le titre, et
les titres homonymes ("The Christmas Secret", "Family Plan"...) restent
ambigus. Pour lever ces ambiguïtés, passe aussi title.basics (--basics) :
le script départage alors par année (± tolérance) et par type (tvMovie, ...).

WORKFLOW EN 2 ÉTAPES
  1) Enrichir : produit le CSV enrichi (cas sûrs remplis) ET un CSV
     "à corriger" listant chaque film ambigu / en désaccord d'année ou de type,
     avec une suggestion pré-remplie, la confiance et la liste des candidats.
  2) Fusionner : une fois le CSV "à corriger" relu/corrigé, il est réinjecté
     dans le CSV enrichi pour obtenir le CSV final.

Exemples :
    python enrichir_hallmark.py hallmark.csv title.akas.tsv --basics title.basics.tsv
        -> hallmark_enrichi.csv + hallmark_a_corriger.csv
    (tu relis hallmark_a_corriger.csv : tu ne corriges que la colonne `imdb_id`)
    python enrichir_hallmark.py fusionner hallmark_enrichi.csv hallmark_a_corriger.csv --akas title.akas.tsv
        -> hallmark_final.csv (titre_francais recalculé depuis l'imdb_id)
"""

import argparse
import csv
import gzip
import io
import re
import sys
import unicodedata
from collections import defaultdict
from itertools import groupby
from pathlib import Path

csv.field_size_limit(sys.maxsize)

# Types IMDb acceptés quand title.basics est fourni, par ordre de préférence.
TYPE_PRIORITY = {"tvMovie": 0, "tvMiniSeries": 1, "movie": 2, "video": 3,
                 "tvSpecial": 4, "tvSeries": 5}


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def normalize(text):
    """Minuscules, sans accents ni ponctuation, '&' -> 'and'."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def open_reader(path, delimiter=None):
    """Ouvre un TSV/CSV (gzip accepté) et renvoie (reader, fichier)."""
    path = Path(path)
    name = path.name.lower()
    if delimiter is None:
        delimiter = "\t" if (".tsv" in name or ".txt" in name) else ","
    if name.endswith(".gz"):
        fh = gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    else:
        fh = open(path, "r", encoding="utf-8-sig", newline="")
    # Les TSV IMDb contiennent des guillemets non échappés : pas de quoting.
    quoting = csv.QUOTE_NONE if delimiter == "\t" else csv.QUOTE_MINIMAL
    return csv.reader(fh, delimiter=delimiter, quoting=quoting), fh


def column_index(header, *names):
    lowered = [h.strip().lower() for h in header]
    for name in names:
        if name.lower() in lowered:
            return lowered.index(name.lower())
    raise SystemExit(f"Colonne introuvable ({' / '.join(names)}) dans : {header}")


def year_of(value):
    m = re.match(r"\s*(\d{4})", value or "")
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------
# Lecture des fichiers
# --------------------------------------------------------------------------
def read_hallmark(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    header, data = rows[0], rows[1:]
    for col in ("titre_francais", "imdb_id", "imdb_match_status"):
        if col in header:  # on repart de zéro si le fichier a déjà été enrichi
            i = header.index(col)
            header.pop(i)
            for r in data:
                if len(r) > i:
                    r.pop(i)
    return header, data


def scan_akas(path, keys, regions, delimiter):
    """
    Une seule passe sur title.akas (potentiellement des dizaines de millions
    de lignes, traitées en flux, donc peu de mémoire).

    Renvoie :
      matches : clé normalisée -> {titleId} dont un titre anglais/original
                correspond à un titre Hallmark
      french  : titleId -> [(priorité, ordering, titre)] pour les ids retenus
    """
    reader, fh = open_reader(path, delimiter)
    with fh:
        header = next(reader)
        i_id = column_index(header, "titleId", "tconst")
        i_ord = column_index(header, "ordering")
        i_title = column_index(header, "title")
        i_region = column_index(header, "region")
        i_lang = column_index(header, "language")
        i_orig = column_index(header, "isOriginalTitle")

        matches = defaultdict(set)
        french = defaultdict(list)
        count = 0

        # Les lignes d'un même titleId sont contiguës dans le fichier IMDb.
        for tid, group in groupby(reader, key=lambda r: r[i_id] if r else ""):
            matched_keys, fr_cands = set(), []
            for r in group:
                count += 1
                if count % 5_000_000 == 0:
                    print(f"  ... {count:,} lignes lues", file=sys.stderr)
                if len(r) <= max(i_orig, i_lang, i_region, i_title, i_ord):
                    continue
                if r[i_orig] == "1" or r[i_region] in regions:
                    k = normalize(r[i_title])
                    if k in keys:
                        matched_keys.add(k)
                if r[i_region] == "FR":
                    prio = 0
                elif r[i_lang] == "fr":
                    prio = 1
                else:
                    continue
                order = int(r[i_ord]) if r[i_ord].isdigit() else 9999
                fr_cands.append((prio, order, r[i_title]))
            if matched_keys:
                for k in matched_keys:
                    matches[k].add(tid)
                french[tid].extend(fr_cands)
    print(f"  {count:,} lignes lues dans {Path(path).name}", file=sys.stderr)
    return matches, french


def read_basics(path, wanted_ids, delimiter):
    reader, fh = open_reader(path, delimiter)
    with fh:
        header = next(reader)
        i_id = column_index(header, "tconst")
        i_type = column_index(header, "titleType")
        i_year = column_index(header, "startYear")
        info = {}
        for r in reader:
            if r and r[i_id] in wanted_ids:
                info[r[i_id]] = (r[i_type], year_of(r[i_year]))
    return info


# --------------------------------------------------------------------------
# Choix de l'id IMDb
# --------------------------------------------------------------------------
def choose(candidates, film_years, basics, tolerance):
    """Renvoie (imdb_id ou '', statut)."""
    if not candidates:
        return "", "not_found"

    if basics is None:
        if len(candidates) == 1:
            return next(iter(candidates)), "title_only"
        return "", "ambiguous: " + ", ".join(sorted(candidates)[:6])

    scored = []
    for tid in candidates:
        ttype, year = basics.get(tid, (None, None))
        if ttype is not None and ttype not in TYPE_PRIORITY:
            continue  # épisode, jeu vidéo, court-métrage...
        if year is None or not film_years:
            diff = 99
        else:
            diff = min(abs(year - y) for y in film_years)
        if diff > tolerance and diff != 99:
            continue
        scored.append((diff, TYPE_PRIORITY.get(ttype, 9), tid))
    if not scored:
        return "", "year_or_type_mismatch"
    scored.sort()
    best = [s for s in scored if s[:2] == scored[0][:2]]
    if len(best) == 1:
        return best[0][2], "matched"
    return "", "ambiguous: " + ", ".join(sorted(s[2] for s in best)[:6])


def best_french_title(cands):
    seen, ordered = set(), []
    for prio, order, title in sorted(cands):
        if title not in seen:
            seen.add(title)
            ordered.append(title)
    return ordered[0] if ordered else ""


# --------------------------------------------------------------------------
# Suggestions pour les cas problématiques
# --------------------------------------------------------------------------
BUG_COLUMNS = ["ligne", "title", "year", "original_airdate", "imdb_match_status",
               "probleme", "candidats", "confiance",
               "suggestion_imdb_id", "suggestion_titre_francais",
               "imdb_id"]


def id_num(tid):
    return int(tid[2:]) if tid[2:].isdigit() else 10 ** 12


def french_for(tid, french, main_key, keep_identical):
    fr = best_french_title(french.get(tid, []))
    if fr and not keep_identical and normalize(fr) == main_key:
        return ""
    return fr


def rank_candidates(candidates, film_years, basics, french, main_key, keep_identical):
    """Classe TOUS les candidats (sans filtre d'année), du meilleur au pire."""
    out = []
    for tid in candidates:
        ttype, year = basics.get(tid, (None, None)) if basics else (None, None)
        diff = min(abs(year - y) for y in film_years) if (year and film_years) else None
        out.append({"tid": tid, "type": ttype, "year": year, "diff": diff,
                    "fr": french_for(tid, french, main_key, keep_identical)})
    out.sort(key=lambda c: (c["diff"] if c["diff"] is not None else 99,
                            TYPE_PRIORITY.get(c["type"], 9),
                            not c["fr"], id_num(c["tid"])))
    return out


def suggest(status, ranked, basics, film_years):
    """Renvoie (candidat ou None, confiance, explication)."""
    usable = [c for c in ranked
              if basics is None or c["type"] is None or c["type"] in TYPE_PRIORITY]
    if not usable:
        return None, "faible", "aucun candidat de type film/téléfilm : à chercher à la main"
    best = usable[0]
    tkey = lambda c: (c["diff"], TYPE_PRIORITY.get(c["type"], 9))
    tied = [c for c in usable if tkey(c) == tkey(best)]

    if status.startswith("ambiguous"):
        with_fr = [c for c in tied if c["fr"]]
        if len(with_fr) == 1 and best["fr"]:
            return best, "moyenne", "seul candidat à égalité ayant un titre français"
        return best, "faible", ("départage arbitraire (candidat avec titre français "
                                "si possible, puis id le plus ancien) : à vérifier")
    # year_or_type_mismatch
    d = best["diff"]
    if d is None:
        return best, "faible", "année IMDb inconnue : impossible de comparer"
    years = "/".join(str(y) for y in sorted(film_years)) or "?"
    why = (f"année IMDb {best['year']} vs CSV {years} (écart {d}) : "
           f"la date du CSV est peut-être fausse")
    if d <= 3:
        return best, ("haute" if (len(usable) == 1 and d <= 2) else "moyenne"), why
    return best, "faible", why


def describe_candidates(ranked, limit=8):
    parts = []
    for c in ranked[:limit]:
        txt = f"{c['tid']} [{c['type'] or '?'}, {c['year'] or '?'}]"
        if c["fr"]:
            txt += f" « {c['fr']} »"
        parts.append(txt)
    if len(ranked) > limit:
        parts.append(f"... (+{len(ranked) - limit})")
    return " | ".join(parts)


def problem_text(status, basics, tolerance):
    if status.startswith("ambiguous"):
        if basics is None:
            return "Plusieurs films portent ce titre (pas d'année sans --basics)"
        return "Plusieurs candidats à égalité (même année et même type)"
    if status == "year_or_type_mismatch":
        return f"Candidats trouvés mais hors tolérance d'année (±{tolerance}) ou de type"
    return "Aucun titre correspondant dans title.akas"


# --------------------------------------------------------------------------
# Fusion : CSV enrichi + CSV "à corriger" -> CSV final
# --------------------------------------------------------------------------
def read_csv_flexible(path):
    """Lit un CSV sauvé par Excel : encodage UTF-8 ou cp1252, ',' ou ';'."""
    raw = Path(path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text else ""
    delim = ";" if first.count(";") > first.count(",") else ","
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    if not rows:
        raise SystemExit(f"Fichier vide : {path}")
    return rows[0], rows[1:]


def french_titles_for_ids(path, wanted):
    """Titres français des seuls ids demandés. Renvoie (titres, ids_vus)."""
    reader, fh = open_reader(path)
    found, seen = defaultdict(list), set()
    with fh:
        header = next(reader)
        i_id = column_index(header, "titleId", "tconst")
        i_ord = column_index(header, "ordering")
        i_title = column_index(header, "title")
        i_region = column_index(header, "region")
        i_lang = column_index(header, "language")
        need = max(i_id, i_ord, i_title, i_region, i_lang)
        for r in reader:
            if len(r) <= need or r[i_id] not in wanted:
                continue
            seen.add(r[i_id])
            if r[i_region] == "FR":
                prio = 0
            elif r[i_lang] == "fr":
                prio = 1
            else:
                continue
            order = int(r[i_ord]) if r[i_ord].isdigit() else 9999
            found[r[i_id]].append((prio, order, r[i_title]))
    return found, seen


def merge_main(argv):
    ap = argparse.ArgumentParser(
        prog="enrichir_hallmark.py fusionner",
        description="Fusionne le CSV enrichi et le CSV 'à corriger' : seul "
                    "imdb_id est à corriger, titre_francais est recalculé "
                    "à partir de l'id.")
    ap.add_argument("enrichi", help="CSV enrichi (étape 1)")
    ap.add_argument("corrections", help="CSV 'à corriger' dont imdb_id a été relu")
    ap.add_argument("--akas", help="title.akas (.tsv/.csv, .gz accepté) : sert à "
                                   "retrouver le titre français des ids que tu "
                                   "as changés")
    ap.add_argument("-o", "--output",
                    help="CSV final (défaut : <enrichi sans _enrichi>_final.csv)")
    ap.add_argument("--keep-identical", action="store_true",
                    help="garder le titre français même s'il est identique "
                         "au titre anglais")
    args = ap.parse_args(argv)

    header, rows = read_csv_flexible(args.enrichi)
    bheader, brows = read_csv_flexible(args.corrections)
    i_title = column_index(header, "title")
    i_id = column_index(header, "imdb_id")
    i_fr = column_index(header, "titre_francais")
    i_st = header.index("imdb_match_status") if "imdb_match_status" in header else None
    b_line = column_index(bheader, "ligne")
    b_title = column_index(bheader, "title")
    b_sid = column_index(bheader, "suggestion_imdb_id")
    b_sfr = column_index(bheader, "suggestion_titre_francais")
    b_id = column_index(bheader, "imdb_id")

    for r in rows:
        r += [""] * (len(header) - len(r))

    def cell(r, i):
        return r[i].strip() if i < len(r) else ""

    # --- passe 1 : retrouver la ligne cible de chaque correction ---------
    updates, skipped = [], 0
    for br in brows:
        if not any(c.strip() for c in br):
            continue
        title, new_id = cell(br, b_title), cell(br, b_id)

        target = None
        if cell(br, b_line).isdigit():
            idx = int(cell(br, b_line)) - 1
            if 0 <= idx < len(rows) and normalize(rows[idx][i_title]) == normalize(title):
                target = rows[idx]
        if target is None:
            same = [r for r in rows
                    if normalize(r[i_title]) == normalize(title) and not r[i_id].strip()]
            if len(same) == 1:
                target = same[0]
        if target is None:
            print(f"  ! ligne {cell(br, b_line)} « {title} » : introuvable dans le "
                  f"CSV enrichi, ignorée", file=sys.stderr)
            skipped += 1
            continue
        if not new_id:
            print(f"  - « {title} » : imdb_id vide, laissé sans id", file=sys.stderr)
            skipped += 1
            continue
        if not re.fullmatch(r"tt\d+", new_id):
            print(f"  ! « {title} » : imdb_id invalide ({new_id!r}), ignoré",
                  file=sys.stderr)
            skipped += 1
            continue
        updates.append((target, new_id, cell(br, b_sid), cell(br, b_sfr)))

    # --- passe 2 : titres français des ids changés (une lecture d'akas) ---
    changed = {u[1] for u in updates if u[1] != u[2]}
    found, seen = {}, set()
    if changed and args.akas:
        print(f"Lecture de title.akas pour {len(changed)} id(s) modifié(s)...",
              file=sys.stderr)
        found, seen = french_titles_for_ids(args.akas, changed)
    elif changed:
        print(f"  ! {len(changed)} id(s) modifié(s) mais --akas non fourni : leur "
              f"titre_francais sera vide", file=sys.stderr)

    applied = 0
    for target, new_id, sid, sfr in updates:
        if new_id == sid:
            fr, status = sfr, "manual_suggestion"
        else:
            fr, status = "", "manual_edit"
            if args.akas:
                if new_id not in seen:
                    print(f"  ! « {target[i_title]} » : {new_id} absent de "
                          f"title.akas (id inexistant ?)", file=sys.stderr)
                else:
                    fr = best_french_title(found.get(new_id, []))
                    if fr and not args.keep_identical \
                            and normalize(fr) == normalize(target[i_title]):
                        fr = ""
        target[i_id], target[i_fr] = new_id, fr
        if i_st is not None:
            target[i_st] = status
        applied += 1

    out_path = Path(args.output) if args.output else Path(args.enrichi).with_name(
        re.sub(r"_enrichi$", "", Path(args.enrichi).stem) + "_final.csv")
    with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\r\n")
        writer.writerow(header)
        writer.writerows(rows)

    remaining = sum(1 for r in rows if not r[i_id].strip())
    print(f"\nFichier écrit : {out_path}", file=sys.stderr)
    print(f"  corrections appliquées : {applied}", file=sys.stderr)
    print(f"  lignes ignorées        : {skipped}", file=sys.stderr)
    print(f"  films toujours sans id : {remaining}", file=sys.stderr)


# --------------------------------------------------------------------------
# Programme principal
# --------------------------------------------------------------------------
def main():
    if sys.argv[1:2] in (["fusionner"], ["merge"]):
        return merge_main(sys.argv[2:])
    ap = argparse.ArgumentParser(
        description="Ajoute titre_francais et imdb_id au CSV des films Hallmark "
                    "à partir de title.akas d'IMDb. (Étape 2 : voir la "
                    "sous-commande 'fusionner'.)")
    ap.add_argument("hallmark_csv", help="CSV des films Hallmark")
    ap.add_argument("akas", help="title.akas (.tsv ou .csv, .gz accepté)")
    ap.add_argument("--basics", help="title.basics (.tsv/.csv) : recommandé, "
                                     "permet de départager par année et type")
    ap.add_argument("-o", "--output",
                    help="CSV de sortie (défaut : <entrée>_enrichi.csv)")
    ap.add_argument("--delimiter", choices=[",", "\\t"],
                    help="séparateur des fichiers IMDb (défaut : selon l'extension)")
    ap.add_argument("--regions", default="US,CA,GB,XWW",
                    help="régions dont les titres sont comparés aux titres "
                         "Hallmark, en plus du titre original (défaut : %(default)s)")
    ap.add_argument("--year-tolerance", type=int, default=1,
                    help="écart d'année toléré avec --basics (défaut : 1)")
    ap.add_argument("--keep-identical", action="store_true",
                    help="garder le titre français même s'il est identique "
                         "au titre anglais")
    ap.add_argument("--bugs",
                    help="CSV des cas à corriger (défaut : <entrée>_a_corriger.csv)")
    ap.add_argument("--include-not-found", action="store_true",
                    help="mettre aussi dans le CSV à corriger les films sans "
                         "aucun candidat (not_found)")
    ap.add_argument("--no-status", action="store_true",
                    help="ne pas ajouter la colonne imdb_match_status")
    args = ap.parse_args()

    delimiter = "\t" if args.delimiter == "\\t" else args.delimiter
    out_path = Path(args.output) if args.output else \
        Path(args.hallmark_csv).with_name(Path(args.hallmark_csv).stem + "_enrichi.csv")
    regions = {r.strip() for r in args.regions.split(",") if r.strip()}

    header, data = read_hallmark(args.hallmark_csv)
    i_title = column_index(header, "title")
    i_year = column_index(header, "year")
    i_aka = header.index("also_known_as") if "also_known_as" in header else None
    i_air = header.index("original_airdate") if "original_airdate" in header else None

    # Clés de recherche : titre principal, puis titres alternatifs en secours.
    films = []
    keys = set()
    for r in data:
        r += [""] * (len(header) - len(r))
        main_key = normalize(r[i_title])
        alt_keys = []
        if i_aka is not None and r[i_aka].strip():
            alt_keys = [normalize(a) for a in re.split(r"[;|]", r[i_aka])]
            alt_keys = [k for k in alt_keys if k and k != main_key]
        years = {y for y in (year_of(r[i_year]),
                             year_of(r[i_air]) if i_air is not None else None) if y}
        films.append((main_key, alt_keys, years))
        keys.update(k for k in [main_key, *alt_keys] if k)

    print(f"{len(data)} films Hallmark, {len(keys)} titres distincts à chercher.",
          file=sys.stderr)
    print("Lecture de title.akas...", file=sys.stderr)
    matches, french = scan_akas(args.akas, keys, regions, delimiter)

    basics = None
    if args.basics:
        print("Lecture de title.basics...", file=sys.stderr)
        wanted = {tid for ids in matches.values() for tid in ids}
        basics = read_basics(args.basics, wanted, delimiter)

    new_header = list(header)
    pos = i_title + 1
    new_cols = ["titre_francais", "imdb_id"] + ([] if args.no_status else ["imdb_match_status"])
    new_header[pos:pos] = new_cols

    stats = defaultdict(int)
    out_rows, bug_rows = [], []
    for n, (r, (main_key, alt_keys, years)) in enumerate(zip(data, films), start=1):
        candidates = set(matches.get(main_key, ()))
        if not candidates:
            for k in alt_keys:
                candidates |= matches.get(k, set())
        imdb_id, status = choose(candidates, years, basics, args.year_tolerance)

        fr_title = ""
        if imdb_id:
            fr_title = french_for(imdb_id, french, main_key, args.keep_identical)
        stats["avec_id" if imdb_id else "sans_id"] += 1
        stats["avec_titre_fr" if fr_title else "sans_titre_fr"] += 1
        stats[status.split(":")[0]] += 1

        values = [fr_title, imdb_id] + ([] if args.no_status else [status])
        out_rows.append(r[:pos] + values + r[pos:])

        is_bug = status.startswith("ambiguous") or status == "year_or_type_mismatch" \
            or (status == "not_found" and args.include_not_found)
        if is_bug:
            ranked = rank_candidates(candidates, years, basics, french,
                                     main_key, args.keep_identical)
            best, conf, why = suggest(status, ranked, basics, years) if ranked \
                else (None, "faible", "aucun candidat")
            sid = best["tid"] if best else ""
            sfr = best["fr"] if best else ""
            bug_rows.append([
                n, r[i_title], r[i_year], r[i_air] if i_air is not None else "",
                status.split(":")[0],
                problem_text(status, basics, args.year_tolerance)
                + (f" — {why}" if ranked else ""),
                describe_candidates(ranked), conf if best else "-",
                sid, sfr, sid])
    stats["a_corriger"] = len(bug_rows)

    with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\r\n")
        writer.writerow(new_header)
        writer.writerows(out_rows)

    print(f"\nFichier écrit : {out_path}", file=sys.stderr)
    if bug_rows:
        bugs_path = Path(args.bugs) if args.bugs else \
            Path(args.hallmark_csv).with_name(Path(args.hallmark_csv).stem + "_a_corriger.csv")
        with open(bugs_path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\r\n")
            writer.writerow(BUG_COLUMNS)
            writer.writerows(bug_rows)
        print(f"Cas à corriger : {bugs_path} ({len(bug_rows)} lignes)", file=sys.stderr)
        print("  -> corrige uniquement la colonne imdb_id, puis :\n"
              f"     python {Path(sys.argv[0]).name} fusionner {out_path} {bugs_path} --akas {args.akas}",
              file=sys.stderr)
    for k in sorted(stats):
        print(f"  {k:<22} {stats[k]}", file=sys.stderr)
    if basics is None:
        print("\nAstuce : ajoute --basics title.basics.tsv pour départager les "
              "titres homonymes par année.", file=sys.stderr)


if __name__ == "__main__":
    main()
