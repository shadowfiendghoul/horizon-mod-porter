<p align="center">
  <a href="README.md"><img alt="English" src="https://img.shields.io/badge/lang-English-blue?style=for-the-badge"></a>
  <a href="README.ru.md"><img alt="Русский" src="https://img.shields.io/badge/%D1%8F%D0%B7%D1%8B%D0%BA-%D0%A0%D1%83%D1%81%D1%81%D0%BA%D0%B8%D0%B9-red?style=for-the-badge"></a>
</p>

# horizon-mod-porter

Claude Code skills for porting Minecraft Java mods (Forge, NeoForge, Fabric, Quilt, legacy Forge; 1.7 → 26.x) to **[Horizon](https://playhorizon.dev)**, the Rust reimplementation of Minecraft: Java Edition 26.3.

Horizon doesn't run Java jars, so a port means **rebuilding** the mod. The skills split that work like this:

- **Data and assets** (models, textures, lang, recipes, loot, tags) are upgraded to the 26.3 formats by a script.
- **Behaviour** is rewritten in Rust against `horizon-mod-api` and packaged as a `.hmod` (content, WebAssembly or native).

The skill treats the vendored SDK as the only source of API names, so it never guesses them. At the end it writes an honest report: each feature is ✅ ported, 🟡 approximated, ⚠️ deferred or ❌ not ported.

> Unofficial. Not affiliated with Mojang, Microsoft or the Horizon project. Respect each mod's licence: publishing a port of an All-Rights-Reserved mod needs the author's permission.

## 🤖 Paste this into Claude to install it for you

Open Claude Code (terminal, desktop app or IDE extension) and paste:

```text
Install the Minecraft-to-Horizon porting skills from
https://github.com/shadowfiendghoul/horizon-mod-porter

1. Clone the repo into a temporary folder.
2. Copy both folders from skills/ (horizon-mod-porter and horizon-port-ultra)
   into ~/.claude/skills/ so they work in every project. If folders with those
   names already exist, show me the differences and ask first.
3. Run the toolchain check with auto-install:
   python ~/.claude/skills/horizon-mod-porter/scripts/check_toolchain.py --kind wasm --install
   If Rust itself is missing, tell me how to install it.
4. Delete the temporary folder and tell me briefly what was installed and what, if anything, is left for me to do.
```

Start a new session afterwards and the skills are available.

## Skills

| Skill | How it runs | What it does |
|---|---|---|
| `horizon-mod-porter` | Automatically, when you ask Claude to port a mod to Horizon, or with `/horizon-mod-porter` | The whole workflow: toolchain check and install, inventory, triage, API map, data migration, logic port, build, report |
| `horizon-port-ultra` | Only when you type `/horizon-port-ultra <mod.jar \| folder>` | Multi-agent mode. The session model (for example Opus) leads and plans; cheap workers (Haiku by default) port each task; reviewers check parity with the Java code; the lead wires the modules and runs the build-and-fix loop |

```
/horizon-port-ultra path/to/mod.jar
/horizon-port-ultra path/to/mod-src --reviewers sonnet --kind wasm --max-build 6
```

## What's inside

```
skills/horizon-mod-porter/
  SKILL.md                      workflow
  references/                   loaders & version eras, Horizon target, concept mapping,
                                data-format migration, multi-agent (ultracode) guide
  scripts/analyze_mod.py        inventory of a jar or source tree (reads bytecode, no decompiler)
  scripts/migrate_data.py       assets/ + data/ → 26.3 formats, with a list of files to review
  scripts/check_toolchain.py    cargo / rustc ≥ 1.95 / wasm target / cargo-horizon-mod (--install sets them up)
  workflows/horizon-port.js     Claude Code Workflow: port → review → build-and-fix
skills/horizon-port-ultra/
  SKILL.md                      the /horizon-port-ultra command
```

The scripts need only Python 3.9+ and the standard library.

## Install

Copy both folders from `skills/` into `~/.claude/skills/` (all projects) or into `<project>/.claude/skills/` (one project):

```powershell
git clone https://github.com/shadowfiendghoul/horizon-mod-porter
Copy-Item -Recurse horizon-mod-porter/skills/* "$env:USERPROFILE/.claude/skills/"
```

```bash
git clone https://github.com/shadowfiendghoul/horizon-mod-porter
cp -r horizon-mod-porter/skills/* ~/.claude/skills/
```

Or download the `.skill` files from the Releases page and add them to Claude.

To build ports you need Rust 1.95+ and `cargo-horizon-mod`. The skill installs whatever is missing on its first run, or you can do it yourself:

```
python ~/.claude/skills/horizon-mod-porter/scripts/check_toolchain.py --kind wasm --install
```

## Status (late November 2026)

- Horizon's mod API is experimental (`api = "0.2"`). Upstream `horizon-rust/horizon` was unreachable when this was written. `cargo-horizon-mod` is installed from the mod-API fork [`arismoko/horizon`](https://github.com/arismoko/horizon) until upstream is reachable again.
- The scripts were tested on real Forge and Fabric jars. The multi-agent workflow passed a dry run with mocked agents. A full end-to-end port against a live Horizon SDK has not been done yet. Issues and PRs are welcome.

## License

MIT
