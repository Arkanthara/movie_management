# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Naming, file names, inventory, IMDb search, classification and web parsing rules."""

import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from film_library.commands.inventory import build_row, classify_languages, list_films
from film_library.commands.undo import read_operations
from film_library.core.filename_parser import parse_filename
from film_library.core.imdb import FILM_TYPES, Index, search_film
from film_library.core.inventory import find_duplicates, read_csv, write_csv
from film_library.core.naming import build_name, clean_name, film_titles, normalize
from film_library.core.planner import make_plan, sync_classics
from film_library.core.rules import ConfigError, Rules, load_config, merge_defaults
from film_library.core.tvlists import TvList
from film_library.web.channels import slugs
from film_library.web.client import PoliteClient
from film_library.web.wikidata import choose_studio
from film_library.web.wikipedia import extract_movies
from tests.helpers import TempFolderTest


class NamingTests(unittest.TestCase):
    def test_normalize_is_accent_and_punctuation_insensitive(self):
        self.assertEqual(normalize("Coeur volé & l'été!"), "coeur vole and l ete")

    def test_clean_name_removes_path_and_platform_forbidden_characters(self):
        self.assertEqual(clean_name("A/B: C? [D] - E."), "A B C D E")

    def test_build_name_uses_audio_order_and_deduplicates_titles(self):
        film = {
            "title_fr": "Le Film", "title_en": "The Film", "year": "2001",
            "audio_languages": "English", "subtitles": "French, German",
        }  # fmt: skip
        self.assertEqual(build_name(film, ".mkv"), "The Film - Le Film (2001) [en] [SUB fr+de].mkv")
        self.assertEqual(build_name(film, ".mp4", ["Same", "Same"], include_year=False), "Same [en] [SUB fr+de].mp4")
        self.assertIn("東京物語 - Токио", build_name(film, ".mkv", ["東京物語", "Токио"]))

    def test_film_titles_lists_english_first_without_repetition(self):
        film = {"title_fr": "Été", "title_en": "Summer", "title_aliases": '{"de": ["Sommer"], "fr": ["ete"]}'}
        self.assertEqual(film_titles(film), ["Summer", "ete", "Sommer"])


class FilenameParserTests(unittest.TestCase):
    def test_extracts_year_and_discards_release_details(self):
        parsed = parse_filename("Le Parrain.1972.1080p.BluRay.x264.mkv")
        self.assertEqual((parsed.titles, parsed.years), (["Le Parrain"], (1972,)))

    def test_extracts_alternative_title_and_episode(self):
        parsed = parse_filename("Coeur vole (Steal Your Heart) - S01 E04 - Le choix _ TF1+.mp4")
        self.assertEqual((parsed.titles, parsed.episode), (["Coeur vole", "Steal Your Heart"], "S01E04"))

    def test_extracts_all_titles_from_application_renamed_file(self):
        parsed = parse_filename("Le Parrain - The Godfather - Der Pate (1972) [fr+en+de].mkv")
        self.assertEqual(
            (parsed.titles, parsed.years),
            (
                ["Le Parrain - The Godfather - Der Pate", "Le Parrain", "The Godfather", "Der Pate"],
                (1972,),
            ),
        )

    def test_ignores_third_title_segment_without_application_language_tag(self):
        parsed = parse_filename("French title - English title - TV program (2015).mkv")
        self.assertEqual(parsed.titles, ["French title - English title - TV program", "French title", "English title"])

    def test_year_only_title_is_not_removed(self):
        parsed = parse_filename("1917.mkv")
        self.assertEqual((parsed.titles, parsed.years), (["1917"], ()))


