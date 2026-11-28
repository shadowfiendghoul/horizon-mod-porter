---
name: horizon-port-ultra
description: Multi-agent port of a Java Minecraft mod (Forge, NeoForge, Fabric, Quilt) to Horizon, the Rust reimplementation of Minecraft 26.3. The session model leads and plans, and cheap worker agents (Haiku by default) rewrite the code through the horizon-port workflow. Requires the horizon-mod-porter skill. Runs only when the user types /horizon-port-ultra.
argument-hint: <mod.jar | source folder> [--workers haiku|sonnet] [--reviewers haiku|sonnet] [--kind wasm|native|content] [--max-build N]
disable-model-invocation: true
---

# /horizon-port-ultra

Arguments: `$ARGUMENTS`

Typing this command is the user's explicit opt-in to multi-agent orchestration. In the porting phase, call the **Workflow** tool as described below; don't ask again whether to use agents. You (the session model) are the **lead**: you make every judgment call, and the workers only carry out a concrete plan.

## 1. Parse the arguments
- The source is the first argument that isn't a flag: a mod `.jar` or a source folder. If no path is given, use the `.jar`, `.zip` or folder the user attached to the message. If there is neither, or the path doesn't exist, ask the user with AskUserQuestion. Don't guess from the disk.
- The Horizon project is created in the current working folder, as a subfolder named after the mod id, unless the user says otherwise.
- `--workers <model>` sets `workerModel` (default `haiku`), and `--reviewers <model>` sets `reviewModel` (default `haiku`). The integrator always runs on your model.
- `--kind` forces the mod kind; otherwise decide it during triage (WASM by default). `--max-build N` sets `maxBuildRounds` (default 4).
- Ignore unknown flags, and mention them in your first message.

## 2. Load the porting skill
Invoke the Skill tool with `horizon-mod-porter`. Its "Base directory for this skill" is the `skillDir` used below. If the skill isn't installed, stop and tell the user that this command needs the horizon-mod-porter skill. Then read, in full, `<skillDir>/SKILL.md` (already loaded) and `<skillDir>/references/ultracode.md`. They define every step below. This file only sets the order and the checkpoints.

## 3. Lead work (inline, no workflow yet)
1. **Toolchain**: run `python <skillDir>/scripts/check_toolchain.py --kind <kind> --install` in the background. It installs whatever is missing (Rust update, WASM target, `cargo-horizon-mod`); the user asked for this, so don't stop to ask. Keep doing the inventory (item 2) while it runs. The workflow's build phase needs the toolchain, so check the script's final result before step 5. If Rust itself is missing, or an install failed, show the user the message and wait for them to fix it or to say to proceed without a build. In that case, port only up to the plan and say so.
2. **Inventory and triage**: SKILL.md steps 1–2 (`analyze_mod.py`, the feature list, tiers A/B/C).
3. **Project and API map**: SKILL.md step 3. Create the project and read `.horizon/sdk/`. Write `PORTING_NOTES.md` with exact SDK signatures, the conventions, and each tier C decision (skipped or approximated).
4. **Data**: SKILL.md step 4, running `migrate_data.py` yourself. Only the flagged files become worker tasks.
5. **Shared types**: write any types several tasks need into lead-owned files (for example `src/shared.rs`), and list them in `sharedFiles`.
6. **Plan**: write `<modDir>/port-plan.json` following `ultracode.md`: unique task ids, disjoint files, flat layout `src/features/<task_id>.rs`, and `apiSymbols` for every logic task.

## 4. Checkpoint (one question, then go)
Show the user, briefly:
- the triage: what ports fully, what gets approximated, what is lost;
- the plan: the number of tasks and what each kind of task does, the models (workers, reviewers, integrator), and a rough agent count. That is about 2–6 agents per task (port, review, up to 2 fix rounds), plus 1 integrator per build round, plus one build fixer per failing task per round.

Ask once with AskUserQuestion: start, adjust the plan, or stop. If the user wants changes, apply them to the plan and ask again. This is the last point where the user can cut what the run will spend.

## 5. Run the workflow
Call **Workflow** with:
- `scriptPath`: `<skillDir>/workflows/horizon-port.js`
- `args`: the parsed content of `port-plan.json` as a JSON value, not a string

Tell the user in one line that it is running and that the notification will come when it is done. Don't poll. If it gets interrupted, re-launch it with the same `scriptPath` and `resumeFromRunId`.

## 6. After the run (inline)
Follow the "After the workflow" section of `ultracode.md` in full:
- re-read every file in `postReviewEdits`, every task with `reviewed: false`, and every file with open issues;
- grep for `todo!(`, `unimplemented!(`, empty bodies and `TODO(horizon-port)`;
- check that every export is wired and that `build.unwired` is empty;
- build the mod yourself.

Fix what you can. Then write the SKILL.md step 7 port report. In it, say which tasks the workers did, what you fixed afterwards, and what was not verified (for example, not run in game).
