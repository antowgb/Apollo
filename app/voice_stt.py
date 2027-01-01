"""Local transcription (Parakeet v3 through sherpa-onnx), run in its own Python environment.

Loads the model once, then answers one JSON line per .wav path received. Argument: the file of words to
favour ("Apollo", the project names). Parakeet v3 is multilingual and picks the language by itself.
"""
import json
import os
import sys
import wave

import numpy as np
import sherpa_onnx

MODEL = os.path.expanduser("~/.local/share/apollo-voice/models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/")

recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
    encoder=MODEL + "encoder.int8.onnx", decoder=MODEL + "decoder.int8.onnx", joiner=MODEL + "joiner.int8.onnx",
    tokens=MODEL + "tokens.txt", num_threads=8, model_type="nemo_transducer", decoding_method="modified_beam_search",
    hotwords_file=sys.argv[1], hotwords_score=2.0, modeling_unit="bpe", bpe_vocab=MODEL + "bpe.vocab")
for line in sys.stdin:
    with wave.open(line.rstrip("\n")) as f:  # already 16 kHz mono
        audio = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
    stream = recognizer.create_stream()
    stream.accept_waveform(16000, audio)
    recognizer.decode_stream(stream)
    print(json.dumps({"text": stream.result.text.strip()}, ensure_ascii=False), flush=True)
