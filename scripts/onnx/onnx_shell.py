"""The thin shell around the student's ONNX graph, in Python.

Part of NoeBerdoz/tsm-machledata-anonymizer#148.

The shell moved to `pii_anonymizer.onnx_student` so that the evaluation and the release
gate score the same code. This module keeps the names the scripts of this folder import.
"""

from pii_anonymizer.onnx_student import (  # noqa: F401
    CHUNK_OVERLAP,
    CHUNK_WORDS,
    ENGINE_WORD,
    GLINER_WORD,
    MAX_WIDTH,
    MAX_WORDS,
    FoundSpan,
    GraphInputs,
    OnnxStudent,
    Prompt,
    decode,
    engine_chunks,
    sigmoid,
)
