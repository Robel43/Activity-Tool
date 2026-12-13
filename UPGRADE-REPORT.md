# Activity Studio Web 1.13 — implementation and verification

This release implements Phases 0–5 in order. Gemini remains the default. All
three pipeline switches default to OFF. Existing data, WAVs, queue files and
exports are retained. No companion validator was changed, and the Gemini
fingerprint implementation matches the v1.12 archive.

## Per-phase results

| Phase | Files changed or added | Tests and results |
|---|---|---|
| Baseline | No implementation changes | Original 76 tests passed. |
| 0: maintenance | Dockerfile; tests/test_packaging.py; tests/test_web_static.py; TESTING.md | 3 new tests; all 79 passed. Imports use a temporary ACTIVITY_DATA in a separate process. Wildcard packaging, JavaScript syntax and loopback static/state delivery covered. |
| 1: audition | tools/voice_audition.py; tools/VOICE-AUDITION.md; later shared installer tools/download_models.py | 79-test regression passed. Actual audition could not run: Kokoro and voice weights are absent. No audio samples or machine timing measurements are claimed. |
| 2: profiles/local synthesis | audio_profiles.py; local_tts.py; requirements-local-ai.txt; tools/download_models.py; core.py; audio_engine.py; audio_queue.py; wave_bundle.py; exporter.py; server.py; Dockerfile; compose.yaml; web/audio-tools.js; web/app.js; web/index.html | 5 new profile tests; all 84 passed. Fake synthesis covers no Google keys/delay, complete replacement, literal Gemini fingerprint, unknown legacy audio, local queue and crash/resume around pointer commit. |
| 3: host runner | tools/codex_runner.py; runner_status.py; Start Codex Runner.cmd; Stop Codex Runner.cmd; server.py; web/audio-tools.js; web/app.js | 6 new runner tests; all 90 passed. Fake CLI subprocess covers opt-in, claim races/staleness, environment scrubbing, login refusal, usage cooldown, no-retry cases, bounded transient retry and partial images. |
| 4: advisory checks | audio_qa.py; core.py; audio_queue.py; exporter.py; server.py; web/audio-tools.js; web/app.js; web/workspace.js | 4 new tests; all 94 passed. Fake transcription covers critical words, short clips, changed WAV/text/model, combined parts, pause/cache and flagged leaf selection. An additional audio hardening run passed 18 tests. |
| 5: optional chaining | pipeline.py; automation_exports.py; core.py; audio_queue.py; exporter.py; server.py; web/audio-tools.js; web/app.js; web/style.css | 5 new tests; full expanded suite passed 99. Version reruns, restart recovery, approval/voice gates and a real Draft ZIP recovered after an injected receipt-write crash are covered. |

README.md, START HERE.txt and TESTING.md describe installation and use. Final
hardening also keeps profile warnings in sync across tabs when global preferences
change, uses the native Codex executable or official Node entry instead of a
Windows batch wrapper, and restricts runner execution to ChatGPT authentication
with the OpenAI provider. It never reads authentication files or copies tokens.

## What the checks establish

- A confirmed voice change generates a complete pending set. The old set stays
  active until every replacement and combined question is valid. A complete old
  backup is copied before the metadata pointer switches; locked old files may
  remain in their original location as well.
- Legacy Gemini is adopted only when its provenance can be verified against the
  current Gemini settings. Unknown recordings can be explicitly retained read-only
  for listening review or replaced completely. Re-recording does not silently mix
  a different engine, voice, speed or model profile into the active set.
- Actual WAV hashes, expected-text hashes, ASR model and comparison configuration
  identify advisory results. A flag asks the educator to listen; it never declares
  the audio wrong or blocks export. Checking never changes a WAV.
- The runner handles only explicit .runner-queued requests, one at a time. Kernel
  locks protect stale-claim replacement; heartbeat/PID checks prevent a live job
  being reclaimed. Raw CLI output and environment secrets are not written to its
  controlled log. Partial valid content remains available when images are missing.
- Automation never sets image approval, Reviewed, educator review or Ready-export
  gates. It prepares requests without opting them into the runner, queues only an
  allowed voice profile after image approval, and creates Draft exports only after
  the existing readiness checks pass. Durable version ledgers and export receipts
  prevent duplicate completed actions across restart/crash boundaries.

