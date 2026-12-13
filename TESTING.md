# Version 1.19 installation and unfinished project transfer

Six transfer tests passed: unfinished images/audio and exact content preservation, active/pending voice sets and progress, history/review notes and screenshots, cross-PC paths/preferences, multi-project import, idempotent reimport, hashes, unsafe files/paths, credential exclusion, streamed HTTP import and same-origin protection. One package builder/checksum test passed using synthetic Docker output, full model categories and public preferences; corrupted runtime verification fails. Two existing static/HTTP checks passed. PowerShell setup parses successfully without executing prerequisite installers.

Headless Chrome verified transfer selection/select-all/mixed state, export download, unfinished project import, idempotent reimport, separate-tab routes and 390px/320px overflow checks. All tests used isolated fixture projects and synthetic audio; no real project was imported or copied by these tests. The actual complete package build and installation on a second Windows PC remain distinct live checks; the latter requires that PC.

# Version 1.18 AI title and CLI checks

Eight AI title workflow tests, six existing runner tests and two static/HTTP tests passed. Checks use a fake signed-in CLI subprocess and isolated storage: queued title-only generation, portable validation, automatic imports, historical title and goal exclusion context, late library collisions, result hash checks, exact/near-duplicate rejection, per-category counts, selected-only idempotent creation and direct CLI queuing for the New activity endpoint. No provider or real account is used by these tests.

The Windows installer reuses the existing AI image and captures before/after Activity, metadata, image, key/settings and WAV metadata preservation records. It then configures normal host-runner startup and writes its result separately. Live installation is not complete until these checks succeed.

# Version 1.17 title generator verification

Eight isolated backend tests passed: three per category and refresh variety, exclusion of existing project/request titles, selected-only request creation, idempotent retries, concurrent tabs, pre-write validation, interrupted-ledger recovery, queue failure messages, live imported links, HTTP routes and same-origin protection. All 10 workspace regressions and both HTTP/static JavaScript tests passed.

Headless Chrome checks passed for 21 suggestions across seven categories, individual/all/mixed selection, selection retained during polling, exact two-title creation with Lower Level/five-scene settings, saved results after reload, independent tabs, refresh confirmation/cancel, and 390px/320px layouts without horizontal overflow. Desktop and mobile screenshots were inspected. Requests were queued only in isolated fixture data; no Codex process or audio provider was invoked. The mobile layout was corrected after the initial 320px check found overflow.

The new installer performs before/after preservation checks and checks Web 1.17 plus the title-plan endpoint and script. Live installation is complete only when its results.json verifies preservation.

# Activity Studio Web 1.13 verification

## Version 1.12

- All 76 offline backend tests passed. New coverage includes review drafts and optimistic revisions, screenshot limits/normalisation, portable review scope validation, stale-source rejection, protected sections and images, repeated same-Activity updates, no-change notes and ChatGPT fallback. Game checks cover safe unique practice-phone controls, packing quantities, planner destinations, recent design context and rejection of repeated complete combinations even when reordered.
- Headless Chrome checks passed for actual switch/slider scoring, packing counters, day-planner placements, inbox reply matching and notebook ordering. Boards passed 320/390/768px overflow checks with desktop/mobile screenshots inspected. No MCQ answer controls or top reading/audio toolbar were present. Tests used synthetic Audio objects for deterministic WAV playback behaviour, without provider calls.
- Browser checks confirmed native sidebar links, separate Activity URLs in two tabs, screenshot upload and correction preparation. A portable validator result was consumed by the actual request watcher; the review displayed before/after changes and the same Activity editor showed the correction. Updated review desktop/mobile screenshots were inspected.
- Production data, keys and user projects were untouched. Docker is unavailable in this environment, so the container build/start itself is unverified. The Python server and browser workflows were tested against isolated data. This release improves website navigation and content review; it does not add internet hosting, authentication or multiple-user access control.

## Earlier version 1.11.3

