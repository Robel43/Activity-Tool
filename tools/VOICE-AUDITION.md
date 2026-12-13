# Voice audition

This standalone tool does not change Activity content or application settings.
Install Python 3.12, espeak-ng and the optional packages in an isolated environment:

    python -m venv .venv
    .venv\Scripts\python -m pip install "kokoro==0.9.4" soundfile
    .venv\Scripts\python -m spacy download en_core_web_sm
    .venv\Scripts\python tools/download_models.py --data data --kokoro-only

Install espeak-ng using your operating system's package manager. Download
hexgrad/Kokoro-82M config.json, kokoro-v1_0.pth, VOICES.md and voices/af_*.pt
into data/models/kokoro, preserving the voices subfolder. The later optional-AI
installer provides a download command; the audition itself never downloads.
English phonemizer dependencies must also be installed before an offline run.

    python tools/voice_audition.py --data data

Open data/voice-audition/index.html. Sky is included only if its af_sky weight
is installed. The two highest publisher-graded installed American female voices
are compared at 0.9, 0.95 and 1.0 speed. Grades come from the downloaded official
VOICES.md, not an invented package rating. If grades are unavailable the page
says so. Metrics report seconds of audio per compute second (higher is faster).
This trial measures generation only, excluding the initial model load.
