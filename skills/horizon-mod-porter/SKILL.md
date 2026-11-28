---
name: horizon-mod-porter
description: Port Minecraft Java mods (Forge, NeoForge, Fabric, Quilt, legacy Forge; any Minecraft version from 1.7 to 26.x) to Horizon, the Rust reimplementation of Minecraft Java Edition 26.3, producing .hmod content, WebAssembly or native mods built on horizon-mod-api. Use this skill whenever the user wants to port, convert, rewrite, "transfer" or remake a Minecraft mod, mod jar, mod source repo or modpack for Horizon (also written "horizen", "хоризон", "хорайзон", "майнкрафт на расте", "Minecraft in Rust"), asks which parts of a Java mod can work on Horizon, wants Forge/Fabric event handlers, registries, block entities, capabilities, configs or mixins translated into Horizon hooks and Parts, or wants mod assets/data upgraded to 26.3 format for Horizon, even if they never say the word "port".
---

# Porting Java Minecraft mods to Horizon

Horizon does not run Java. A Fabric, NeoForge or Forge jar never executes there. The launcher can only copy a mod's `assets/` and `data/`. So "porting" means **rebuilding** the mod:

- **Data and assets** (models, textures, lang, sounds, recipes, loot tables, tags) carry over after an upgrade to the 26.3 formats.
- **Behaviour** (event handlers, custom blocks/items/entities, block entities, GUIs, networking) is rewritten in Rust against `horizon-mod-api`.

Horizon's mod API is **experimental** (manifest `api = "0.2"`). It changes from build to build and is only partly documented online. The SDK vendored into the mod project (`.horizon/sdk/`) and the `cargo horizon-mod hooks` search are the only reliable sources of API names. The files in `references/` are a map, not the territory. If a trait, hook or Host method is not in the SDK, treat it as missing. Do not write code against a name you guessed: a plausible but wrong API wastes the user's build time and erodes trust.

## Reference files (read when the step needs them)

| File | Read it when |
|---|---|
| `references/java-loaders.md` | Reading the source mod: how each loader and version era structures registries, events, networking, capabilities, configs and mixins |
| `references/horizon-target.md` | Setting up the Horizon project: mod kinds, manifest, layout, tooling, install, what is and isn't supported (researched 2026-11-28) |
| `references/concept-mapping.md` | Translating features: Java concept → Horizon approach, plus search terms for `cargo horizon-mod hooks` |
| `references/data-migration.md` | Upgrading `assets/` and `data/` from older versions to 26.3 |
| `references/ultracode.md` | The user asked for ultracode, a workflow, or a multi-agent port (for example "Opus plans, Haiku agents rewrite"): how to split the work and launch `workflows/horizon-port.js` |

Scripts (Python 3.9+, stdlib only):
- `scripts/check_toolchain.py [--kind wasm|native|content] [--install] [--min-rust 1.95]` checks `cargo`, `rustc` (version 1.95 or newer), `rustup`, the WASM target and `cargo-horizon-mod`, printing `[OK]` or `[MISSING]` for each. With `--install` it also fixes what is missing, then checks again: it runs `rustup update stable`, `rustup target add …` and `cargo install … cargo-horizon-mod` from upstream horizon-rust/horizon, or from the mod-API fork arismoko/horizon while upstream is unreachable. Rust itself is never installed automatically. Exit code 1 means something is still missing.
- `scripts/analyze_mod.py <mod.jar | source-dir> [--out inventory.md] [--json inventory.json]` builds an inventory: loader, MC version, mod id, dependencies, mixins, registered content (from lang and assets), API usage by category, event classes, class hierarchy, and the shape of the data and asset trees.
- `scripts/migrate_data.py <jar | resources-dir | project-dir>... --out <mod-dir> [--namespace-map old=new] [--dry-run] [--report report.md]` copies `assets/` and `data/` and applies the mechanical upgrades: singular folder names, legacy `.lang`, recipe result and ingredient shapes, and 1.21.4 item model definitions. It lists every file that still needs a person to look at it. The changes depend only on each file's shape, so running it again is safe.

## Workflow

### 0. Gather inputs

Find out, from the conversation or by looking:
- **Source**: a `.jar`, a source checkout (Gradle project), or a link. Downloading a jar or a decompiler is a download from the internet, so ask before fetching. Prefer a source checkout: decompiled code is harder to read and loses comments.
- **Target**: which Horizon build or SDK the user has.
- **Toolchain**: run `python scripts/check_toolchain.py --kind wasm` (or `native`/`content` once you know the kind; re-run it if the kind changes in step 2). Do this before planning, not after writing code: a missing Rust 1.95, WASM target or `cargo-horizon-mod` decides whether you can build and verify the port at all. If anything is `[MISSING]`, set it up yourself straight away: run the script again with `--install`. The skill's owner chose this, so don't stop to ask first. Run it in the background, because compiling `cargo-horizon-mod` takes minutes, and tell the user in one line what is being installed. The one thing the script can't do is install Rust/rustup itself, because that needs the rustup installer and its terms accepted. If `cargo` is missing, give the user the rustup instructions it prints and wait for them. If an install fails, show the error. You can still do steps 1, 2 and 4 and write the Rust code, but say plainly in the report that it was never compiled.
- **Licence**: a port is a derivative work. Read the mod's licence (from the metadata or a LICENSE file). For All-Rights-Reserved or no-redistribution licences, tell the user that a private port is their business, but publishing it needs the author's permission. Say this once and briefly, then carry on.

