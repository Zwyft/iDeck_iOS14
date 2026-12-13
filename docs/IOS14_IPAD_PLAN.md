# iDeck on iPadOS 14 — conversion plan

Status: **plan only.** No code is changed yet.
Written: 2026-12-13. Baseline: this checkout, branch
`freebuff/a848ae07ab24f95c34f2163d`.

Confirmed target: **an iPad on iPadOS 14.4**, connected through MCP.
Deployment target for this build: **iOS 14.4**, not 14.0. That makes the
compiler flag every API between 14.4 and 14.8 (for example the DualSense
controller class, iOS 14.5), so the build cannot call something the device
lacks.

---

## 1. Short answer

- The **SwiftUI part is mechanical**. About 600 call sites use APIs newer than
  iOS 14. Each one has a known replacement (section 6).
- The **hard part is the toolchain, and the iPad's version now makes it
  sharper:**
  - Apple's Xcode 26 release notes say it **supports on-device debugging in
    iOS 15 and later**. Your iPad runs 14.4. So Xcode 26 **cannot install,
    run or debug** a build on it, and it cannot attach the debugger that
    enables JIT.
  - Xcode 26 can probably still **compile** with a 14.4 deployment target.
    Apple's support table shows 15 as the recommended minimum, but DTS says
    the compiler accepts lower values. Phase 0 tests it.
  - The last Xcode that debugs iOS 14 is **Xcode 15.4** (device support iOS 12
    and later, SDK iOS 17.5). That Xcode cannot compile the iOS 18 and 26
    calls in this project, so about 20 sites must be deleted first.
- Consequence: two routes, and Phase 0 picks one.

  | | Route A (default) | Route B |
  | --- | --- | --- |
  | Build with | Xcode 26, target 14.4 | Xcode 15.4, target 14.4 |
  | Install with | SideStore / AltStore / Sideloadly | Xcode, cable |
  | Debug on device | **No** — logs from the app's own log file | Yes, LLDB |
  | Delete iOS 18/26 code | No, guards stay | Yes, ~20 sites |
  | JIT | SideStore's enable-JIT | LLDB attach |
  | Extra work | none | 4–6 days |

- Effort: **route A about 30–40 engineer-days, route B about 35–45.**

**What I cannot do from this workspace:** this machine is Linux, with no macOS,
Xcode or iOS SDK, so I cannot compile here. I also see no MCP tool for the iPad
in this chat. All builds run on a Mac; all device steps run on the iPad. Send
me the MCP server name and I can drive the device steps.

---

## 2. Measured baseline

| Item | Value | Where |
| --- | --- | --- |
| **Device** | iPad on **iPadOS 14.4**, connected through MCP (model and RAM unknown) | your report |
| App deployment target | **17.0** (project level; the app target does not override) | `app/Madeira.xcodeproj/project.pbxproj:885,914` |
| Helper extension target | **26.0** | `project.pbxproj:1037,1068` |
| Device family | `"1,2"` (iPhone + iPad) | `project.pbxproj:972,1022` |
| Swift mode | 5.0 | `project.pbxproj:971` |
| Bundled JIT framework | `StikJIT.xcframework`, `-target arm64-apple-ios17.4` | `build/stikjit-source/build.sh:15,24` |
| Swift sources | 70 files, 37,097 lines | `app/Madeira` |
| Largest files | ContentView 5,014 · Library 4,637 · HardwareInput 2,150 · StikJITHelper 1,649 · SteamGames 1,335 | `app/Madeira` |
| State model | 21 `ObservableObject` classes; **one** `@Observable` (`SteamSession`) | `SwiftSteam/Core/SteamSession.swift:13` |
| Runtime submodules | filled 2026-12-13 at the recorded pins: FEX `f59cab95`, dxmt `128b297c`, madeira-dock `72558e41`, wine `9129e968` | repo root |

### API census (approximate line counts)

