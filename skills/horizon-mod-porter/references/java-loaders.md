# Reading the source mod: loaders and version eras

This file helps you turn a Java mod into a feature list. For each loader it covers where things live and what the code idioms mean. Read the section for the mod's loader and era. `scripts/analyze_mod.py` reports both.

## Contents
1. Identify loader and Minecraft version
2. Legacy Forge (1.7.10 – 1.12.2)
3. Forge (1.13 – 1.20.x; also later Forge)
4. NeoForge (1.20.2+)
5. Fabric and Quilt
6. Mixins, access transformers, access wideners
7. Multi-loader projects and Kotlin
8. Decompiled and obfuscated code
9. Common libraries
10. Feature checklist

## 1. Identify loader and Minecraft version
| File | Loader |
|---|---|
| `META-INF/neoforge.mods.toml` | NeoForge 1.20.5+ |
| `META-INF/mods.toml` with `loaderVersion` and a `neoforge` dependency | NeoForge 1.20.2–1.20.4 |
| `META-INF/mods.toml` with `javafml` and a `forge` dependency | Forge 1.13+ |
| `mcmod.info` (JSON array) | Legacy Forge ≤1.12.2 |
| `fabric.mod.json` | Fabric (Quilt also loads these) |
| `quilt.mod.json` | Quilt |

The Minecraft version is in `[[dependencies.<modid>]] modId="minecraft" versionRange="[1.20.1,1.21)"` (TOML), in `depends.minecraft` (Fabric), or in `gradle.properties` as `minecraft_version` for source checkouts. Nested jars (`META-INF/jars/`, `META-INF/jarjar/`) are bundled libraries; list them, but don't port them wholesale.

## 2. Legacy Forge (1.7.10 – 1.12.2)
- Entry point: `@Mod(modid=...)` class with `@EventHandler` (`@Mod.EventHandler`) methods `preInit`/`init`/`postInit(FML*Event)`.
- Registration: `GameRegistry.register*` (1.7–1.11), `RegistryEvent.Register<Block>` (1.12). Blocks use **numeric metadata** (`getStateFromMeta`, `damage` values on items). After the 1.13 flattening every meta value is its own block or item id, or a blockstate property, so a block with 16 colour metas becomes 16 blocks.
- Tile entities: `TileEntity` plus `ITickable`. NBT in `readFromNBT`/`writeToNBT`.
- Side split: `@SidedProxy(clientSide=..., serverSide=...)`. The client proxy holds renderers and models.
- GUIs: `IGuiHandler`, `Container` and `GuiContainer`.
- Networking: `SimpleNetworkWrapper` and `IMessage`/`IMessageHandler`.
- Ore dictionary (`OreDictionary.registerOre("ingotCopper", ...)`) becomes tags (`c:ingots/copper`).
- Config: `Configuration` (`.cfg`) or the `@Config` annotation.
- Assets: lang in `en_US.lang` (`key=value`), item models in `models/item`, blockstate variants keyed by meta, textures at `textures/blocks`, `textures/items` (plural). Recipes are JSON only from 1.12; earlier ones live in code (`GameRegistry.addRecipe`), so rebuild those recipes from the code.

## 3. Forge (1.13 – 1.20.x)
- Entry point: `@Mod("modid")` class. Its constructor gets the mod event bus: `FMLJavaModLoadingContext.get().getModEventBus()`.
- Registration: `DeferredRegister.create(ForgeRegistries.BLOCKS, MODID)` and `RegistryObject<T>` fields (often in `ModBlocks`, `ModItems`, `ModEntities`, `ModBlockEntities`, `ModMenus`, `ModSounds`, `ModEffects`, `ModEnchantments` and `ModRecipes` classes). Each `register("name", ...)` call is one registry id.
- Events: `@SubscribeEvent` methods, in classes annotated `@Mod.EventBusSubscriber(bus = Bus.MOD | Bus.FORGE, value = Dist.CLIENT)` or registered with `MinecraftForge.EVENT_BUS.register(...)`. Mod-bus events are lifecycle and registration events; Forge-bus events are gameplay. `event.setCanceled(true)` and `event.setResult(...)` are the cancel and override mechanisms.
- Capabilities: `ICapabilityProvider`, `LazyOptional`, `Capability<IItemHandler|IFluidHandler|IEnergyStorage>`, `AttachCapabilitiesEvent`. Item, fluid and energy transfer → Horizon Capabilities. Custom data → Attachments.
- Networking: `SimpleChannel` (`NetworkRegistry.newSimpleChannel`), message classes with `encode`/`decode`/`handle`.
- Config: `ForgeConfigSpec.Builder` with `define`/`defineInRange`, registered with `ModLoadingContext.registerConfig(Type.COMMON|CLIENT|SERVER, ...)`.
- Data generation: `GatherDataEvent` providers. The output in `src/generated/resources` is what ships, so port the generated JSON, not the generator code.
- Client: `EntityRenderersEvent.RegisterRenderers`, `BlockEntityRenderer`, `MenuScreens.register`, `KeyMapping` with `RegisterKeyMappingsEvent`, and `ItemBlockRenderTypes.setRenderLayer` (cutout/translucent; from 1.19 often in model JSON as `render_type`).
- Mapping names: Mojang official mappings from about 1.17. Older code uses MCP names (`func_xxx`, `field_xxx` once decompiled).