- All 66 offline backend tests passed. New key-storage tests cover saved/reloaded order, replacement/removal/empty-list persistence, masked public metadata, atomic-write failures preserving both old file and memory, corrupt files kept without exposing their contents, startup in a fresh server process, fake audio generation using restored keys, and denial of secret-file HTTP access. Existing project/export checks still exclude credentials.
- Browser checks restarted the actual Python server process several times against the same isolated data folder. Settings save, empty-save protection, ordering, persistent removal, confirmation/cancel for clearing all keys, no cleared-key resurrection, masked API/UI and 390px layout passed. Desktop/mobile screenshots were inspected. Only fake keys were used; no provider requests were made.
- Credential files use the mounted data directory, outside project/export/request paths. New Linux files are created with 0600 and the directory with 0700. Windows follows its filesystem access controls. Plaintext storage is documented; this update does not claim encryption at rest. Docker startup itself remains untested in this environment; process restarts with the same data folder were tested.

## Earlier version 1.11.2 checks

## Version 1.11.2

Pronoun-policy and workspace tests passed. New checks cover explicit male/female plans, matching he/him or she/her references in the controlled examples, gender-description mismatches, explicit neutral pronoun declarations, varied new reservations, policy delivery to draft/video/exercise/image/edit requests, preservation of existing character identity and portable handoff imports. This is generation guidance plus structural checks; it does not claim to resolve every pronoun antecedent automatically. No external generation or audio requests were made.

## Earlier version 1.11.1 checks

## Version 1.11.1

All three short-instruction tests and five existing exercise tests passed. Checks cover all supported layouts, concise guides, matching learner text and WAV scripts, optional Skip only in stages 1–5, strict 12-word task limits for new drafts/redesigns, legacy loading, portable companion handoffs and detecting only six outdated instruction clips while preserving existing WAV files. Changes affect wording and generation rules, without changing interactions. No external API calls were made.

## Earlier version 1.11 checks

- All 54 offline backend tests passed. Compression coverage includes progressive JPEG/photo resizing, preserved aspect ratio, PNG transparency, no upscaling, EXIF orientation, cache reuse and source-change invalidation, unchanged originals and edit tokens, mixed image manifests, all HTML export variants, Word/PDF/Rise asset references, reimport, and correct HTTP preview MIME types. The existing source/queue/video/export regressions passed.
- Browser checks passed for compressed library/editor images, live story/exercise previews, visible export-size savings, offline story/questions/exercise/Both variants, and 390px story layout. The tested delivery photo requests were below 300 KB and did not fetch the original multi-megabyte PNGs. Desktop/mobile screenshots and a side-by-side original/compressed comparison were inspected.
- Six real existing photos measured 23,781,464 bytes before and 1,029,843 bytes after compression: 95.7% saved. Measurements cover scene image assets, not the audio files or the whole ZIP. Tests used an isolated data folder and no external generation/API calls.
- Docker startup remains untested here. Dockerfile includes image_assets.py. Source originals are preserved; existing published exports require re-export/replacement to receive compressed images.

## Earlier version 1.10.1 checks

## Version 1.10.1

All nine presenter-video tests and eight workspace/handoff tests passed. The new opening check covers both levels, the exact Activity title, rejection of Welcome/story-first introductions for new scripts, generated Codex/ChatGPT instructions, video-only import enforcement and compatibility when opening existing projects. Word/TXT narration content and portable companion validators passed their existing checks. The updated examples use the title-first opening and explain the concept before the story example. This update changes guidance and validation; no external generation or new image/audio calls were made.

## Earlier version 1.10 checks

## Version 1.10

- All 48 offline backend tests passed. Added coverage for direct external writes without revision changes, stale-token save rejection, coherent snapshots when an external writer changes the source during a read, repeated draft/edit/exercise results updating the same Activity, request watcher follow-ups, portable edit validators, concurrent character reservations, diverse background allocation, dynamic matching examples and in-place ChatGPT updates preserving image approvals. Existing audio queue, export, video and learner-support suites passed.
- Browser integration passed against the Python server with an isolated data folder: three tabs retain different Activities/sections; deep links, reload, browser Back and Ctrl+click work; direct source edits refresh without revision increments; saved updates preserve the current section; independent dirty fields merge while preserving typing focus/caret; overlapping edits support both conflict choices; typing during an in-flight save survives; two completed Codex follow-ups update the original Activity without duplicates or navigation in another tab.
- Eight new requests prepared concurrently received eight unique names and eight different background plans. Their Codex examples and ChatGPT briefs contained the assigned character. Existing Activity edit requests had no new character allocation. These checks validate the plans/instructions, not photographs generated by an external model.
- Desktop and 390px mobile editor screenshots were inspected. The conflict dialog shows local and saved text with readable field names. Startup focus before the main script initializes is guarded.
- Docker image startup remains untested here. Tests use an isolated local Python server and no live Google/OpenAI calls. Changing the Activity source updates the editor; affected WAVs/images and exported files still require their normal regeneration/export workflow.