| API | Min iOS | Sites |
| --- | --- | --- |
| `.foregroundStyle` | 15 | 197 |
| `.tint` | 15 | 22 |
| `.onChange(of:) { old, new in }` | 17 | 44 (+1 `initial:`) |
| `NavigationStack` | 16 | 15 |
| `LabeledContent` | 16 | 26 |
| `.buttonStyle(.bordered…)` | 15 | 34 |
| `.safeAreaInset` | 15 | 11 |
| `.confirmationDialog` | 15 | 13 |
| `.alert(_:isPresented:)` / `.alert(item:)` | 15 | 12 |
| `Material` | 15 | 11 |
| `@Environment(\.dismiss)` | 15 | 9 |
| `.topBarLeading` / `.topBarTrailing` | 17 | 6 |
| `.textSelection` | 15 | 5 |
| `AsyncImage` | 15 | 4 |
| `ShareLink` | 16 | 2 |
| `.searchable` | 15 | 2 |
| `.refreshable` | 15 | 1 |
| `Grid` | 16 | 3 |
| `ViewThatFits` | 16 | 1 |
| `@FocusState` / `.focused` | 15 | 2 |
| `.defaultScrollAnchor` | 17 | 1 |
| `.scrollIndicators` | 16 | 1 |
| `.toolbarBackground` | 16 | 4 |
| `.contentTransition(.symbolEffect)` | 17 | 1 |
| `.onGeometryChange` | **18** | 1, **not guarded** |
| `GCDualSenseGamepad` / `GCDualShockGamepad` | **14.5** | 4, **not guarded** |
| `handlesGameControllerEvents` / `GCEventInteraction` | 18 | 2, guarded |
| `glassEffect` | 26 | 3 |
| `BGContinuedProcessingTask` | 26 | 15 refs, 2 files |
| `requestGeometryUpdate` | 16 | 1 |
| `@Observable` | 17 | 1 class |
| `URLSession.data(for:)` (async) | 15 | 4 |
| `.formatted()` / `FormatStyle` | 15 | 3 |
| `Duration` | 16 | 5 |

Two of these are already **runtime bugs on 14.4 today**, guard or no guard:

- `SteamUIExperiment.swift:1219` calls `.onGeometryChange` with no
  availability check. The view exists only on newer systems, but the call is
  compiled in.
- `GamepadInput.swift:112,436` uses the DualSense and DualShock classes with no
  check. iPadOS 14.4 has no DualSense support; it arrived in 14.5.

---

## 3. Blockers, and the test that decides each one

### B1. Toolchain: compile yes, debug no

Facts:

- Xcode 26 release notes: "supports on-device debugging in iOS 15 and later".
- A 14.4 iPad therefore cannot be a debug destination for Xcode 26, and LLDB
  cannot attach. LLDB attach is also the simplest JIT route.
- Xcode 26 documents deployment targets 15–26, but DTS confirms the compiler
  accepts lower values than the table shows. Xcode 16 is documented down to
  iOS 12 for compiling, while its device debugging also stops at 15.
- Xcode 15.4 documents iOS 12–17.5 for both compile and device support.

**Test (Phase 0, 1 hour each):**

1. Set a scratch copy to 14.4 and build with Xcode 26. Does it compile? Record
   the exact warning or error.
2. Connect the iPad. Does Xcode 26 offer it as a run destination? Expect no.
3. Sideload a test build and run it. Expect yes.

- **Both 1 and 3 pass:** take route A.
- **1 fails:** the only compiler that accepts 14.4 is Xcode 15.4 (or older).
  That is route B, with the iOS 18/26 calls deleted.
- **3 fails:** the device refuses a development-signed app. Stop and fix
  signing before the UI work.

### B2. JIT on iPadOS 14.4

The runtime needs JIT. Current sources do not work here:

- `MadeiraJITHelper.appex` needs **iOS 26** (`JITBuiltInHost.swift:51`).
- Pairing (`JITPairing.swift`, `build/rppairing-ios`) is built for **17.0** and
  the docs describe it as iOS 27.
- StikDebug and StikJIT need **17.4 and later**.
- Xcode 26 cannot attach to 14.4.

What is left:

1. **SideStore, or AltStore Classic.** Both support iOS 14. SideStore
   documents its own JIT for iOS 16 and below: My Apps → long-press →
   enable JIT. This is the no-Mac route, and the default for route A.
2. **Xcode 15.4 + LLDB.** Works on 14.4 (device support iOS 12+). Only
   available on route B, or when a second Mac with Xcode 15.4 exists.

**Test (Phase 0, 1 hour):** sideload any development-signed app that has
`get-task-allow`, enable JIT through SideStore, and confirm the app reports a
debugger. `ContentView` already calls `isDebuggerAttached()`.

The app already has what this path needs: `get-task-allow`,
`com.apple.security.cs.allow-jit`, and file sharing for logs
(`UIFileSharingEnabled`).

### B3. Native runtime and Metal level

- Current build floors: `build/rppairing-ios/build.sh` (17.0),
  `build/stikjit-source/build.sh` (17.4),
  `build/madeira-d3d12/build-canary-ios.sh` (`-target arm64-apple-ios15.0`),
  and `docs/BUILDING.md` configures LLVM with
  `LLVM_HOST_TRIPLE=arm64-apple-ios17.0`.
- All of these need `-mios-version-min=14.4` and `arm64-apple-ios14.4` triples.
- iPadOS 14.4 has Metal 2.3 and **no MetalFX** (iOS 16+). Frame generation
  (`MTLFXFrameInterpolator`, iOS 26) is off on this build.
