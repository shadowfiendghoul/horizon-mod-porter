# Migrating assets/ and data/ to 26.3 for Horizon

Horizon reads **vanilla 26.3 formats**. Mods from older versions need their JSON and folder layout upgraded. Do the mechanical part with `scripts/migrate_data.py`, then go through the files it flags by hand.

**Ground truth:** before hand-editing any kind of file, open a vanilla 26.3 file of the same kind and copy its shape. Use the data `horizon-prepare` produced from the user's jar, or `data/minecraft/…` and `assets/minecraft/…` inside a 26.3 jar. The changelog below is a memory aid. Formats after 1.21.4 are not listed in detail here, so diff against vanilla.

## 1. Ids and namespaces
- A Horizon mod id must match `[a-z0-9_]{1,64}`. Java mod ids may contain `-` (Fabric) or uppercase letters (old Forge). Normalise them: lowercase, `-` → `_`, strip everything else.
- **Keep the original resource namespace** when the files use it (`assets/oldns/`, `data/oldns/`) and something else refers to it (other mods, packs, saved worlds, commands). Declare it in `namespaces = ["oldns"]` in the manifest. If the namespace isn't valid there, or the user wants a clean id, rename it with `migrate_data.py --namespace-map oldns=newid`. That rewrites the folder names, the `"oldns:…"` and `"#oldns:…"` strings in JSON, and the lang keys `block.oldns.x` → `block.newid.x`.
- `minecraft`, `c` and `horizon` can't be listed in `namespaces`. A mod that adds entries to `c:` or `minecraft:` tags (such as `minecraft:mineable/pickaxe`) still ships those files under `data/c/` or `data/minecraft/`. Check that Horizon loads them **(verify)**. If it doesn't, the block loses its tool requirement, so mark that in the report.

## 2. Version changelog (upgrade everything newer than the source version)
**1.13 "flattening"** (from 1.12.2 and older)
- Numeric ids and metadata are gone. Every meta variant becomes its own block or item id (`wool:3` → `light_blue_wool`), or a blockstate property. Make a table of old id:meta → new id.
- Lang `en_US.lang` (`key=value`) becomes `en_us.json`. The script converts this. Old keys such as `tile.modid.name.name` should become `block.modid.name`; `item.modid.name.name` becomes `item.modid.name`.
- Texture and model folders: `textures/blocks` → `textures/block`, `textures/items` → `textures/item`, `models/blocks` → `models/block`. The script renames these and also rewrites references inside models.
- Blockstates keyed by meta (`"normal"`, `"inventory"`, `"meta=3"`) must be rewritten by hand into property variants (`""`, `"facing=north"`).
- Recipes defined in code (`GameRegistry.addRecipe`) must be written as JSON by hand.
- The ore dictionary becomes tags (`c:ingots/copper`).

**1.14 – 1.20.4**: mostly additive. Recipe `category` fields and `show_notification` are optional. `forge:` common tags become `c:` (NeoForge and Fabric agreed on `c:` in 1.21). The script reports `forge:` tags; replace them with `c:` equivalents.

**1.20.5**: item **data components** replace item NBT.
- Recipe results: `{"item": "x", "count": 2}` → `{"id": "x", "count": 2}`. A string result becomes `{"id": "x"}`. The script does this.
- Loot functions `set_nbt` → `set_components` / `set_custom_data`, and `copy_nbt` → `copy_custom_data` / `copy_components`. The script flags these, because the payloads differ.
- NBT item predicates in advancements and recipes become component predicates. These are flagged.

**1.21**: registry folders become singular. The script renames them:
`recipes→recipe`, `loot_tables→loot_table`, `advancements→advancement`, `structures→structure`, `functions→function`, `predicates→predicate`, `item_modifiers→item_modifier`, `tags/blocks→tags/block`, `tags/items→tags/item`, `tags/fluids→tags/fluid`, `tags/entity_types→tags/entity_type`, `tags/game_events→tags/game_event`, `tags/functions→tags/function`.
Enchantments become data-driven (`data/<ns>/enchantment/*.json`), so a code enchantment needs a JSON definition plus hooks for its behaviour.

**1.21.2**: recipe ingredients become plain strings. `{"item": "x"}` → `"x"`; `{"tag": "t"}` → `"#t"`; a list of item alternatives → a list of strings. A list that mixes tags and items can't be expressed and is flagged. The script does this for `key`, `ingredients`, `ingredient`, `base`, `addition` and `template`.

**1.21.4**: **item model definitions**. Every item needs `assets/<ns>/items/<name>.json`:
```json
{ "model": { "type": "minecraft:model", "model": "<ns>:item/<name>" } }
```
The script creates one for each `models/item/<name>.json` that lacks one. Old model `overrides` (custom predicates for bows, compasses and so on) must be redone by hand as `select`/`condition`/`range_dispatch` definitions, and the script flags them.

**After 1.21.4, up to 26.3**: diff against vanilla. Horizon's asset decoder targets the **26.3 model format**, so if Horizon rejects a model, compare it with a vanilla 26.3 model of the same kind.

## 3. Loader-specific data the script flags (fix by hand)
- `forge:conditions`, `neoforge:conditions` and `fabric:load_conditions` in recipes and loot. Evaluate them: either remove the condition (the dependency exists or doesn't) or drop the file.
- Recipe `type`s outside `minecraft:` (custom serializers, `forge:`/`neoforge:` shapes such as `neoforge:conditional`). These are code, so they are tier C unless the SDK supports custom recipe types. Convert to a vanilla type when the result is equivalent.
- Model `"loader": "forge:obj" | "neoforge:composite" | "fabric:…"`: custom model loaders. Bake the model to plain cuboids or mark it tier C.
- `data/<ns>/forge/biome_modifier`, `neoforge/biome_modifier`, `worldgen/**`: Horizon doesn't apply worldgen yet. Keep the files and mark them ⚠️ Deferred.
- `global_loot_modifiers` (Forge/NeoForge): code-backed, so port them through loot hooks.
- GeckoLib `geo/` and `animations/` folders: not vanilla, so they are tier C.

## 4. Blocks and items for Horizon
For each registered block or item (the lang keys and blockstate files list them):
1. Pick the vanilla template with the same *behaviour*: material and sound, hardness, tool, light, transparency, shape family (stairs, slab, door, pane, lantern, crop…).
2. Write `data/<id>/horizon/block/<name>.json` and `data/<id>/horizon/item/<name>.json` (block items may come from the block; check what `cargo horizon-mod new` generates).
3. Make sure that the blockstate, block model, item model definition, texture and lang entry all exist under the same namespace.
4. If no template fits (a custom shape with custom logic), the block needs a Part (tier B), or gets the nearest shape and is marked 🟡.

## 5. Final check
- Run `cargo horizon-mod check`.
- Look for broken references with this check: every model `parent` and `textures` value resolves to a file in the mod or in vanilla, every lang key matches a registered id, and every loot table and recipe output names an existing item. A quick script over the JSON is worth writing for big mods.