### 1. Inventory the source mod

Run `python scripts/analyze_mod.py <input> --out <work>/inventory.md --json <work>/inventory.json`, then read the inventory. When the mod's logic matters and you only have a jar, decompile it (Vineflower or CFR; ask before downloading) into its own directory and read the classes the inventory flags.

Using `references/java-loaders.md`, write down every **feature** the mod has, as the player sees it: "copper lantern block that emits light 12", "+20% mining speed with enchantment X", "machine that smelts with RF". The aim is behaviour, not classes: Horizon has no class hierarchy to copy, and porting class by class produces code that maps to nothing.

### 2. Triage and plan

Put each feature in one tier:

| Tier | What it is | Horizon target |
|---|---|---|
| **A. Content** | Blocks/items whose behaviour matches a vanilla template, recipes, loot, tags, models, textures, sounds, lang | Content mod: JSON plus assets, no code |
| **B. Logic** | Behaviour the SDK can express: hooks, Parts (custom blocks, items, entity behaviour), Attachments (saved data), Capabilities (item/fluid/energy transfer), mod settings | WASM mod by default, native if needed |
| **C. Gap** | Needs something the SDK lacks: arbitrary world edits, custom rendering or shaders, custom networking packets, worldgen from code, mixins into vanilla internals, custom container GUIs, anything marked **Not on wasm** | Native route, an approximation, or "not ported", each spelled out to the user |

Check tier B and C claims against the SDK (step 3) before you promise anything. For a small mod (a handful of features, all tier A/B), go ahead. For a larger one, or when a tier C feature is central to the mod, show the plan first: the feature table, the tier for each, and what will be lost or approximated. The user may well say "skip the machine GUI" or "approximate is fine", and that changes the whole port.

**WASM or native?** Default to WASM: it is sandboxed, the game compiles it, players need no Rust toolchain, and it can survive more builds. Choose native only when a needed API item is marked **Not on wasm** or the native route is needed. Tell the user that native mods run unsandboxed and are pinned to a Horizon build. A mod can be content-only plus one code crate. It cannot be WASM and native at once.

### 3. Set up the Horizon project and read the SDK

1. Make sure `scripts/check_toolchain.py --kind <kind>` now passes for the kind chosen in step 2. If it still shows `[MISSING]`, stop and resolve that with the user first (see step 0). Building against a missing or too-old toolchain only produces confusing errors.
2. Create the project: `cargo horizon-mod new <id> --template wasm` (or `--template native`, or no template for content only). The mod id must match `[a-z0-9_]{1,64}`. Java ids with `-` or uppercase need normalising (see `references/data-migration.md`).
3. **Read the API before writing code.** Open `.horizon/sdk/`. Run `cargo doc --no-deps` there (or in the mod crate) and read the generated docs or the source of `horizon-mod-api`. Start with the `Hooks` trait, `ServerHost`/`ClientHost`, the Part, Attachment and Capability types, and the items marked "Not on wasm".
4. For every Java event or callback in the inventory, run `cargo horizon-mod hooks "<Java event name or short description>"`. The search matches NeoForge, Fabric and Paper names. Use `--all` to search the whole API, not only hooks.
5. Record the results in `PORTING_NOTES.md` in the mod project: Java symbol → Horizon symbol, or "none found". This file is your contract for step 5, and it saves you searching the same thing twice.

When a needed capability is missing, say so plainly. Suggest the user open an upstream issue titled `mod API: <what's missing>`, and fall back to the tier C options.

### 4. Port data and assets

Follow `references/data-migration.md`. In short:
1. Run `scripts/migrate_data.py` with `--dry-run`, read the report, then run it for real into the mod folder.
2. Use the vanilla 26.3 files as the format reference: the data Horizon prepared with `horizon-prepare`, or a 26.3 client/server jar. Comparing the mod's JSON with a vanilla file of the same kind is more reliable than any changelog you remember.
3. Declare each block and item in `data/<id>/horizon/block/<name>.json` and `data/<id>/horizon/item/<name>.json` with the nearest vanilla `template`. Pick the template by behaviour (hardness, sound, tool, light, shape), not by name.
4. Keep the original namespace when other mods or packs reference it: list it in the manifest's `namespaces` (`minecraft`, `c` and `horizon` cannot be listed there).