- MSL 2.3 is the language level for iOS 14. Check what DXMT generates at
  runtime; it may emit 3.x code.

**Test (Phase 0, half a day):** build `dxmt-ios` and `fex-ios` at 14.4, link a
small app, create an `MTLDevice`, compile one DXMT shader and run one
FEX-translated function on the iPad.

### B4. Hardware floor

iPadOS 14.4 runs on iPad Air 2 and later. The 14.4 release (March 2021) still
covered these chips:

| iPad | Chip | RAM |
| --- | --- | --- |
| iPad Pro 11" 3rd gen / 12.9" 5th gen | M1 | 8–16 GB |
| iPad Air 4 | A14 | 4 GB |
| iPad 8th gen, mini 5, Air 3 | A12 | 3 GB |
| iPad Pro 10.5" | A10X | 4 GB |
| Pro 9.7", iPad 6th–7th gen, mini 4 | A9/A9X | 2–3 GB |
| iPad Air 2 | A8X | 2 GB |

Wine + FEX + Steam needs well over 2 GB. **A12 with 3 GB or more is the
floor.** On an Air 2 or a 2 GB iPad, stop after Phase 1: the launcher will run,
the runtime will not.

**Test (Phase 0, 2 minutes):** read the model from the app
(`DeviceDiagnostics`) or from Xcode's devices window, and record
`os_proc_available_memory()`.

### B5. iPad-only

- `TARGETED_DEVICE_FAMILY = "2"`.
- `NavigationView` defaults to a **split view on iPad**. The comment at
  `ContentView.swift:1293` warns about exactly this. Every replacement uses
  `.navigationViewStyle(StackNavigationViewStyle())`.
- Delete the phone rotation path (`GameSessionOrientation`,
  `requestGeometryUpdate`).
- Remove `LSSupportsGameMode`, `GCSupportsGameMode` and
  `CADisableMinimumFrameDurationOnPhone` from `Info.plist`.

---

## 4. Approach

1. **One branch and one build flavour, not a dual-availability tree.** Add
   `IDECK_IOS14` to `SWIFT_ACTIVE_COMPILATION_CONDITIONS` in a new
   configuration. Keep `main` as the iOS 26 build. Do not add
   `if #available` at 600 UI sites.
2. **All shims in one folder:** `app/Madeira/Compat14/`
   - `CompatNavigation.swift` — `NavigationView` + stack style, link helper.
   - `CompatObservation.swift` — `SteamSession` as `ObservableObject`.
   - `CompatBlur.swift` — `VisualEffectView` for `Material`.
   - `CompatAsyncImage.swift` — `URLSession` loader with a small cache.
   - `CompatShare.swift` — `UIActivityViewController`.
   - `CompatLabeledContent.swift` — `HStack` layout.
   - `CompatAlert.swift` — `Alert` and `actionSheet`.
   - `CompatModifiers.swift` — `onChangeCompat`, button styles,
     `.navigationBarLeading`.
3. **Mechanical replace where the mapping is exact:** `.foregroundStyle` →
   `.foregroundColor`, `.tint` → `.accentColor`, `.topBarLeading` →
   `.navigationBarLeading`, `.buttonStyle(.borderedProminent)` → compat style.
4. **On route B, delete the iOS 18/26 calls first**, at these sites:
   `ContentView:1254,4391,4536-4540`, `Library:1423,1686,3999`,
   `JITBuiltInHost:51`, `JITPairing:135,249,252,257,263,275,294`,
   `SteamDownloadBackground:84,92,117,128,140,158`, `GamepadInput:460,469-471`,
   `SteamUIExperiment:1219`.
5. **Keep behaviour, drop decoration.** Liquid Glass, soft scroll edge, symbol
   transitions and continued background processing are cosmetic or iOS 26-only.
6. **The shared core does not change:** Steam protocol, downloads, Wine launch,
   input mapping, logging.

---

## 5. Phases

### Phase 0 — Spike and go/no-go (2–3 days)

| Task | Output |
| --- | --- |
| Build a scratch copy at 14.4 with Xcode 26 | Exact message; route A or B |
| Offer the iPad as a run destination | Confirmed: no |
| Sideload a test build, run it | Install works |
| Enable JIT through SideStore on 14.4 | JIT works / does not |
| Record iPad model and RAM | Hardware floor confirmed |
| Build `dxmt-ios` and `fex-ios` at 14.4, run one shader and one FEX call | Runtime is possible |

**Exit:** a written go/no-go with the chosen route. Stop here if the iPad has
2 GB of RAM.

### Phase 1 — Build settings, iPad shell (1–2 days)

Done:

