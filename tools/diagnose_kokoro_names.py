import importlib.metadata
import inspect
import json
import os
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
from kokoro import KPipeline
from misaki import espeak

out = Path("/data/local-ai-setup/kokoro-pronunciation-diagnostic.json")
result = {
    "versions": {name: importlib.metadata.version(name) for name in ["kokoro", "misaki", "spacy"]},
    "fallbackSource": inspect.getsource(espeak.EspeakFallback),
    "pipelineInit": inspect.getsource(KPipeline.__init__),
}
p = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", model=False, device="cpu")
result["fallbackType"] = type(p.g2p.fallback).__name__
result["g2pCallSource"] = inspect.getsource(type(p.g2p).__call__)
result["tests"] = []
for text in [
    "Amelia saves 30 dollars.",
    "Daniel puts his shopping list in his bag.",
    "Maya checks her phone.",
    "Claire leaves the library.",
    "Sam wants black headphones.",
    "Priya asks Omar for help.",
]:
    phonemes, tokens = p.g2p(text)
    result["tests"].append(
        {
            "text": text,
            "phonemes": phonemes,
            "tokens": [{"text": t.text, "phonemes": t.phonemes} for t in tokens],
        }
    )
out.write_text(json.dumps(result, indent=2), encoding="utf-8")
print("Pronunciation diagnostic saved. Existing recordings were not changed.")