### 5. Port the logic

Work feature by feature, using `references/concept-mapping.md` and your `PORTING_NOTES.md`:
- **Port behaviour and numbers, not structure.** Keep damage, durations, ranges, probabilities and tick intervals the same (20 ticks per second), so that the port plays like the original.
- **Keep the side right.** A Forge `Dist.CLIENT`, a Fabric `client` entrypoint, or anything under `net.minecraft.client` goes in client hooks (`ClientHost`). Game logic goes on the server side (`ServerHost`). Set `side` in `horizon-mod.toml` to match (`client`, `server` or `both`). Calling the wrong host is a compile error, which helps.
- **Saved state** (NBT on block entities, Forge capabilities, NeoForge data attachments, Cardinal Components) becomes Attachments. Keep the defaults and semantics. Note in the report that worlds saved by the Java version will not carry this data over.
- **Configs** (`ForgeConfigSpec`/`ModConfigSpec`, Cloth Config, MidnightLib) become mod settings, with the same keys, defaults and ranges where possible.
- **Mixins** need the most thought. Work out what each mixin changes in vanilla behaviour, then look for a hook, a writable event field, or event cancellation that gives the same result. If nothing fits, it is tier C.
- **Library dependencies** (Architectury, GeckoLib, Curios/Trinkets, Fabric API, Patchouli, Cloth Config): don't port the library. Port the parts this mod uses, or note the gap. For multi-loader projects (`common/`, `fabric/`, `neoforge/`), port from `common/` and use the loader folders only for the glue code.

Write idiomatic Rust: small functions per hook, constants for the gameplay numbers (with a comment giving the Java source location), and no `unsafe` or native-only items in a WASM mod.

### 6. Build and verify

```text
cargo horizon-mod check        # manifest + API checks
cargo horizon-mod build --wasm # or `build` for content/native; output target/horizon-mod/<id>.hmod
cargo horizon-mod fits         # does it fit the current Nightly?
cargo horizon-mod run --game <path-to-horizon-game-folder>   # try it in game, if the user has Horizon
```

Fix compiler errors against the SDK, not against your memory of the Java API. If you can't run the game, give the user a short manual test list taken from the feature table ("place the lantern: light level 12; break it with a stone pickaxe: it drops itself") and say what you could not verify. Hand-installed mods also need `mod.<id>:true` in `horizon-mods.txt`. Load errors show on the in-game Mods screen.

### 7. Report

End with a porting report in the user's language:

```markdown
# Port report: <Mod name> <version> (<loader> <MC version>) → Horizon <build/SDK>
Kind: content | wasm | native · Output: target/horizon-mod/<id>.hmod

| Feature | Java source | Horizon implementation | Status |
|---|---|---|---|
| Copper lantern | ModBlocks.COPPER_LANTERN | data/<id>/horizon/block/copper_lantern.json (template minecraft:lantern) | ✅ Ported |
| Lantern flicker particles | client/LanternRenderer | — no client particle API in SDK 0.2 | ❌ Not ported |
| Ore vein worldgen | data/…/worldgen | data-pack worldgen not applied by Horizon yet | ⚠️ Deferred |

## Not verified
## API gaps worth reporting upstream ("mod API: …")
## Differences a player will notice
```

Statuses: ✅ Ported (same behaviour), 🟡 Approximated (say how it differs), ⚠️ Deferred (waiting on Horizon), ❌ Not ported (say why). Honest statuses matter more than a long ✅ column: the user will test the port, and an over-claim found in game costs more trust than a gap you named up front.

## Multi-agent mode (ultracode)

When the user has opted into multi-agent work (they wrote **ultracode**, or asked for a workflow or for agents to do the port) and the mod has more than a handful of features, split the roles. You, the session model, are the **lead**. Do steps 0–4 yourself, including a `PORTING_NOTES.md` with exact SDK signatures. Then write a `port-plan.json` in which every file belongs to exactly one task, and run `workflows/horizon-port.js` with the Workflow tool. Cheap workers (Haiku by default) port each task. Reviewers check each port against the Java code. An integrator on your model wires the modules together and runs the build-and-fix loop. Finish with steps 6–7 yourself. Read `references/ultracode.md` before writing the plan: how good the workers' output is depends almost entirely on how concrete the plan is. Never start this mode without the user's opt-in, because it spends many agents. If the companion `horizon-port-ultra` skill is installed, the user can start this mode directly with `/horizon-port-ultra <mod.jar | folder>`.

## Porting several mods or a modpack

Port in dependency order: libraries' used parts first, then dependants. For mods already on 26.3, the Horizon launcher may import data and assets itself and rate the mod Works/Partly/Doesn't run. Check that first and port only the logic it lacks. Keep one `.hmod` per original mod unless the user wants them merged, so that updates map one to one.
