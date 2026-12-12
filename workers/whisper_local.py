"""CPU-only Whisper subprocess. Install its dependencies outside the main environment."""

import json
import sys
from pathlib import Path


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
        raise PermissionError("Offline inference only")


def transcribe(model_path, pcm, lang):
    # Never pass an unknown model identifier to a library that can download models.
    local_file = Path(model_path).resolve(strict=True)
    if not local_file.is_file():
        raise ValueError("Local model required")
    sys.addaudithook(offline)
    import numpy as np
    from pywhispercpp.model import Model

    samples = np.fromfile(pcm, dtype="<i2").astype(np.float32)
    samples /= 32768
    if not len(samples) or np.max(np.abs(samples)) < 0.001:
        return {"lang": lang, "segments": []}
    model = Model(
        str(local_file),
        context_params={"use_gpu": False},
        n_threads=2,
        print_progress=False,
        print_realtime=False,
    )
    if lang == "auto":
        (lang, _), _ = model.auto_detect_language(samples[: 30 * 16000], n_threads=2)
    segments = model.transcribe(samples, language=lang, no_context=True, temperature_inc=0.0)
    # pywhispercpp provides centiseconds. Store integers in milliseconds.
    return {"lang": lang, "segments": [[s.t0 * 10, s.t1 * 10, s.text] for s in segments]}


if __name__ == "__main__":
    model_path, pcm, lang, destination = sys.argv[1:]
    Path(destination).write_text(
        json.dumps(transcribe(model_path, pcm, lang), ensure_ascii=False), encoding="utf8"
    )
