export const meta = {
  name: 'horizon-port',
  description: 'Port a Java Minecraft mod to Horizon from a lead-written plan: cheap workers port each task, reviewers check parity, then a build-and-fix loop',
  whenToUse: 'After the horizon-mod-porter skill (lead model) has written port-plan.json: inventory, triage, API map and disjoint file ownership per task',
  phases: [
    { title: 'Port', detail: 'one worker per task (plan.workerModel, default haiku), writes only its own files' },
    { title: 'Review', detail: 'parity check against the Java source (plan.reviewModel, default haiku), then targeted fixes' },
    { title: 'Build', detail: 'integrator (session model) wires modules and builds; errors fan out to workers, one agent per task' },
  ],
}

// ------------------------------------------------------------------ args / plan
// args = the port plan object described in references/ultracode.md (pass it as a JSON value, not a string).
const plan = (typeof args === 'string') ? JSON.parse(args) : (args || {})
const tasks = Array.isArray(plan.tasks) ? plan.tasks : []
if (!plan.modDir || !plan.notesPath || !tasks.length) {
  throw new Error('args must be the port plan {modDir, notesPath, skillDir, kind, tasks:[...]} — see references/ultracode.md')
}
const norm = p => String(p).replace(/\\/g, '/').replace(/^\.\//, '')
const modDir = norm(plan.modDir).replace(/\/+$/, '')
const notesPath = plan.notesPath
const skillDir = plan.skillDir || '(skill directory not given)'
const kind = plan.kind || 'wasm'
if (!['wasm', 'native', 'content'].includes(kind)) throw new Error(`plan.kind must be wasm, native or content (got ${kind})`)
const isCode = kind !== 'content'
const W = plan.workerModel || 'haiku'
const R = plan.reviewModel || 'haiku'
const I = plan.integratorModel || undefined // undefined → session (lead) model
const maxFix = Number.isInteger(plan.maxFixRounds) ? plan.maxFixRounds : 2
const maxBuild = Number.isInteger(plan.maxBuildRounds) ? Math.max(1, plan.maxBuildRounds) : 4
const buildCmd = plan.buildCommand || (kind === 'wasm' ? 'cargo horizon-mod build --wasm' : 'cargo horizon-mod build')
const integratorFiles = (plan.integratorFiles || (isCode ? ['src/lib.rs', 'Cargo.toml', 'horizon-mod.toml'] : ['horizon-mod.toml'])).map(norm)
const sharedFiles = (plan.sharedFiles || []).map(norm) // lead-written before launch, read-only for every agent

// Relative path inside the mod folder (strips an absolute mod-dir prefix, case-insensitively).
function rel(p) {
  let f = norm(p)
  if (f.toLowerCase().startsWith(modDir.toLowerCase() + '/')) f = f.slice(modDir.length + 1)
  return f.replace(/^\/+/, '')
}

// File ownership must be disjoint: workers run concurrently in the same folder.
const owner = {}   // relative file -> task object
const seenIds = new Set()
for (const t of tasks) {
  if (!t.id || !Array.isArray(t.files) || !t.files.length) throw new Error(`task ${t.id || '(no id)'} needs an id and a non-empty files list`)
  if (seenIds.has(t.id)) throw new Error(`duplicate task id ${t.id}; ids must be unique`)
  seenIds.add(t.id)
  t.files = t.files.map(rel)
  for (const f of t.files) {
    if (owner[f]) throw new Error(`file ${f} is owned by both ${owner[f].id} and ${t.id}; give each file to exactly one task`)
    if (integratorFiles.includes(f)) throw new Error(`file ${f} (task ${t.id}) belongs to the integrator; list it in the task's exports instead`)
    if (sharedFiles.includes(f)) throw new Error(`file ${f} (task ${t.id}) is a lead-owned shared file; tasks may only read it`)
    if (/(^|\/)mod\.rs$/.test(f)) throw new Error(`file ${f} (task ${t.id}): use the flat layout src/features/<task_id>.rs; mod.rs files belong to the integrator`)
    owner[f] = t
  }
}
log(`${tasks.length} tasks, ${Object.keys(owner).length} owned files · kind=${kind} · workers=${W} reviewers=${R} integrator=${I || 'session model'}`)

// ------------------------------------------------------------------ prompts
const KIND_RULE = {
  wasm: 'This is a WASM mod: no unsafe, no std::fs / std::net / threads, nothing the SDK marks "Not on wasm".',
  native: 'This is a native mod: still use the mod API, not game internals, unless the porting notes say otherwise.',
  content: 'This is a CONTENT mod: JSON data and assets only. Write no Rust code and no Cargo files.',
}[kind]

const RULES = `You are one worker in a multi-agent port of a Java Minecraft mod to Horizon, a Rust reimplementation of Minecraft Java Edition 26.3.
Mod project folder: ${modDir}
Porting notes written by the lead (Java symbol → Horizon API, decisions, conventions, what is approximated or skipped): ${notesPath} — read it first.
Skill references (formats, concept mapping): ${skillDir}/references/
Mod kind: ${kind}.${sharedFiles.length ? `\nShared files written by the lead (read and use their items; never edit them): ${sharedFiles.join(', ')}` : ''}

Rules — they exist because other agents edit other files in the same folder at the same time:
1. Write ONLY the files listed under "Your files" (paths are relative to the mod folder). Never edit any other file — not src/lib.rs, mod.rs files, Cargo.toml, horizon-mod.toml, shared files, or another task's files. Don't create extra files. The integrator wires modules together afterwards from your "exports".
2. Use only Horizon API names that appear in the porting notes, in the shared files, or in the SDK source under ${modDir}/.horizon/sdk/. Never guess an API name, signature or field. If what you need does not exist, write \`// TODO(horizon-port): <what is missing>\` at that spot (in JSON: leave the field out and report it), keep the rest working, and list it in "gaps". Never use todo!() or unimplemented!() and never leave a function body empty to make things compile.
3. Keep gameplay numbers identical to the Java source (damage, durations, tick intervals at 20 ticks/s, chances, ranges, stack sizes, capacities). Put them in named constants with a comment citing the Java file and member.
4. Do not run cargo build/check/run, do not install anything and do not use the network: the integrator builds once every worker is done, and parallel builds would block each other.
5. ${KIND_RULE}
6. JSON data files use vanilla 26.3 formats${plan.vanillaRef ? ` — compare with the vanilla files under ${plan.vanillaRef}` : ''}; see ${skillDir}/references/data-migration.md.`

function describeTask(t, onlyFiles) {
  return [
    `Task id: ${t.id}`,
    `Kind: ${t.kind || (isCode ? 'logic' : 'data')}`,
    `Feature: ${t.feature || t.id}`,
    t.description ? `What it does in the Java mod: ${t.description}` : '',
    `Java sources to read: ${(t.javaSources || []).join(', ') || '(none)'}`,
    `Your files (write only these): ${(onlyFiles || t.files).join(', ')}`,
    t.apiSymbols && t.apiSymbols.length ? `Horizon API to use (resolved by the lead):\n- ${t.apiSymbols.join('\n- ')}` : '',
    t.instructions ? `Lead's instructions:\n${t.instructions}` : '',
    t.acceptance ? `Done when: ${t.acceptance}` : '',
  ].filter(Boolean).join('\n')
}

const PORT_SCHEMA = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['done', 'partial', 'blocked'] },
    filesWritten: { type: 'array', items: { type: 'string' } },
    summary: { type: 'string', description: 'what was ported and how, 2-5 sentences' },
    exports: {
      type: 'array',
      description: 'ALL items the integrator must wire up for this task (pub fns, structs, hook handlers, Part registrations), with exact Rust paths; empty for JSON-only tasks',
      items: { type: 'object', properties: { file: { type: 'string' }, item: { type: 'string' }, purpose: { type: 'string' } }, required: ['file', 'item', 'purpose'] },
    },
    gaps: { type: 'array', items: { type: 'string' }, description: 'ALL behaviour not ported or approximated for this task, and why' },
  },
  required: ['status', 'filesWritten', 'summary', 'exports', 'gaps'],
}