- New app target **`Madeira-iPad14`** (`C1500001`) with configurations
  `Debug-iPad14` / `Release-iPad14`, added to the project and to a shared
  scheme `iDeck-iPad14`. `tools/check-ipad14-target.py` fails when the two
  targets' source lists differ, and the `.github/workflows/ipad14-target.yml`
  job runs it on every change to the project file or to `app/Madeira`.
- `IPHONEOS_DEPLOYMENT_TARGET = 14.4`, `TARGETED_DEVICE_FAMILY = 2`,
  `IDECK_IOS14 = 1`, and `IDECK_IOS14` in
  `SWIFT_ACTIVE_COMPILATION_CONDITIONS`.
- The target has **no** `MadeiraJITHelper` dependency, no `Embed JIT Helper`
  and no `Embed StikJIT` phase. It shares Sources (89), Frameworks (34),
  Resources (15), and the `Bundle Wine Mono` and `Sign bundled dylibs`
  scripts. Xcode cannot make a dependency conditional per configuration, so
  the flavour is a second target, not a fifth configuration.
- DualSense and DualShock checks guarded through `Compat14/GamepadCompat.swift`
  (`GamepadInput.swift:112,436`).
- `.onGeometryChange` replaced by `Compat14/GeometryCompat.swift`
  (`SteamUIExperiment.swift:1219`).
- `JITBuiltInHost.swift` and `JITPairing.swift` are compiled out on the
  flavour. Their callers in `JITSetup.swift`, `Onboarding.swift` and
  `SteamUIExperiment.swift` keep the StikDebug path and hide the Built-in
  StikJIT and pairing screens. The target no longer links
  `ExtensionFoundation.framework` or `StikJIT.xcframework`.

Still to do:

- `Info.plist`: remove the three iOS 26 / phone keys listed in B5.
- Set the Metal language version to 2.3.
- `StikJITHelper.swift` stays compiled: it is the StikDebug client plus the
  JIT memory and status code, and it never linked StikJIT. Its built-in-only
  members are reached only from guarded code.

**Exit:** the app compiles at 14.4 with `-D IDECK_IOS14`, and the helper target
is excluded. The configuration is in place, but the availability pass (Phases
3 and 4) must finish before this compiles: every iOS 15+ API in section 6 is
still an error at 14.4.

### Phase 1b — iOS 15+ call sites (first pass)

Shared files call the newer API through `app/Madeira/Compat14/SwiftUICompat14.swift`.
Each shim calls the real API on every other build and the iOS 14 equivalent on
the flavour, so most sites need no `#if` at all:

| Pattern | Sites | iOS 14 equivalent |
| --- | ---: | --- |
| `foregroundStyle(color)` → `ideckForeground` | 191 | `foregroundColor` |
| `foregroundStyle(.tint)` → `ideckForegroundTint()` | 6 | `foregroundColor(.accentColor)` |
| `tint(color)` → `ideckTint` | 22 | `accentColor` |
| `.buttonStyle(.borderedProminent)` → `ideckProminentButton()` | 22 | the same rounded fill, in the accent colour |
| `.buttonStyle(.bordered)` → `ideckBorderedButton()` | 12 | a rounded fill in a light accent colour |
| `NavigationStack { }` → `IDeckNavigationStack { }` | 11 | single-column `NavigationView` |
| `onChange(of:) { new in }` → `ideckOnChange` | 44 | `onChange(of:perform:)` |
| `.task { }` and `.task(id:)` → `ideckTask` | 13 | start on appear, again on an `id` change, cancel on disappear |
| `confirmationDialog` → `ideckConfirmationDialog` | 13 | `actionSheet` with `ActionSheet` buttons |
| `.overlay { }` → `ideckOverlay { }` | 9 | `.overlay(content)` |
| `textInputAutocapitalization` → `ideckTextInputAutocapitalization` | 8 | none: the keyboard keeps the user's setting |
| `textSelection(.enabled)` → `ideckTextSelection()` | 5 | none |
| `searchable` → `ideckSearchable` | 2 | a field and a Search button in the bar |
| `toolbarBackground` twice → `ideckNavigationBarBackground` | 2 | none: the system bar |
| `scrollIndicators` → `ideckScrollIndicators()` | 1 | the default, which shows them |
| `scrollContentBackground` → `ideckScrollContentBackgroundHidden()` | 1 | none: the system background |
| `contentTransition(.symbolEffect)` → `ideckSymbolReplace()` | 1 | an instant swap |
| `defaultScrollAnchor(.bottom)` → `ideckScrollToBottom()` | 1 | none |

Total: 364 call sites, plus 3 sites with an inline `#if IDECK_IOS14` guard:
`safeAreaInset` becomes `overlay`, `refreshable` is left out, and the glass
background closure gets a plain white fallback for the missing Material. The
iOS 17+ app takes the first branch of every shim, so its UI is unchanged. None
of this has been compiled: there is no Xcode here.

