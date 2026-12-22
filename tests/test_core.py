"""Regression tests for the file, naming, matching, and classification rules."""

import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "film_library"))

from classification import Rules, make_plan, merge_defaults
from common import build_name, clean_name, find_duplicates, normalize, read_csv, write_csv
from classification import sync_classics
from build_inventory import classify_languages, list_films
from filename_parser import parse_filename
from imdb_data import FILM_TYPES, Index, search_film
from studios import choose_studio
from tv_lists import extract_movies
from http_polite import PoliteClient
from undo_history import read_operations


class CommonTests(unittest.TestCase):
    def test_normalize_is_accent_and_punctuation_insensitive(self):
        self.assertEqual(normalize("Coeur volé & l'été!"), "coeur vole and l ete")

    def test_clean_name_removes_path_and_platform_forbidden_characters(self):
        self.assertEqual(clean_name('A/B: C? [D] - E.'), "A B C D E")

    def test_build_name_uses_audio_order_and_deduplicates_titles(self):
        film = {
            "title_fr": "Le Film", "title_en": "The Film", "year": "2001",
            "audio_languages": "English", "subtitles": "French, German",
        }
        self.assertEqual(build_name(film, ".mkv"), "The Film - Le Film (2001) [en] [SUB fr+de].mkv")
        self.assertEqual(build_name(film, ".mp4", ["Same", "Same"], include_year=False), "Same [en] [SUB fr+de].mp4")

    def test_csv_round_trip_preserves_unicode_and_delimiters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "films.csv"
            write_csv(path, ["name", "title_fr"], [{"name": "film;one.mkv", "title_fr": "Été"}])
            self.assertEqual(read_csv(path), (["name", "title_fr"], [{"name": "film;one.mkv", "title_fr": "Été"}]))

    def test_duplicates_need_reliable_matching_ids(self):
        films = [
            {"name": f"copy-{i}.mkv", "imdb_id": "tt1234567", "imdb_status": status, "full_path": f"/films/copy-{i}.mkv"}
            for i, status in enumerate(("verified", "automatic", "to check"))
        ]
        groups = find_duplicates(films)
        self.assertEqual([film["name"] for film in groups[("tt1234567", "")]], ["copy-0.mkv", "copy-1.mkv"])


class InventoryTests(unittest.TestCase):
    def test_language_codes_are_grouped_and_unknowns_retained(self):
        self.assertEqual(classify_languages(["eng", "fra", "und", "jpn"]), ("French, English", "jpn, undetermined"))

    def test_video_scan_skips_recycle_bins_and_non_video_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.mkv").touch()
            (root / "notes.txt").touch()
            (root / "$RECYCLE.BIN").mkdir()
            (root / "$RECYCLE.BIN" / "deleted.mp4").touch()
            paths, skipped = list_films(root)
            self.assertEqual([path.name for path in paths], ["a.mkv"])
            self.assertEqual(skipped, 1)


class ImdbSearchTests(unittest.TestCase):
    def test_search_uses_type_year_and_vote_count(self):
        index = Index(
            infos={"tt1000001": ("Example", 2000, "movie", "Drama"), "tt1000002": ("Example", 2010, "tvMovie", "Comedy")},
            titles={"example": {"tt1000001", "tt1000002"}},
            votes={"tt1000001": 100, "tt1000002": 500}, ratings={}, candidates=set(),
        )
        result = search_film(["Example"], (2010,), index, FILM_TYPES)
        self.assertEqual(result.imdb_id, "tt1000002")
        self.assertTrue(result.sure)


