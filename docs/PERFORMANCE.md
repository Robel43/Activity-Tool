# Measuring performance before optimization

This release adds passive timing only. Polling intervals, generation concurrency,
project scanning, caching and workflow rules are unchanged.

## Collection

Starting the updated server enables private rotating JSON Lines logs at
`data/logs/performance.jsonl`. Each record includes an epoch timestamp, event,
elapsed milliseconds and safe operation labels. Operations over one second have
WARNING severity; other operations have INFO severity. Retention is limited to
one 10 MiB file and seven rotated files, not a guaranteed number of days.
The log directory is mode 0700 and files are 0600 on Linux; Windows uses the
permissions of the data directory. These files are private and excluded from Git.
No request bodies, scripts, credentials, activity titles, media names, exception
messages, query strings or user-provided URL paths are added to timing records.
Existing diagnostic traceback logging remains separate in studio.log.

Timing uses a monotonic clock. Each span measures one invocation's wall time,
including blocking IO and lock acquisition, rather than CPU time. Nested spans
overlap: do not add their durations together as total elapsed time.

- http.request: dispatch through upload cleanup and response writes. Route is a
  fixed handler name, static or unmatched. response_bytes is the declared body
  length (zero for HEAD), not confirmed bytes received by the client. Status 0
  means no response status was recorded. Handled HTTP errors retain their status.
- pipeline.tick: the existing whole scan, including project token checks.
- pipeline.process: one project evaluation and eligible local operations.
- pipeline.matching_image_request: request-folder lookup.
- pipeline.record: metadata read, lock and transition write, including unchanged
  transition checks. This is not the time spent waiting in a pipeline state.
- pipeline.operation: image request preparation, audio queue insertion or Draft
  export. Image preparation does not measure AI image generation. Queue insertion
  does not measure later audio synthesis. Exceptions remain handled as before.
- audio.synthesis: one Gemini request or Kokoro call, including local conversion
  and any model startup within that invocation. Engine is logged, never text.
- audio.transcription: one Whisper transcription call, including model startup.

This does not measure educator review time, time waiting in a queue, all Codex CLI
work, or separate AI image-provider generation. Absence of these spans is not
proof that those steps are fast. No AI calls are started for measurement.

## Review after normal use

Use the tool normally, then run from the installation folder:

```powershell
docker compose exec studio python tools/performance_report.py --days 7
```

Without Docker: `python tools/performance_report.py --days 7`. It reads
ACTIVITY_DATA (or this installation's data folder). You can override the log
folder with `--logs PATH`. It only reads existing timing files.

The JSON summary groups events by route, engine and pipeline step and reports
count, nearest-rank p50/p95, maximum, count over one second, declared response
bytes and HTTP error count. It skips records outside the window and reports
malformed/truncated lines, which can occur while reading an active log.
A small sample's p95 is not a reliable capacity forecast. Compare repeated
sessions and separate first-use model startup from warmed runs where possible.

Review this evidence before choosing optimizations. This patch does not change
request payloads, interval polling, static cache policy or generation behavior.