Still left: nothing from the SwiftUI pass. `NavigationView` (1) works on 14 as
it is. The native runtime (Phase 2) is the remaining blocker.

### Phase 1c — iOS 15+ types and views (second pass)

New file: `app/Madeira/Compat14/UICompat14.swift`. A view that a shim cannot
wrap (a whole row or page) needs its own type, so these are named types with the
same call shape as the system one.

| Pattern | Sites | iOS 14 equivalent |
| --- | ---: | --- |
| `.background(.regularMaterial[, in: shape])` → `ideckMaterialBackground` | 5 | `UIVisualEffectView` behind the content |
| `LabeledContent` → `IDeckLabeledContent` | 26 | an `HStack` with the title and the value |
| `AsyncImage` → `IDeckAsyncImage` / `IDeckAsyncImageWithPlaceholder` | 4 | a `URLSession` load into an `Image` |
| `ShareLink` → `IDeckShareLink` | 2 | a button with the share sheet |
| `.alert(_:isPresented:)` → `ideckAlert` | 12 | `Alert` for one action, an action sheet for more |
| `.swipeActions` → `ideckRowActions` | 1 | a long-press menu |
| `.submitLabel` → `ideckSubmitLabel` | 3 | none: the keyboard's own key |
| `.font(x.monospaced())` | 13 | `.system(x, design: .monospaced)`, the same on both builds |
| `ContentUnavailableView` → `IDeckContentUnavailableView` | 3 | a symbol over a title |
| `AnyShape` → `IDeckAnyShape` | 5 | a shape kept as its path |

A sweep of every 14 branch and every shim call site found two more leaks of the
same kind: `.controlSize(.large)` (iOS 15) after `ideckProminentButton` and
`ideckBorderedButton` in `Onboarding`, now `ideckLargeControl()`; and
`Button("Reset", role: .destructive)` inside `ideckRowActions` in
`ConfigCatalog`, now `IDeckDestructiveButton`. The 14 branches themselves use
only iOS 14 or older API.

Total: 74 sites. `jitConnectionActions` now builds its buttons from one
`[IDeckDialogAction]` list, so the JIT Setup rows and the JIT alert cannot drift
apart. The iPad target compiles 91 sources.

### Phase 1d — iOS 15+ call sites (third pass)

| Pattern | Sites | iOS 14 equivalent |
| --- | ---: | --- |
| `Button(_:role:)` → `IDeckDestructiveButton` | 12 | a plain button |
| `Button(_:systemImage:)` → `IDeckSystemImageButton` | 10 | a button with a `Label` |
| `Color(uiColor:)` → `Color.ideckUI` | 18 | `Color(UIColor…)` |
| `.background(colour, in:)` → `ideckBackground` | 19 | `shape.fill(colour)` |
| `.topBarLeading` / `.topBarTrailing` → `.ideckLeading` / `.ideckTrailing` | 6 | `.navigationBarLeading` / `.navigationBarTrailing` |
| `TimelineView` → `IDeckTimeline` | 4 | a `Timer` that redraws the content |
| `ViewThatFits` → `IDeckViewThatFits` | 1 | the first layout |
| `@FocusState` / `.focused` → `ideckFocused` | 2 + 4 | none: tap each field |
| `.onSubmit` → `ideckOnSubmit` | 4 | none: the option field saves when the keyboard closes |
| `Label(…).fontWeight(.semibold)` | 2 | `.font(.system(.body, weight: .semibold))` |

The eight remaining `fontWeight` calls sit on `Text`, where the modifier is
`Text.fontWeight` (iOS 13), so they stay as they are.

`.github/workflows/ipad14-target.yml` now has a `build` job on `macos-26` that
runs `xcodebuild -target Madeira-iPad14 -configuration Debug-iPad14` at 14.4, so
the 14 branches are compiled on every change to the project.

### Phase 1e — last call sites and the shim review

- `@Environment(\.dismiss)` (iOS 15) at 9 sites: on the 14 build `\.dismiss` is
  now a value CPA14 adds to `EnvironmentValues`, so the 9 declarations and every
  `dismiss()` call stay exactly as they were.
- `.lineLimit(1...4)` (iOS 16) at 1 site: `ideckLineLimit(1...4)`, which keeps
  the upper bound on 14.

The review cut four things and merged one:

| Removed | Why |
| --- | --- |
| `ideckScrollIndicators` | `.scrollIndicators(.visible)` is the default on every build |
| `ActionSheet` code in `ideckAlert` | it now calls `ideckConfirmationDialog`, so one place builds action sheets |
| `IDeckAsyncImagePhase.failure(Error?)` | the error was never read: `.failure` |
| `IDeckMaterial.thin` | no call site used it |

