"""Fetch every cited source and check that each quote is really in it.

Each git source is pinned to a commit, so this is a reproducible check: the
same commit gives the same file, and every ``quote`` in the data must appear
in that file verbatim. Web pages (Circle's and Tether's address lists) are not
pinned; for those the quote (an address) must appear in the page as served
today, ignoring case, and a failure there means the page changed, not that the
registry is wrong. Read the report before deciding which.

    python tools/verify_sources.py              # fetch and check everything
    python tools/verify_sources.py --git-only   # skip the unpinned web pages
    python tools/verify_sources.py --cache DIR  # read git files from DIR/<repo>/<path>

Needs the network (raw.githubusercontent.com and the two web hosts). The test
suite never runs it; the scheduled ``verify-sources`` workflow does.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "registrylab" / "data"
USER_AGENT = "registry-lab-verify/1 (+https://github.com/simomistralii/registry-lab)"


def citations() -> dict[str, list[tuple[str, str]]]:
    """source id -> [(where the citation is, quote)] across chains and tokens."""
    found: dict[str, list[tuple[str, str]]] = defaultdict(list)

    def walk(where: str, provenance: dict[str, Any]) -> None:
        for fact, cites in provenance.items():
            for cite in cites:
                found[cite["source"]].append((f"{where} {fact}", cite["quote"]))

    for path in sorted((DATA / "chains").glob("*.json")):
        walk(path.stem, json.loads(path.read_text(encoding="utf-8")).get("provenance", {}))
    for path in sorted((DATA / "tokens").glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        for token in body["tokens"]:
            walk(f"{body['chain']} {token['symbol']}", token.get("provenance", {}))
    return found


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        body: bytes = response.read()
    return body.decode("utf-8", errors="replace")


def page_text(raw: str) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--git-only", action="store_true")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args(argv)
    sources = json.loads((DATA / "sources.json").read_text(encoding="utf-8"))
    cites = citations()
    failures = 0
    unused = sorted(set(sources) - set(cites) - {"erc-20", "erc-165", "erc-721", "erc-1155"})
    for sid in sorted(cites):
        source = sources.get(sid)
        if source is None:
            print(f"FAIL {sid}: cited but not in sources.json")
            failures += 1
            continue
        if source["kind"] == "web" and args.git_only:
            print(f"skip {sid} (web page, not pinned)")
            continue
        try:
            if source["kind"] == "git" and args.cache is not None:
                text = (args.cache / source["repo"] / source["path"]).read_text(encoding="utf-8")
            else:
                text = fetch(source["raw"] if source["kind"] == "git" else source["url"])
        except Exception as exc:  # report every source, do not stop at the first
            print(f"FAIL {sid}: could not read {source['url']}: {exc}")
            failures += len(cites[sid])
            continue
        haystack = text if source["kind"] == "git" else page_text(text).lower()
        missing = [
            (where, quote)
            for where, quote in cites[sid]
            if (quote if source["kind"] == "git" else quote.lower()) not in haystack
        ]
        status = "ok  " if not missing else "FAIL"
        print(f"{status} {sid}: {len(cites[sid]) - len(missing)}/{len(cites[sid])} quotes found")
        for where, quote in missing:
            print(f"     missing for {where}: {quote}")
        failures += len(missing)
    for sid in unused:
        print(f"note {sid}: listed in sources.json but not cited by any chain or token")
    print(f"{'all quotes found' if not failures else f'{failures} quote(s) not found'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
