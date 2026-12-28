# Principal-Engineer Stack & Engine Failure Matrices

Consult the relevant domain matrix below during **Pass 2 (The 10-Principal-Engineer Deep Audit)** to catch stack-specific, high-severity defects that generic code reviews miss.

---

## Matrix A: 2D/3D Game Engines, Physics Loops & Shaders (WebGL/GLSL, Canvas, Pygame, Godot, Unity)

### 1. Frame-Time & Delta-Time (`dt`) Mathematical Integrity

- **Variable Frame-Rate Damping Bug:** Flag exponential decay written as `velocity *= 0.95` inside `requestAnimationFrame` / `_process(delta)` / `Update()`. On a 144Hz monitor or 120Hz mobile screen, damping occurs 2.4x faster than at 60Hz.
  - *Required Fix Pattern:* Frame-rate independent damping: `velocity *= Math.pow(0.95, dt * 60)` or `velocity = lerp(velocity, target, 1.0 - Math.exp(-decayRate * dt))`.
- **Unclamped Delta-Time Tunneling (Spiral of Death):** When a browser tab loses focus or a mobile device stutters, `dt` spikes to `>0.5s` (500ms). Multiplying `position += velocity * dt` teleports entities through thin collision walls.
  - *Required Fix Pattern:* Clamp `const safeDt = Math.min(dt, 0.05)` (max 50ms) or use a fixed-timestep accumulator (`FIXED_DT = 1 / 60`) with render interpolation alpha.
- **Zero-Vector Normalization NaN Poisoning:** Calculating unit direction vectors `dx / dist` when two entities occupy the exact same coordinates (`dist === 0`) produces `NaN`, permanently poisoning position/velocity state and making sprites vanish.
  - *Required Fix Pattern:* Guard with `const distSq = dx * dx + dy * dy; if (distSq > 1e-8) { const invDist = 1.0 / Math.sqrt(distSq); ... }`.

### 2. Garbage Collection (GC) Stutter & Hot-Loop Allocation Traps