## Earlier version 1.9 checks

## Version 1.9

- All 40 offline backend tests passed. New tests cover concept/story balance, scene-reference validation (including malformed types), exact excerpt text and existing narration IDs, Lower Level three-card step grouping without losing actions/order/recording references, preservation of source project data, Level 1 exclusions, feedback prefix normalization and WAV matching, brief feedback limits in new drafts, and Both exports with separate Level 1 exercise files and correct narration assets.
- Browser checks passed for correct/retry story modals, automatic WAV play requests, replay/stop, Escape, focus restoration, retry selection reset and correct-answer continuation. Wrong feedback does not reveal the correct choice. Choice clicking still plays its WAV without a separate speaker button. Narration was simulated for deterministic checks; no live provider calls were made.
- Level 0 exercise checks passed for exact linked story excerpts, reuse of sentence WAVs, three grouped legacy route cards, sequential original card recordings, correct scoring and concept-stage exclusion. Level 1 retains its legacy step count and excludes memory reminders. Responsive layouts checked at 320, 390, 768 and 1366 pixels; mobile route cards use a single column to keep long wording readable. Desktop/mobile screenshots were inspected.
- Editor browser checks passed for practice-focus edits, numeric story-scene input, Lower Level step-count controls, Level 1 fourth-step allowance and migration guidance for old projects. Existing Activities need new references or a companion redesign; old exports remain unchanged. New drafts/redesigns use the updated rules; already-prepared requests need to be prepared again.
- Docker startup remains untested in this environment. The update is a code package and does not replace the user's data.

## Earlier version 1.8 checks

## Passed

- Full backend regression run: 33 tests passed. Expanded queue suite: all nine tests passed (36 unique backend tests across these runs). Queue tests cover sequential execution, deduplication, latest waiting script, ready-clip skipping, pause/reorder/remove/resume, restart without keys, shared quota failure/retry, active script/preferences edits without stale writes, cross-batch request spacing, manual-test reservation, atomic bulk validation and corrupt-queue recovery with the original bytes preserved.
- Browser queue workflow passed across two tabs: bulk add, shared paused state, duplicate prevention, reordering/removal, progress, stable controls/keyboard focus during progress updates, editing another Activity while generating, all client tabs closed while the server continued, automatic next batch/completion, and removed Activity recordings untouched. Mobile layout checked at 390px, including long filenames. The per-project Generate / queue all path also passed. Tests used an isolated fake provider and synthetic WAVs, no live Google requests.
- Queue metadata is whitelisted and contains no API keys or clip text. Dockerfile includes the new audio_queue.py module. Learner templates are unchanged from 1.7.

Prior game and companion checks retained:


- All 27 offline backend tests passed, including exercise-only immutable content checks, stale-result/revision rejection, safe named exports, template exports, WAV handling and companion handoffs. New checks cover focus notification WAVs, valid timing bounds, rejection of MCQ/practice designs and allowing four chat pairs. The example uses five mechanics and relevant chat/inspection simulations.
- 23 learner cases passed across retained boards, legacy inputs rendered without compulsory pagination, and new message studio, radar, inspection and focus desk cases. Checked placing all replies, inspecting all signals, ordering tasks and enabling focus mode, automatic correct/retry WAV feedback, tokens, skips, navigation, desktop and mobile widths. Real synthetic WAV files were used; no speech API was called.
- Additional simulation checks passed at 320, 390 and 768px: three messages share a phone, four inspection points share a board, three desk tasks share a clipboard, no single-task labels, no answer-picking UI, no top controls, explicit touch-sized audio buttons. Held synthetic audio made timing tests deterministic.
- Distraction timing pauses during active narration, feedback (including after its audio stops), hidden tabs, pointer drags and learner pause. Timed notifications appear, have a WAV speaker button and can be silenced. Focus mode plus correctly ordered tasks completes the stage. Long elapsed time alone does not fail a stage or change points. Radar motion is pausable and respects reduced motion.
- Editor/HTTP checks passed for new game-type options without MCQ/practice options on fresh Activities, numeric distraction settings, exercise-only Codex validation/watcher import, ChatGPT paste completing its request, preserved story/questions/video and draft export containing the new game engine.
- Desktop/mobile screenshots of the phone, scanner and desk were inspected. Story HTML remains byte-identical to 1.6. The reference phone/radar/conversation files were re-read; findings are in REFERENCE REVIEW.txt.
- Update ZIP integrity and absence of replacement user data are checked before delivery.

