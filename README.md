# Activity Studio

**Activity Studio Web 1.24** is a browser-based workspace for authoring practical life-skills learning activities. Educators can build connected stories, interactive exercises, narration, worksheets and presenter video scripts, then review and export them for learners.

The learning content is designed for adults who benefit from clear language, short instructions, readable layouts and audio support, including people with intellectual disabilities. Educator review remains essential before sharing an activity.

This repository contains the application source. It does **not** include personal activities, API keys, account sessions, generated recordings, downloaded AI models or the large prebuilt Windows installer.

## Features

| Area | Capabilities |
| --- | --- |
| Activities | Photo-card library, independent browser tabs, activity-specific URLs and responsive authoring screens. |
| AI titles | Requests three suggestions per category, checks against existing titles and creates requests for selected suggestions. |
| Story | Connected character scenes, scene images, questions, narration and HTML previews. |
| Exercise | Six stages using supported game interactions selected for the learning goal, including messaging, scanning, device practice, sequencing, packing and planning. |
| Learning levels | Level-specific generation rules, including story reminders and up to three connected-step cards for Level 0. |
| Images | Upload, review and compressed delivery assets while retaining original source images. |
| Audio | Gemini narration or optional local Kokoro, saved voice profiles, selected-clip regeneration and a sequential activity queue. |
| Audio checks | Optional Whisper transcription flags clips for listening review; it does not replace educator judgement. |
| Video scripts | Concept-first presenter scripts with the activity title, explanations, story examples and practical tips. Produces scripts, not finished videos. |
| Review & updates | Title/category search, issue reports, screenshots and scoped correction requests. |
| Batch updates | Recover older content, prepare conversions and check each activity before export. |
| Transfer | Move unfinished activities between installations using project-transfer ZIPs. |
| Export | Story/exercise HTML, narration assets, worksheets and the formats offered on Finish. |

**Earlier in 1.21:** automatic Rise 360 publishing has been removed, including its page, upload endpoints and browser-worker startup. **Rise Web/SCORM ZIP import remains supported.** Adding exported content to Rise is a manual step.

## Platform improvements in 1.22

- Rotating private traceback logs and a lightweight `/healthz` endpoint.
- Explicit `ALLOWED_HOSTS` and `STUDIO_BIND` for protected LAN/VPN/proxy access.
- Finish-page readability warnings, local axe browser audits and direct SCORM 1.2/2004 export.
- Activity content/image version history with revision-checked restore.
- A private Settings backup ZIP, with confirmation that saved API keys are included.
- Disk-backed large uploads, cached request summaries, separated storage/request/editor code, CI and the [MIT licence](LICENSE).

See [platform configuration and limits](docs/PLATFORM-UPGRADE.md), including LMS resume behavior and required manual accessibility checks. Use SCORM 1.2 for standard Moodle installations.

## Requirements

- Docker Engine with Compose v2, or Docker Desktop using Linux containers.
- A modern browser and internet for initial builds and optional model downloads.
- For the host Codex runner: Python 3.12 and an installed, signed-in Codex CLI. Installing that CLI through npm also requires Node.js/npm.
- For Gemini narration: your own compatible Google audio API key and speech-model access.
- For local Kokoro/Whisper: the optional AI image and model files. CPU inference is supported; speed depends on the computer.

The app runs inside Docker. The Codex runner runs on the host and shares the app's data folder. A phone accesses the browser interface; it does not run Docker or the CLI.

## Install from source

### Download and configure

```powershell
git clone https://github.com/Robel43/Activity-Tool.git
cd Activity-Tool
```

Alternatively, extract the repository ZIP into a permanent, writable folder. For a **new** installation:

```powershell
Copy-Item .env.example .env
```

If `.env` exists, edit it instead of overwriting it. Defaults:

```dotenv
INSTALL_LOCAL_AI=0
STUDIO_PORT=8765
```

For the host runner with Docker on Windows, set the shared host path before starting:

```powershell
$env:ACTIVITY_HOST_DATA = Join-Path $PWD 'data'
```

