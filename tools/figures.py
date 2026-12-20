"""Draw the README's figures and generated sections from the registry itself.

Nothing in these pictures is typed by hand: every key, CAIP-2 id, chain ID,
genesis prefix, source and count is read from ``registrylab.load()``, and
every Bitcoin genesis shown as "re-derived" is hashed again here before it is
drawn.

    python tools/figures.py           # rewrite docs/assets/*.svg and the README sections
    python tools/figures.py --check   # exit 1 if anything committed is stale

``tests/test_figures.py`` runs the check, so adding a chain, a token or a
source fails the suite until the pictures and tables are regenerated.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter
from html import escape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from registrylab import Chain, Registry, load  # noqa: E402
from registrylab.encoding import bitcoin_header_hash  # noqa: E402

ASSETS = ROOT / "docs" / "assets"
README = ROOT / "README.md"

SURFACE = "#0b1020"
PANEL = "#111a30"
INK = "#e8eefc"
INK_2 = "#8d9bbd"
GRID = "#1d2742"
CYAN = "#2ee6d6"
BLUE = "#4c8dff"
VIOLET = "#9b6bff"
AMBER = "#ffb547"
GREEN = "#3ddc97"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
FAMILY_COLOR = {"bitcoin": AMBER, "evm": BLUE, "solana": VIOLET}
FAMILY_TITLE = {"bitcoin": "Bitcoin family", "evm": "EVM", "solana": "Solana"}


def _text(x: float, y: float, body: str, *, size: float = 14, fill: str = INK, **attrs: Any) -> str:
    extra = "".join(f' {key.replace("_", "-")}="{value}"' for key, value in attrs.items())
    return f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" fill="{fill}"{extra}>{escape(body)}</text>'


def _open(width: int, height: int, label: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}">',
        f"<title>{escape(label)}</title>",
    ]


REDUCED = "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"


def identity(chain: Chain) -> str:
    if chain.chain_id is not None:
        return f"chain ID {chain.chain_id}"
    assert chain.genesis_hash is not None
    return f"genesis {chain.genesis_hash[:10]}…"


def rederived(reg: Registry) -> list[Chain]:
    """Bitcoin-family chains whose genesis this script hashes again from the header."""
    out = []
    for chain in reg.chains(family="bitcoin"):
        assert chain.bitcoin is not None
        header = chain.bitcoin.genesis_header
        computed = bitcoin_header_hash(
            version=header.version,
            prev_hash=header.prev_hash,
            merkle_root=header.merkle_root,
            time=header.time,
            bits=header.bits,
            nonce=header.nonce,
        )
        if computed != chain.genesis_hash:
            raise SystemExit(f"{chain.key}: genesis header does not hash to the recorded genesis")
        out.append(chain)
    return out


def stats(reg: Registry) -> dict[str, int]:
    citations = sum(len(c) for chain in reg.chains() for c in chain.provenance.values())
    tokens = [t for chain in reg.chains() for t in reg.tokens(chain.key)]
    citations += sum(len(c) for token in tokens for c in token.provenance.values())
    unverified = sum(len(chain.unverified) for chain in reg.chains())
    unverified += sum(len(token.unverified) for token in tokens)
    return {
        "chains": len(reg),
        "mainnets": len(reg.chains(network="mainnet")),
        "tokens": len(tokens),
        "abis": len(reg.abi_names()),
        "sources": len(reg.sources()),
        "pinned": sum(1 for s in reg.sources() if s.kind == "git"),
        "citations": citations,
        "unverified": unverified,
        "rederived": len(rederived(reg)),
    }


# ---------------------------------------------------------------------- banner


def banner(reg: Registry) -> str:
    """A ring of every chain around the registry; facts flow in from sources and verify."""
    width, height = 1200, 340
    s = stats(reg)
    parts = _open(width, height, f"registry-lab: {s['chains']} chains, every fact cited")
    parts.append(
        "<style>"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        "@keyframes pulse{0%,100%{opacity:.25}50%{opacity:1}}"
        "@keyframes flow{to{stroke-dashoffset:-40}}"
        "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}"
        ".ring{transform-origin:900px 170px;animation:spin 90s linear infinite}"
        ".node{animation:pulse 4s ease-in-out infinite}"
        ".flow{stroke-dasharray:4 6;animation:flow 1.6s linear infinite}"
        ".cursor{animation:blink 1.1s steps(1) infinite}"
        f"{REDUCED}</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" rx="18" fill="{SURFACE}"/>')
    for x in range(0, width, 40):
        parts.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{height}" stroke="{GRID}" stroke-width="1" opacity=".5"/>')
    for y in range(0, height, 40):
        parts.append(f'<line x1="0" y1="{y}" x2="{width}" y2="{y}" stroke="{GRID}" stroke-width="1" opacity=".5"/>')

    parts.append(_text(56, 92, "registry-lab", size=50, fill=INK, font_family=SANS, font_weight="700"))
    parts.append(f'<rect class="cursor" x="372" y="56" width="18" height="40" fill="{CYAN}"/>')
    parts.append(
        _text(
            58, 132, "one registry of chains · every fact cites a pinned source", size=18, fill=INK_2, font_family=SANS
        )
    )
    stat_items = [
        (str(s["chains"]), "chains"),
        (str(s["citations"]), "citations"),
        (str(s["sources"]), "sources"),
        (str(s["rederived"]), "genesis re-hashed"),
    ]
    for i, (value, label) in enumerate(stat_items):
        x = 58 + i * 150
        parts.append(f'<rect x="{x}" y="166" width="136" height="78" rx="12" fill="{PANEL}" stroke="{GRID}"/>')
        parts.append(_text(x + 16, 208, value, size=32, fill=CYAN, font_family=MONO, font_weight="700"))
        parts.append(_text(x + 16, 232, label, size=13, fill=INK_2, font_family=SANS))
    parts.append(
        _text(
            58,
            292,
            "offline · stdlib only · CAIP-2 · EIP-155 · SLIP-44 · ERC ABIs",
            size=14,
            fill=INK_2,
            font_family=MONO,
        )
    )

    chains = reg.chains()
    cx, cy, radius = 900, 170, 128
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{GRID}" stroke-width="2"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="46" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>')
    parts.append(_text(cx, cy - 4, "registry", size=13, fill=INK, font_family=MONO, text_anchor="middle"))
    parts.append(
        _text(cx, cy + 14, f"{len(chains)} chains", size=11, fill=INK_2, font_family=MONO, text_anchor="middle")
    )
    parts.append('<g class="ring">')
    for i, chain in enumerate(chains):
        angle = 2 * math.pi * i / len(chains) - math.pi / 2
        px, py = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
        color = FAMILY_COLOR[chain.family]
        delay = f"{(i * 0.37) % 4:.2f}"
        parts.append(
            f'<line class="flow" x1="{px:.1f}" y1="{py:.1f}" x2="{cx}" y2="{cy}" stroke="{color}" '
            f'stroke-width="1" opacity=".45"/>'
        )
        r = 8 if chain.is_mainnet else 5
        parts.append(
            f'<circle class="node" style="animation-delay:{delay}s" cx="{px:.1f}" cy="{py:.1f}" r="{r}" '
            f'fill="{color}"><title>{escape(chain.name)}: {escape(chain.caip2)}</title></circle>'
        )
    parts.append("</g>")
    for i, family in enumerate(("bitcoin", "evm", "solana")):
        count = len(reg.chains(family=family))
        x = 1072
        y = 40 + i * 22
        parts.append(f'<circle cx="{x}" cy="{y - 4}" r="5" fill="{FAMILY_COLOR[family]}"/>')
        parts.append(_text(x + 12, y, f"{FAMILY_TITLE[family]} {count}", size=12, fill=INK_2, font_family=SANS))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------- chains map


def chain_map(reg: Registry) -> str:
    families = ("bitcoin", "evm", "solana")
    columns = {family: reg.chains(family=family) for family in families}
    col_width, row_height, top = 392, 34, 96
    height = top + max(len(v) for v in columns.values()) * row_height + 40
    width = 24 + col_width * 3
    parts = _open(width, height, "Every chain in registry-lab, by family, with the id that identifies it")
    parts.append(
        "<style>@keyframes scan{0%{transform:translateY(0)}100%{transform:translateY("
        f"{height - top}px)}}"
        ".scan{animation:scan 6s linear infinite}"
        "@keyframes glow{0%,100%{opacity:.35}50%{opacity:1}}.dot{animation:glow 3s ease-in-out infinite}"
        f"{REDUCED}</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" rx="16" fill="{SURFACE}"/>')
    for c, family in enumerate(families):
        x0 = 12 + c * col_width
        color = FAMILY_COLOR[family]
        parts.append(
            f'<rect x="{x0}" y="16" width="{col_width - 12}" height="{height - 32}" rx="12" '
            f'fill="{PANEL}" stroke="{GRID}"/>'
        )
        parts.append(_text(x0 + 18, 48, FAMILY_TITLE[family], size=18, fill=color, font_family=SANS, font_weight="700"))
        rule = {"bitcoin": "bip122: + genesis[:32]", "evm": "eip155: + chain ID", "solana": "solana: + genesis[:32]"}[
            family
        ]
        parts.append(_text(x0 + 18, 72, f"CAIP-2 = {rule}", size=12, fill=INK_2, font_family=MONO))
        parts.append(
            f'<rect class="scan" x="{x0 + 4}" y="{top - 10}" width="{col_width - 20}" height="2" '
            f'fill="{color}" opacity=".35"/>'
        )
        for r, chain in enumerate(columns[family]):
            y = top + r * row_height + 16
            parts.append(
                f'<circle class="dot" style="animation-delay:{r * 0.2:.1f}s" cx="{x0 + 24}" cy="{y - 5}" '
                f'r="{5 if chain.is_mainnet else 3.5}" fill="{color}"/>'
            )
            weight = "700" if chain.is_mainnet else "400"
            parts.append(_text(x0 + 38, y, chain.key, size=13, fill=INK, font_family=MONO, font_weight=weight))
            parts.append(
                _text(x0 + col_width - 30, y, identity(chain), size=12, fill=INK_2, font_family=MONO, text_anchor="end")
            )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------- provenance


def provenance(reg: Registry) -> str:
    """Sources on the left, the checks in the middle, the registry on the right."""
    sources = reg.sources()
    counts: Counter[str] = Counter()
    for chain in reg.chains():
        for cites in chain.provenance.values():
            counts.update(c.source for c in cites)
        for token in reg.tokens(chain.key):
            for cites in token.provenance.values():
                counts.update(c.source for c in cites)
    owners: Counter[str] = Counter()
    for source in sources:
        owners[source.repo.split("/")[0] if source.kind == "git" else source.url.split("/")[2]] += counts[source.id]
    top = owners.most_common(12)
    width, height = 1200, 120 + len(top) * 30
    s = stats(reg)
    parts = _open(width, height, "Where the facts come from and what checks them")
    parts.append(
        "<style>@keyframes flow{to{stroke-dashoffset:-30}}.flow{stroke-dasharray:3 7;"
        f"animation:flow 1.2s linear infinite}}{REDUCED}</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" rx="16" fill="{SURFACE}"/>')
    parts.append(_text(32, 44, "pinned sources", size=16, fill=INK_2, font_family=SANS))
    parts.append(_text(600, 44, "checks", size=16, fill=INK_2, font_family=SANS, text_anchor="middle"))
    parts.append(_text(1168, 44, "registry", size=16, fill=INK_2, font_family=SANS, text_anchor="end"))
    biggest = max(n for _, n in top)
    for i, (owner, n) in enumerate(top):
        y = 80 + i * 30
        bar = 160 * n / biggest
        parts.append(f'<rect x="32" y="{y - 14}" width="{bar:.1f}" height="18" rx="4" fill="{BLUE}" opacity=".35"/>')
        parts.append(_text(40, y, owner, size=13, fill=INK, font_family=MONO))
        parts.append(_text(330, y, f"{n} quotes", size=12, fill=INK_2, font_family=MONO, text_anchor="end"))
        parts.append(
            f'<path class="flow" d="M340 {y - 5} C 420 {y - 5}, 420 {height / 2}, 480 {height / 2}" '
            f'fill="none" stroke="{CYAN}" stroke-width="1.2" opacity=".6"/>'
        )
    checks = [
        "quote found at pinned commit",
        "genesis = sha256d(header)",
        "CAIP-2 derived, not typed",
        "EIP-55 checksum on every address",
        "ERC-165 ids from the ABI",
        "uncited facts listed as unverified",
    ]
    box_top = height / 2 - len(checks) * 13 - 10
    parts.append(
        f'<rect x="480" y="{box_top:.0f}" width="240" height="{len(checks) * 26 + 20}" rx="12" '
        f'fill="{PANEL}" stroke="{CYAN}"/>'
    )
    for i, check in enumerate(checks):
        cy_ = box_top + 30 + i * 26
        parts.append(_text(498, cy_, "✓", size=14, fill=GREEN, font_family=MONO))
        parts.append(_text(518, cy_, check, size=12, fill=INK, font_family=MONO))
    parts.append(f'<path class="flow" d="M720 {height / 2} L 900 {height / 2}" stroke="{CYAN}" stroke-width="2"/>')
    summary = [
        (f"{s['chains']} chains", f"{s['mainnets']} mainnets"),
        (f"{s['tokens']} tokens", "USDC, USDT"),
        (f"{s['abis']} ABIs", "ERC-20/165/721/1155"),
        (f"{s['citations']} citations", f"{s['pinned']} pinned files"),
        (f"{s['unverified']} unverified", "said out loud"),
    ]
    for i, (big, small) in enumerate(summary):
        sy = height / 2 - 80 + i * 36
        parts.append(_text(1168, sy, big, size=16, fill=INK, font_family=MONO, text_anchor="end", font_weight="700"))
        parts.append(_text(1168, sy + 15, small, size=11, fill=INK_2, font_family=SANS, text_anchor="end"))
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------- README sections


def chains_table(reg: Registry) -> str:
    rows = ["| Chain | Key | CAIP-2 | Identified by | Native | Public RPC |", "| --- | --- | --- | --- | --- | --- |"]
    for chain in reg.chains():
        public = len(chain.rpc_urls("public"))
        flag = " ¹" if chain.unverified else ""
        rows.append(
            f"| {chain.name}{flag} | `{chain.key}` | `{chain.caip2}` | {identity(chain)} | "
            f"{chain.native.symbol} | {public if public else 'own node'} |"
        )
    return "\n".join(rows)


def unverified_list(reg: Registry) -> str:
    lines = []
    for chain in reg.chains():
        for item in chain.unverified:
            lines.append(f"- **{chain.key}** `{item.field}`: {item.why}.")
        for token in reg.tokens(chain.key):
            for item in token.unverified:
                lines.append(f"- **{chain.key} {token.symbol}** `{item.field}`: {item.why}.")
    return "\n".join(lines)


def sources_table(reg: Registry) -> str:
    counts: Counter[str] = Counter()
    for chain in reg.chains():
        for cites in chain.provenance.values():
            counts.update(c.source for c in cites)
        for token in reg.tokens(chain.key):
            for cites in token.provenance.values():
                counts.update(c.source for c in cites)
    rows = ["| Source | Pinned at | Quotes |", "| --- | --- | --- |"]
    for source in sorted(reg.sources(), key=lambda s: (-counts[s.id], s.id)):
        pin = f"`{source.commit[:10]}`" if source.kind == "git" else f"read {source.retrieved}"
        used = str(counts[source.id]) if counts[source.id] else "ABIs"
        rows.append(f"| [{source.title}]({source.url}) | {pin} | {used} |")
    return "\n".join(rows)


def numbers(reg: Registry) -> dict[str, str]:
    return {key: str(value) for key, value in stats(reg).items()}


SECTIONS = {"chains": chains_table, "unverified": unverified_list, "sources": sources_table}


def render_readme(text: str, reg: Registry) -> str:
    for name, build in SECTIONS.items():
        pattern = re.compile(rf"(<!-- {name}:start -->\n)(?:.*?\n)?(<!-- {name}:end -->)", re.S)
        if not pattern.search(text):
            raise SystemExit(f"README.md has no {name} section markers")
        body = build(reg)

        def fill(match: re.Match[str], body: str = body) -> str:
            return match.group(1) + body + "\n" + match.group(2)

        text = pattern.sub(fill, text)
    for key, value in numbers(reg).items():
        text = re.sub(rf"(<!-- n:{key} -->)[^<]*(<!-- /n -->)", rf"\g<1>{value}\g<2>", text)
    return text


def outputs(reg: Registry) -> dict[Path, str]:
    files = {
        ASSETS / "banner.svg": banner(reg),
        ASSETS / "chains.svg": chain_map(reg),
        ASSETS / "provenance.svg": provenance(reg),
    }
    files[README] = render_readme(README.read_text(encoding="utf-8"), reg)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a committed file is stale")
    args = parser.parse_args(argv)
    reg = load()
    stale = []
    for path, content in outputs(reg).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            continue
        if args.check:
            stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    if stale:
        print("stale (run python tools/figures.py):", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