## Verification limits

Docker is unavailable here, so image/container startup was not tested. The Python app was exercised locally. No real Google or external content-generation requests were made; generated teaching content and voice delivery still need educator review. Changed stage guides and notification clips must be generated before ready export. Existing requests/exports retain their older rules/content; prepare a fresh redesign and re-export.

The supplied PDF worksheet layout is unchanged. Word XML/package and content checks passed; visual Word pagination is unverified because LibreOffice is unavailable. Simulations do not send messages, scan real signals or change actual phone/device settings.

## Maintenance phase 0

Packaging tests import every top-level Python module in a subprocess with temporary ACTIVITY_DATA set before imports. Docker wildcard coverage is checked. Browser sources receive node --check when Node is installed (otherwise explicitly skipped). A separate isolated test server checks every web asset, / and JSON /api/state over loopback. This does not verify a Docker build, browser interactions, external APIs or model inference.

## Phase 1 and 2

Voice audition did not run: Kokoro, Torch, soundfile, faster-whisper and voice weights are absent. No sample recordings or performance measurements are claimed. Synthetic-synthesizer tests cover local generation without Google keys/delay, profile isolation, queue execution, complete replacement activation, unknown legacy audio, and an injected crash between set rename and pointer commit followed by resume. A literal known Gemini fingerprint checks compatibility. Real voices, phonemizer/model dependencies and Docker installation need an on-machine trial.

## Phase 3

A fake CLI subprocess covers opt-in only, claim races, stale heartbeat with live/dead processes, credential environment scrubbing, refusal of API-key login, usage cooldown, no retries for validation/input errors, bounded transient retries and partial image success. Prompts are injected in tests, so no network or real account is used. Headless image generation and a real signed-in Codex execution were not tested.

## Phase 4

Fake transcriptions test contractions/numbers, critical-token flags, short-clip wording, actual WAV-byte invalidation even when audio progress metadata is updated, changed text/model, combined clips derived from parts, pause and flagged leaf selection. Audio bytes remain unchanged. Whisper inference was not run because optional packages/models are absent.

## Phase 5 and release verification

The complete expanded suite passed 99 tests, including every original test. Five pipeline tests cover defaults off, image-request recovery after an interrupted ledger write, relevant-content reruns, queue idempotence across simulated restarts, image/voice/review gates, and one real Draft ZIP recovered after a simulated crash before receipt commit. The export uses labelled synthetic photos and WAVs; no generated teaching media is claimed.

Headless Chrome checks with an isolated Python server and synthetic synthesis/transcription confirmed local-mode generation with no Google keys, advisory mismatch display, re-recording only the one flagged leaf clip, a complete voice-profile switch, runner opt-in, pipeline timeline and 390px Finish/Settings layouts. Desktop/mobile screenshots were inspected. The initial profile-switch browser wait hit the test's 30-second timeout; the backend completed at 30.7 seconds, and a continuation verified the switched complete set in the UI. These checks do not verify actual voice quality or transcription accuracy.

All companion validator files and the Gemini fingerprint function were compared with the v1.12 ZIP and remained unchanged. Docker read-only/cap-drop/loopback settings were retained. No user data or actual API credentials were used in tests or included in packaging.

Not verified: Docker build/start, native host launcher installation on a clean PC, actual Kokoro/Whisper inference, voice audition timings, and actual signed-in/headless Codex image generation. Optional dependencies and model files are absent here. New runtime code paths are tested using fakes; no subscription or paid API calls were made.

## Batch updates release 1.14 — 2026-12-02

