# Multi-agent porting (ultracode / Workflow)

In this mode, the session model (for example Opus 5.5) is the **lead**. It does the work that needs judgment: inventory, triage, the API map, the task plan, and the final check. Cheap **workers** (Haiku 5.5 by default) do the bulk rewriting through `workflows/horizon-port.js`. The split works because the lead turns every hard decision into explicit instructions before any worker starts. A worker that has to guess an API name or decide whether a feature is feasible will get it wrong. A worker given the Java file, its own target files, and the exact SDK signatures usually gets it right.

## When to use it
- The user opted into multi-agent work: they wrote **ultracode**, or asked in their own words for a workflow, agents, or "Haiku agents rewrite it". This mode spends many agents, so never start it on your own.
- The mod is big enough to split: about 5 or more independent features, or hundreds of data files to fix by hand. For a small mod, port it yourself; the workflow overhead isn't worth it.

## What the lead does before launching (inline, not in the workflow)
1. Steps 0–2 of SKILL.md: run the toolchain check, the inventory and the triage. Show the user the triage and get a go-ahead on what will be lost.
2. Step 3: create the project, read the SDK, and write `PORTING_NOTES.md`. In this mode the notes are the workers' main source, so make them concrete:
   - for every Horizon symbol a worker will use, the **exact signature copied from the SDK**, not paraphrased;
   - the conventions: module layout (`src/features/<task_id>.rs`), naming, how constants cite their Java source;
   - the tier C decisions: what is approximated and what is skipped, so that workers don't try to invent it.
3. Step 4: run `migrate_data.py` yourself. Only the files it flags become worker tasks.
4. Lay out the crate so that each task owns separate files. Use the flat layout `src/features/<task_id>.rs`; the script rejects tasks that own a `mod.rs`. The integrator agent owns `src/lib.rs`, `Cargo.toml`, `horizon-mod.toml` and the module declarations.
5. **Shared types first.** When several tasks need the same thing (an Attachment such as a chest inventory, a tier table, ids, a settings struct), write it yourself before launch in a lead-owned file such as `src/shared.rs`. List that file in `sharedFiles` (read-only for every agent), and put the exact item paths in the notes and in each dependent task's `apiSymbols`. Without this, concurrent workers each invent their own copy, or guess `crate::features::<other>::Name` paths that don't exist.
6. Write `port-plan.json` (format below) into the mod folder, show the user a short summary (task count, models, what each worker does), then launch.

## Splitting into tasks (what makes Haiku succeed)
- One player-visible feature per logic task, with 1–3 target files and at most about 300 lines of Java to read. Split anything bigger.
- Data tasks: one kind of fix per task (for example "loot tables using set_nbt", "recipes with forge: tags"), at most about 15 files each.
- Content-definition tasks (`data/<id>/horizon/block|item/*.json`): batches of at most about 20 blocks, with the Java block properties summarised in `instructions`, so that the worker picks templates from facts.
- Fill in `apiSymbols` for every logic task. An empty `apiSymbols` on a logic task is a sign that you haven't done step 3 for it yet.
- Every file belongs to exactly one task, and task ids are unique. The script refuses plans that break either rule, because concurrent workers would overwrite each other.
- Write each tier C decision into the notes ("GUI: skipped, no ui API"). Reviewers are told that documented skips and honest `TODO(horizon-port)` gaps are not defects. Without that note, a reviewer pushes the worker to implement something that cannot be built.
- Put the Java paths in `javaSources` (source checkout or decompiled output), so that workers don't search for them.

