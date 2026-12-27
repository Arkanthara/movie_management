# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Production company of a film, asked to Wikidata from its IMDb ID (the IMDb datasets have no studios).

Wikidata links a film to its production companies (P272), sometimes only to its distributor (P750), and
TV films to the network that first aired them (P449), which is needed to tell a Disney Channel movie.
Answers are cached in studios_cache.json; local_studios.csv (imdb_id;studio) has priority.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from film_library import USER_AGENT
from film_library.core.files import read_json, write_json
from film_library.core.inventory import extract_imdb_id, read_csv
from film_library.core.rules import DISTRIBUTOR_SUFFIX

SPARQL_URL = "https://query.wikidata.org/sparql"
BATCH_SIZE = 50  # IMDb IDs per request
PAUSE_BETWEEN_BATCHES = 1.0  # seconds
MAX_TRIES = 3
MAX_STUDIOS = 3  # companies kept per film (networks: 2)
CACHE_NAME = "studios_cache.json"
LOCAL_NAME = "local_studios.csv"


class NetworkUnavailable(Exception):
    """Wikidata cannot be reached."""


def build_query(ids: list[str]) -> str:
    values = " ".join(f'"{imdb_id}"' for imdb_id in ids)
    return f"""
SELECT ?imdb ?role ?companyLabel WHERE {{
  VALUES ?imdb {{ {values} }}
  ?film wdt:P345 ?imdb .
  {{ ?film wdt:P272 ?company . BIND("prod" AS ?role) }}
  UNION
  {{ ?film wdt:P750 ?company . BIND("dist" AS ?role) }}
  UNION
  {{ ?film wdt:P449 ?company . BIND("net" AS ?role) }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,fr". }}
}}"""


def _send(query: str) -> dict:
    data = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"}
    request = urllib.request.Request(SPARQL_URL, data=data, headers=headers)
    last_error = None
    for attempt in range(1, MAX_TRIES + 1):
        print(f"Wikidata: sending request (attempt {attempt}/{MAX_TRIES}, timeout 60 s)...", flush=True)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504):
                break  # permanent error: no point in retrying
        except (OSError, ValueError) as error:
            last_error = error
        if attempt < MAX_TRIES:
            print(f"Wikidata: request failed ({last_error}); retrying after {5 * attempt} s.", flush=True)
            time.sleep(5 * attempt)
    raise NetworkUnavailable(str(last_error))


def read_response(response: dict) -> dict[str, dict[str, list[str]]]:
    """{imdb_id: {"prod": [...], "dist": [...], "net": [...]}} from a Wikidata response."""
    result = {}
    for row in response.get("results", {}).get("bindings", []):
        name = row.get("companyLabel", {}).get("value", "").strip()
        if not name or (name[0] == "Q" and name[1:].isdigit()):  # no label: a raw Wikidata identifier
            continue
        roles = result.setdefault(row["imdb"]["value"], {"prod": [], "dist": [], "net": []})
        if name not in roles[row["role"]["value"]]:
            roles[row["role"]["value"]].append(name)
    return result


def choose_studio(found: dict[str, list[str]] | None) -> str:
    """Networks, then production companies if known, otherwise distributors (flagged as such)."""
    if not found:
        return ""
    networks = found.get("net", [])[:2]
    if found["prod"]:
        return ", ".join(networks + found["prod"][:MAX_STUDIOS])
    if found["dist"]:
        return ", ".join(networks + found["dist"][:MAX_STUDIOS]) + DISTRIBUTOR_SUFFIX
    return ", ".join(networks)


def load_local(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    columns, rows = read_csv(path)
    if "imdb_id" not in columns or "studio" not in columns:
        print(f"Warning: {path.name} ignored (expected columns: imdb_id;studio)", file=sys.stderr)
        return {}
    studios = {extract_imdb_id(row["imdb_id"]): row["studio"].strip() for row in rows}
    return {imdb_id: studio for imdb_id, studio in studios.items() if imdb_id and studio}


def find_studios(
    ids: set[str], cache_file: Path, local_file: Path, redo_empty: bool = False, refresh_all: bool = False
) -> dict[str, str]:
    """{imdb_id: studio} ("" if unknown) from the local file, then the cache, then Wikidata.

    redo_empty asks again for cached films without a studio, refresh_all for every film. IDs that could
    not be asked (Wikidata unreachable) are absent from the result and will be retried next time.
    """
    local = load_local(local_file)
    cache = {key: str(value) for key, value in read_json(cache_file, {}).items()}
    result = {i: local[i] for i in ids if i in local}
    to_ask = sorted(i for i in ids - result.keys() if i not in cache or (redo_empty and not cache[i]) or refresh_all)
    result.update({i: cache[i] for i in ids - result.keys() - set(to_ask) if i in cache})

    if to_ask:
        print(f"Studios: {len(to_ask)} film(s) to ask Wikidata...")
    for start in range(0, len(to_ask), BATCH_SIZE):
        batch = to_ask[start : start + BATCH_SIZE]
        if start:
            time.sleep(PAUSE_BETWEEN_BATCHES)
        try:
            found = read_response(_send(build_query(batch)))
        except NetworkUnavailable as error:
            print(
                f"Warning: Wikidata unreachable ({error}). Studios not retrieved for {len(to_ask) - start} film(s); "
                "try again later.",
                file=sys.stderr,
            )
            break
        for imdb_id in batch:
            cache[imdb_id] = result[imdb_id] = choose_studio(found.get(imdb_id))
        write_json(cache_file, cache, indent=0, sort_keys=True)  # after every batch: nothing is lost
        print(f"Studios: {start + len(batch)}/{len(to_ask)}")
    return result