class MetadataTests(unittest.TestCase):
    def test_classic_tag_tracks_both_thresholds(self):
        rows = [{"name": "classic.mkv", "full_path": "/classic.mkv", "genres": "Drama", "votes": "1200", "rating": "8.0"}]
        self.assertEqual(sync_classics(rows, 1000, 7.5), 1)
        self.assertEqual(rows[0]["genres"], "Drama, Classic")
        self.assertEqual(sync_classics(rows, 2000, 7.5), 1)
        self.assertEqual(rows[0]["genres"], "Drama")

    def test_studio_prefers_network_and_production_over_distributor(self):
        self.assertEqual(
            choose_studio({"net": ["Hallmark Channel"], "prod": ["Example Films"], "dist": ["Example Distribution"]}),
            "Hallmark Channel, Example Films",
        )

    def test_wikipedia_table_extracts_movie_title_and_year(self):
        html = "<table><tr><th>Title</th><th>Release date</th></tr><tr><td>Snowy Night</td><td>November 1, 2020</td></tr></table>"
        movies, series = extract_movies(html, "Example page")
        self.assertEqual((movies[0]["title"], movies[0]["year"], movies[0]["source_page"]), ("Snowy Night", "2020", "Example page"))
        self.assertEqual(series, [])

    def test_http_client_reads_response_and_counts_request(self):
        client = PoliteClient(min_delay=0, jitter=0, sleep=lambda _: None, clock=lambda: 10)
        with patch("http_polite.urllib.request.urlopen") as open_url:
            response = open_url.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = "https://example.test/final"
            response.read.return_value = b"ok"
            result = client.request("https://example.test/page")
        self.assertEqual((result.status, result.url, result.body), (200, "https://example.test/final", b"ok"))
        self.assertEqual(client.requests, 1)


class FilenameParserTests(unittest.TestCase):
    def test_extracts_year_and_discards_release_details(self):
        parsed = parse_filename("Le Parrain.1972.1080p.BluRay.x264.mkv")
        self.assertEqual(parsed.titles, ["Le Parrain"])
        self.assertEqual(parsed.years, (1972,))

    def test_extracts_alternative_title_and_episode(self):
        parsed = parse_filename("Coeur vole (Steal Your Heart) - S01 E04 - Le choix _ TF1+.mp4")
        self.assertEqual(parsed.titles, ["Coeur vole", "Steal Your Heart"])
        self.assertEqual(parsed.episode, "S01E04")

    def test_year_only_title_is_not_removed(self):
        parsed = parse_filename("1917.mkv")
        self.assertEqual(parsed.titles, ["1917"])
        self.assertEqual(parsed.years, ())


class ClassificationTests(unittest.TestCase):
    def test_plan_moves_verified_film_to_matching_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "film.mkv"
            source.touch()
            film = {"name": source.name, "full_path": str(source), "imdb_status": "verified", "genres": "Action, Adventure", "studio": "", "imdb_id": "tt1234567"}
            config = merge_defaults({"by_studio": False, "by_genre": True})
            plan = make_plan([film], Rules(config), root)
            self.assertEqual(len(plan.moves), 1)
            self.assertEqual(plan.moves[0].new, root / "Movies" / "Action-Adventure" / source.name)
            self.assertEqual(film["classification_folder"], "Movies/Action-Adventure")

    def test_unverified_film_is_left_for_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "film.mkv"
            source.touch()
            film = {"name": source.name, "full_path": str(source), "imdb_status": "to check", "genres": "Drama", "studio": "", "imdb_id": "tt1234567"}
            plan = make_plan([film], Rules(merge_defaults({"by_genre": True})), root)
            self.assertEqual(plan.moves, [])
            self.assertEqual(plan.counters["waiting"], 1)


class CommandLineTests(unittest.TestCase):
    def test_every_documented_cli_has_working_help(self):
        folder = Path(__file__).resolve().parents[1] / "film_library"
        scripts = ("build_inventory.py", "find_imdb_ids.py", "rename_films.py", "manage_duplicates.py", "classify.py", "undo_history.py", "download_imdb.py", "tv_lists.py", "tv_lookup.py")
        for script in scripts:
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, str(folder / script), "--help"], capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout.lower())

    def test_rename_history_is_read_in_reverse_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "rename_history_test.csv"
            write_csv(history, ["old_path", "new_path"], [
                {"old_path": "/library/one.mkv", "new_path": "/library/One.mkv"},
                {"old_path": "/library/two.mkv", "new_path": "/library/Two.mkv"},
            ])
            kind, operations, warnings = read_operations(history)
            self.assertEqual(kind, "rename")
            self.assertEqual(operations[0], (Path("/library/Two.mkv"), Path("/library/two.mkv")))
            self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
