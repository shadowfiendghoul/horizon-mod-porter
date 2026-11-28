# Horizon as a porting target

Researched 2026-11-28 from playhorizon.dev/docs (mods, mod-manifest, mod-code, make-a-mod, content-mods, apis) and from the public Orbital Laser mod. The API is experimental and changes from build to build. Anything marked **(verify)** was not documented in detail, so check it against `.horizon/sdk/` before you rely on it. When this file and the SDK disagree, the SDK is right.

## Contents
1. What Horizon is
2. Three kinds of mod
3. `horizon-mod.toml`
4. `.hmod` layout
5. Code mods: `mod_api`
6. Tooling
7. Install and enable
8. Data packs, resource packs, Java mod imports
9. Known limits (late 2026)
10. Repo and crate names

## 1. What Horizon is
Horizon is an open-source reimplementation of Minecraft: Java Edition **26.3** in Rust, aimed at 1:1 vanilla parity. It includes its own client (wgpu renderer), dedicated server (`horizon-server`), launcher and prepare tool. It is unofficial and not affiliated with Mojang or Microsoft. Vanilla data and assets come from the user's own Minecraft jar via `horizon-prepare`. Docs: `playhorizon.dev/docs`.

**Where the code lives (checked 2026-11-28):**
- The upstream repo `github.com/horizon-rust/horizon` (earlier `ludovic111/horizon`) answered "Repository not found" from outside.
- The mod API was built in the fork **`github.com/arismoko/horizon`**. Its `crates/` holds `cargo-horizon-mod`, `horizon-mod-api`, `horizon-mod-runtime`, `horizon-mod-wasm` and the rest. It has a mod book at `arismoko.github.io/horizon` and SDK releases. That work is being merged upstream (horizon-rust/horizon#16941). The fork now gets bug fixes only, so use it until upstream is reachable again.
- Part of the mod team moved on to **Sunrise** (`playsunrise.net`, `github.com/sunrise-org/sunrise`). It is a separate project with renamed crates (`cargo-sunrise-mod`, `sunrise-mod-api`). Don't mix the two: target Sunrise only if the user asks for it.
- `scripts/check_toolchain.py --install` tries upstream first, then the fork.

Horizon mods are "made for Horizon and not compatible with Java mods". Its APIs are not modelled on any Java loader's.

## 2. Three kinds of mod (all shipped as `.hmod`)
| Kind | Contents | Notes |
|---|---|---|
| Content | `assets/`, `data/` only | No code. Blocks and items come from vanilla templates. |
| WebAssembly | Rust crate compiled to `mod.wasm` | Sandboxed, with time and memory limits. The game compiles `mod.wasm` at install, so players need no Rust toolchain. API items marked **Not on wasm** are unavailable, and so is the native route. |
| Native | Rust crate (`Cargo.toml`, `src/lib.rs`) | The launcher compiles it on the player's machine against the prebuilt game. **Unsandboxed.** Pinned to a Horizon build, though a mod that uses only the mod API can keep working on later builds where nothing it uses changed. Nested `[native.*]` tables and declared game internals break that portability. |

Hooks, Parts, Attachments and dependencies work the same in WASM and native mods. The old native format `.hnmod` no longer loads (since 2026-11-18); such mods must be republished as `.hmod`.

## 3. `horizon-mod.toml`
It sits at the root of the mod folder and of the `.hmod`. It alone sets the mod's id and version; Cargo's package name and version are ignored. **Unknown keys are an error.**

```toml
id = "copper_lights"          # 1–64 chars of a-z, 0-9, _ ; also the default namespace
name = "Copper Lights"
version = "1.0.0"
description = "Port of Copper Lights for Horizon"
authors = ["Original Author", "Port: ..."]
license = "MIT"
homepage = "https://..."      # optional
issues = "https://..."        # optional
api = "0.2"                   # must match exactly
side = "both"                 # "client" (default) | "both" | "server"
capabilities = ["registries"] # needed when adding blocks/items
namespaces = ["copperlights"] # optional: extra namespaces this mod's files use (not minecraft, c, horizon)

[dependencies]
base = "^1.2"
extra = { version = "^2", optional = true }

# Code mods have exactly one of:
# [native]  -> Minecraft version + exact Horizon build (written by tooling)
# [wasm]    -> mod.wasm hash + Rust version (written by tooling; don't edit by hand)
```

Don't hand-write `[native]` or `[wasm]`; `cargo horizon-mod new` and `build` manage them. The WASM SDK pin lives in `Cargo.toml` under `[package.metadata.horizon] sdk`.

## 4. `.hmod` layout (a zip with no wrapping folder)
```
horizon-mod.toml
icon.png                      # optional, square, ≤512×512, ≤256 KiB
assets/<id>/...               # blockstates, models, textures, lang, sounds (vanilla 26.3 formats)
data/<id>/...                 # recipes, loot tables, tags, structures (vanilla 26.3 formats)
data/<id>/horizon/block/<name>.json
data/<id>/horizon/item/<name>.json
mod.wasm                      # WASM mods
Cargo.toml, src/lib.rs        # native mods
```

Content definitions:
```json
// data/<id>/horizon/block/copper_lantern.json
{ "template": "minecraft:lantern", "properties": { } }
// data/<id>/horizon/item/copper_ingot_plus.json
{ "template": "minecraft:diamond", "rarity": "uncommon" }
```
The `properties` you can override are **(verify)** in the SDK and content docs. Names come from `assets/<id>/lang/en_us.json`.

## 5. Code mods: `mod_api`
- One crate. Depend on `horizon-mod-api` (imported as `mod_api`) by path: `.horizon/sdk/`. **Never depend on the game's own crates.**
- The crate root implements `mod_api::Hooks` for one `#[derive(Default)]` struct, annotated `#[mod_api::horizon_mod]`. Implement only the hook methods you need. Don't write a `hooks()` function yourself.
- Each hook gets a host: `&mut dyn ServerHost` on the server, `ClientHost` on the client. Using the wrong side fails to compile. Event fields marked writable can be changed, which is how cancel and modify work **(verify the cancellation and ordering rules in the SDK)**.

Documented example:
```rust
use mod_api::{self, Hooks, PlayerLoggedInEvent, ServerHost, Text};

#[derive(Default)]
struct Mod;

#[mod_api::horizon_mod]
impl Hooks for Mod {
    fn player_logged_in(&self, host: &mut dyn ServerHost, event: &mut PlayerLoggedInEvent<'_>) {
        let line = format!("Welcome, {}!", event.name);
        if let Some(player) = host.player(event.player) {
            player.tell(host, Text::literal(line));
        }
    }
}
```
(The exact form of `host.player(...)`, which may or may not return an `Option`, is **(verify)**; copy the SDK's own example.)

Concepts the docs name, whose exact APIs are **(verify)** in the SDK rustdoc:
- **Hooks and the Host**: one method per moment in the game.
- **Parts**: custom blocks, items and entity behaviour.
- **Attachments**: data stored on players, entities, block entities, chunks and levels.
- **Capabilities**: moving items, fluids and energy between blocks.
- **Mod settings**: config files.
- **Client**: rendering, sound and keys.
- **Dependencies, load order, event cancellation.**
- **Native route**: native-only access to internals.

## 6. Tooling
```text
cargo install --locked --git https://github.com/arismoko/horizon cargo-horizon-mod   # or horizon-rust/horizon if reachable
cargo horizon-mod new <id> --template wasm     # or --template native; omit for content
cargo horizon-mod hooks "<text>"               # offline search by name/description/NeoForge/Fabric/Paper name
cargo horizon-mod hooks --all "<text>"         # search the whole API
cargo horizon-mod check
cargo horizon-mod build --wasm                 # WASM; `build` for content/native -> target/horizon-mod/<id>.hmod
cargo horizon-mod run --game <path>
cargo horizon-mod fits                         # checks against current Nightly
cargo horizon-mod update                       # move the pin to a newer build and list what breaks
horizon-launcher native-build . --instance "My Instance" --trust-native-code
```
Requirements: Rust 1.95 or newer and, for WASM, `rustup target add wasm32-unknown-unknown` **(verify which target the SDK expects)**. `new` downloads the SDK into `.horizon/sdk/`.

Building Horizon itself (only needed for a custom fork): `cargo run --release -p horizon-prepare -- --prepare --server-jar <server.jar>`, then `cargo build --release -p horizon-client --features mods`. Without `--features mods` the client has no mod runtime.

## 7. Install and enable
- Launcher: Mods page → pick "Horizon" (next to Modrinth).
- By hand: content and WASM mods go in `<game>/horizon-mods/`, native mods in `<game>/horizon-native-mods/`. Then add `mod.<id>:true` to `horizon-mods.txt` (next to `options.txt`).
- The in-game Mods screen (title screen, or Options → Mods) lists mods and their load errors. It has no on/off switch.
- Servers: a `side = "both"` mod must be the same version on client and server. Dedicated servers run native mods from a server build exported by the launcher.

## 8. Data packs, resource packs, Java mod imports
- Vanilla data packs (`pack.mcmeta`, in the world's `datapacks/`) work in single-player and LAN worlds for functions (`.mcfunction`, including macros), function tags (`minecraft:load`, `minecraft:tick`), predicates and item modifiers, plus `/function`, `/datapack` and `/reload`.
- **Not applied from data packs yet:** custom recipes, loot tables, advancements and worldgen. Recipes and loot tables are applied from *content mods*, so put them in the `.hmod`, not in a data pack.
- Resource packs work once enabled in the Resource Packs screen.
- Java mods for **26.3**: the launcher's Mods page can list Fabric/NeoForge/Forge mods with a verdict (Works / Partly / Doesn't run). Install copies their data and assets into `horizon-mods`, and blocks get the nearest vanilla block's shape, hardness and sounds. The code is never run. Use this as a head start for 26.3 mods, then port the logic.

## 9. Known limits (late 2026, re-check)
- The stock mod API could not change the world freely or draw custom effects. The Orbital Laser mod needed a fork (`Stink-O/horizon`, branch `mod-api-input-ui-render-world`) adding capabilities named `input`, `ui`, `render` and `world`. Treat arbitrary world edits, custom rendering, input and UI as **likely gaps** until the SDK shows otherwise. Don't target a fork unless the user asks.
- No documented custom-packet or networking API.
- No data-pack worldgen.
- No Java bytecode patching (no mixins, access transformers or coremods).

## 10. Repo and crate names (for orientation)
Top level: `crates/`, `docs/` (with `docs/modding/` and `docs/api/`), `launcher/`, `mods/`, `tools/`, `xtask/`, `tests/`, `website/`. Crates mentioned: `horizon-client`, `horizon-server`, `horizon-core`, `horizon-assets`, `horizon-prepare`, `horizon-launcher`, `horizon-ctl`, `horizon-mod-api` (`mod_api`), `cargo-horizon-mod`. When online docs fail to load, the mod API reference is in the repo at `docs/modding/src/reference/api.md` and `docs/api/README.md`.