## 4. NeoForge (1.20.2+)
Like Forge, with these differences:
- The mod constructor receives `IEventBus modBus` (and `ModContainer`). The game bus is `NeoForge.EVENT_BUS`. `@EventBusSubscriber` lost its `Bus` parameter in later versions.
- `DeferredRegister.Blocks`/`DeferredRegister.Items` (`registerSimpleBlock`, `registerSimpleItem`) and `DeferredHolder`/`DeferredBlock`/`DeferredItem`.
- **Data attachments** (`AttachmentType.builder(...).serialize(codec)`, `NeoForgeRegistries.ATTACHMENT_TYPES`, `entity.getData(TYPE)`) → Horizon Attachments, close to one to one in concept.
- **Capabilities rework** (1.20.3+): `BlockCapability`, `ItemCapability`, `EntityCapability`, `RegisterCapabilitiesEvent`, `Capabilities.ItemHandler.BLOCK`. Maps to Horizon Capabilities.
- **Networking**: `CustomPacketPayload` records with a `StreamCodec`, registered in `RegisterPayloadHandlersEvent` with `PayloadRegistrar.playToServer|playToClient`. There is no documented Horizon equivalent: tier C.
- Config: `ModConfigSpec`.
- 1.20.5+: **data components** replace item NBT (`DataComponentType`, `item.get(DataComponents.CUSTOM_DATA)`). Custom components on items → item Attachments or Part data **(verify)**.

## 5. Fabric and Quilt
- `fabric.mod.json`: `entrypoints.main` (`ModInitializer.onInitialize`), `entrypoints.client` (`ClientModInitializer`), `entrypoints.server`, `entrypoints["fabric-datagen"]`, `mixins: [...]`, `accessWidener`, `depends`.
- Registration is direct: `Registry.register(Registries.BLOCK, Identifier.of(MOD_ID, "name"), block)` (`new Identifier(...)` before 1.21; `Registry.BLOCK` before 1.19.3). There is often a `ModBlocks.initialize()` that is called only to force class loading.
- Events are Fabric API callbacks, always `X.EVENT.register(lambda)` or `XEvents.Y.register(...)`. Examples: `ServerTickEvents.END_SERVER_TICK`, `ServerLifecycleEvents.SERVER_STARTED`, `ServerPlayConnectionEvents.JOIN`, `PlayerBlockBreakEvents.BEFORE/AFTER`, `UseBlockCallback.EVENT`, `UseItemCallback.EVENT`, `AttackEntityCallback.EVENT`, `ServerLivingEntityEvents.ALLOW_DAMAGE/AFTER_DEATH`, `LootTableEvents.MODIFY`, `CommandRegistrationCallback.EVENT`, `ItemGroupEvents.modifyEntriesEvent`, `ClientTickEvents`, `HudRenderCallback` (now `HudLayerRegistrationCallback`/`HudElementRegistry`), `WorldRenderEvents`. A callback returning `ActionResult.FAIL`/`SUCCESS` (or `false` for `ALLOW_*`) is a cancel.
- Much of the behaviour hides in **mixins** (section 6). Fabric mods mix in far more than Forge mods do.
- Data: Cardinal Components API (`ComponentKey`, `ComponentRegistry`), Fabric data attachments (`AttachmentRegistry`, 1.20.5+).
- Transfer: Fabric Transfer API (`Storage<ItemVariant>`, `ItemStorage.SIDED`, `FluidStorage.SIDED`) and Team Reborn Energy.
- Networking: `PayloadTypeRegistry.playC2S/playS2C` and `ServerPlayNetworking.registerGlobalReceiver` (1.20.5+). Before that, `PacketByteBuf` with `ServerPlayNetworking.registerGlobalReceiver(Identifier, ...)`.
- Config: Cloth Config/AutoConfig, MidnightLib, YACL, owo-config.
- Mapping names: Yarn (`net.minecraft.block.Block`, `net.minecraft.util.Identifier`) or, in newer projects, Mojang mappings. Decompiled jars show intermediary names (`class_2248`, `method_9576`, `field_10124`).