const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    ok: { type: 'boolean' },
    issues: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          file: { type: 'string' },
          category: { type: 'string', enum: ['invented_api', 'number', 'behaviour', 'side', 'format', 'scope', 'stub'] },
          problem: { type: 'string' },
          fix: { type: 'string' },
          severity: { type: 'string', enum: ['blocker', 'major', 'minor'] },
        },
        required: ['file', 'category', 'problem', 'fix', 'severity'],
      },
    },
  },
  required: ['ok', 'issues'],
}

const BUILD_SCHEMA = {
  type: 'object',
  properties: {
    ok: { type: 'boolean', description: 'true only if check and build both succeeded in this round' },
    output: { type: 'string', description: 'path of the built .hmod, or the last 40 lines of failing output' },
    unwired: { type: 'array', items: { type: 'string' }, description: 'exports you could not wire, and why' },
    errors: {
      type: 'array',
      description: 'remaining errors, one per error, file path relative to the mod folder',
      items: { type: 'object', properties: { file: { type: 'string' }, message: { type: 'string' } }, required: ['file', 'message'] },
    },
  },
  required: ['ok', 'output', 'unwired', 'errors'],
}

// Merge a fix report into the previous one so nothing the fixer forgot to repeat is lost.
function mergeReports(prev, next) {
  if (!next) return prev
  const key = e => `${rel(e.file)}::${e.item}`
  const exp = {}
  for (const e of [...(prev.exports || []), ...(next.exports || [])]) exp[key(e)] = e
  return {
    status: next.status,
    summary: next.summary || prev.summary,
    filesWritten: [...new Set([...(prev.filesWritten || []), ...(next.filesWritten || [])].map(rel))],
    exports: Object.values(exp),
    gaps: [...new Set([...(prev.gaps || []), ...(next.gaps || [])])],
  }
}