Added a preserved-source batch workflow for up to 50 older Lower Level Activities, following the Cleaning Up After Myself pilot. Story/exercise folders and ZIPs can be paired automatically or manually. Originals are retained; each conversion uses a separate subscription-based companion request and a separate Studio project. Embedded scene photographs are staged as references when the legacy structure is readable. Arbitrary source JavaScript is never executed. Extracted agent instructions/executable helpers are not activated in request workspaces.

The new batch page supports normal links/new tabs, sequential opt-in host-runner requests or a copied batch prompt, per-item conversion notes/errors, checks, fixed Kokoro voice jobs and checked exports. Queue overrides survive restart without changing global settings or requiring Google keys. Existing ordinary queue behavior and voice-switch safeguards remain in force.

Each converted project is linked to a server-held validation policy. Before all exports, including drafts from the normal Finish page, it must pass the current new-draft content specs, have current scene images and WAVs, and use Kokoro. Final exports retain educator approval requirements. An invalid item does not stop valid neighbours; successful per-Activity ZIPs and a checks report are combined into a batch ZIP. Interrupted operations retain sources/projects and can be retried. Completed import bindings can recover an interrupted receipt write.

Verification: the full suite passed 124 tests before the final source-instruction filter and immutable-policy regression additions. The final targeted batch suite passed all 16 tests (126 tests covered across full and targeted runs). It includes one actual synthetic-media draft export next to an invalid neighbour, strict draft gating, persisted Kokoro overrides with global Gemini/no Google keys, source pairing/isolation/path rejection, embedded photos, request idempotence and immutable validation requirements. Existing validators and Gemini fingerprints were not weakened.

Headless Chrome verified folder/ZIP upload, matching, request preparation, refresh and another tab, preserved draft selection, desktop and 390px mobile layouts with no horizontal overflow or page errors. Screenshots were visually inspected. UI tests used an isolated data folder and synthetic sources; no provider or subscription work was run. Actual Codex conversion remains an explicit user/runner action; semantic fidelity still requires educator review. The pilot chat separately verified real Kokoro narration and the current learner players.

## Direct Rise recovery release 1.15 — 2026-12-02

Added streamed Rise web/SCORM ZIP uploads and a main ZIP containing independent Rise exports. Recognized published course data is decoded as inert JSON; source scripts are never executed. The importer recovers inline stories, packaged exercise web objects, local/embedded pictures and audio, native Rise process/question source data and attachments. Each course retains its own source roots; original uploads are preserved. Equivalent recovered content is deduplicated, while different versions with the same title remain separate.

The upload path streams to disk with a 1 GB input limit. Expansion has shared 3 GB/20,000-entry, four-level nesting and 50-course bounds. Unsafe paths, links, encrypted/unrecognized/broken packages and external-only content are reported. Failure of one course does not discard other recovered courses. Manual pairing can complete a partial Rise recovery and survives rediscovery. Published-course content is not an authoring-project reconstruction.

The existing conversion, Kokoro queue and server-held new-Activity export policies remain in force. Recovery alone starts no provider, runner or audio jobs and does not edit existing Activities.

Verification: the full suite passed 143 tests before the final additional pairing and mixed-wrapper regressions. The final targeted Rise suite passed 19 tests, and the existing batch suite passed 16 tests (145 cases covered across full and focused runs). Cases include individual web/SCORM fixtures, main ZIPs, nested web-object ZIPs, native process media, embedded audio, partial/missing/external content, duplicate imports, different same-title versions, unsafe/deep/oversized collections, mixed unpacked course roots and the streamed HTTP endpoint. No 1 GB stress-test claim is made.

An isolated integration check recovered four available real Accepting a Different Choice web exports individually and inside one main ZIP: three distinct versions were retained and one identical recovered version skipped. All recovered versions included the story image files and 24 exercise WAVs. SCORM paths/manifests were verified using synthetic fixtures; no real SCORM package was supplied for this change.

Headless Chrome verified the new upload button, one main ZIP yielding two independent courses, duplicate/error reporting, conversion request preparation, refresh/new tab and desktop/390px mobile layouts with no page errors or horizontal overflow. Screenshots were inspected. Existing validators and Gemini fingerprints were not changed. Source preservation was verified after deployment: 13 Activities and 16 saved keys remained; SHA-256 comparisons covered definitions/settings/key-file/.env, and filename/size/mtime comparisons covered 11,088 existing WAVs, with no differences. The installed image reuses the existing AI runtime without model/dependency downloads.