## 6. Mixins, access transformers, access wideners
- Mixin configs (`*.mixins.json`) list `package`, `mixins` (both sides), `client` and `server`. Each mixin class is `@Mixin(TargetClass.class)` with `@Inject(method=..., at=@At("HEAD"|"RETURN"|...), cancellable=true)`, `@Redirect`, `@ModifyVariable`, `@ModifyArg`, `@ModifyReturnValue`/`@WrapOperation` (MixinExtras), `@Overwrite`, `@Accessor` or `@Invoker`.
- For each mixin, write one sentence: "when X happens in vanilla, it also does / instead does Y". That sentence is what you port. Then look for a Horizon hook at that moment (`cargo horizon-mod hooks`), with a writable field or cancellation that gives Y.
- `@Accessor`/`@Invoker` mixins, access transformers (`META-INF/accesstransformer.cfg`) and access wideners only expose private vanilla fields and methods. They are not features: find what the code does with the field.
- Client-only mixins that tweak rendering (`GameRenderer`, `LevelRenderer`, `ItemRenderer`, `InGameHud`/`Gui`) are almost always tier C.

## 7. Multi-loader projects and Kotlin
- Architectury or MultiLoader-Template layout: `common/` holds the logic; `fabric/`, `forge/`, `neoforge/` hold the glue. Port from `common/` and read the glue only to see which events the common code is wired to.
- Architectury API (`dev.architectury.event.events.common.*`, `RegistrySupplier`) wraps loader APIs. Map its events the same way.
- Kotlin mods (`fabric-language-kotlin`, `KotlinForForge`): `object` singletons are registries, `by lazy`/`by registerObject` are deferred registrations, and extension functions are helpers. Read them like Java.

## 8. Decompiled and obfuscated code
- Decompile into a fresh directory (Vineflower handles modern Java best). Don't run anything from the jar.
- Names: `m_12345_`/`f_12345_` (SRG), `func_12345_a`/`field_12345_a` (MCP-era SRG) and `method_1234`/`class_1234` (Fabric intermediary) are vanilla members. Work out what they are from context: the string constants, the types and the call sites. You can also look them up in the mappings for that version (Parchment, Yarn, linkie.shedaniel.dev) if the user is fine with a web lookup.
- The mod's own classes keep their names, so its package (for example `com.author.modname`) is what to read.

## 9. Common libraries (don't port the library; port what the mod uses)
| Library | Used for | Horizon direction |
|---|---|---|
| Fabric API / Forge / NeoForge | Events, registries | Hooks, Parts |
| Architectury | Cross-loader wrappers | As the wrapped loader API |
| GeckoLib | Animated entity, block and armor models (`.geo.json`, `.animation.json`) | Likely tier C (custom models and animation) **(verify client rendering API)** |
| Curios / Trinkets / Accessories | Extra equipment slots | Tier C unless the SDK has slots |
| Patchouli / Modonomicon | In-game books | Tier C, or a written book via commands/data |
| Cloth Config / YACL / MidnightLib | Config screens | Mod settings |
| Cardinal Components | Data on entities and worlds | Attachments |
| TerraBlender / Biolith | Biome injection | Tier C (no worldgen) |
| JEI / REI / EMI plugins | Recipe viewers | Drop (no Horizon equivalent needed) |

## 10. Feature checklist (walk the mod against this)
- Blocks: shape, hardness and resistance, tool and harvest level, light, sounds, waterlogging, blockstate properties, random ticks, redstone, interaction (use), drops.
- Items: stack size, durability, food, tool and armor stats, use action, tooltips, enchantability, rarity.
- Block entities: ticking, inventory, persistence, comparator output, GUI.
- Entities: type, size, attributes, AI goals, spawn rules, renderer and model, loot.
- Effects, enchantments, potions, damage types (data-driven in newer versions).
- Recipes, including custom recipe types and serializers (custom types are code, not only JSON).
- Loot tables and loot modifiers (Forge `IGlobalLootModifier`, Fabric `LootTableEvents`).
- Worldgen: ores, features, structures, biomes.
- Commands (Brigadier `CommandDispatcher` registration).
- Advancements, criteria triggers.
- Client: renderers, particles, HUD overlays, screens, key bindings, sounds, shaders.
- Networking: every packet, which side sends it and why.
- Config: every option, its default and range.
