"""Production company of a film (Disney, DreamWorks, Reel One...), found from its IMDb ID.

The IMDb datasets do NOT contain studios. They are asked to Wikidata (the database behind Wikipedia):
each film is linked there to its IMDb ID (property P345) and to its production company or companies
(P272), sometimes only to its distributor (P750), and, for TV films, to the network that first aired it
(P449, "original broadcaster": Hallmark Channel, Disney Channel...). The network is added to the studios
because a production company alone does not tell that a film is a Disney Channel Original Movie.

To avoid asking the Internet every time:
    - every answer is kept in a local cache (studios_cache.json): a film already searched is never
      asked again (even when Wikidata does not know it);
    - an optional file local_studios.csv (columns imdb_id;studio) lets you enter or fix a studio by
      hand. It has priority over Wikidata and works offline.

Not meant to be run: used by find_imdb_ids.py.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from common import extract_imdb_id, read_csv

SPARQL_URL = "https://query.wikidata.org/sparql"
USER_AGENT = "film-library-tools/1.0 (personal use; Python script)"  # Wikidata requires an identifying User-Agent
BATCH_SIZE = 50          # IMDb IDs asked in one request
PAUSE_BETWEEN_BATCHES = 1.0  # seconds, out of politeness towards Wikidata
MAX_TRIES = 3
MAX_STUDIOS = 3          # a film co-produced by more than 3 companies: keep the first 3 (networks: first 2)
DISTRIBUTOR_SUFFIX = " (distrib.)"  # added when Wikidata only gives the distributor

CACHE_NAME = "studios_cache.json"
LOCAL_NAME = "local_studios.csv"


class NetworkUnavailable(Exception):
    """Wikidata cannot be reached (no Internet, site down, access blocked...)."""


def build_query(ids: list[str]) -> str:
    values = " ".join(f'"{i}"' for i in ids)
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
    request = urllib.request.Request(SPARQL_URL, data=data, headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"})
    last_error = None
    for attempt in range(1, MAX_TRIES + 1):
        print(f"Wikidata: sending request (attempt {attempt}/{MAX_TRIES}, timeout 60 s)...", flush=True)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504):
                break  # permanent error (400, 403...): no point in retrying
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            last_error = error
        if attempt < MAX_TRIES:
            print(f"Wikidata: request failed ({last_error}); retrying after {5 * attempt} s.", flush=True)
            time.sleep(5 * attempt)
    raise NetworkUnavailable(str(last_error))


def _is_wikidata_id(text: str) -> bool:
    """Without a label, Wikidata returns the raw identifier (Q12345): useless as a name."""
    return len(text) > 1 and text[0] == "Q" and text[1:].isdigit()


def read_response(response: dict) -> dict[str, dict[str, list[str]]]:
    """{imdb_id: {"prod": [companies], "dist": [distributors], "net": [networks]}} from a Wikidata response."""
    result: dict[str, dict[str, list[str]]] = {}
    for row in response.get("results", {}).get("bindings", []):
        name = row.get("companyLabel", {}).get("value", "").strip()
        if not name or _is_wikidata_id(name):
            continue
        names = result.setdefault(row["imdb"]["value"], {"prod": [], "dist": [], "net": []})[row["role"]["value"]]
        if name not in names:
            names.append(name)
    return result


def choose_studio(found: dict[str, list[str]] | None) -> str:
    """Networks, then production companies if Wikidata knows some, otherwise distributors (flagged as such)."""
    if not found:
        return ""
    networks = found.get("net", [])[:2]
    if found["prod"]:
        return ", ".join(networks + found["prod"][:MAX_STUDIOS])
    if found["dist"]:
        return ", ".join(networks + found["dist"][:MAX_STUDIOS]) + DISTRIBUTOR_SUFFIX
    return ", ".join(networks)


def load_cache(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(path: Path, cache: dict[str, str]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def load_local(path: Path) -> dict[str, str]:
    """Read local_studios.csv (imdb_id;studio). Missing or unreadable file: no local studio."""
    if not path.is_file():
        return {}
    columns, rows = read_csv(path)
    if "imdb_id" not in columns or "studio" not in columns:
        print(f"Warning: {path.name} ignored (expected columns: imdb_id;studio)", file=sys.stderr)
        return {}
    return {extract_imdb_id(r["imdb_id"]): r["studio"].strip() for r in rows if extract_imdb_id(r["imdb_id"]) and r["studio"].strip()}


def find_studios(ids: set[str], cache_file: Path, local_file: Path, redo_empty: bool = False, refresh_all: bool = False) -> dict[str, str]:
    """{imdb_id: studio} for the requested IDs ("" if unknown). Order: local file, cache, Wikidata.

    redo_empty=True asks Wikidata again for the films of the cache for which nothing was found;
    refresh_all=True asks again for every film (e.g. to get the networks added in a later version).
    If Wikidata cannot be reached, the remaining IDs are simply absent from the result (and not
    cached: they will be retried on the next run).
    """
    local = load_local(local_file)
    cache = load_cache(cache_file)
    result = {i: local[i] for i in ids if i in local}
    to_ask = sorted(i for i in ids if i not in result and (i not in cache or (redo_empty and not cache[i]) or refresh_all))
    for i in ids:
        if i not in result and i in cache and i not in to_ask:
            result[i] = cache[i]

    if to_ask:
        print(f"Studios: {len(to_ask)} film(s) to ask Wikidata...")
    batches = (len(to_ask) + BATCH_SIZE - 1) // BATCH_SIZE
    for number in range(batches):
        batch = to_ask[number * BATCH_SIZE:(number + 1) * BATCH_SIZE]
        try:
            found = read_response(_send(build_query(batch)))
        except NetworkUnavailable as error:
            print(f"Warning: Wikidata unreachable ({error}). Studios not retrieved for {len(to_ask) - number * BATCH_SIZE} film(s); try again later.", file=sys.stderr)
            break
        for imdb_id in batch:
            cache[imdb_id] = result[imdb_id] = choose_studio(found.get(imdb_id))
        save_cache(cache_file, cache)  # saved after every batch: nothing is lost if interrupted
        print(f"Studios: {min((number + 1) * BATCH_SIZE, len(to_ask))}/{len(to_ask)}")
        if number + 1 < batches:
            time.sleep(PAUSE_BETWEEN_BATCHES)
    return result