Kept on purpose: one named shim per system API. A generic escape hatch
(`ideckNewer { $0.… }`) would have removed eight small shims, but it hides which
newer API a site needs, so the named form stays.

### Phase 2 — Native runtime at 14.4 (5–10 days)

- Reconfigure and rebuild the iOS LLVM (`toolchains/llvm-ios-build`) with
  `LLVM_HOST_TRIPLE=arm64-apple-ios14.4`.
- Rebuild in this order: `build/gnutls-ios`, `build/ffmpeg`, `build/fex-ios`,
  `build/ntdll-unix`, `build/wineserver`, `build/win32u-unix`,
  `build/wine-pe`, `build/dxmt-ios`, `build/madeira-d3d12`.
- Grep the C/C++ trees for `API_AVAILABLE(ios(1[5-9]`, `MTLFX`, `MetalFX` and
  `kern.osversion` checks. Port or disable.
- Force frame generation off (`env.MADEIRA_FRAMEGEN` default 0).

**Exit:** the app links all archives and reaches its first screen on the iPad
with no Metal error.

#### Phase 2 progress (2026-12-13)

Done in this checkout:

- Submodules are filled at the pins `.gitmodules` records: `FEX` `f59cab95`,
  `dxmt` `128b297c`, `madeira-dock` `72558e41`, `wine` `9129e968`, plus the
  nested repositories the build reads. The three `External/fex-*-bins` test
  corpora are not cloned: no build step reads them.
- Two checkout traps, recorded because they return on any Windows machine.
  The system git config sets `core.autocrlf=true`, so every submodule was
  rewritten with `core.autocrlf=false`; a CRLF `wine/configure` or
  `wine/tools/make_makefiles` breaks configure outright. And `git submodule`'s
  own clone of the nested repositories stops with `fatal: '$GIT_DIR' too big`
  from this worktree, so they were cloned directly and checked out at the
  recorded commit.
- The deployment target is one switch. Every native script reads
  `MADEIRA_IOS_MIN` and keeps today's value as the default (`17.0`, `dxmt-ios`
  `18.0`), so `MADEIRA_IOS_MIN=14.4` sets the whole chain with no edits.
- `build/llvm-ios/build.sh` (new) builds the iOS LLVM for that target: clones
  `llvm-project` at the pinned commit, applies the `AddLLVM.cmake`
  `Darwin|iOS` change, builds a host `llvm-tblgen`, then the libraries with
  `LLVM_HOST_TRIPLE=arm64-apple-ios$MADEIRA_IOS_MIN`. It stops when
  `toolchains/llvm-ios-build` was configured for another target.
  `build/fex-ios` and `build/freetype-ios` now read their own CMake cache the
  same way, so `MADEIRA_IOS_MIN=14.4` cannot reuse a 17.0 tree. Remove the
  cache folder to change a target.
- The `native-14` workflow (`.github/workflows/native-14.yml`) runs on macOS
  and builds `build/freetype-ios` and `build/fex-ios` at 14.4. It then reads
  the target back from both caches and checks that a 17.0 run stops on the
  guard. It is separate from the app build so a push cannot cancel it.
- Scan of `wine/`, `FEX/` and `dxmt/` for newer-OS use: no
  `API_AVAILABLE(ios(15…` and no `@available(iOS 15…` to port. The only guard
  is dxmt's MetalFX frame interpolator (`@available(iOS 26.0)`,
  `dxmt/src/winemetal/unix/winemetal_unix.c:3319`), and frame generation is
  already off unless `MADEIRA_FRAMEGEN=1` (same file, line 3181).

Left, on a Mac with the iOS SDK (none of this runs on Windows):

1. `MADEIRA_IOS_MIN=14.4 bash build/llvm-ios/build.sh` (hours).
2. The same variable through `build/gnutls-ios`, `build/ffmpeg`,
   `build/freetype-ios`, `build/fex-ios`, `build/ntdll-unix`,
   `build/wineserver`, `build/win32u-unix`, `build/wine-pe`,
   `build/dxmt-ios`, `build/rppairing-ios`. `wine/build-macos` (Wine's own
   configure) must exist first: the unix libraries include its `config.h`.
3. Build the app; the linker names every archive that still needs a newer OS.

### Phase 3 — Compatibility layer (4–6 days)

Build `Compat14/` against a sampler screen, one shim per build. Order: blur,
alert and action sheet, labeled content, share, async image, navigation,
observation, modifiers.

**Exit:** the sampler screen, then onboarding, renders on the iPad.

### Phase 4 — UI conversion, file by file (10–15 days)

Work in this order. The number is the approximate count of hot lines in the
file. Commit one file or screen group at a time.