`Start Studio.cmd` sets that path automatically. You can also put `ACTIVITY_HOST_DATA` with the installation's absolute data-folder path in your private `.env`.

### Start the app

Start Docker Desktop first, then:

```powershell
docker compose up -d --build
```

Open **http://127.0.0.1:8765**. Use your chosen port if you changed `STUDIO_PORT`. Windows users can use `Start Studio.cmd` for subsequent starts and `Stop Studio.cmd` to stop it.

In **Settings**, save narration preferences and add Gemini keys if needed. Keys persist in the mounted data folder; rebuilding or restarting the container should not remove them.

## Enable local Kokoro audio

Set `INSTALL_LOCAL_AI=1` in your private `.env`, keeping other values. Run:

```powershell
docker compose stop
docker compose build
docker compose run --rm studio python tools/download_models.py
docker compose up -d
```

The build installs optional AI dependencies. The explicit download command fetches Kokoro and the default Whisper `small.en` model into `data/models`. Downloads can be large. For Kokoro only:

```powershell
docker compose run --rm studio python tools/download_models.py --kokoro-only
```

To compare installed local voices:

```powershell
docker compose run --rm studio python tools/voice_audition.py --data /data
```

Open `data/voice-audition/index.html`, listen, then choose **Kokoro** and save voice/speed in Settings. Keep `INSTALL_LOCAL_AI=1` for future rebuilds. Models remain in `data/models` and are excluded from Git.

## Set up the Codex runner

The runner processes explicitly queued generation and conversion requests without copying prompts into a chat. Install Python 3.12 on the host. If an appropriate Codex CLI is not already installed:

```powershell
npm install -g @openai/codex
codex login
codex login status
```

Complete **ChatGPT sign-in**. This runner expects ChatGPT authentication and refuses API-key-only authentication. Your account's access and usage limits still apply.

Start Studio, then run:

```powershell
python tools/codex_runner.py --data "./data" --port 8765
```

On Windows, `Start Codex Runner.cmd` can locate the installed CLI, help with sign-in and start the runner in the background. Send the desired requests to the runner from the tool. They run sequentially; inspect progress and errors in **Codex requests**.

For a custom port/data location, supply matching `--port` and `--data`. The Docker mount, runner and Codex companion-folder setting must reference the same data directory.

Stop gracefully with `Stop Codex Runner.cmd`, or:

```powershell
python tools/codex_runner.py --data "./data" --stop
```

The runner does not bypass account limits or approve educator review. Image completion depends on the available generation workflow; use the manual companion/upload route when images remain missing.

## Create and update activities

1. **Title generator or Activities:** request titles, select suggestions or start an activity directly.
2. **Codex requests:** queue creation and resolve generation/validation issues.
3. **Editor:** review Brief, Story, Questions, Exercise and Images; correct content and approve images.
4. **Audio:** select clips or use select all, queue missing/changed narration and listen. Audio queue processes queued activities one after another.
5. **Video script:** review the script and produce the finished video separately if required.
6. **Finish:** run checks, complete educator review and export.

Use **Review & updates** to search existing activities by title or category, describe an error, select sections allowed to change and add screenshots. Send the report to the Codex CLI, preview the separate proposal, then approve or reject it. After approval, regenerate affected audio and export again.

Saving global preferences does not silently replace an existing activity's voice. Confirm a complete replacement in its Audio voice options when changing engine/voice/profile. Old recordings remain active until the replacement set passes checks.

## Import older activities

In **Batch updates**, upload supported legacy content or Rise 360 Web/SCORM ZIPs. You can upload a main ZIP containing independent Rise export ZIPs. The importer looks for recoverable story/exercise content and embedded images/audio, then prepares conversion requests for selected activities.

Recovery depends on the export's contents. Read recovery notes, supply missing assets and check each converted activity before export. Conversion does not automatically approve content for learners. See [BATCH-UPDATES.md](BATCH-UPDATES.md).

Rise ZIP recovery does not need a signed-in Rise browser. This version does not upload courses to Rise.

