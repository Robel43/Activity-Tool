# Web 1.22 platform changes

## Diagnostics and health

Request access events and caught exceptions are recorded in `data/logs/studio.log`,
rotating at 5 MB with five backups. Tracebacks stay on the server; clients receive
friendly messages. Known saved audio keys and common token patterns are redacted.
Logs remain private and are not served by the HTTP API. Inspect them locally when
reporting a failure; remove personal content before sharing.

`GET /healthz` and `HEAD /healthz` report process liveness without scanning projects
or invoking AI. Docker uses this endpoint. Liveness does not certify AI-provider
availability, content validity, model readiness or writable disk capacity.

## LAN, VPN and reverse proxies

Localhost remains allowed. Configure exact additional addresses in `.env`:

```dotenv
ALLOWED_HOSTS=studio.example.org,192.168.1.8,100.90.80.70
STUDIO_BIND=100.90.80.70
```

Use your actual VPN/LAN interface for `STUDIO_BIND`, or bind a proxy to the existing
loopback address. An IPv6 host can be written as `[fd00::8]`. Schemes, paths,
wildcards and CIDR ranges are not supported. Ports in incoming Host headers are
validated but do not change hostname matching. Local addresses remain accepted so
the Docker health probe works.

A reverse proxy must preserve the original Host and Origin headers; forwarded-host
headers are not blindly trusted. POST requests still require the matching Origin
and Activity Studio header. This is not authentication. Keep an authenticated proxy
or private VPN between the app and untrusted users; do not expose the app publicly.

## Finish: advisory checks and LMS export

Saved Easy Read story text and exercise prompts receive sentence-length warnings
and a rough English Flesch-Kincaid grade estimate. This is a heuristic, not a
learner assessment or assurance of understandable language.

The browser accessibility button renders the actual story/exercise previews and
runs the pinned local axe-core engine against the opening screens. It reports
violations and manual-review cases. It does not certify WCAG conformance or test
every dynamic state. Review all stages, dialogs, drag alternatives, keyboard paths
and focus order manually. `tools/check_export_a11y.cjs path/to/index.html` also
audits an exported HTML file and records a short tab tour.

Docker fetches pinned axe assets during the build, validates the npm archive's
SHA-512 integrity and retains its third-party licence. For source development use
`npm install --no-package-lock` then `npm run vendor:axe`. No CDN or learner data
transfer is used for the audit. If the engine is unavailable, the UI reports that
checks could not run; it does not present a pass.

Finish offers SCORM 1.2 and SCORM 2004 4th Edition, with a learning-level selector.
The package is one SCO with learner HTML and assets, a worksheet when available,
and an LMS launch shell. Completing all six exercise stages sets completion and
a 0–100 practice progress score. Skipped stages do not count as completed. This
is a practice-progress measure, not an assessment grade. A completed attempt is
not downgraded on replay.

Bookmarks save the current stage, unlocked frontier, earned tokens and skipped
stages through suspend_data. An interrupted stage restarts; individual partially
placed cards and story-question answers are not saved. Session time and exit are
reported on closing the launch page. The standalone HTML remains usable without
an LMS but cannot save LMS progress. Test both completion and resume in your own
Moodle test course before using packages with learners. Use SCORM 1.2 for standard
Moodle: its [SCORM FAQ](https://docs.moodle.org/en/SCORM_FAQ) states that native
SCORM 2004 is unsupported. Use the 2004 option with a compatible LMS/player.

The implementation follows the [SCORM runtime reference](https://scorm.com/scorm-explained/technical-scorm/run-time/run-time-reference/).
Automated accessibility checks supplement manual evaluation, as described by
[W3C WAI](https://www.w3.org/WAI/test-evaluate/tools/selecting/) and
[Playwright's accessibility guidance](https://playwright.dev/docs/accessibility-testing).

## History and backups

New writes retain the previous activity content and deduplicated scene images in
each project's `versions` folder. Finish lists these versions and restores them
with an optimistic revision/source-token check. The current version is kept before
rollback. Restored content/images require educator/image approval again; audio is
checked against the restored text. Versions captured before this feature existed
are not retroactively reconstructed. Existing older `history` files are retained.

Settings provides **Backup data**, with explicit confirmation that the ZIP includes
saved audio keys. It contains projects, assets, request records, history and settings.
It excludes downloaded models, browser sign-ins, logs, import staging, previous
backups, symlinks and runner coordination markers. Keep `.env` separately. Stop
background work first; active audio/runner work prevents creation, and changed
files cause the backup to fail rather than silently mixing versions. Restore by
stopping Studio/runners and restoring the complete `data` tree, including hidden
`.secrets`. This is an explicit data backup, not a credential-free activity transfer.

POSIX secret directories/files are tightened to 0700/0600 when saving and loading.
Windows follows its filesystem ACLs. The CI Docker test uses synthetic keys to
check modes and persistence across container restart; never use real credentials
in tests. Backups and logs are private files too. The app does not encrypt keys or
backup ZIPs at rest.

## Maintenance

Uploads stream in 1 MB blocks to temporary files. ZIP/batch import paths consume
files directly; JSON is limited to 2 MB and image/screenshot byte buffers to 32/16
MB. Temporary uploads are removed before the response. The request catalogue caches
summaries and skips completed folders between periodic follow-up checks. Directory
discovery is cached; existing request folders and history are not deleted.

`core.py` remains a compatibility facade over storage, validation and request modules.
Page renderers are separated from the main browser event/state code. CI discovers
the complete Python suite from the repository root, runs Node tests and an axe
browser self-test, and checks the Docker health/key-persistence path.

## Verification

[The Linux CI run](https://github.com/Robel43/Activity-Tool/actions/runs/49103641937)
passed 181 Python tests, six Node tests, an axe self-test, the 390-pixel authoring
workflow (search, restore, accessibility checks and backup), actual exported HTML
audits, and a fresh Docker build/restart with synthetic-key persistence and POSIX
secret-mode assertions. No real activities, credentials or provider calls were
used. Actual Moodle completion/resume and educator keyboard review remain required.
