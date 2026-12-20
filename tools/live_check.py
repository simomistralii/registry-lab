"""Ask the public endpoints themselves: does each one serve the chain the registry says?

For every chain with public endpoints, this sends each endpoint the read-only
calls from ``Chain.identity_checks()`` (chain ID and block 0 hash for EVM,
genesis hash for Solana) and, on EVM chains, reads ``decimals()`` from every
registered token contract. Nothing is written anywhere; the registry is not
changed. It prints one line per endpoint and per token and exits 1 if any
answer disagrees with the data. An endpoint that does not answer is reported
as unreachable and does not fail the run on its own, since public nodes come
and go; a wrong answer always fails.

    python tools/live_check.py                 # every chain with public endpoints
    python tools/live_check.py polygon base    # only these
    python tools/live_check.py --json          # machine-readable report

Needs the network. The test suite never runs it; the scheduled
``verify-sources`` workflow does.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from registrylab import Chain, Registry, load  # noqa: E402
from registrylab.encoding import selector  # noqa: E402

USER_AGENT = "registry-lab-live-check/1 (+https://github.com/simomistralii/registry-lab)"
DECIMALS = selector("decimals()")


def rpc(url: str, method: str, params: list[Any], timeout: float) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # https URLs from the registry only
        answer = json.loads(response.read(1_000_000))
    if not isinstance(answer, dict):
        raise ValueError("not a JSON-RPC response")
    if answer.get("error"):
        raise ValueError(f"node error: {answer['error']}")
    return answer.get("result")


def check_chain(reg: Registry, chain: Chain, timeout: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    working: str | None = None
    for url in chain.rpc_urls("public"):
        row: dict[str, Any] = {"chain": chain.key, "endpoint": url, "status": "ok", "details": []}
        try:
            for check in chain.identity_checks():
                result = rpc(url, check.method, list(check.params), timeout)
                value = result.get(check.field) if check.field and isinstance(result, dict) else result
                ok = check.matches(result)
                row["details"].append({"what": check.what, "expect": check.expect, "got": value, "ok": ok})
                if not ok:
                    row["status"] = "WRONG"
        except Exception as exc:  # report every endpoint
            row["status"] = "unreachable"
            row["details"].append({"error": f"{type(exc).__name__}: {exc}"[:200]})
        if row["status"] == "ok" and working is None:
            working = url
        rows.append(row)
    if chain.family == "evm" and working is not None:
        for token in reg.tokens(chain.key):
            row = {"chain": chain.key, "token": token.symbol, "endpoint": working, "status": "ok", "details": []}
            try:
                raw = rpc(working, "eth_call", [{"to": token.address, "data": DECIMALS}, "latest"], timeout)
                got = int(raw, 16) if isinstance(raw, str) and raw.startswith("0x") and len(raw) > 2 else None
                row["details"].append({"what": "decimals()", "expect": token.decimals, "got": got})
                if got != token.decimals:
                    row["status"] = "WRONG"
            except Exception as exc:
                row["status"] = "unreachable"
                row["details"].append({"error": f"{type(exc).__name__}: {exc}"[:200]})
            rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("chains", nargs="*", help="chain keys or aliases (default: all with public endpoints)")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    reg = load()
    chains = [reg.chain(name) for name in args.chains] if args.chains else reg.chains()
    rows = [row for chain in chains if chain.rpc_urls("public") for row in check_chain(reg, chain, args.timeout)]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            subject = f"{row['chain']} {row['token']}" if "token" in row else row["chain"]
            print(f"{row['status']:<11} {subject:<24} {row['endpoint']}")
            for detail in row["details"]:
                if "error" in detail:
                    print(f"            {detail['error']}")
                elif row["status"] == "WRONG":
                    print(f"            {detail['what']}: expected {detail['expect']!r}, got {detail['got']!r}")
    wrong = [row for row in rows if row["status"] == "WRONG"]
    reached = {row["chain"] for row in rows if row["status"] == "ok" and "token" not in row}
    with_public = {chain.key for chain in chains if chain.rpc_urls("public")}
    print(
        f"{len(rows)} checks: {len(wrong)} wrong, "
        f"{sum(r['status'] == 'unreachable' for r in rows)} unreachable, "
        f"{len(reached)}/{len(with_public)} chains confirmed by at least one endpoint",
        file=sys.stderr,
    )
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