## Transfer activities between computers

1. Select activities in **Transfer activities** and download the transfer ZIP.
2. Copy that ZIP to the other computer.
3. Import it on that installation's **Transfer activities** page and continue editing.

Unfinished activity content and assets are supported. Running jobs and account sign-ins do not move. Each computer retains its own saved keys and preferences.

### Full Windows package

From an installation with a working AI image and downloaded models:

```powershell
python tools/build_second_pc_package.py --output "C:/Activity-Studio-Second-PC"
```

The builder produces app source, a Docker image archive, installed models, a manifest and `SETUP.cmd`/`START.cmd`. Copy the **whole folder** to the other PC before running `SETUP.cmd`. It excludes personal projects, keys and sessions; transfer projects separately.

The GitHub ZIP is **not** that prebuilt package. Do not run `tools/setup_second_pc.ps1` directly from a source checkout: it expects the generated package's runtime archives and manifest. Follow that package's setup notes for prerequisites and first-run prompts.

## Updates and backups

Keep the **entire `data` folder**, including hidden files/subfolders, plus your private `.env`. Compose mounts `./data` into `/data`; replacing an application image does not replace that folder.

Before updating, finish or pause audio jobs, stop the runner, stop Studio and make a separate backup of `data` and `.env`. Then:

For an existing installation with working local Kokoro, download the updated source
without replacing `data` or `.env`, then run **Update Studio.cmd**. It uses the
existing container's exact image as its runtime base, verifies local AI dependencies,
checks preservation before/after, and replaces application code only. It does not
install AI packages or download models. If a code build fails, the working container
is kept; failed post-update verification restores the previous image.
Model-cache checks run inside Docker, avoiding Windows errors when the cache
contains Linux links or reparse files.

For a Git checkout, update the source first with `git pull --ff-only`, then run
`Update Studio.cmd`. The helper is for an already running local-AI installation;
use the installation sections above for a fresh machine. A small accessibility
engine download may be needed when upgrading an older image that lacks axe.

`Start Studio.cmd` now starts an existing image with `--no-build`. It only builds
when no installed image exists, avoiding repeated local-AI downloads at startup.

Restart the runner and reload with **Ctrl+F5**. Keep `INSTALL_LOCAL_AI=1` if enabled. Never replace existing data with an empty folder from another installation.

Keys are stored under `data/.secrets`. They are persistent credentials protected by the machine's filesystem permissions; the app does not claim encrypted storage at rest. Do not commit data, `.env`, browser profiles, CLI authentication files or transfer exports.

When upgrading from a custom Rise-enabled installation, stop its old publisher and remove the **Activity Studio Rise Publisher** Windows startup entry. The compatibility `rise_launcher.py`/`rise_worker.py` files here are inert; current setup does not start a Rise browser.

## Hosting and phone access

Default Compose binds to `127.0.0.1`. To use protected LAN/VPN access, set exact `ALLOWED_HOSTS` and the appropriate `STUDIO_BIND` interface in `.env`; see [configuration](docs/PLATFORM-UPGRADE.md). The app is intended for a single trusted author and **does not include public multi-user authentication or authorization**.

For phone/remote access, use an authenticated access layer with HTTPS, or a private network/VPN with appropriate host binding. Protect the runner and persistent storage and configure backups. Do not expose port 8765 directly to the public internet. GitHub hosts the source, not the running Python app or runner.

A server needs Docker, persistent storage and a supported host environment for the signed-in runner. Local audio also needs optional dependencies/models and sufficient CPU/memory. Windows launchers are not Linux service installers; server access control and process supervision require deployment configuration.

## Stories, practical exercises and approval-based reviews

Web 1.23 teaches the meaning, importance and practical use of a concept at both levels. New practical exercise types include a bookmark playground, savings pots and short branching scenarios with realistic character reactions, recorded choice audio and animated rewards. Review & updates sends corrections directly to the Codex CLI and retrieves a separate proposal for preview and explicit approval. [Workflow and compatibility details](docs/LEARNING-AND-REVIEW.md).