class InventoryTests(TempFolderTest):
    def test_csv_round_trip_preserves_unicode_and_delimiters(self):
        path = self.folder / "films.csv"
        write_csv(path, ["name", "title_fr"], [{"name": "film;one.mkv", "title_fr": "Été"}])
        self.assertEqual(read_csv(path), (["name", "title_fr"], [{"name": "film;one.mkv", "title_fr": "Été"}]))

    def test_old_french_csv_saved_by_excel_is_upgraded(self):
        path = self.folder / "old.csv"
        path.write_text("nom;statut_imdb;genres;langues_audio\nété.mkv;vérifié;Drame;français, anglais\n", "cp1252")
        columns, rows = read_csv(path)
        self.assertEqual(columns, ["name", "imdb_status", "genres", "audio_languages"])
        self.assertEqual(list(rows[0].values()), ["été.mkv", "verified", "Drama", "French, English"])

    def test_duplicates_need_reliable_matching_ids(self):
        films = [
            {"name": f"copy-{i}.mkv", "imdb_id": "tt1234567", "imdb_status": status, "full_path": f"/f/copy-{i}.mkv"}
            for i, status in enumerate(("verified", "automatic", "to check"))
        ]
        groups = find_duplicates(films)
        self.assertEqual([film["name"] for film in groups["tt1234567", ""]], ["copy-0.mkv", "copy-1.mkv"])

    def test_language_codes_are_grouped_and_unknowns_retained(self):
        self.assertEqual(classify_languages(["eng", "fra", "und", "jpn"]), ("French, English", "jpn, undetermined"))

    def test_inventory_probes_audio_and_subtitles_once_without_windows_console(self):
        source = self.folder / "film.mkv"
        source.touch()
        output = (
            '{"streams": ['
            '{"codec_type": "audio", "tags": {"language": "fra"}},'
            '{"codec_type": "subtitle", "tags": {"language": "eng"}}]}'
        )
        with (
            patch("film_library.commands.inventory.sys.platform", "win32"),
            patch("film_library.commands.inventory.subprocess.CREATE_NO_WINDOW", 0x08000000, create=True),
            patch(
                "film_library.commands.inventory.subprocess.run",
                return_value=CompletedProcess([], 0, stdout=output, stderr=""),
            ) as run,
        ):
            row = build_row(source)

        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)
        self.assertEqual((row["audio_languages"], row["subtitles"]), ("French", "English"))

    def test_video_scan_skips_recycle_bins_and_non_video_files(self):
        for name in ("a.mkv", "notes.txt", "$RECYCLE.BIN/deleted.mp4"):
            (self.folder / name).parent.mkdir(exist_ok=True)
            (self.folder / name).touch()
        paths, skipped = list_films(self.folder)
        self.assertEqual(([path.name for path in paths], skipped), (["a.mkv"], 1))

    def test_rename_history_is_read_in_reverse_order(self):
        history = self.folder / "rename_history_test.csv"
        rows = [{"old_path": f"/l/{n}.mkv", "new_path": f"/l/{n.title()}.mkv"} for n in ("one", "two")]
        write_csv(history, ["old_path", "new_path"], rows)
        kind, operations, warnings = read_operations(history)
        self.assertEqual((kind, warnings), ("rename", []))
        self.assertEqual(operations[0], (Path("/l/Two.mkv"), Path("/l/two.mkv")))


class ImdbSearchTests(unittest.TestCase):
    def test_search_uses_type_year_and_vote_count(self):
        index = Index(
            infos={"tt1000001": ("Example", 2000, "movie", ""), "tt1000002": ("Example", 2010, "tvMovie", "")},
            titles={"example": {"tt1000001", "tt1000002"}},
            votes={"tt1000001": 100, "tt1000002": 500},
            ratings={},
            candidates=set(),
        )
        result = search_film(["Example"], (2010,), index, FILM_TYPES)
        self.assertEqual((result.imdb_id, result.sure), ("tt1000002", True))

    def test_search_uses_later_language_title_from_application_renamed_file(self):
        parsed = parse_filename("Titre français - English title - Deutscher Titel (2015) [fr].mkv")
        index = Index(
            infos={"tt1000003": ("Original title", 2015, "movie", "")},
            titles={"deutscher titel": {"tt1000003"}},
            votes={"tt1000003": 500},
            ratings={},
            candidates=set(),
        )
        result = search_film(parsed.titles, parsed.years, index, FILM_TYPES)
        self.assertEqual((result.imdb_id, result.sure), ("tt1000003", True))


