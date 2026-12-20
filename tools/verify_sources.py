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
    python tools/verify_sources.py --live       # also repeat the live node readings the data cites

A ``live`` source is a reading taken from a public node by ``tools/live_check.py``.
Its quotes have one of two shapes, and ``--live`` asks the node again:

    <endpoint> eth_getBlockByNumber 0x0 hash = <hash>
    <endpoint> eth_call <token address> decimals() = <n>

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


_LIVE_BLOCK = re.compile(r"^(https://\S+) eth_getBlockByNumber (0x[0-9a-f]+) hash = (0x[0-9a-f]{64})$")
_LIVE_DECIMALS = re.compile(r"^(https://\S+) eth_call (0x[0-9a-fA-F]{40}) decimals\(\) = (\d+)$")


def live_quote_holds(quote: str, call: Any) -> bool:
    """Ask the node in *quote* the same question again; ``call(url, method, params)`` does the asking."""
    block = _LIVE_BLOCK.fullmatch(quote)
    if block:
        url, number, expected = block.groups()
        result = call(url, "eth_getBlockByNumber", [number, False])
        return isinstance(result, dict) and str(result.get("hash", "")).lower() == expected
    decimals = _LIVE_DECIMALS.fullmatch(quote)
    if decimals:
        url, address, expected = decimals.groups()
        data = "0x313ce567"  # decimals()
        result = call(url, "eth_call", [{"to": address, "data": data}, "latest"])
        return isinstance(result, str) and result.startswith("0x") and int(result, 16) == int(expected)
    raise ValueError(f"not a live-check quote: {quote!r}")


def page_text(raw: str) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--git-only", action="store_true")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--live", action="store_true", help="repeat the cited live node readings")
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
        if source["kind"] == "live":
            if not args.live:
                print(f"skip {sid} (node readings; use --live)")
                continue
            from live_check import rpc

            bad = []
            for where, quote in cites[sid]:
                try:
                    if not live_quote_holds(quote, lambda url, method, params: rpc(url, method, params, 30)):
                        bad.append((where, quote, "the node now answers differently"))
                except Exception as exc:  # a node that is down is reported, not fatal on its own
                    bad.append((where, quote, f"unreachable: {exc}"[:160]))
            wrong = [b for b in bad if not b[2].startswith("unreachable")]
            print(
                f"{'ok  ' if not wrong else 'FAIL'} {sid}: {len(cites[sid]) - len(bad)}/{len(cites[sid])} readings "
                "repeated"
            )
            for where, quote, why in bad:
                print(f"     {why} for {where}: {quote}")
            failures += len(wrong)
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
