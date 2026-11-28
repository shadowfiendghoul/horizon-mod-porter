#!/usr/bin/env python3
"""Inventory a Minecraft Java mod (jar or source tree) before porting it to Horizon.

Usage:
    python analyze_mod.py <mod.jar | mod.zip | source-dir> [--out inventory.md] [--json inventory.json]

Reads only; never executes anything from the mod. Standard library only (Python 3.9+).
Reports: loader + Minecraft version, metadata, dependencies, nested jars, mixins,
registered content (from lang files / blockstates / source), API usage by category,
event classes, class hierarchy, asset/data tree shape and version-era hints.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import re
import struct
import sys
import zipfile
from pathlib import PurePosixPath

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None

SKIP_DIRS = {".git", ".gradle", "build", "out", "run", "runs", "node_modules", ".idea", "bin", ".architectury-transformer"}
CODE_EXT = {".java", ".kt", ".class", ".groovy", ".scala"}
META_NAMES = ("META-INF/neoforge.mods.toml", "META-INF/mods.toml", "fabric.mod.json", "quilt.mod.json", "mcmod.info")

# Fabric intermediary names for the most common vanilla classes (decompiled / remapped-to-intermediary jars).
INTERMEDIARY = {
    "class_2248": "Block", "class_1792": "Item", "class_2586": "BlockEntity", "class_2591": "BlockEntityType",
    "class_1299": "EntityType", "class_1297": "Entity", "class_1309": "LivingEntity", "class_1308": "MobEntity",
    "class_1314": "PathAwareEntity", "class_437": "Screen", "class_465": "HandledScreen", "class_1703": "ScreenHandler",
    "class_3917": "ScreenHandlerType", "class_2378": "Registry", "class_7923": "Registries", "class_304": "KeyBinding",
    "class_4587": "MatrixStack", "class_2540": "PacketByteBuf", "class_3414": "SoundEvent", "class_2396": "ParticleType",
    "class_1865": "RecipeSerializer", "class_3956": "RecipeType", "class_18": "PersistentState", "class_3031": "Feature",
    "class_827": "BlockEntityRenderer", "class_897": "EntityRenderer", "class_8710": "CustomPayload",
    "class_1291": "StatusEffect", "class_1887": "Enchantment", "class_1761": "ItemGroup", "class_2960": "Identifier",
}

CATEGORIES = collections.OrderedDict([
    ("registration", r"DeferredRegister|RegistryObject|DeferredHolder|DeferredBlock|DeferredItem|GameRegistry|RegistryEvent|\.RegisterEvent|ForgeRegistries|NeoForgeRegistries|BuiltInRegistries|core\.registries\.Registries|registry\.Registries|\.registry\.Registry$|\.core\.Registry$|class_2378|class_7923"),
    ("events_forge_neoforge", r"^net\.(minecraftforge|neoforged)\.(?!(.*\.)?(eventbus|bus)\.api\.)(.*\.)?[A-Z]\w*Event(\$\w+)*$"),
    ("events_fabric", r"^net\.fabricmc\.fabric\.api\..*(Events?|Callback)(\$[\w$]+)*$"),
    ("events_architectury", r"^dev\.architectury\.event\."),
    ("networking", r"SimpleChannel|NetworkRegistry|CustomPacketPayload|PayloadRegistrar|RegisterPayloadHandler|ServerPlayNetworking|ClientPlayNetworking|PayloadTypeRegistry|SimpleNetworkWrapper|IMessageHandler|FriendlyByteBuf|PacketByteBuf|StreamCodec|class_2540|class_8710|\.network\.(simple|PacketDistributor)"),
    ("saved_data_capabilities", r"ICapabilityProvider|LazyOptional|\.capabilities\.|\.common\.capabilities|AttachmentType|onyxstudios\.cca|ladysnake\.cca|fabric\.api\.transfer|fabric\.api\.attachment|IItemHandler|IFluidHandler|IEnergyStorage|team\.reborn\.energy|SavedData|PersistentState|class_18$"),
    ("config", r"ForgeConfigSpec|ModConfigSpec|me\.shedaniel\.autoconfig|me\.shedaniel\.clothconfig|eu\.midnightdust|dev\.isxander\.yacl|wispforest\.owo\.config|common\.config\.Configuration|common\.config\.Config$"),
    ("client_rendering", r"^net\.minecraft\.client\.render|BlockEntityRenderer|EntityRenderer|BakedModel|RenderType|PoseStack|MatrixStack|VertexConsumer|ShaderInstance|GameRenderer|LevelRenderer|WorldRenderer|class_4587|class_827|class_897"),
    ("client_gui_screens", r"client\.gui\.screens?\.|AbstractContainerScreen|HandledScreen|GuiContainer|client\.gui\.GuiScreen|class_437|class_465|HudRenderCallback|RenderGuiEvent|RenderGuiLayerEvent|RenderGameOverlayEvent"),
    ("menus_containers", r"AbstractContainerMenu|ScreenHandler|MenuType|ScreenHandlerType|IContainerFactory|IGuiHandler|inventory\.Container$|class_1703|class_3917"),
    ("keybinds", r"KeyMapping|KeyBinding|RegisterKeyMappingsEvent|KeyBindingHelper|class_304"),
    ("block_entities", r"BlockEntity|TileEntity|class_2586|class_2591"),
    ("entities_ai", r"\.EntityType$|PathfinderMob|world\.entity\.Mob$|\.ai\.goal\.|\.ai\.brain\.|entity\.ai\.|class_1299|class_1308|class_1314"),
    ("worldgen", r"worldgen|levelgen|\.gen\.feature|world\.gen\.|BiomeModifier|terrablender|biolith|class_3031"),
    ("commands", r"com\.mojang\.brigadier|CommandRegistrationCallback|RegisterCommandsEvent|command\.CommandBase$|command\.ICommand$"),
    ("custom_recipes", r"RecipeSerializer|crafting\.RecipeType$|recipe\.RecipeType$|IRecipe$|class_1865|class_3956"),
    ("loot_modifiers", r"IGlobalLootModifier|LootModifier|LootTableEvents|LootTableLoadEvent"),
    ("particles", r"ParticleType|ParticleProvider|ParticleFactory|class_2396"),
    ("mixin", r"^org\.spongepowered\.asm\.mixin|llamalad7\.mixinextras"),
    ("libraries", r"software\.bernie\.geckolib|theillusivec4\.curios|dev\.emi\.trinkets|vazkii\.patchouli|mezz\.jei|me\.shedaniel\.rei|dev\.emi\.emi|dev\.architectury|wispforest\.accessories|com\.teamresourceful|net\.blay09|fuzs\.puzzleslib"),
])
CATEGORY_RX = {k: re.compile(v) for k, v in CATEGORIES.items()}
FQN_RX = re.compile(r"[A-Za-z_][\w$]*(?:[./][A-Za-z_][\w$]*){2,}")
DESC_RX = re.compile(r"L([A-Za-z_][\w$]*(?:/[\w$]+)+);")           # type descriptors in bytecode
INTERNAL_RX = re.compile(r"[A-Za-z_][\w$]*(?:/[\w$]+){2,}")          # plain internal class names


def class_refs_from_utf8(s: str):
    if ";" in s or "(" in s:
        return DESC_RX.findall(s)
    return [s] if INTERNAL_RX.fullmatch(s) else []


# ---------------------------------------------------------------- inputs
class Source:
    """Uniform read access to a jar/zip or a directory."""

    def __init__(self, path: str):
        self.path = path
        self.is_dir = os.path.isdir(path)
        if self.is_dir:
            self.files = []
            for root, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for f in files:
                    full = os.path.join(root, f)
                    self.files.append(PurePosixPath(os.path.relpath(full, path).replace(os.sep, "/")).as_posix())
        else:
            self.zip = zipfile.ZipFile(path)
            self.files = [n for n in self.zip.namelist() if not n.endswith("/")]

    def read(self, name: str) -> bytes:
        if self.is_dir:
            with open(os.path.join(self.path, name), "rb") as fh:
                return fh.read()
        return self.zip.read(name)

    def text(self, name: str) -> str:
        return self.read(name).decode("utf-8-sig", errors="replace")


# ---------------------------------------------------------------- class files
def parse_class(data: bytes):
    """Return (this_name, super_name, interfaces, utf8_strings) or None."""
    if data[:4] != b"\xca\xfe\xba\xbe":
        return None
    try:
        count = struct.unpack_from(">H", data, 8)[0]
        pos, i = 10, 1
        utf8, classes = {}, {}
        while i < count:
            tag = data[pos]
            pos += 1
            if tag == 1:
                ln = struct.unpack_from(">H", data, pos)[0]
                utf8[i] = data[pos + 2:pos + 2 + ln].decode("utf-8", errors="replace")
                pos += 2 + ln
            elif tag in (3, 4):
                pos += 4
            elif tag in (5, 6):
                pos += 8
                i += 1
            elif tag == 7:
                classes[i] = struct.unpack_from(">H", data, pos)[0]
                pos += 2
            elif tag in (8, 16, 19, 20):
                pos += 2
            elif tag in (9, 10, 11, 12, 17, 18):
                pos += 4
            elif tag == 15:
                pos += 3
            else:
                return None
            i += 1
        _access, this_i, super_i, n_if = struct.unpack_from(">HHHH", data, pos)
        pos += 8
        ifaces = [utf8.get(classes.get(struct.unpack_from(">H", data, pos + 2 * k)[0], 0), "") for k in range(n_if)]
        name = utf8.get(classes.get(this_i, 0), "")
        sup = utf8.get(classes.get(super_i, 0), "") if super_i else ""
        return name, sup, ifaces, list(utf8.values())
    except (struct.error, IndexError):
        return None


def readable(name: str) -> str:
    dotted = name.replace("/", ".")
    last = dotted.rsplit(".", 1)[-1]
    return f"{dotted} ({INTERMEDIARY[last]})" if last in INTERMEDIARY else dotted


# ---------------------------------------------------------------- metadata
def load_toml(text: str) -> dict:
    if tomllib:
        try:
            return tomllib.loads(text)
        except Exception:
            pass
    out: dict = {"mods": [{}]}
    for key in ("modId", "version", "displayName", "description", "authors", "license"):
        m = re.search(rf'^\s*{key}\s*=\s*"""?(.*?)"""?\s*$', text, re.M)
        if m:
            target = out if key == "license" else out["mods"][0]
            target[key] = m.group(1)
    deps = re.findall(r'modId\s*=\s*"(minecraft|forge|neoforge)"[^\[]*?versionRange\s*=\s*"([^"]*)"', text, re.S)
    out["_deps"] = deps
    return out


def read_metadata(src: Source, inv: dict) -> None:
    meta_files = [f for f in src.files if any(f == n or f.endswith("/" + n) for n in META_NAMES)]
    meta_files = [f for f in meta_files if "/test/" not in f]
    inv["metadata_files"] = meta_files
    loaders, mods = set(), []
    for f in meta_files:
        txt = src.text(f)
        if f.endswith("neoforge.mods.toml") or f.endswith("mods.toml"):
            data = load_toml(txt)
            is_neo = f.endswith("neoforge.mods.toml") or "neoforge" in txt
            loaders.add("NeoForge" if is_neo else "Forge (1.13+)")
            deps = []
            for k, v in data.get("dependencies", {}).items() if isinstance(data.get("dependencies"), dict) else []:
                for d in v if isinstance(v, list) else []:
                    deps.append({"of": k, "id": d.get("modId"), "range": d.get("versionRange"), "type": d.get("type") or d.get("mandatory")})
            for mid, rng in data.get("_deps", []):
                deps.append({"id": mid, "range": rng})
            for m in data.get("mods", []):
                mods.append({"id": m.get("modId"), "version": m.get("version"), "name": m.get("displayName"),
                             "license": data.get("license"), "authors": m.get("authors"), "dependencies": deps})
        elif f.endswith("fabric.mod.json") or f.endswith("quilt.mod.json"):
            try:
                data = json.loads(txt)
            except ValueError:
                continue
            if f.endswith("quilt.mod.json"):
                loaders.add("Quilt")
                ql = data.get("quilt_loader", {})
                mods.append({"id": ql.get("id"), "version": ql.get("version"), "name": ql.get("metadata", {}).get("name"),
                             "dependencies": ql.get("depends"), "entrypoints": ql.get("entrypoints"), "mixins": data.get("mixin")})
            else:
                loaders.add("Fabric")
                mods.append({"id": data.get("id"), "version": data.get("version"), "name": data.get("name"),
                             "license": data.get("license"), "authors": data.get("authors"),
                             "dependencies": data.get("depends"), "entrypoints": data.get("entrypoints"),
                             "mixins": data.get("mixins"), "accessWidener": data.get("accessWidener")})
        elif f.endswith("mcmod.info"):
            loaders.add("Legacy Forge (<=1.12.2)")
            try:
                data = json.loads(txt)
                data = data.get("modList", data) if isinstance(data, dict) else data
                for m in data:
                    mods.append({"id": m.get("modid"), "version": m.get("version"), "name": m.get("name"),
                                 "mcversion": m.get("mcversion"), "authors": m.get("authorList")})
            except (ValueError, AttributeError):
                pass
    inv["loaders"] = sorted(loaders)
    inv["mods"] = mods
    # gradle.properties (source trees)
    props = {}
    for f in src.files:
        if f.endswith("gradle.properties") and f.count("/") <= 1:
            for line in src.text(f).splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if re.search(r"minecraft|mc_version|forge|neo|fabric|loader|mod_id|mod_version|parchment|yarn|quilt|architectury", k, re.I):
                        props[k] = v.strip()
    inv["gradle_properties"] = props
    inv["nested_jars"] = [f for f in src.files if f.endswith(".jar") and ("META-INF/jars/" in f or "META-INF/jarjar/" in f)]
    inv["access_transformers"] = [f for f in src.files if f.endswith("accesstransformer.cfg") or f.endswith(".accesswidener") or f.endswith(".classtweaker")]


# ---------------------------------------------------------------- mixins
def read_mixins(src: Source, inv: dict, class_refs: dict) -> None:
    configs = []
    for f in src.files:
        if not f.endswith(".json") or "mixin" not in f.lower() or "/assets/" in f or "/data/" in f:
            continue
        try:
            data = json.loads(src.text(f))
        except ValueError:
            continue
        if not isinstance(data, dict) or "package" not in data:
            continue
        pkg = data["package"]
        entry = {"file": f, "package": pkg, "mixins": {}}
        for side in ("mixins", "client", "server"):
            names = data.get(side) or []
            items = []
            for n in names:
                fq = f"{pkg}.{n}"
                targets = class_refs.get(fq.replace(".", "/"), [])
                items.append({"class": n, "likely_targets": targets[:3]})
            if items:
                entry["mixins"][side] = items
        configs.append(entry)
    inv["mixin_configs"] = configs


# ---------------------------------------------------------------- code scan
def scan_code(src: Source, inv: dict) -> dict:
    cat_hits = {k: collections.Counter() for k in CATEGORIES}
    supers = collections.defaultdict(list)
    own_classes = []
    mixin_targets = {}
    subscribed, fabric_regs, registered, kotlin = collections.Counter(), collections.Counter(), [], False
    src_mixin_targets = {}

    def classify(names, weight_key):
        for n in set(names):
            dotted = n.replace("/", ".").strip("L;")
            for cat, rx in CATEGORY_RX.items():
                if rx.search(dotted):
                    cat_hits[cat][dotted] += 1

    for f in src.files:
        ext = os.path.splitext(f)[1]
        if ext == ".class":
            parsed = parse_class(src.read(f))
            if not parsed:
                continue
            name, sup, ifaces, strings = parsed
            if name.startswith(("kotlin/", "META-INF/")) or "/" not in name:
                continue
            own_classes.append(name)
            if sup and sup != "java/lang/Object":
                supers[readable(sup)].append(name.replace("/", "."))
            refs = set()
            for s in strings:
                refs.update(class_refs_from_utf8(s))
            classify(refs, name)
            mc = collections.Counter(r.replace("/", ".") for r in refs if r.startswith("net/minecraft/") and "$" not in r)
            mixin_targets[name] = [readable(t) for t, _ in mc.most_common(3)]
        elif ext in (".java", ".kt"):
            if ext == ".kt":
                kotlin = True
            txt = src.text(f)
            imports: dict = {}
            for m in re.finditer(r"^\s*import\s+([\w.]+)(?:\s+as\s+\w+)?\s*;?\s*$", txt, re.M):
                fq = m.group(1)
                imports[fq.rsplit(".", 1)[-1]] = fq
            refs = set(imports.values()) | set(FQN_RX.findall(txt))
            classify(refs, f)
            pkg_m = re.search(r"^\s*package\s+([\w.]+)", txt, re.M)
            pkg = pkg_m.group(1) if pkg_m else ""
            def resolve(t: str) -> str:
                head = t.split(".")[0]
                return imports.get(head, head) + t[len(head):]

            for m in re.finditer(r"\bclass\s+(\w+)(?:<[^{]*?>)?\s+extends\s+([\w.]+)", txt):
                supers[resolve(m.group(2))].append(f"{pkg}.{m.group(1)}")
                own_classes.append(f"{pkg}.{m.group(1)}")
            for m in re.finditer(r"\bclass\s+(\w+)[^{:\n]*?:\s*([\w.]+)\s*\(", txt):
                supers[resolve(m.group(2))].append(f"{pkg}.{m.group(1)}")
                own_classes.append(f"{pkg}.{m.group(1)}")
            for m in re.finditer(r"@SubscribeEvent[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:public\s+|private\s+|protected\s+)?(?:static\s+)?(?:final\s+)?void\s+\w+\s*\(\s*(?:final\s+)?([\w.$]+)", txt):
                subscribed[resolve(m.group(1))] += 1
            for m in re.finditer(r"@SubscribeEvent[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:private\s+|internal\s+)?fun\s+\w+\s*\(\s*\w+\s*:\s*([\w.$]+)", txt):
                subscribed[resolve(m.group(1))] += 1
            for m in re.finditer(r"\b([A-Z]\w*(?:Events?|Callback))\.([A-Z_]+|EVENT)\.register\b", txt):
                fabric_regs[f"{m.group(1)}.{m.group(2)}"] += 1
            for m in re.finditer(r"\.(?:register|registerBlock|registerItem|registerSimpleBlock|registerSimpleItem|registerBlockItem|registerEntity)\w*\(\s*\"([a-z0-9_./-]+)\"", txt):
                registered.append(m.group(1))
            for m in re.finditer(r"@Mixin\s*\(\s*(?:value\s*=\s*)?\{?\s*([\w.]+)\.class", txt):
                src_mixin_targets[f"{pkg}.{os.path.splitext(os.path.basename(f))[0]}"] = [imports.get(m.group(1), m.group(1))]

    # own package guess
    prefixes = collections.Counter(".".join(c.replace("/", ".").split(".")[:-1][:3]) for c in own_classes)
    inv["kotlin"] = kotlin or any(f.startswith("kotlin/") for f in src.files)
    inv["class_count"] = len(own_classes)
    inv["top_packages"] = prefixes.most_common(5)
    inv["api_usage"] = {cat: {"distinct_symbols": len(c), "examples": [n for n, _ in c.most_common(15)]}
                        for cat, c in cat_hits.items() if c}
    interesting = {k: sorted(set(v)) for k, v in supers.items()
                   if not k.startswith(("java.", "kotlin.")) and k not in ("Object", "Enum", "Record")}
    inv["class_hierarchy"] = dict(sorted(interesting.items(), key=lambda kv: -len(kv[1]))[:40])
    inv["subscribed_events_source"] = [n for n, _ in subscribed.most_common()]
    inv["fabric_callbacks_source"] = [n for n, _ in fabric_regs.most_common()]
    inv["registered_names_source"] = sorted(set(registered))
    refs = dict(mixin_targets)
    for k, v in src_mixin_targets.items():
        refs[k.replace(".", "/")] = v
    return refs


# ---------------------------------------------------------------- assets/data
def scan_resources(src: Source, inv: dict) -> None:
    trees = collections.defaultdict(lambda: collections.Counter())
    hints = set()
    lang_files = []
    blockstates = collections.defaultdict(set)
    for f in src.files:
        if os.path.splitext(f)[1] in CODE_EXT:
            continue
        parts = f.split("/")
        for i, p in enumerate(parts[:-2]):
            if p in ("assets", "data") and (i == 0 or parts[i - 1] in ("resources", "generated") or "resources" in parts[:i]):
                ns = parts[i + 1]
                rest = parts[i + 2:]
                if not rest:
                    break
                cat = rest[0]
                if cat in ("tags", "models", "textures", "worldgen", "forge", "neoforge", "fabric") and len(rest) > 2:
                    cat = f"{rest[0]}/{rest[1]}"
                trees[f"{p}/{ns}"][cat] += 1
                if p == "assets" and rest[0] == "lang":
                    lang_files.append((ns, f))
                if p == "assets" and rest[0] == "blockstates":
                    blockstates[ns].add(os.path.splitext(rest[-1])[0])
                if p == "assets" and rest[0] == "items" and len(rest) == 2:
                    hints.add("assets/<ns>/items/ item model definitions → 1.21.4+")
                if p == "data" and rest[0] in ("recipes", "loot_tables", "advancements", "structures", "functions", "predicates"):
                    hints.add(f"data/<ns>/{rest[0]}/ plural folder → pre-1.21")
                if p == "data" and rest[0] in ("recipe", "loot_table", "advancement", "structure"):
                    hints.add(f"data/<ns>/{rest[0]}/ singular folder → 1.21+")
                if p == "data" and rest[0] == "tags" and len(rest) > 1 and rest[1] in ("blocks", "items", "fluids", "entity_types"):
                    hints.add("data/<ns>/tags/<plural>/ → pre-1.21")
                if p == "assets" and rest[0] == "textures" and len(rest) > 1 and rest[1] in ("blocks", "items"):
                    hints.add("textures/blocks|items → pre-1.13")
                if f.endswith(".lang"):
                    hints.add(".lang files → pre-1.13")
                if p == "data" and ns in ("forge", "c"):
                    hints.add(f"data/{ns}/ tags present (common tags)")
                break
    inv["resource_trees"] = {k: dict(sorted(v.items())) for k, v in sorted(trees.items())}
    inv["version_hints"] = sorted(hints)

    content = collections.defaultdict(lambda: collections.defaultdict(list))
    for ns, f in lang_files:
        base = os.path.basename(f).lower()
        if not base.startswith("en_us"):
            continue
        txt = src.text(f)
        entries = {}
        if f.endswith(".json"):
            try:
                entries = json.loads(txt)
            except ValueError:
                entries = {}
        else:
            for line in txt.splitlines():
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    entries[k.strip()] = v.strip()
        for key, val in entries.items():
            bits = key.split(".")
            if len(bits) == 3 and bits[0] in ("block", "item", "entity", "effect", "enchantment", "biome", "fluid", "painting", "sound_event"):
                content[ns][bits[0]].append(f"{bits[2]} = {val}")
            elif len(bits) == 4 and bits[0] in ("tile", "item") and bits[3] == "name":  # legacy 1.12 keys
                content[ns]["block" if bits[0] == "tile" else "item"].append(f"{bits[2]} = {val}")
            elif bits[0] in ("key", "itemGroup", "creativetab") or (bits[0] in ("container", "gui", "screen") and len(bits) >= 2):
                content[ns][bits[0]].append(key)
    for ns, names in blockstates.items():
        content[ns]["blockstates"] = sorted(names)
    inv["registered_content"] = {ns: {k: sorted(v) for k, v in d.items()} for ns, d in content.items()}


# ---------------------------------------------------------------- report
def md(inv: dict) -> str:
    out = [f"# Mod inventory: {os.path.basename(inv['input'])}", ""]
    out.append(f"- Loader(s): {', '.join(inv['loaders']) or 'unknown'}")
    out.append(f"- Kotlin: {'yes' if inv['kotlin'] else 'no'} · classes scanned: {inv['class_count']}")
    if inv["top_packages"]:
        out.append("- Main packages: " + ", ".join(f"`{p}` ({n})" for p, n in inv["top_packages"]))
    for m in inv["mods"]:
        out.append(f"- Mod `{m.get('id')}` \"{m.get('name')}\" version {m.get('version')} · licence: {m.get('license')}")
        for k in ("mcversion", "dependencies", "entrypoints", "mixins", "accessWidener"):
            if m.get(k):
                out.append(f"  - {k}: `{json.dumps(m[k], ensure_ascii=False)}`")
    if inv["gradle_properties"]:
        out.append("- gradle.properties: " + ", ".join(f"`{k}={v}`" for k, v in inv["gradle_properties"].items()))
    if inv["version_hints"]:
        out.append("- Version-era hints: " + "; ".join(inv["version_hints"]))
    if inv["nested_jars"]:
        out.append("- Nested jars (bundled libs): " + ", ".join(f"`{j}`" for j in inv["nested_jars"]))
    if inv["access_transformers"]:
        out.append("- Access transformers/wideners: " + ", ".join(f"`{a}`" for a in inv["access_transformers"]))

    out += ["", "## Registered content (from lang / blockstates / source)"]
    for ns, kinds in inv["registered_content"].items():
        out.append(f"### namespace `{ns}`")
        for kind, items in kinds.items():
            shown = items[:60]
            out.append(f"- **{kind}** ({len(items)}): " + ", ".join(shown) + (" …" if len(items) > 60 else ""))
    if inv["registered_names_source"]:
        out.append(f"- register(\"…\") calls in source ({len(inv['registered_names_source'])}): " + ", ".join(inv["registered_names_source"][:80]))

    out += ["", "## Events"]
    if inv["subscribed_events_source"]:
        out.append("- @SubscribeEvent handlers (source): " + ", ".join(f"`{e}`" for e in inv["subscribed_events_source"]))
    if inv["fabric_callbacks_source"]:
        out.append("- Fabric callbacks registered (source): " + ", ".join(f"`{e}`" for e in inv["fabric_callbacks_source"]))
    for cat in ("events_forge_neoforge", "events_fabric", "events_architectury"):
        if cat in inv["api_usage"]:
            out.append(f"- {cat} referenced: " + ", ".join(f"`{e}`" for e in inv["api_usage"][cat]["examples"]))

    out += ["", "## API usage by category (porting tier hints)", "| Category | Distinct symbols | Examples |", "|---|---|---|"]
    for cat, d in inv["api_usage"].items():
        if cat.startswith("events_"):
            continue
        out.append(f"| {cat} | {d['distinct_symbols']} | " + ", ".join(f"`{e}`" for e in d["examples"][:6]) + " |")

    if inv["mixin_configs"]:
        out += ["", "## Mixins (each needs a behavioural description + hook search)"]
        for c in inv["mixin_configs"]:
            out.append(f"### `{c['file']}` (package `{c['package']}`)")
            for side, items in c["mixins"].items():
                for it in items:
                    tg = ", ".join(f"`{t}`" for t in it["likely_targets"]) or "?"
                    out.append(f"- [{side}] `{it['class']}` → likely target(s): {tg}")

    out += ["", "## Class hierarchy (superclass → mod classes)"]
    for sup, subs in inv["class_hierarchy"].items():
        out.append(f"- `{sup}` ({len(subs)}): " + ", ".join(f"`{s.rsplit('.', 1)[-1]}`" for s in subs[:20]) + (" …" if len(subs) > 20 else ""))

    out += ["", "## Resource trees (file counts)"]
    for root, cats in inv["resource_trees"].items():
        out.append(f"- `{root}`: " + ", ".join(f"{k}={v}" for k, v in cats.items()))
    out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help="mod .jar/.zip or source directory")
    ap.add_argument("--out", help="write markdown report here (default: stdout)")
    ap.add_argument("--json", help="also write the raw inventory as JSON")
    args = ap.parse_args()
    if not os.path.exists(args.input):
        print(f"not found: {args.input}", file=sys.stderr)
        return 2
    try:
        src = Source(args.input)
    except zipfile.BadZipFile:
        print("input is neither a directory nor a valid jar/zip", file=sys.stderr)
        return 2
    inv: dict = {"input": os.path.abspath(args.input)}
    read_metadata(src, inv)
    refs = scan_code(src, inv)
    read_mixins(src, inv, refs)
    scan_resources(src, inv)
    report = md(inv)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"wrote {args.out}")
    else:
        sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
        print(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(inv, fh, indent=2, ensure_ascii=False)
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
