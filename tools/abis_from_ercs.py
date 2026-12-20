"""Rebuild the shipped ABIs from the Solidity in the ERC documents themselves.

The ABIs in ``src/registrylab/data/abis`` are not typed by hand: this script
reads the pinned ERC markdown files named in ``sources.json``, pulls every
``interface`` (or, for ERC-20, the method and event lines), and writes JSON
ABIs with the source and the interfaces each entry came from.

    python tools/abis_from_ercs.py            # fetch the pinned ERCs and rewrite the ABIs
    python tools/abis_from_ercs.py --check    # exit 1 if the shipped ABIs differ
    python tools/abis_from_ercs.py --cache DIR  # read ERC files from DIR/<repo>/<path> instead

Network is only needed without ``--cache``; the test suite never runs this.
``tests/test_abis.py`` checks the result offline instead: the ERC-165 interface
id of every interface, computed from its ABI, must equal the id the ERC states.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "registrylab" / "data"

# Which ERC file feeds which ABI, and which of its interfaces to keep.
PLAN: dict[str, tuple[str, tuple[str, ...]]] = {
    "erc20": ("erc-20", ()),
    "erc165": ("erc-165", ("ERC165",)),
    "erc721": ("erc-721", ("ERC721", "ERC721Metadata", "ERC721Enumerable")),
    "erc1155": ("erc-1155", ("ERC1155", "ERC1155Metadata_URI")),
}

_DECL = re.compile(r"\b(function|event)\s+(\w+)\s*\(([^)]*)\)([^;{]*)[;{]", re.S)
_INTERFACE = re.compile(r"interface\s+(\w+)(?:\s+is\s+[\w\s,]+)?\s*\{", re.S)
_ERC20_LINE = re.compile(r"^(function|event) .*\)(?: public)?(?: view)?(?: returns \(.*\))?$", re.M)


def _params(text: str, *, event: bool) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for raw in filter(None, (part.strip() for part in text.replace("\n", " ").split(","))):
        words = raw.split()
        kind = words[0]
        indexed = "indexed" in words[1:]
        rest = [w for w in words[1:] if w not in ("indexed", "calldata", "memory", "storage", "payable")]
        name = rest[-1] if rest else ""
        entry: dict[str, object] = {"name": name, "type": _canonical(kind)}
        if event:
            entry["indexed"] = indexed
        out.append(entry)
    return out


def _canonical(kind: str) -> str:
    if kind == "uint":
        return "uint256"
    if kind == "int":
        return "int256"
    if kind.startswith("uint[") or kind.startswith("uint "):
        return "uint256" + kind[4:]
    return kind


def _returns(tail: str) -> list[dict[str, object]]:
    match = re.search(r"returns\s*\(([^)]*)\)", tail)
    return _params(match.group(1), event=False) if match else []


def _entry(kind: str, name: str, params: str, tail: str, interface: str) -> dict[str, object]:
    if kind == "event":
        return {
            "type": "event",
            "name": name,
            "inputs": _params(params, event=True),
            "anonymous": False,
            "interface": interface,
        }
    words = tail.split()
    if "pure" in words:
        mutability = "pure"
    elif "view" in words:
        mutability = "view"
    elif "payable" in words:
        mutability = "payable"
    else:
        mutability = "nonpayable"
    return {
        "type": "function",
        "name": name,
        "inputs": _params(params, event=False),
        "outputs": _returns(tail),
        "stateMutability": mutability,
        "interface": interface,
    }


def _interfaces(markdown: str) -> dict[str, str]:
    """Body of every ``interface X { ... }`` in the document, by name (first wins)."""
    found: dict[str, str] = {}
    for match in _INTERFACE.finditer(markdown):
        depth, i = 1, match.end()
        while depth and i < len(markdown):
            depth += {"{": 1, "}": -1}.get(markdown[i], 0)
            i += 1
        found.setdefault(match.group(1), markdown[match.end() : i - 1])
    return found


def _code(markdown: str) -> str:
    """Only the Solidity code blocks: prose and JSON examples can hold a stray ``/*``."""
    return "\n".join(re.findall(r"```solidity\n(.*?)```", markdown, flags=re.S))


def _strip_comments(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"//[^\n]*", "", code)


_STATED_ID = re.compile(r"identifier for this interface is `?(0x[0-9a-f]{8})")
_INTERFACE_NAME = re.compile(r"^interface\s+(\w+)", re.M)


def stated_ids(markdown: str) -> dict[str, str]:
    """The ERC-165 ids the document itself states, by interface name.

    The statement sits in the comment right above an interface (ERC-721,
    ERC-1155) or in the prose right after it (ERC-165), so each id goes to the
    next interface within a few lines, else to the one just before it.
    """
    ids: dict[str, str] = {}
    for match in _STATED_ID.finditer(markdown):
        following = _INTERFACE_NAME.search(markdown, match.end(), match.end() + 600)
        if following is not None:
            ids.setdefault(following.group(1), match.group(1))
            continue
        preceding = list(_INTERFACE_NAME.finditer(markdown, 0, match.start()))
        if preceding:
            ids.setdefault(preceding[-1].group(1), match.group(1))
    return ids


def build(name: str, markdown: str, source: str) -> dict[str, object]:
    _, wanted = PLAN[name]
    entries: list[dict[str, object]] = []
    if not wanted:  # ERC-20 writes its methods as bare lines, not an interface
        for line in (m.group(0) for m in _ERC20_LINE.finditer(markdown)):
            decl = _DECL.search(line + ";")
            if decl:
                entries.append(_entry(decl.group(1), decl.group(2), decl.group(3), decl.group(4), "ERC20"))
    else:
        bodies = _interfaces(_strip_comments(_code(markdown)))
        for interface in wanted:
            if interface not in bodies:
                raise SystemExit(f"{source}: no interface {interface}")
            for decl in _DECL.finditer(bodies[interface]):
                entries.append(_entry(decl.group(1), decl.group(2), decl.group(3), decl.group(4), interface))
    seen: set[tuple[str, str]] = set()
    unique = []
    for entry in entries:
        inputs = entry["inputs"]
        assert isinstance(inputs, list)
        key = (str(entry["type"]), f"{entry['name']}({','.join(str(i['type']) for i in inputs)})")
        if key not in seen:
            seen.add(key)
            unique.append(entry)
    stated = stated_ids(markdown)
    interface_ids = {interface: stated[interface] for interface in wanted if interface in stated}
    return {"name": name, "source": source, "interface_ids": interface_ids, "abi": unique}


def _read(source: dict[str, str], cache: Path | None) -> str:
    if cache is not None:
        return (cache / source["repo"] / source["path"]).read_text(encoding="utf-8")
    with urllib.request.urlopen(source["raw"], timeout=30) as response:
        body: bytes = response.read()
    return body.decode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args(argv)
    sources = json.loads((DATA / "sources.json").read_text(encoding="utf-8"))
    stale = []
    for name, (sid, _) in PLAN.items():
        rendered = json.dumps(build(name, _read(sources[sid], args.cache), sid), indent=2) + "\n"
        path = DATA / "abis" / f"{name}.json"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != rendered:
                stale.append(path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(rendered, encoding="utf-8")
    if stale:
        print("stale:", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
