#!/usr/bin/env python3
"""Copy a Java mod's assets/ and data/ into a Horizon mod folder, applying the
mechanical upgrades to the 26.3 formats, and list everything a human must review.

Usage:
    python migrate_data.py <source>... --out <horizon-mod-dir> [--namespace-map old=new ...] [--dry-run]
                           [--report migration-report.md]

<source> is a mod .jar/.zip, a resources folder that contains assets/ and/or data/,
or a project folder (resources roots such as src/main/resources and
src/generated/resources are found automatically; later sources win on conflicts).

Mechanical changes (all are shape-based and idempotent, so re-running is safe):
  * 1.21 singular registry folders (recipes→recipe, loot_tables→loot_table, tags/items→tags/item, ...)
  * pre-1.13 texture/model folders (textures/blocks→textures/block, ...) and the references to them
  * pre-1.13 lang: en_US.lang → en_us.json, tile.<ns>.<x>.name → block.<ns>.<x>, item.<ns>.<x>.name → item.<ns>.<x>
  * 1.20.5 recipe results: {"item": x} → {"id": x}; string result → {"id": x}
  * 1.21.2 recipe ingredients: {"item": x} → "x", {"tag": t} → "#t", item lists → string lists
  * 1.21.4 item model definitions: assets/<ns>/items/<name>.json generated for item models that lack one
  * optional namespace renames (folders, "ns:..." / "#ns:..." strings, lang keys)
Everything it cannot convert safely is copied unchanged and listed in the report.
Standard library only (Python 3.9+). Never executes anything from the input.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import zipfile

DATA_RENAMES = {"recipes": "recipe", "loot_tables": "loot_table", "advancements": "advancement",
                "structures": "structure", "functions": "function", "predicates": "predicate",
                "item_modifiers": "item_modifier"}
TAG_RENAMES = {"blocks": "block", "items": "item", "fluids": "fluid", "entity_types": "entity_type",
               "game_events": "game_event", "functions": "function"}
ASSET_DIR_RENAMES = {("textures", "blocks"): "block", ("textures", "items"): "item",
                     ("models", "blocks"): "block", ("models", "items"): "item"}
INGREDIENT_KEYS = ("ingredients", "ingredient", "base", "addition", "template")
LOADER_CONDITION_KEYS = ("conditions", "forge:conditions", "neoforge:conditions", "fabric:load_conditions")
SKIP_DIRS = {".git", ".gradle", "build", "out", "run", "runs", "node_modules", "bin"}


class Report:
    def __init__(self):
        self.changes = collections.Counter()
        self.flags = collections.defaultdict(list)

    def change(self, what: str):
        self.changes[what] += 1

    def flag(self, reason: str, path: str):
        if path not in self.flags[reason]:
            self.flags[reason].append(path)


# ---------------------------------------------------------------- input discovery
def iter_source_files(src: str):
    """Yield (relative path starting with assets/ or data/, bytes)."""
    if os.path.isfile(src):
        with zipfile.ZipFile(src) as z:
            for n in z.namelist():
                if (n.startswith("assets/") or n.startswith("data/")) and not n.endswith("/"):
                    yield n, z.read(n)
        return
    roots = []
    if os.path.isdir(os.path.join(src, "assets")) or os.path.isdir(os.path.join(src, "data")):
        roots.append(src)
    else:
        for root, dirs, _files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            if os.path.basename(root) == "resources" and any(d in ("assets", "data") for d in dirs):
                roots.append(root)
                if "test" in root.replace(os.sep, "/").split("/"):
                    roots.pop()
    # main before generated so hand-written files lose to nothing unexpected; report conflicts anyway
    roots.sort(key=lambda r: ("generated" in r, r))
    for r in roots:
        for top in ("assets", "data"):
            base = os.path.join(r, top)
            for root, dirs, files in os.walk(base):
                for f in files:
                    full = os.path.join(root, f)
                    rel = os.path.relpath(full, r).replace(os.sep, "/")
                    with open(full, "rb") as fh:
                        yield rel, fh.read()


# ---------------------------------------------------------------- path rewriting
def rewrite_path(rel: str, ns_map: dict, rep: Report) -> str:
    parts = rel.split("/")
    if len(parts) < 3:
        return rel
    top, ns = parts[0], parts[1]
    if ns in ns_map:
        parts[1] = ns_map[ns]
        rep.change("namespace folder renamed")
    if top == "data":
        if parts[2] in DATA_RENAMES:
            parts[2] = DATA_RENAMES[parts[2]]
            rep.change("data folder → singular (1.21)")
        if parts[2] == "tags" and len(parts) > 3 and parts[3] in TAG_RENAMES:
            parts[3] = TAG_RENAMES[parts[3]]
            rep.change("tag folder → singular (1.21)")
    else:
        if len(parts) > 3 and (parts[2], parts[3]) in ASSET_DIR_RENAMES:
            parts[3] = ASSET_DIR_RENAMES[(parts[2], parts[3])]
            rep.change("textures/models folder → singular (1.13)")
        if parts[2] == "lang":
            parts[-1] = parts[-1].lower()
            if parts[-1].endswith(".lang"):
                parts[-1] = parts[-1][:-5] + ".json"
    return "/".join(parts)


# ---------------------------------------------------------------- JSON helpers
def map_strings(obj, fn):
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [map_strings(x, fn) for x in obj]
    if isinstance(obj, dict):
        return {k: map_strings(v, fn) for k, v in obj.items()}
    return obj


def ns_string_fn(ns_map: dict):
    rx = re.compile(r"^(#?)([a-z0-9_.-]+):") if ns_map else None

    def fn(s: str) -> str:
        if not rx:
            return s
        m = rx.match(s)
        if m and m.group(2) in ns_map:
            return f"{m.group(1)}{ns_map[m.group(2)]}:{s[m.end():]}"
        return s
    return fn


MODEL_REF_RX = re.compile(r"^(#?(?:[a-z0-9_.-]+:)?)(blocks|items)/")


def fix_model_refs(s: str) -> str:
    m = MODEL_REF_RX.match(s)
    if m:
        return f"{m.group(1)}{'block' if m.group(2) == 'blocks' else 'item'}/{s[m.end():]}"
    return s


def norm_ingredient(x, path: str, rep: Report):
    """Return the 1.21.2+ form of an ingredient, or the input unchanged (flagged) if unsafe."""
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        keys = set(x) - {"count"}
        if keys == {"item"}:
            rep.change("ingredient {item} → string (1.21.2)")
            return x["item"]
        if keys == {"tag"}:
            rep.change("ingredient {tag} → #tag (1.21.2)")
            return "#" + x["tag"]
        rep.flag("custom/loader ingredient (type, nbt, components…): convert by hand", path)
        return x
    if isinstance(x, list):
        conv = [norm_ingredient(e, path, rep) for e in x]
        if all(isinstance(e, str) and not e.startswith("#") for e in conv):
            return conv
        if len(conv) == 1 and isinstance(conv[0], str):
            return conv[0]
        rep.flag("ingredient list mixes tags/items (not expressible since 1.21.2): make a tag or split the recipe", path)
        return x
    return x


def upgrade_recipe(d: dict, path: str, rep: Report) -> dict:
    rtype = d.get("type", "")
    if rtype and not (rtype.startswith("minecraft:") or ":" not in rtype):
        rep.flag(f"non-vanilla recipe type `{rtype}` (code-backed; port or convert to a vanilla type)", path)
    if "result" in d:
        r = d["result"]
        if isinstance(r, str):
            d["result"] = {"id": r}
            rep.change("recipe result string → {id} (1.20.5)")
        elif isinstance(r, dict) and "item" in r and "id" not in r:
            r = dict(r)
            r["id"] = r.pop("item")
            if "nbt" in r:
                rep.flag("recipe result has nbt → rewrite as components", path)
            d["result"] = r
            rep.change("recipe result {item} → {id} (1.20.5)")
    if isinstance(d.get("key"), dict):
        d["key"] = {k: norm_ingredient(v, path, rep) for k, v in d["key"].items()}
    for k in INGREDIENT_KEYS:
        if k in d:
            if k == "ingredients" and isinstance(d[k], list):
                d[k] = [norm_ingredient(e, path, rep) for e in d[k]]
            else:
                d[k] = norm_ingredient(d[k], path, rep)
    return d


def scan_flags(rel: str, d, rep: Report):
    parts = rel.split("/")
    text = json.dumps(d)
    if isinstance(d, dict):
        for k in LOADER_CONDITION_KEYS:
            if k in d:
                rep.flag("loader load-conditions: resolve (keep or drop the file)", rel)
    if parts[0] == "data":
        if re.search(r'"function":\s*"(minecraft:)?(set_nbt|copy_nbt)"', text):
            rep.flag("loot function set_nbt/copy_nbt → set_components/copy_custom_data (1.20.5)", rel)
        if '"nbt"' in text:
            rep.flag("`nbt` field (item predicate/stack) → data components (1.20.5)", rel)
        if re.search(r'"#?forge:', text):
            rep.flag("forge: tag reference → c: equivalent", rel)
        if len(parts) > 2 and parts[2] in ("worldgen", "forge", "neoforge", "fabric", "dimension", "dimension_type"):
            rep.flag("worldgen/biome modifiers: not applied by Horizon yet (⚠️ Deferred)", rel)
        if len(parts) > 2 and parts[2] in ("advancement",):
            rep.flag("advancements: not applied by Horizon yet (⚠️ Deferred)", rel)
        if "global_loot_modifiers" in rel or (len(parts) > 2 and parts[2] == "loot_modifiers"):
            rep.flag("global loot modifiers: code-backed, port via loot hooks", rel)
    else:
        if isinstance(d, dict) and "loader" in d:
            rep.flag(f"custom model loader `{d.get('loader')}`: bake to cuboids or tier C", rel)
        if isinstance(d, dict) and "overrides" in d and len(parts) > 3 and parts[2] == "models":
            rep.flag("item model overrides → items/<name>.json select/condition/range_dispatch (1.21.4)", rel)
        if len(parts) > 2 and parts[2] in ("geo", "animations", "animation"):
            rep.flag("GeckoLib model/animation: tier C", rel)


# ---------------------------------------------------------------- per-file transform
def transform(rel_in: str, data: bytes, ns_map: dict, rep: Report):
    rel = rewrite_path(rel_in, ns_map, rep)
    parts = rel.split("/")
    ns_fn = ns_string_fn(ns_map)

    if rel_in.endswith(".lang"):
        entries = {}
        for line in data.decode("utf-8-sig", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                k = k.strip()
                m = re.match(r"^(tile|item)\.([^.]+)\.(.+)\.name$", k)
                if m:
                    k = f"{'block' if m.group(1) == 'tile' else 'item'}.{m.group(2)}.{m.group(3)}"
                    rep.change("legacy lang key renamed")
                if ns_map:
                    k = re.sub(r"^([a-z_]+)\.([^.]+)\.", lambda mm: f"{mm.group(1)}.{ns_map.get(mm.group(2), mm.group(2))}.", k)
                entries[k] = v.strip()
        rep.change(".lang → .json")
        rep.flag("legacy lang converted: check ids match the flattened (1.13+) names", rel)
        return rel, entries, True

    if not rel.endswith(".json") and not rel.endswith(".mcmeta"):
        return rel, data, False
    try:
        d = json.loads(data.decode("utf-8-sig"))
    except ValueError:
        rep.flag("invalid JSON (copied unchanged; may be JSON5/comments)", rel)
        return rel, data, False
    before = json.dumps(d, sort_keys=True)

    if ns_map:
        d = map_strings(d, ns_fn)
        if len(parts) > 2 and parts[2] == "lang" and isinstance(d, dict):
            d = {re.sub(r"^([a-z_]+)\.([^.]+)\.", lambda m: f"{m.group(1)}.{ns_map.get(m.group(2), m.group(2))}.", k): v
                 for k, v in d.items()}
    if parts[0] == "assets" and len(parts) > 2 and parts[2] in ("models", "blockstates", "items"):
        new = map_strings(d, fix_model_refs)
        if new != d:
            rep.change("model/texture reference → singular folder (1.13)")
        d = new
    if parts[0] == "data" and len(parts) > 2 and parts[2] == "recipe" and isinstance(d, dict):
        d = upgrade_recipe(d, rel, rep)
    scan_flags(rel, d, rep)
    changed = json.dumps(d, sort_keys=True) != before
    return rel, (d if changed else data), changed


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+", help="mod jar/zip, resources dir, or project dir")
    ap.add_argument("--out", required=True, help="Horizon mod folder to write assets/ and data/ into")
    ap.add_argument("--namespace-map", action="append", default=[], metavar="OLD=NEW")
    ap.add_argument("--no-item-definitions", action="store_true", help="don't generate assets/<ns>/items/*.json")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--report", help="write the markdown report here (default: stdout)")
    args = ap.parse_args()

    ns_map = {}
    for pair in args.namespace_map:
        if "=" not in pair:
            ap.error(f"bad --namespace-map {pair!r}, expected OLD=NEW")
        old, new = pair.split("=", 1)
        if not re.fullmatch(r"[a-z0-9_]{1,64}", new):
            ap.error(f"new namespace {new!r} must match [a-z0-9_]{{1,64}}")
        ns_map[old] = new

    rep = Report()
    outputs: dict = {}
    origin: dict = {}
    for src in args.sources:
        if not os.path.exists(src):
            ap.error(f"not found: {src}")
        for rel_in, data in iter_source_files(src):
            rel, payload, changed = transform(rel_in, data, ns_map, rep)
            if rel in outputs and origin[rel] != rel_in:
                rep.flag(f"two source files map to the same output (kept the later one, from {rel_in})", rel)
            outputs[rel] = (payload, changed)
            origin[rel] = rel_in

    # 1.21.4 item model definitions
    if not args.no_item_definitions:
        registered = collections.defaultdict(set)
        for rel, (payload, _c) in outputs.items():
            p = rel.split("/")
            if p[0] == "assets" and len(p) == 4 and p[2] == "lang" and p[3] == "en_us.json":
                d = payload if isinstance(payload, dict) else json.loads(payload.decode("utf-8-sig"))
                for k in d:
                    b = k.split(".")
                    if len(b) == 3 and b[0] in ("item", "block"):
                        registered[b[1]].add(b[2])
        for rel in list(outputs):
            p = rel.split("/")
            if p[0] == "assets" and len(p) >= 5 and p[2] == "models" and p[3] == "item" and rel.endswith(".json"):
                ns, name = p[1], "/".join(p[4:])[:-5]
                target = f"assets/{ns}/items/{name}.json"
                if target in outputs:
                    continue
                if registered.get(ns) and name not in registered[ns]:
                    continue  # probably a parent/template model, not a real item
                outputs[target] = ({"model": {"type": "minecraft:model", "model": f"{ns}:item/{name}"}}, True)
                rep.change("item model definition generated (1.21.4)")

    if not args.dry_run:
        for rel, (payload, changed) in outputs.items():
            dst = os.path.join(args.out, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if isinstance(payload, (dict, list)):
                with open(dst, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(payload, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
            else:
                with open(dst, "wb") as fh:
                    fh.write(payload)

    lines = [f"# Data migration report{' (dry run)' if args.dry_run else ''}", "",
             f"- Sources: {', '.join(args.sources)}", f"- Output: {args.out}",
             f"- Files: {len(outputs)} ({sum(1 for _p, c in outputs.values() if c)} modified or generated)", ""]
    if ns_map:
        lines.append("- Namespace map: " + ", ".join(f"{k}→{v}" for k, v in ns_map.items()))
    lines += ["## Automatic changes"] + ([f"- {k}: {v}" for k, v in sorted(rep.changes.items())] or ["- none"])
    lines += ["", "## Needs review"]
    if not rep.flags:
        lines.append("- nothing flagged")
    for reason, paths in sorted(rep.flags.items()):
        lines.append(f"### {reason} ({len(paths)})")
        lines += [f"- `{p}`" for p in paths[:50]]
        if len(paths) > 50:
            lines.append(f"- … and {len(paths) - 50} more")
    namespaces = sorted({r.split('/')[1] for r in outputs if r.count('/') >= 2})
    lines += ["", "## Namespaces in output", "- " + ", ".join(namespaces),
              "  (list non-mod-id namespaces in horizon-mod.toml `namespaces`; minecraft/c/horizon can't be listed)", ""]
    text = "\n".join(lines)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"wrote {args.report}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
