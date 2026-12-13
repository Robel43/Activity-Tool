"""Require pronunciation coverage before Kokoro can synthesize a recording."""


def prepare_runtime(model_dir):
    """Use the writable model cache for phonemizer's temporary library copies."""
    import tempfile
    directory = model_dir / 'runtime-tmp'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    # phonemizer makes per-instance copies of its shared library. Docker's
    # /tmp is noexec, so those copies must live in the existing model mount.
    # Set the standard tempfile location before constructing any backend.
    tempfile.tempdir = str(directory.resolve())


class CheckedPronunciation:
    """Keep the normal dictionary and reject words with no speech sounds."""

    def __init__(self, converter):
        self.converter = converter

    def __getattr__(self, name):
        return getattr(self.converter, name)

    def __call__(self, text, *args, **kwargs):
        phonemes, tokens = self.converter(text, *args, **kwargs)
        missing = [token.text for token in tokens
                   if any(c.isalnum() for c in token.text)
                   and not (token.phonemes or '').strip()]
        if missing:
            import core
            words = ', '.join(dict.fromkeys(missing))
            raise core.UserError('Kokoro could not pronounce: ' + words +
                                 '. This recording was not saved. Check the spelling or use another voice engine.')
        return phonemes, tokens


def configure_pronunciation(pipeline, fallback=None):
    """Explicitly enable the installed offline fallback; never silently omit names."""
    if fallback is None:
        from misaki.espeak import EspeakFallback
        fallback = EspeakFallback(british=False)
    converter = pipeline.g2p
    # KPipeline catches fallback initialization failures and continues without it.
    # Require a working backend instead of accepting that silent degradation.
    converter.fallback = fallback
    pipeline.g2p = CheckedPronunciation(converter)
    return pipeline