- **Per-Frame Heap Churn (`>16.67ms` Frame Budget Violation):** Flag any instantiation inside 60–120Hz loops (`new Vector2()`, `new Color()`, `.map()`, `.filter()`, `[...arr]`, object literals `{ x, y }`, or template strings for HUD text that hasn't changed).
  - *Required Fix Pattern:* Pre-allocate scratch vectors/arrays at module/class init, mutate in-place, and use a fixed-capacity ring buffer or Object Pool (`acquire()` / `release()`) for particles, projectiles, and floating combat text.
- **O(N^2) All-Pairs Collision Scans:** Nested loops testing every entity against every other entity without broad-phase filtering or using `Math.sqrt()` inside the inner loop.
  - *Required Fix Pattern:* Use squared distance comparisons (`dx*dx + dy*dy < (r1+r2)*(r1+r2)`) and partition space via a uniform 2D Spatial Hash Grid or Quadtree when $N > 32$.

### 3. WebGL / GLSL / HTML5 Canvas & Audio Lifecycle Leaks

- **Mobile Fragment Shader Float Precision Collapse:** Using `precision mediump float;` (16-bit FP16, max value `65504`, 10-bit mantissa) for `u_time` or world coordinates causes visible stepping/jitter after `~180` seconds on mobile GPUs (Adreno/Mali/Apple).
  - *Required Fix Pattern:* Use `precision highp float;` or wrap `u_time = mod(rawTime, 3600.0)` on the CPU before uniform upload.
- **GPU & WebAudio Resource Leaks on Scene/Component Unmount:** Recreating `gl.createTexture()`, `gl.createBuffer()`, `gl.createProgram()`, or `new AudioContext()` on level restart without explicit `.deleteTexture()` / `.close()`, exhausting mobile VRAM or hitting the browser's 6-AudioContext hardware limit.
- **High-DPI (`devicePixelRatio`) Blur & Input Coordinate Desync:** Setting `<canvas width>` equal to CSS pixels without scaling by `Math.min(window.devicePixelRatio || 1, 2)`, or failing to transform `PointerEvent.clientX/Y` via `getBoundingClientRect()` ratio when the canvas is letterboxed.

### 4. Motion Trails, Retained Geometry & Visual Artefact Classes

- **Retained Polyline History Across Teleports (full-span line artefact):** A motion trail stores the last N positions and strokes them as one polyline. Any teleport — edge wrap (`x < 0 -> width`), pointer drag, viewport resize — leaves a pre-teleport point beside a post-teleport point, so the renderer connects them into a straight line the full width or height of the canvas, in that entity's colour. Many entities make it look like a permanent lattice. Flag every position buffer that survives a coordinate jump without being cleared.
  - *Required Fix Pattern:* Clear the history on every teleport, AND split the buffer into runs at draw time, dropping any segment longer than a threshold no legitimate per-frame move can reach (e.g. 160 px when max speed is a few px/frame). Belt and braces: the clear handles the known paths, the split handles the ones you missed.
  - *Detection:* hook `moveTo`/`lineTo` in a real browser and count segments above the threshold; a static read of the draw function cannot distinguish a 1,440 px streak from a 2 px one because both are the same `lineTo` call.
- **Dual-Source Visual Rules (CSS ban, canvas painter survives):** A visual artefact already "removed" in a stylesheet can still be painted by the canvas/renderer layer — the CSS fix and the canvas fix are separate changes. Grep the renderer for the painter (`drawSubtleGridPattern`, `strokeRect` loops over grid spacing) before declaring the artefact gone, and keep a behavioural test that fails if a full-span stroke returns.
- **Monochrome Ink Monoculture ("no bright colours"):** A palette with a handful of hue families plus one hard-coded accent used for *every* connector renders as a single-hue haze regardless of entity colour, because the connectors carry more pixel mass than the entities. Audit hue coverage of the rendered output, not the palette array: measure the share of vivid pixels per hue band. A band stuck at 0 % is the defect even when the array lists that colour.
  - *Required Fix Pattern:* One ink family per hue band, per-sprite connector colour instead of a global accent, and a contract test asserting hue-band coverage + a saturation floor + non-text contrast against the theme backdrop.

---

## Matrix B: Reactive Web Apps, Next.js, Svelte, React & Serverless/BaaS (Convex / Supabase / Node)

### 1. AI "Split-Brain" State & Hydration Desync

- **Derived State Synchronization Anti-Pattern:** AI-generated code frequently stores props or server queries into local `useState` and synchronizes them via `useEffect`, causing a 1-frame stale render, cascading re-renders, or infinite loops.
  - *Required Fix Pattern:* Compute derived values inline during render (`useMemo` only if $>O(N \log N)$) and maintain a Single Source of Truth.
- **SSR / Client Hydration Mismatch:** Reading `window.innerWidth`, `localStorage`, `Date.now()`, or `Math.random()` directly during initial component render in Next.js/SvelteKit, breaking SSR hydration or flashing layout shifts.
- **Stale Closure Capture in Event Listeners & Intervals:** Registering `window.addEventListener` or `setInterval` inside `useEffect(fn, [])` with an empty dependency array while reading React state variables inside `fn`, locking the callback to the initial render's state forever.

### 2. Backend/Database Concurrency, Cost & Trust Boundaries

- **Unbounded Table Scans & Bandwidth Bombs:** Calling `.collect()` in Convex or `SELECT *` without `.withIndex()` and `.take(limit)`, which works in local testing with 20 rows but hits execution memory/time limits in production with 10,000 rows.
- **Client-Authoritative Trust Flaws:** Trusting client-supplied scores, currency deltas, timestamps, or role flags (`isAdmin`, `payRate`, `hoursLogged`) in mutation payloads instead of deriving identity from `ctx.auth.getUserIdentity()` and validating invariants server-side.
- **TOCTOU (Time-of-Check to Time-of-Use) Race Conditions:** Non-transactional read-then-write flows (e.g., checking if a class slot or payroll entry exists, awaiting an external fetch, then inserting) that create duplicate records on double-click or network retry.
- **Dual-Bucket Rate Limiting Without Distributed State:** Per-instance in-memory rate limit maps (e.g., `Map<string, number[]>`) reset on cold start and share no state across Vercel serverless instances. Use Vercel KV or Redis for atomic INCR + TTL when rate limits must be enforced globally.
- **Lazy KV Init Silent Fallback:** `ensureKv()` that catches all errors and falls back to in-memory `Map` without logging means a misconfigured Vercel KV or missing `@vercel/kv` binding fails silently. Always `console.warn('[KV] fallback to memory:', err)` and emit a metric.
- **Paystack Webhook Returns 200 on Error (Correct but Dangerous):** Paystack requires webhook to return 200 within 10s to avoid retries. A `catch` block that returns 200 with an error body is correct for Paystack, but errors are lost unless logged externally. Add structured logging / alerting; treat missing observability as a P2 finding.
- **Hardcoded Live Keys in Client Config:** A live public key (e.g., `pk_live_...`) committed to `config.js` or any client-shipped file must be moved to build-time env injection. Public keys are safe to ship, but live keys must come from Vercel/Netlify env at deploy, not source control. Audit `config.js` and similar files for hardcoded live credentials before enabling paywall.
- **Duplicated Validation Logic Across Server/Client/Shared:** The same payment match/order check (`paymentMatchesOrder`) appearing in `license-store.js`, `paystackAuth.ts`, and `http.ts` is a maintenance hazard. Extract to a single shared module (`shared/payment.ts` or `convex/paystackAuth.ts`) and import everywhere.
- **Duplicated Crypto/Key Generation Across Handlers:** `makeKey` and `sha256Hex` duplicated in `license-store.js` and `http.ts` creates drift. Extract to `shared/crypto.ts`.
- **PayPal Webhook Verification Round-Trips to PayPal API:** Calling PayPal's `/v1/notifications/verify-webhook-signature` endpoint on every webhook adds latency and an external dependency. Implement local Ed25519 verification with PayPal's cert as primary; keep API call as fallback only.
- **Consent-bypassing tombstones in last-write-wins sync:** When deletes are supposed to need a second party's approval (`pendingDeletes`-style request/approve rows), check EVERY write path that merges client records (couple board, account board, offline replay). A push mutation that merges a client `deleted: true` record by LWW makes the approval UI advisory only — a direct mutation call deletes shared rows unilaterally. Fix pattern: strip unauthorized tombstones server-side before merge and return the rejected keys; do not throw, because a throw fails the whole payload and the offline queue retries it forever. Allow an idempotent echo of a tombstone the server already applied, and a tombstone for a key the server never saw (stale local write-stamps otherwise brick every later push). Apply it in every push mutation, with the payload size cap and clock clamp alongside it.
- **Timestamp-only pagination cursors drop boundary rows:** A seek of `lt(parsedAt, cursor)` returns nothing for rows that share the page-boundary timestamp; a page boundary that lands inside a same-millisecond group silently skips the rest of the group. Fix pattern: cursor becomes `${timestamp}:${id}`, the query seeks with `lte` and skips forward to the cursor row before collecting (falling back to strict `lt` for deleted/legacy cursors). Update tests that assert the cursor is a bare timestamp string.
- **Server-confirm-before-local-write loses the item:** Confirming a server-side draft before writing the local row means a local write failure destroys the receipt (draft confirmed, no ledger entry). Fix pattern: write local rows first, remember the row ids per draft id, replace them on retry instead of duplicating, delete them on discard, then confirm; when a late failure leaves both, keep the local row and the draft so the user can retry.
- **Convex Production Deployment Requires Vercel Env Sync:** After `npx convex deploy --yes`, the production Convex URL and deployment name must be added to Vercel production env as Config type (not Secret) so the client bundle can read them. Forgetting this step leaves production Vercel deployment pointing at dev Convex deployment.

---

## Matrix C: Python, C++, CLI Tools, Linux/PRoot Environments & Autonomous Agents

### 1. Subprocess, Filesystem & Sandbox Integrity

- **Non-Atomic File Writes (Data Corruption on Crash/OOM):** Writing state, JSON configs, or spreadsheets directly via `open(target, "w")` instead of writing to a sibling temporary file + `os.fsync()` + `os.replace(tmp, target)`.
- **Path Traversal & Symlink Sandbox Escapes:** Using `str.startswith()` to validate directory containment (`if file_path.startswith(workspace_dir)`), which is trivially bypassed via `../` or symlinks (`Path(p).resolve().is_relative_to(Path(root).resolve())` is required).
- **Shell Injection & Zombie Subprocesses:** Passing interpolated strings to `subprocess.Popen(..., shell=True)` or `child_process.exec()`, or failing to set `timeout=` and clean up process groups (`os.killpg`) when a child CLI hangs.

### 2. Python / C++ Runtime Footguns

- **Python Mutable Default Arguments & Late-Binding Closures:** `def add_item(item, bucket=[]):` sharing state across invocations, or lambdas inside loops (`[lambda: process(x) for x in items]`) all binding to the final value of `x`.
- **Asyncio Event Loop Blocking:** Calling synchronous `requests.get()`, `time.sleep()`, or heavy CPU/disk I/O inside an `async def` coroutine without `asyncio.to_thread()`, freezing the entire agent/server event loop.
- **C++ / Native Memory & UB Hazards:** Dangling references to `std::vector` elements across `push_back()` reallocations, signed integer overflow UB, virtual destructor omission on polymorphic base classes, and uninitialized struct fields.

---

## Matrix D — Modern Standards, Supply-Chain & Governance Checks

Apply alongside Matrices A–C whenever dependencies, schemas, containers, or CI workflows exist:

- **Vulnerability Triage (CVSS v4.0 + EPSS + CISA KEV):** Pair CVSS v4.0 base/threat severity with EPSS exploitation probability and CISA KEV active-exploitation status. Verify reachability rather than flagging unimported transitive packages: run `osv-scanner --call-analysis` where supported before marking a dev/transitive CVE as P0.
- **SBOM & Lockfile Traceability:** Expect reproducible CycloneDX (`1.6`/`1.7`) or SPDX (`3.0.1`) inventory alignment with lockfiles; flag floating unpinned ranges or undocumented binary blobs.
- **Structural Pattern Sweeps (`ast-grep` / `sg`):** Prefer AST-aware pattern searches (`ast-grep`) over brittle regex when auditing multi-line sink patterns (`dangerouslySetInnerHTML`, unawaited promises, `subprocess(..., shell=True)`).
- **Schema Strictness (`JSON Schema Draft 2020-12`):** Flag API/tool contracts omitting `additionalProperties: false` / `unevaluatedProperties: false` where unexpected fields can trigger prototype pollution or silently pass validation.
- **Agent & Toolchain Boundaries (`AGENTS.md` / MCP):** Verify repository `AGENTS.md` conventions align with CI gates and that any MCP integrations use pinned transport/auth scopes without ambient wildcard permissions.
