# Java concept → Horizon approach

The right-hand column says **where to look**, not the exact symbol. The Horizon names exist only in the vendored SDK, so confirm each one there with `cargo horizon-mod hooks "<term>"` (add `--all` for non-hook API) and record it in `PORTING_NOTES.md`. The one hook confirmed in the public docs is `player_logged_in` with `PlayerLoggedInEvent`.

## Registries and content
| Java | Horizon |
|---|---|
| Simple block (`new Block(Properties.of()...)`), stairs, slabs, walls, fences, doors, trapdoors, pillars, lanterns, glass, leaves | Content: `data/<id>/horizon/block/<name>.json` with the nearest vanilla `template` (`minecraft:oak_stairs`, `minecraft:lantern` and so on) + blockstates/models/textures |
| Simple item, food, tool, armor with vanilla-like stats | Content: `data/<id>/horizon/item/<name>.json` with `template` (+ properties such as `rarity`); check in the SDK or content docs which stats can be overridden |
| Block with custom behaviour (`use`, `onPlace`, `randomTick`, `neighborChanged`, `entityInside`, redstone) | Part on the block → search: `"block use"`, `"random tick"`, `"neighbor"`, `"entity inside"` |
| Item with custom behaviour (`use`, `useOn`, `finishUsingItem`, `inventoryTick`, `hurtEnemy`) | Part on the item → `"item use"`, `"use on block"`, `"finish using"`, `"inventory tick"`, `"hurt enemy"` |
| Block entity (`BlockEntity` + ticker) | Block Part + Attachment on the block entity (saved state) + tick hook **(verify)** |
| Custom entity (`EntityType`, `Mob`, AI goals) | Entity behaviour Part on a vanilla-like entity template **(verify)**. Custom models and animation (GeckoLib) are probably tier C |
| Creative tab (`CreativeModeTab`, `ItemGroupEvents`) | `--all "creative tab"`; if missing, note it (items stay reachable via `/give`) |
| Sounds (`SoundEvent` registration + `sounds.json`) | `assets/<id>/sounds.json` + `.ogg` files; playing them from code → `--all "play sound"` |
| Effects, enchantments, damage types, paintings, banner patterns, trims | Data-driven in 26.3 (`data/<id>/enchantment/`, …). Port as data, and port effect *behaviour* through hooks |
| Custom recipe *type* or serializer (code) | Tier C unless the SDK has recipe Parts. Plain recipe JSON of vanilla types ports as data |
| Tags (`forge:`/`c:` and the mod's own) | Data: `data/<ns>/tags/<registry>/…`. Forge-era `forge:ingots/copper` becomes `c:ingots/copper` |

## Events (search terms for `cargo horizon-mod hooks`)
| Forge / NeoForge | Fabric API | Search |
|---|---|---|
| `PlayerEvent.PlayerLoggedInEvent` | `ServerPlayConnectionEvents.JOIN` | `player logged in` → `player_logged_in` (documented) |
| `PlayerEvent.PlayerLoggedOutEvent` | `ServerPlayConnectionEvents.DISCONNECT` | `player logged out` |
| `PlayerEvent.PlayerRespawnEvent`, `Clone` | `ServerPlayerEvents.AFTER_RESPAWN`, `COPY_FROM` | `respawn`, `clone` |
| `BlockEvent.BreakEvent` | `PlayerBlockBreakEvents.BEFORE/AFTER` | `block break` |
| `BlockEvent.EntityPlaceEvent` | `UseBlockCallback` (placement) | `block place` |
| `PlayerInteractEvent.RightClickBlock` | `UseBlockCallback.EVENT` | `right click block`, `use block` |
| `PlayerInteractEvent.RightClickItem` | `UseItemCallback.EVENT` | `use item` |
| `PlayerInteractEvent.EntityInteract` | `UseEntityCallback.EVENT` | `interact entity` |
| `AttackEntityEvent` | `AttackEntityCallback.EVENT` | `attack entity` |
| `LivingIncomingDamageEvent` / `LivingHurtEvent` / `LivingDamageEvent` | `ServerLivingEntityEvents.ALLOW_DAMAGE` | `damage`, `hurt` |
| `LivingDeathEvent` | `ServerLivingEntityEvents.AFTER_DEATH` | `death` |
| `LivingDropsEvent` | `LootTableEvents.MODIFY` / mixin | `drops` |
| `EntityJoinLevelEvent` | `ServerEntityEvents.ENTITY_LOAD` | `entity join`, `entity load` |
| `TickEvent.ServerTickEvent` / `ServerTickEvent.Post` | `ServerTickEvents.END_SERVER_TICK` | `server tick` |
| `TickEvent.PlayerTickEvent` / `PlayerTickEvent.Post` | (mixin or server tick + player loop) | `player tick` |
| `TickEvent.LevelTickEvent` | `ServerTickEvents.END_WORLD_TICK` | `level tick`, `world tick` |
| `ServerStartingEvent`, `ServerStartedEvent`, `ServerStoppingEvent` | `ServerLifecycleEvents.*` | `server started`, `server stopping` |
| `RegisterCommandsEvent` | `CommandRegistrationCallback.EVENT` | `--all command` |
| `ItemTooltipEvent` (client) | `ItemTooltipCallback.EVENT` | `tooltip` |
| `ServerChatEvent` | `ServerMessageEvents.*` | `chat` |
| `LootTableLoadEvent`, global loot modifiers | `LootTableEvents.MODIFY` | `loot` |
| `ClientTickEvent` | `ClientTickEvents.END_CLIENT_TICK` | `client tick` |
| `RenderGuiEvent`/`RenderGuiLayerEvent` | `HudRenderCallback` / HUD layers | `hud`, `overlay` |
| `InputEvent.Key`, `RegisterKeyMappingsEvent` | `KeyBindingHelper.registerKeyBinding` | `--all key` |

Cancellation: Forge `setCanceled(true)` and Fabric `return ActionResult.FAIL` / `return false` correspond to a writable or cancel field on the Horizon event. Check the SDK for the exact name, the priority and the order between mods. Never assume that an event can be cancelled.

## State, transfer, config
| Java | Horizon |
|---|---|
| Block entity NBT (`saveAdditional`/`load`), `CompoundTag` | Attachment on the block entity |
| Forge capability with custom data / NeoForge `AttachmentType` / Cardinal Components / Fabric attachments | Attachment on player, entity, block entity, chunk or level |
| `SavedData` (world-global data) | Level Attachment |
| Persisting across death (`copyOnDeath`, `PlayerEvent.Clone`) | Attachment options or a respawn hook **(verify)** |
| `IItemHandler`, `IFluidHandler`, `IEnergyStorage`, Fabric Transfer API, Team Reborn Energy | Capabilities (items, fluids, energy). Keep capacities and transfer rates |
| Item NBT or data components (1.20.5+) carrying custom data | Item Attachment or Part data **(verify)** |
| `ForgeConfigSpec`/`ModConfigSpec`, Cloth/AutoConfig, MidnightLib | Mod settings. Keep key names, defaults and ranges. Note client-only vs server options |

## Client, networking, world
| Java | Horizon |
|---|---|
| `BlockEntityRenderer`, `EntityRenderer`, custom `BakedModel`, shaders | Client rendering API **(verify)**. Static models port as JSON models. Dynamic rendering is often tier C |
| Particles (`ParticleType` + provider) | `--all particle`. Vanilla particle reuse is more likely to exist than custom particle types |
| Screens / `AbstractContainerMenu` GUIs | Probably tier C (stock API lacked a `ui` capability in late 2026). Fallbacks: chat/commands, vanilla container templates **(verify)** |
| Key bindings | Client keys API **(verify)** |
| Custom packets (`SimpleChannel`, `CustomPacketPayload`, Fabric networking) | Most packets only sync state, so check whether Attachments or hooks already sync it. If not, tier C: no networking API was documented |
| Setting blocks, spawning entities, explosions from code | Host methods **(verify)**. The stock API had limited world mutation in late 2026 |
| Worldgen (features, biomes, structures, biome modifiers) | Tier C: Horizon doesn't apply data-pack worldgen yet. Keep the JSON in the port for later and mark ⚠️ Deferred |
| Advancements, custom criteria | Data advancements aren't applied yet: ⚠️ Deferred |
| Commands (Brigadier) | `--all command`; datapack functions (`.mcfunction`) are a fallback for simple commands |
| Mixins | See `java-loaders.md` §6: describe the effect, then search for a hook moment with a writable field |

## When nothing fits
1. Search with other words. The search matches descriptions as well as names: `"when a player breaks"`, `"before damage"`.
2. Check for "Not on wasm" items that would cover it. If so, offer native, and say it means unsandboxed code pinned to a build.
3. Approximate (🟡), state the difference, and keep the numbers.
4. Otherwise ❌ or ⚠️, and propose an upstream `mod API: …` issue with a one-line use case.
