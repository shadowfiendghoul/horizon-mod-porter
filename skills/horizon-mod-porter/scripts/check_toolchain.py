#!/usr/bin/env python3
"""Check (and with --install, set up) the Rust toolchain needed to build Horizon mods.

Usage:
    python check_toolchain.py [--kind wasm|native|content] [--install] [--min-rust 1.95]
                              [--wasm-target wasm32-unknown-unknown]

Checks: cargo, rustc (version >= --min-rust), rustup, the WASM target (wasm mods only)
and the cargo-horizon-mod subcommand.

Without --install: read-only; prints [OK]/[MISSING] per check and the fix commands.
With --install: runs the fix commands for whatever is missing, then checks again:
    rustup update stable                       (rustc too old)
    rustup target add <wasm target>            (wasm mods)
    cargo install --locked --git <first reachable of horizon-rust/horizon, arismoko/horizon> cargo-horizon-mod
Rust/rustup itself is never installed automatically (that needs the rustup installer
and accepting its terms): the script prints how to install it and exits 1.
Exit code: 0 = everything needed is present, 1 = something is still missing.
Standard library only (Python 3.9+).
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys

# Where cargo-horizon-mod can come from, in order of preference. Upstream horizon-rust/horizon
# was unreachable in late November 2026; arismoko/horizon is the mod-API fork that holds
# crates/cargo-horizon-mod (its mod API is being merged upstream as horizon-rust/horizon#16941).
HORIZON_REPOS = ["https://github.com/horizon-rust/horizon", "https://github.com/arismoko/horizon"]


def horizon_repo() -> str:
    """First candidate repo that answers git ls-remote (falls back to the last one)."""
    for url in HORIZON_REPOS:
        if shutil.which("git") and run(["git", "ls-remote", "--exit-code", url, "HEAD"], timeout=30)[0] == 0:
            return url
    return HORIZON_REPOS[-1]


def install_horizon_cmd() -> list[str]:
    return ["cargo", "install", "--locked", "--git", horizon_repo(), "cargo-horizon-mod"]
RUSTUP_HINT = "install Rust via rustup: https://rustup.rs (Windows: rustup-init.exe or `winget install Rustlang.Rustup`), then open a new terminal"


def run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def run_live(cmd: list[str]) -> int:
    print("\n$ " + " ".join(cmd), flush=True)
    try:
        return subprocess.run(cmd, timeout=3600).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"failed: {e}")
        return -1


def parse_version(text: str):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    return tuple(int(x or 0) for x in m.groups()) if m else None


def check(args) -> list[dict]:
    """Return one dict per check: ok, name, detail, fix (str for humans), auto (cmd list or None)."""
    min_rust = parse_version(args.min_rust)
    res = []
    cargo = bool(shutil.which("cargo"))
    has_rustup = bool(shutil.which("rustup"))

    if cargo:
        res.append(dict(ok=True, name="cargo", detail=run(["cargo", "--version"])[1], fix="", auto=None))
    else:
        res.append(dict(ok=False, name="cargo", detail="not found on PATH", fix=RUSTUP_HINT, auto=None))

    if shutil.which("rustc"):
        out = run(["rustc", "--version"])[1]
        ver = parse_version(out)
        ok = ver is not None and ver >= min_rust
        res.append(dict(ok=ok, name=f"rustc >= {args.min_rust}", detail=out,
                        fix="" if ok else "rustup update stable",
                        auto=None if ok or not has_rustup else ["rustup", "update", "stable"]))
    else:
        res.append(dict(ok=False, name=f"rustc >= {args.min_rust}", detail="not found on PATH", fix=RUSTUP_HINT, auto=None))

    if args.kind == "wasm":
        if has_rustup:
            out = run(["rustup", "target", "list", "--installed"])[1]
            ok = args.wasm_target in out.split()
            res.append(dict(ok=ok, name=f"target {args.wasm_target}", detail="installed" if ok else "not installed",
                            fix="" if ok else f"rustup target add {args.wasm_target}",
                            auto=None if ok else ["rustup", "target", "add", args.wasm_target]))
        else:
            res.append(dict(ok=False, name=f"target {args.wasm_target}", detail="rustup not found, can't check",
                            fix=RUSTUP_HINT, auto=None))
    else:
        res.append(dict(ok=True, name="rustup", detail="found" if has_rustup else "not found (only needed for WASM targets/updates)",
                        fix="", auto=None))

    if cargo:
        code, out = run(["cargo", "horizon-mod", "--help"])
        ok = code == 0
        cmd = None if ok else install_horizon_cmd()
        res.append(dict(ok=ok, name="cargo-horizon-mod", detail=(out.splitlines()[0] if out else "") if ok else "not installed",
                        fix="" if ok else " ".join(cmd), auto=cmd))
    else:
        res.append(dict(ok=False, name="cargo-horizon-mod", detail="needs cargo first",
                        fix="install Rust first, then re-run this script with --install", auto=None))
    return res


def report(res: list[dict]) -> bool:
    width = max(len(r["name"]) for r in res)
    for r in res:
        print(f"{('[OK]' if r['ok'] else '[MISSING]').ljust(10)}{r['name'].ljust(width)}  {r['detail']}")
    return all(r["ok"] for r in res)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=("wasm", "native", "content"), default="wasm",
                    help="mod kind being built (content mods still need cargo-horizon-mod to build the .hmod)")
    ap.add_argument("--install", action="store_true", help="install whatever is missing (except Rust itself), then re-check")
    ap.add_argument("--min-rust", default="1.95", help="minimum rustc version (Horizon docs, late 2026: 1.95)")
    ap.add_argument("--wasm-target", default="wasm32-unknown-unknown",
                    help="rustup target WASM mods compile to; confirm against the SDK's docs")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    res = check(args)
    if report(res):
        print(f"\nToolchain ready for a {args.kind} mod.")
        return 0

    if args.install:
        todo = [r for r in res if not r["ok"] and r["auto"]]
        if todo:
            print("\nInstalling what is missing (cargo-horizon-mod compiles from source and can take several minutes)...")
            for r in todo:
                code = run_live(r["auto"])
                if code != 0:
                    print(f"[FAILED] {r['name']}: exit code {code}")
            print("\nRe-checking:")
            res = check(args)
            if report(res):
                print(f"\nToolchain ready for a {args.kind} mod.")
                return 0

    left = [r for r in res if not r["ok"]]
    print("\nStill missing:" if args.install else "\nTo fix (in this order, or re-run with --install):")
    for r in left:
        manual = " (manual step)" if not r["auto"] else ""
        print(f"  - {r['name']}: {r['fix']}{manual}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