Headless Chrome was exercised with an isolated server and synthetic narration and
transcription. It verified local mode without Google keys, advisory UI, only the
one flagged leaf being re-recorded, a complete voice replacement, runner opt-in,
the pipeline timeline, and desktop/mobile layouts. Screenshots were inspected.
One browser wait used the default 30-second timeout while a synthetic complete
replacement took 30.7 seconds; a continuation verified the finished set in the UI.

## What was NOT verified

- Docker build or container startup: Docker is unavailable in this environment.
- Real Kokoro synthesis, Whisper transcription, narration quality or speed: their
  packages/models are not installed. Synthetic tests do not establish model quality.
- Sky on this installed runtime: no voices are installed. `af_sky` is listed in the
  publisher's voice catalog; the app/audition still verify local weight availability.
- Real signed-in Codex execution, subscription-limit behaviour against a live
  account, or headless image generation. The manual companion workflow remains.
- Host Python/Codex installation on a clean Windows PC and the Windows launchers
  against that installation. CLI behaviour was tested using fake subprocesses.

No production projects, real credentials or account sessions were used in tests.
The release ZIP excludes data except data/.gitkeep, credential files and model
weights. Keep the complete existing data folder during an update.

## Exact installation and start commands

Run in the extracted Activity-Studio-Web folder. Keep your existing data directory.
For the normal Gemini build:

```powershell
docker compose stop
docker compose up -d --build
```

Before the optional build, create or edit .env in the Studio folder and set INSTALL_LOCAL_AI=1. Keep other existing values. This preserves the optional build when Start Studio.cmd is used later; setting only a PowerShell environment variable lasts for that shell. See .env.example.

For optional local narration and Whisper, stop Studio before downloading/updating
models. In PowerShell:

```powershell
docker compose stop
$env:INSTALL_LOCAL_AI="1"
docker compose build
docker compose run --rm studio python tools/download_models.py
docker compose up -d
docker compose run --rm studio python tools/voice_audition.py --data /data
```

Initial downloads need internet. The optional build installs espeak-ng and English
phonemizer assets; model weights/cache persist under data/models. Open
`data/voice-audition/index.html` and listen. It compares installed Sky plus the
highest publisher-graded available American female voices; the top two are tested
at 0.9, 0.95 and 1.0 speed. Grades describe the publisher's training-data assessment.
The tool prints audio seconds per compute second (higher is faster). If you need
Kokoro assets only, add `--kokoro-only` to the downloader command.

For the host runner, install Python 3.12 and the official Codex CLI. If Node/npm is
already installed, the official npm installation is:

```powershell
npm install -g @openai/codex
codex login
codex login status
python tools/codex_runner.py --data ".\data" --port 8765
```

Choose ChatGPT sign-in. Use **Codex requests → Send to runner** for the request you
want executed. Start Codex Runner.cmd is a launcher for the same command. Stop
Codex Runner.cmd requests a graceful stop. For a custom folder/port, pass matching
`--data`/`--port` arguments. To stop a custom data folder:

```powershell
python tools/codex_runner.py --data ".\data" --stop
```

Use the same host data-folder location in Settings → Codex companion folder. The
runner stays outside Docker. It strips OpenAI/Codex key/token/cookie/secret
variables before spawning, verifies ChatGPT login, and supplies workspace-write,
forced ChatGPT login and OpenAI provider settings. `--skip-git-repo-check` permits
prepared request folders outside Git; it does not weaken the sandbox. It never
uses full-auto, danger or network-bypass flags.

Reload Studio with Ctrl+F5 after updating. Save the desired engine/voice/speed in
Settings. Confirm a full replacement in an existing Activity when changing its
voice. After content corrections, update affected audio and export again.

## References checked

- [Official Codex non-interactive execution](https://learn.chatgpt.com/docs/non-interactive-mode)
- [Official Codex authentication](https://learn.chatgpt.com/docs/auth)
- [Official configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Kokoro implementation](https://github.com/hexgrad/kokoro)
- [Publisher voice list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