// ------------------------------------------------------------------ stages
async function portStage(task) {
  return agent(`${RULES}\n\n${describeTask(task)}\n\nPort this task now. Read the Java sources, the porting notes and the shared files, write your files, then report.`,
    { label: `port:${task.id}`, phase: 'Port', model: W, schema: PORT_SCHEMA })
}

async function reviewFixStage(port, task) {
  if (!port) return { task, port: null, review: null, reviewed: false, note: 'worker failed or was skipped' }
  let review = null
  let reviewed = false
  for (let round = 0; round <= maxFix; round++) {
    const r = await agent(`${RULES}\n\nYou are the REVIEWER for this task, not its author. Do not edit any file.\n${describeTask(task)}\n\nWorker's report:\n${JSON.stringify(port)}\n\nCompare the files the worker wrote with the Java sources and the porting notes. Report:
- invented_api (blocker): any Horizon name not found in the notes, the shared files or the SDK under ${modDir}/.horizon/sdk/ — open the SDK to check;
- number: a gameplay value that differs from Java;
- behaviour: logic that differs from Java, or a part of the feature that was simply left out without a TODO/gap;
- side: client code on the server side or the reverse;
- format: JSON not in 26.3 format;
- scope: files written outside "Your files";
- stub (blocker): todo!(), unimplemented!(), empty bodies or placeholder values that hide missing work.
NOT issues: things the worker listed in "gaps" or marked TODO(horizon-port) because the API is missing, and anything the porting notes say to approximate or skip — an honest gap is the correct result. Report every real problem, no style nits. ok=true only if no blocker or major issue remains.`,
      { label: `review:${task.id}#${round + 1}`, phase: 'Review', model: R, schema: REVIEW_SCHEMA })
    if (!r) { reviewed = false; break } // keep the previous review's issues, mark unreviewed
    review = r
    reviewed = true
    let serious = review.issues.filter(i => i.severity !== 'minor')
    if (port.status === 'blocked') serious = serious.filter(i => ['invented_api', 'scope', 'stub'].includes(i.category))
    if (review.ok || !serious.length || round === maxFix) break
    const fixed = await agent(`${RULES}\n\n${describeTask(task)}\n\nYour previous report:\n${JSON.stringify(port)}\n\nA reviewer found these problems in your task's files. Fix them (only in your files). If a fix needs an API that does not exist, turn it into a TODO(horizon-port) + gap instead of guessing. Then report again with the same schema, listing ALL exports and gaps of the task (not only what changed).\n${JSON.stringify(serious, null, 1)}`,
      { label: `fix:${task.id}#${round + 1}`, phase: 'Review', model: W, schema: PORT_SCHEMA })
    port = mergeReports(port, fixed)
    reviewed = false // the fixed code has not been reviewed yet; the next loop round reviews it
  }
  return { task, port, review, reviewed }
}

phase('Port')
const results = await pipeline(tasks, portStage, reviewFixStage)
const done = results.filter(Boolean)
const portedOk = done.filter(r => r.port)
if (done.length < tasks.length) log(`${tasks.length - done.length} task(s) produced no result`)
const unreviewedIds = done.filter(r => r.port && !r.reviewed).map(r => r.task.id)
if (unreviewedIds.length) log(`not reviewed after their last change: ${unreviewedIds.join(', ')}`)