## `port-plan.json`
```json
{
  "modDir": "C:/mods/ironchest-horizon",
  "notesPath": "C:/mods/ironchest-horizon/PORTING_NOTES.md",
  "skillDir": "<this skill's base directory>",
  "kind": "wasm",
  "vanillaRef": "C:/horizon/prepared/data",
  "workerModel": "haiku",
  "reviewModel": "haiku",
  "integratorModel": null,
  "maxFixRounds": 2,
  "maxBuildRounds": 4,
  "sharedFiles": ["src/shared.rs"],
  "tasks": [
    {
      "id": "chest_upgrade_item",
      "kind": "logic",
      "feature": "Chest upgrade items convert a placed chest in place, keeping its contents",
      "description": "Right-click a chest of tier N with the N→N+1 upgrade: replaces the block, moves inventory, consumes the item",
      "javaSources": ["C:/mods/ironchest-src/src/main/java/com/progwml6/ironchest/common/item/ChestUpgradeItem.java"],
      "files": ["src/features/chest_upgrade_item.rs"],
      "apiSymbols": ["<exact signatures copied from the SDK>"],
      "instructions": "Expose pub fn on_use_on_block(...) for the integrator. Tier table is in PORTING_NOTES.md §Tiers.",
      "acceptance": "Upgrading keeps all 27..108 slots; the wrong tier does nothing and is not consumed"
    }
  ]
}
```
Fields:
- `kind`: `wasm`, `native` or `content`. With `content`, workers are told to write JSON and assets only, the integrator wires no code, and `integratorFiles` defaults to `["horizon-mod.toml"]`.
- `buildCommand` (optional): defaults to `cargo horizon-mod build --wasm` for WASM mods and `cargo horizon-mod build` otherwise.
- `integratorFiles` (optional): defaults to `["src/lib.rs", "Cargo.toml", "horizon-mod.toml"]` for code mods.
- `sharedFiles` (optional): lead-written files that every agent may read but none may edit.
- Task `kind`: a free label (`logic`, `data`, `content`); the workers see it.
- `integratorModel`: `null` or omitted means the session (lead) model. That is the right default, because wiring the modules and fixing build errors across files needs the stronger model.

Model names are passed through to the Workflow `model` option. `haiku`, `sonnet` and `opus` are tier aliases (latest model of each tier), so `haiku` means Haiku 5.5 here. Set `reviewModel` to `sonnet` when parity matters more than cost. The phase details in the permission dialog show the defaults, and the workflow's first log line shows the models actually used.

## Launching
Call the Workflow tool with:
- `scriptPath`: `<this skill's base directory>/workflows/horizon-port.js`
- `args`: the plan object itself, as a JSON value, not a string. Read `port-plan.json` and pass its parsed content.

What runs:
1. **Port** (pipeline, one worker per task): the worker reads the Java code, the notes and the shared files, writes only its own files, and returns `exports` (what the integrator must wire up) and `gaps`.
2. **Review**, per task, as soon as that task's port finishes: a reviewer agent compares the result with the Java code and the notes. It reports issues by category (`invented_api`, `number`, `behaviour`, `side`, `format`, `scope`, `stub`) and severity. Blocker and major issues go back to the worker, together with its previous report, for up to `maxFixRounds` rounds. Reports are merged, so exports and gaps are never lost. For a task the worker reported as `blocked`, only `invented_api`, `scope` and `stub` issues are sent back.
3. **Build**, after all tasks: the integrator agent (lead model) wires the modules and runs `cargo horizon-mod check` and the build. In every round it is told which files it owns, gets the full export list, and hears how the previous round's errors were routed. Errors in task files go to one fixer **per task**, never two fixers on one task. Errors in files no task owns go back to the integrator. Absolute error paths are mapped back to relative ones. The last round never starts fixers whose work no build would check.

The workflow returns:
- `build`: `ok`, `rounds`, `output`, `unwired` exports and the remaining `errors`;
- `tasks[]`: status, summary, files, exports, gaps, `reviewed` and `openIssues` for each task;
- `postReviewEdits`: the files that build fixers changed after review, with their replies;
- `missingTasks`.

If the run is interrupted, re-launch with `resumeFromRunId`: finished agents come from the cache.

## After the workflow (lead, inline)
1. Read the result. Don't trust the reported statuses on their own. Open these files: every file with open issues, every task with `reviewed: false` or a `partial`/`blocked` status, **every file in `postReviewEdits`** (build fixers ran after review, so nobody checked them), and a sample of the rest.
2. Hunt for hidden stubs: grep the crate for `todo!(`, `unimplemented!(`, `TODO(horizon-port)` and empty `pub fn` bodies. A `TODO(horizon-port)` is an honest gap for the report; the others are bugs you need to fix.
3. Check the wiring: every `exports[].item` must be referenced from the integrator's files, and `build.unwired` must be empty. Dead-code warnings in the build output point to unwired features.
4. Run `cargo horizon-mod check` and the build yourself, so that "it builds" is something you saw.
5. Do step 6 (verify in game, or give the user a manual test list) and step 7 (the report). Mention in the report which tasks the workers did and which ones you fixed.