## Embedded image repair 1.15.1 — 2026-12-02

Reference staging now recognizes embedded WebP and GIF images alongside PNG/JPEG before attempting filesystem access. Validated images are decoded into PNG references with bounded size and dimensions. Unsupported or broken image data produces a short error; stored legacy errors are redacted and bounded before display.

Verification: six focused image-staging tests, 16 batch tests and 19 Rise recovery tests passed (41 focused tests). All 61 recovered story images in the 12 affected real requests decoded successfully. The deployed repair prepared those 12 requests using their existing IDs, leaving the other 11 request inputs unchanged. No AI or audio jobs were queued. Installation preservation checks confirmed unchanged activity definitions, settings, saved keys and metadata for 11,088 existing WAV files. Version 1.15.1 reuses the installed AI runtime.

## UI 1 authoring workspace 1.16 — 2026-12-04

Applied the approved UI 1 layout across the authoring workspace: photo-card library, independent-tab editor, images, narration and queue, presenter scripts, Codex requests, batch updates, corrections, file checks, settings and export checks. Removed the design name, sidebar filler and promotional panels. Learner export templates and Gemini fingerprint logic are unchanged.

Narration has explicit clip checkboxes, Select all (Select all shown when filtered), mixed state, selected count, clear selection and regeneration of the exact checked clips. Existing voice-profile checks and recording backups remain in effect. Browser generation endpoints were intercepted; no provider or real voice generation was used.

Eight new backend tests passed for explicit image reapproval after prompt edits, retained approval after title-only changes, stale-review rejection, absent-image rejection, derived runner-status reconciliation after uploads, read-only status summaries, request-heartbeat detection and exclusion of stale claims from the Running count. Reapproval updates only the reviewed scene; it does not approve content or other images.

The full suite ran 158 cases: 156 passed and two synthetic audio-job tests exceeded their timing windows during the interrupted long-running session. Both unchanged tests passed on an isolated rerun (37.5 seconds). After a rapid hash-navigation race was fixed, all 10 workspace regressions and both static HTTP/JavaScript checks passed again. No assertion or production audio logic was weakened to clear the timeouts.

Headless Chrome against isolated sample data verified three photo cards; 120 clips; individual/all/mixed/filtered/clear selection; selection retained through polling; exact selected-clip regeneration payload; independent tabs; upload/status reconciliation; enabled stale-image review with explicit confirmation; retention of other stale images; eight editor sections; workspace pages; notifications; and 390px/320px layouts. No page errors occurred. Light, dark and mobile screenshots were inspected and sidebar/link contrast corrections applied. Photographs and synthetic WAVs are fixtures, not new teaching media.

The code-only installer reuses the existing AI runtime. It captures SHA-256 checks of existing activity definitions, metadata, images, settings and saved keys, plus WAV filename/size/timestamp records; checks the new version and UI assets; and compares preservation records after restart. Docker installation is not complete until live verification succeeds.

Live Web 1.17 installation verified: all 36 Activities and 16 saved keys retained, 261 SHA-256 file checks and 24,263 WAV filename/size/timestamp checks passed, and no requests were lost. The title-plan endpoint and script are available; no title generation, Codex or audio jobs were started in production.

Live installation verified Web 1.18 and unchanged 36 Activities, 16 saved keys, 261 hash-checked files and 24,263 WAV file metadata records. CLI sign-in and automatic Windows sign-in startup completed. One real title-only CLI job generated 21 suggestions, passed the portable validator and imported automatically. No activities, images or audio were generated by that smoke test. Desktop/mobile browser checks also passed using synthetic title results; two selected fixture drafts and a single New activity draft queued without prompt copying.

Live Web 1.19 installation passed preservation checks: all 36 Activities, 16 saved keys, 261 SHA-256 files and 24,263 WAV metadata records retained. The complete second-PC folder was built from the real current runtime. Linux model cache links required Docker-side dereferencing; the resulting tar contains 80 ordinary model files, all 11 installed Kokoro voices, and no credential filenames. All 146 package manifest entries passed SHA-256/size verification. The two updated package/restore tests passed, including model-archive link/path rejection and retention of existing files. Actual fresh installation still needs to run on the other PC.