| # | File | Hot lines | Notes |
| --- | --- | --- | --- |
| 1 | `Library.swift` | 141 | Tabs, search field, detail sheet, iOS 26 toolbar branches |
| 2 | `ContentView.swift` | 81 | Root navigation, sheets, alerts, glass controls |
| 3 | `SteamGames.swift` | 76 | Cloud and install sheets, `LabeledContent`, `AsyncImage` |
| 4 | `Onboarding.swift` | 36 | Skip the iOS 26 / 27 steps |
| 5 | `SteamUIExperiment.swift` | 32 | Launcher, pairing status, `.onGeometryChange` |
| 6 | `SteamSignInView.swift` | 13 | Alerts, dismiss |
| 7 | `ConfigCatalog.swift` | 13 | Search and editing |
| 8 | `JITSetup.swift`, `JITPairing.swift` | 23 | Replace with the JIT card (Phase 5) |
| 9 | `MadeiraDockView.swift`, `DockStartScreen.swift` | 12 | |
| 10 | `SteamDownloadBackground.swift` | 8 | Delete `BGContinuedProcessingTask` |
| 11 | `TouchControlPresets.swift`, `SteamOwnedLibrary.swift` | 10 | |
| 12 | `GlassSkin.swift`, `WineMono.swift`, `SavesAndShortcuts.swift`, `FPSOverlay.swift`, `SteamCloud.swift`, `Steam64ClientInstaller.swift`, `SteamAuthAPI.swift`, `HardwareInput.swift`, `MadeiraApp.swift` | 1–4 each | `data(for:)`, `Duration`, `.formatted()` |

Rule: no `#available(iOS 15+)` branch stays on this flavour. Delete it and keep
the lower path.

**Exit:** every screen opens on the iPad, with no crash and no empty layout.

### Phase 5 — JIT and launch flow (3–5 days)

- New "Enable JIT" card: SideStore steps, plus the Xcode 15.4 route if one is
  available.
- Hide the built-in helper, pairing and the iOS 26/27 onboarding pages behind
  `#if !IDECK_IOS14`.
- Add a clear failure message when JIT is off; the launch path already detects
  `CS_DEBUGGED`.

**Exit:** a cold launch with JIT enabled by hand reaches the Wine prefix.

### Phase 6 — Device bring-up (5–8 days)

1. First screen and library list, no Steam.
2. Steam sign-in.
3. Library sync.
4. Steam Big Picture.
5. One game for 10 minutes.
6. Return from the game.
7. Controller, touch, keyboard and mouse.
8. Background download pause and resume.

Because Xcode 26 cannot attach, read the app's own log file from Files
(`UIFileSharingEnabled` is on) and use the diagnostics screens. Record memory
headroom, frame time and the first failure.

**Exit:** the README's four-step checklist completes on the iPad.

### Phase 7 — Hardening, docs, packaging (2–4 days)

- Update `README.md` (target line), `docs/GETTING_STARTED.md`,
  `docs/INSTALL_IPA.md`, `docs/JIT.md` with the iPadOS 14 route.
- Add `build/ideck-ipad14.sh` that runs Phase 2, then
  `xcodebuild -scheme iDeck-iPad14`.
- Write the limits: no frame generation, no Liquid Glass, no continued
  processing, no built-in pairing, no DualSense before 14.5.

**Total: 30–40 engineer-days on route A; 35–45 on route B**, plus the
multi-hour LLVM rebuild.

---

## 6. API migration map

