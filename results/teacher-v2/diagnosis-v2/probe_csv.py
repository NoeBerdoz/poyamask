"""Record actual word offsets, chunk counts and encoder inputs on CSV only."""

import json
from pathlib import Path
from unittest.mock import patch

from gliner2.inference import runtime
from reproduce import CHECKPOINTS

from pii_anonymizer.candidate_report import (
    DEFAULT_DATASET,
    GLINER2_LABELS,
    POLICY31,
    load_gliner2_checkpoint,
    load_slices,
    set_thread_variables,
)
from pii_anonymizer.evaluate import DETECTORS
from pii_anonymizer.spans import load_dataset

OUT = Path(__file__).parent


def inspect_csv(key, rows):
    detector = (
        load_gliner2_checkpoint(CHECKPOINTS[key]) if key in CHECKPOINTS else DETECTORS["gliner2"]()
    )
    model = detector.model
    processor = model.processor
    split = runtime.split_text_into_chunks
    transform = processor._transform_record
    inventory = GLINER2_LABELS if key == "card" else POLICY31
    records = {}

    def capture_chunks(*args, **kwargs):
        chunks = split(*args, **kwargs)
        record["chunks"] = [[c.start_char, c.end_char, c.start_word, c.end_word] for c in chunks]
        return chunks

    def capture_transform(*args, **kwargs):
        transformed = transform(*args, **kwargs)
        record["encoder"].append(
            {
                "input_ids": len(transformed.input_ids),
                "words": list(
                    zip(transformed.start_token_idx, transformed.end_token_idx, strict=False)
                ),
            }
        )
        return transformed

    for index, row in rows:
        record = {"encoder": []}
        with patch.object(runtime, "split_text_into_chunks", capture_chunks):
            with patch.object(processor, "_transform_record", capture_transform):
                detector.detect_at(row.text, inventory, 0.50 if key == "card" else 0.40)
        records[index] = record

    position_limit = getattr(model.encoder.config, "max_position_embeddings", None)
    return {"encoder_position_limit": position_limit, "rows": records}


if __name__ == "__main__":
    set_thread_variables()
    cohort = load_dataset(DEFAULT_DATASET)
    rows = [
        (i, row)
        for i, (row, sl) in enumerate(
            zip(cohort, load_slices(DEFAULT_DATASET, cohort), strict=False)
        )
        if sl.format == "csv"
    ]
    result = {key: inspect_csv(key, rows) for key in ("v2", "card", "screen")}
    (OUT / "csv-tokens.json").write_text(json.dumps(result))