Existing activities are retained. Use Review & updates to improve their content, then generate changed audio and export again.

## Development and testing

Python 3.12 is the target. The server uses Python's standard-library HTTP server; the frontend uses vanilla JavaScript/CSS without a build step. Pillow, ReportLab and python-docx support assets/document exports; optional AI dependencies are separate.

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python server.py --host 127.0.0.1 --port 8765
```

On Linux/macOS, use `.venv/bin/python`. Set `ACTIVITY_DATA` to a separate directory for development. Never point experiments at production activities.

```powershell
python -m unittest discover -s tests
node tests/review-search.test.cjs
```

The development requirements also include Ruff and Black. To format changes:

```powershell
python -m ruff check --fix --select I .
python -m black .
```

Node is needed for JavaScript tests. Web 1.22 passed **181 Python tests and six Node tests** in Linux CI, plus the phone authoring workflow, axe browser self-test, exported story/exercise scans and an isolated Docker restart/key-permission check. Ruff and Black formatted the source; CI checks formatting on future changes. These checks do not establish live AI-provider availability, LMS certification or installation on every machine. [TESTING.md](docs/TESTING.md) and [UPGRADE-REPORT.md](docs/UPGRADE-REPORT.md) contain historical results for their named releases.

### Source layout

```text
server.py                HTTP routes and application startup
core.py                  Public compatibility facade
core_storage.py          Storage and archive imports
core_validation.py       Parsing and content validation
core_requests.py         Generation requests and result import
web/                     Authoring UI and browser navigation
templates/               Learner HTML and exercise runtime
companion/               Generation/correction instructions and validators
audio_*.py, local_tts.py  Profiles, queue, synthesis and advisory checks
review_engine.py         Scoped corrections and review history
batch_updates.py         Legacy conversion workflow
rise_recovery.py         Rise Web/SCORM ZIP extraction
title_generator.py       AI title workflow
project_transfer.py      Portable unfinished-project transfer
tools/                   Host runner, downloads, setup and packaging
tests/                   Isolated regression tests
data/                    Created at runtime; private, excluded from Git
```

Passive request, pipeline and audio timings are documented in [Performance measurement](docs/PERFORMANCE.md). Collect normal-use data before choosing optimizations.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| App will not start | Start Docker's Linux engine; run `docker compose ps` and `docker compose logs --tail 100 studio`. Check for port conflicts. |
| Requests stay Queued | Check host runner status, ChatGPT sign-in and matching data directory/port. |
| CLI not found | Open a new terminal after installation, check `codex login status`, or use `Start Codex Runner.cmd`. |
| Kokoro unavailable | Keep `INSTALL_LOCAL_AI=1`, rebuild, download models explicitly and inspect local voice availability in Settings. |
| Voice-profile warning | Retain the existing voice or confirm a complete replacement in the activity's Audio options. |
| Missing/stale audio | Save text changes, regenerate affected clips and listen before export. Transcription flags are advisory. |
| Keys missing after reinstall | Confirm Compose mounts the original `data`, including `.secrets`. Never paste keys into reports. |
| Old interface | Reload with Ctrl+F5 and confirm the rebuilt container is running. |
| Missing Rise-import assets | Review recovery notes, supply missing files and run checks before export. |

Bug reports should include the app version, operating system, affected screen, reproduction steps and sanitized errors/screenshots. Exclude credentials, account information and private learner content.

## Licence

Application source is available under the [MIT licence](LICENSE). Third-party dependencies and downloaded AI models retain their own licences. The locally installed axe-core assets include their MPL-2.0 licence.


## HeyGen video generation

The Video script page can queue a 1080p presenter video using a private HeyGen template, the selected level’s saved narration and approved story images. Generation uses the host Codex runner’s HeyGen OAuth connection and the account’s plan credits. Review, download and export current completed videos from the same activity. Personal template IDs and sign-ins stay outside the source repository. [Setup, recovery and verification](docs/HEYGEN-VIDEO.md).