| Modern API | iOS 14 replacement | Sites |
| --- | --- | --- |
| `NavigationStack { }` | `NavigationView { }.navigationViewStyle(StackNavigationViewStyle())` | 15 |
| `.onChange(of:) { old, new in }` | `.onChange(of:) { new in }` | 44 |
| `.onChange(of:initial:)` | `.onAppear` + `.onChange` | 1 |
| `@Observable` | `ObservableObject` + `@Published` | 1 class |
| `.foregroundStyle(x)` | `.foregroundColor(x)` | 197 |
| `.tint(x)` | `.accentColor(x)` | 22 |
| `.background(.regularMaterial)` | `VisualEffectView(.systemMaterial)` | 11 |
| `AsyncImage` | `URLSession` loader + `Image` | 4 |
| `ShareLink` | `UIActivityViewController` | 2 |
| `LabeledContent` | `HStack { Text; Spacer; Text }` | 26 |
| `.alert(_:isPresented:)` / `.alert(item:)` | `Alert` + `alert(isPresented:content:)` | 12 |
| `.confirmationDialog` | `actionSheet(isPresented:content:)` | 13 |
| `.buttonStyle(.bordered/.borderedProminent)` | `CompatBorderedButtonStyle` | 34 |
| `.safeAreaInset(edge:)` | `.overlay(alignment:)` + padding, or `GeometryReader` | 11 |
| `.searchable` | the app's own search field in `Library.swift` | 2 |
| `.refreshable` | explicit refresh button | 1 |
| `.toolbarBackground` | `UINavigationBarAppearance` | 4 |
| `.scrollIndicators` | `ScrollView(showsIndicators:)` | 1 |
| `.defaultScrollAnchor(.bottom)` | `ScrollViewReader.scrollTo` on appear | 1 |
| `.contentTransition(.symbolEffect)` | none (instant swap) | 1 |
| `.onGeometryChange` | `GeometryReader` + `PreferenceKey` | 1 |
| `Grid` / `ViewThatFits` | `HStack`/`VStack` + `GeometryReader` | 4 |
| `@FocusState` + `.focused` | `@State` + `UITextField` representable | 2 |
| `@Environment(\.dismiss)` | `@Environment(\.presentationMode)` | 9 |
| `.topBarLeading` | `.navigationBarLeading` | 6 |
| `.textSelection(.enabled)` | none | 5 |
| `glassEffect` | `Material` shim (cosmetic only) | 3 |
| `BGContinuedProcessingTask` | delete; keep grace period + clean pause | 15 |
| `requestGeometryUpdate` | none (iPad; phone lock removed) | 1 |
| `GCDualSenseGamepad` / `GCDualShockGamepad` | `#available(iOS 14.5)` + generic pad | 4 |
| `handlesGameControllerEvents` / `GCEventInteraction` | delete on 14.4 | 2 |
| `URLSession.data(for:)` | `withCheckedThrowingContinuation` + `dataTask` | 4 |
| `Duration`, `.formatted()` | `Double` seconds, `DateFormatter` / `String(format:)` | 8 |

---

## 7. iPad test plan

Build on a Mac:

```sh
xcodebuild -project app/Madeira.xcodeproj -scheme iDeck-iPad14 \
  -destination 'generic/platform=iOS' -configuration Debug \
  -allowProvisioningUpdates build
```

Install on the 14.4 iPad. `xcrun devicectl` needs iOS 17 or later, so it will
not work here. Use one of these:

```sh
# A: sideload tools (route A) - SideStore / AltStore / Sideloadly, or libimobiledevice
ideviceinstaller -i ideck-ipad14.ipa

# B: Xcode 15.4 with the cable (route B)
ios-deploy --bundle Madeira.app --debug
```

Device checks, in order, with the log tag to watch:

| Check | Pass condition | Log |
| --- | --- | --- |
| Launch | first screen in under 5 s | `[build]` |
| JIT | the app reports a debugger | `[jit]` |
| Metal device | no `MTL` error on a 14.4 device | `[metal]` |
| Steam64 launch | prefix starts, client window appears | `[steam64]` |
| Controller | pad shows in settings | `[xinput]` |
| Game start | 10 minutes without a crash | `[wine]` |
| Return from game | library appears again | `[session-once]` |

If an MCP server can install and launch on the iPad, the same steps apply. I
need its tool name.

---

## 8. Risks and stop conditions

| Risk | Effect | Response |
| --- | --- | --- |
| Xcode 26 rejects target 14.4 | Only Xcode 15.4 can build | Take route B; delete the iOS 18/26 calls |
| No JIT on iPadOS 14.4 | Steam cannot start | SideStore route only; document it |
| iPad has 2 GB RAM (Air 2, mini 4, iPad 5th/6th) | Steam is killed | Stop after Phase 1; raise the floor |
| `onGeometryChange` reached on 14.4 | Crash in the library menu | Replace in Phase 4, item 5 |
| DXMT needs MSL 3.x | No Direct3D on 14.4 | WineD3D only, or stop |
| Xcode 15.4 needs macOS 14.x | A Mac on macOS 26 cannot run it | Use a second Mac or a VM for route B |
| Xcode 15 weak-symbol crash on iOS 14 | Random launch crash in C++ | Prefer 16.x, or add `-Wl,-ld_classic` (Apple 114813650) |
| No iOS SDK on the Windows machine | The 14 line archives cannot be built here | Run the Phase 2 build list on a Mac |

**Stop the port** if Phase 0 shows both: no JIT route and no Metal 2.3 shader
path. The iPad can then run the launcher UI only.

---

## 9. Open questions

1. **What is the iPad model?** This decides go/no-go. iPad Air 2 and the 2 GB
   iPads cannot run the runtime. Send the model name, or the output of
   Settings → General → About.
2. **Is a Mac with Xcode 26 available, and its macOS version?** Route B needs
   macOS 14.x for Xcode 15.4.
3. **Which MCP tool reaches the iPad?** I see none in this chat. A name lets me
   automate install and launch.