// ------------------------------------------------------------------ build loop (barrier: needs every module)
phase('Build')
const exportsList = portedOk.flatMap(r => (r.port.exports || []).map(e => ({ task: r.task.id, file: rel(e.file), item: e.item, purpose: e.purpose })))
const ownerSummary = Object.entries(owner).map(([f, t]) => `${f} → ${t.id}`).join('\n')
const postReviewEdits = [] // files changed by build-fix agents after review: the lead must re-read these
let build = null
let round = 0
let prevRouting = ''
while (round < maxBuild) {
  round++
  const wiring = isCode
    ? `Wire everything together (or finish/repair the wiring from earlier rounds): declare each worker module (flat layout: src/features/<task_id>.rs, declared from src/lib.rs or a src/features/mod.rs you own), implement the mod_api::Hooks methods in the crate root by dispatching to the workers' functions, and register their Parts/Attachments/settings, using only API names from the notes, the shared files or the SDK under .horizon/sdk/. Every export below must be referenced from your files; list the ones you could not wire in "unwired". Never stub anything with todo!()/unimplemented!() to make it compile.\nExports to wire:\n${JSON.stringify(exportsList, null, 1)}`
    : 'This is a content mod: there is no Rust code and nothing to wire. Only fix horizon-mod.toml problems yourself.'
  build = await agent(`You are the INTEGRATOR of a multi-agent port of a Java Minecraft mod to Horizon (build round ${round} of at most ${maxBuild}). Mod folder: ${modDir}. Porting notes: ${notesPath}. Mod kind: ${kind}.
You own: ${integratorFiles.join(', ')}${isCode ? ', and any mod.rs / module declaration files' : ''}, plus any file that no task owns. Read-only for you: ${sharedFiles.length ? sharedFiles.join(', ') + ' (lead-owned shared files) and ' : ''}every task-owned file:\n${ownerSummary}
${prevRouting}
${wiring}
Then, in ${modDir}, run: cargo horizon-mod check, then ${buildCmd}. Fix errors in files you own yourself and re-run until only errors in task-owned or shared files remain (or it builds). Report each remaining error with its file path relative to the mod folder. ok=true only if both commands succeed now.`,
    { label: `build#${round}`, phase: 'Build', model: I, schema: BUILD_SCHEMA })
  if (!build || build.ok) break
  if (round === maxBuild) break // no fan-out we could not verify afterwards
  const byTask = {}
  const leftover = []
  for (const e of build.errors) {
    const f = rel(e.file)
    const t = owner[f]
    if (!t) { leftover.push(`${f}: ${e.message}`); continue }
    const slot = byTask[t.id] || (byTask[t.id] = { task: t, files: {}, count: 0 })
    ;(slot.files[f] = slot.files[f] || []).push(e.message)
    slot.count++
  }
  const slots = Object.values(byTask)
  log(`build #${round}: ${build.errors.length} error(s) — ${slots.length} task(s) get a fixer, ${leftover.length} left for the integrator`)
  if (!slots.length) {
    prevRouting = `Previous round left these errors in files no worker owns — they are yours to fix:\n${leftover.join('\n')}`
    continue
  }
  const replies = await parallel(slots.map(s => () =>
    agent(`${RULES}\n\n${describeTask(s.task)}\n\nThe build failed with these errors in your task's files. Fix them in your files only, using real SDK names (look in ${modDir}/.horizon/sdk/). If the right fix is in a file you don't own, don't touch it: say so in your reply. Never make it compile with todo!(), unimplemented!(), empty bodies or by deleting behaviour; use TODO(horizon-port) + an honest reply instead. Reply with one line per file describing the fix.\n${Object.entries(s.files).map(([f, msgs]) => `${f}:\n  ${msgs.join('\n  ')}`).join('\n')}`,
      { label: `buildfix:${s.task.id}#${round}`, phase: 'Build', model: W })))
  slots.forEach((s, i) => postReviewEdits.push({ round, task: s.task.id, files: Object.keys(s.files), reply: replies[i] || '(fixer failed)' }))
  prevRouting = `Previous round: errors in ${slots.map(s => s.task.id).join(', ')} were sent to their task's fixer (replies: ${JSON.stringify(replies)}).${leftover.length ? `\nThese errors were in files no task owns — fix them yourself:\n${leftover.join('\n')}` : ''}`
}
if (build && !build.ok) log(`build still failing after ${round} round(s)`)

return {
  build: build
    ? { ok: build.ok, rounds: round, output: build.output, unwired: build.unwired, errors: build.errors }
    : { ok: false, rounds: round, output: 'integrator failed', unwired: [], errors: [] },
  tasks: done.map(r => ({
    id: r.task.id,
    status: r.port ? r.port.status : 'failed',
    summary: r.port ? r.port.summary : r.note,
    files: r.port ? r.port.filesWritten : [],
    exports: r.port ? r.port.exports : [],
    gaps: r.port ? r.port.gaps : [],
    reviewed: r.reviewed,
    openIssues: r.review ? r.review.issues : [],
  })),
  postReviewEdits,
  missingTasks: tasks.filter(t => !done.some(r => r.task.id === t.id)).map(t => t.id),
}