class ClassificationTests(TempFolderTest):
    def film(self, **values) -> dict:
        source = self.folder / "film.mkv"
        source.touch()
        film = {"name": source.name, "full_path": str(source), "imdb_status": "verified", "imdb_id": "tt1234567",
                "genres": "Action, Adventure", "studio": ""}  # fmt: skip
        return {**film, **values}

    def test_plan_moves_verified_film_to_matching_category(self):
        film = self.film()
        plan = make_plan([film], Rules(merge_defaults({})), self.folder)
        self.assertEqual([move.new for move in plan.moves], [self.folder / "Movies" / "Action-Adventure" / "film.mkv"])
        self.assertEqual(film["classification_folder"], "Movies/Action-Adventure")

    def test_unverified_film_is_left_for_review(self):
        plan = make_plan([self.film(imdb_status="to check")], Rules(merge_defaults({})), self.folder)
        self.assertEqual((plan.moves, plan.counters["waiting"]), ([], 1))

    def test_equal_priorities_are_ambiguous_until_chosen(self):
        rules, film = Rules(merge_defaults({})), self.film(genres="Comedy, Drama")
        plan = make_plan([film], rules, self.folder)
        self.assertEqual(plan.ambiguous[0].candidates, ["Comedy", "Drama"])
        choices = {"films": {}, "groups": {plan.ambiguous[0].signature: "Drama"}}
        self.assertEqual(make_plan([film], rules, self.folder, choices=choices).moves[0].label, "Movies/Drama")

    def test_most_specific_studio_group_wins(self):
        rules = Rules(merge_defaults({}))
        self.assertEqual(rules.studio_group(["Walt Disney Pictures", "Disney Channel"]), "Disney Channel")

    def test_classic_tag_tracks_both_thresholds(self):
        rows = [{"name": "c.mkv", "full_path": "/c.mkv", "genres": "Drama", "votes": "1200", "rating": "8.0"}]
        self.assertEqual((sync_classics(rows, 1000, 7.5), rows[0]["genres"]), (1, "Drama, Classic"))
        self.assertEqual((sync_classics(rows, 2000, 7.5), rows[0]["genres"]), (1, "Drama"))

    def test_broken_configuration_is_explained(self):
        path = self.folder / "classification.json"
        path.write_text("{bad")
        with self.assertRaisesRegex(ConfigError, "not valid JSON"):
            load_config(path)


class WebTests(unittest.TestCase):
    def test_studio_prefers_network_and_production_over_distributor(self):
        found = {"net": ["Hallmark Channel"], "prod": ["Example Films"], "dist": ["Example Distribution"]}
        self.assertEqual(choose_studio(found), "Hallmark Channel, Example Films")

    def test_wikipedia_table_extracts_movie_title_and_year(self):
        html = ("<table><tr><th>Title</th><th>Release date</th></tr>"
                "<tr><td>Snowy Night (CTC)</td><td>November 1, 2020</td></tr></table>")  # fmt: skip
        movies, series = extract_movies(html, "Example page")
        expected = ("Snowy Night", "2020", "Countdown to Christmas")
        self.assertEqual((movies[0]["title"], movies[0]["year"], movies[0]["seasonal_programming"]), expected)
        self.assertEqual(series, [])

    def test_tv_list_lookup_by_title_and_year(self):
        movies = TvList([{"title": "Snowy Night", "year": "1999"}, {"title": "Snowy Night", "year": "2020"}])
        self.assertEqual(movies.lookup({"title_en": "Snowy Night", "year": "2021"})["year"], "2020")

    def test_web_address_of_a_title_with_and_without_article(self):
        self.assertEqual(slugs("The Christmas Card"), ["the-christmas-card", "christmas-card"])

    def test_http_client_reads_response_and_counts_request(self):
        client = PoliteClient(min_delay=0, jitter=0, sleep=lambda _: None, clock=lambda: 10)
        with patch("film_library.web.client.urllib.request.urlopen") as open_url:
            response = open_url.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = "https://example.test/final"
            response.read.return_value = b"ok"
            result = client.request("https://example.test/page")
        self.assertEqual((result.status, result.url, result.body), (200, "https://example.test/final", b"ok"))
        self.assertEqual(client.requests, 1)


if __name__ == "__main__":
    unittest.main()
