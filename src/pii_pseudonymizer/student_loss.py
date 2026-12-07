"""The POLICY31 student objective on GLiNER2's native training span lattice."""

import numpy as np
import torch
from torch.nn import functional as F

from pii_pseudonymizer.teacher_labels import POLICY31, to_example
from pii_pseudonymizer.teacher_targets import load_character_targets


def training_examples(rows):
    return [
        {
            "input": row["text"],
            "output": {
                "entities": {label: gold.get(label, []) for label in POLICY31},
                "supervised": [i for i, label in enumerate(POLICY31) if label in gold],
                "row_id": row["id"],
                "text_length": len(row["text"]),
            },
        }
        for row in rows
        for gold in [to_example(row["text"], row["entities"], row["source"])]
    ]


def character_logits(scores, starts, ends, length):
    """Max-pool valid span logits onto original character offsets, including gaps."""
    words, widths = scores.shape[-2:]
    if len(starts) != words or len(ends) != words:
        raise ValueError("Student span lattice and processor offsets differ")
    span_indices, char_starts, span_lengths = [], [], []
    for word, start in enumerate(starts):
        for width in range(min(widths, words - word)):
            count = min(ends[word + width], length) - start
            if count > 0:
                span_indices.append(word * widths + width)
                char_starts.append(start)
                span_lengths.append(count)
    sizes = np.asarray(span_lengths, dtype=np.int64)
    # Repeat each span index once per character and construct the matching
    # [start, end) offsets without densifying the character-by-span lattice.
    chars = np.repeat(np.asarray(char_starts, dtype=np.int64) - (sizes.cumsum() - sizes), sizes)
    chars += np.arange(chars.size)
    source = torch.as_tensor(np.repeat(span_indices, sizes), dtype=torch.long, device=scores.device)
    index = torch.as_tensor(chars, device=scores.device)
    values = scores.flatten(1).index_select(1, source)
    # BCE's log floor keeps a positive target on an unrepresentable character
    # finite. This also excludes synthetic punctuation from the target length.
    logits = scores.new_full((scores.shape[0], length), -100)
    return logits.scatter_reduce(1, index.expand_as(values), values, reduce="amax")


def student_forward(model, batch, *, alpha, cache):
    """Reuse the encoder, span scorer and gold target alignment from GLiNER2 2.1."""
    parameter = next(model.parameters())
    batch = batch.to(parameter.device)
    words, schema_embeddings = model._encode_batch(batch)
    lattice = model._compute_training_span_scores_batched(
        words, schema_embeddings, batch.task_types, batch.structure_labels
    )
    losses = []
    for i, schema in enumerate(batch.original_schemas):
        if batch.task_types[i] != ["entities"] or len(lattice[i]) != 1 or lattice[i][0] is None:
            raise ValueError("Student batch is missing its POLICY31 entity lattice")
        scores = lattice[i][0].float()
        fields = batch.schema_tokens_list[i][0]
        prompts = [fields[j + 1] for j, marker in enumerate(fields) if marker == "[E]"]
        if prompts != POLICY31 or scores.shape[:2] != (1, len(POLICY31)):
            raise ValueError("Student span scores do not follow ordered POLICY31")
        supervised = schema["supervised"]
        count, (matches,) = batch.structure_labels[i][0]
        gold_scores = scores[:, supervised]
        length, width = gold_scores.shape[-2:]
        spans = sum(min(width, length - start) for start in range(length))
        gold = model.compute_struct_loss_from_scores(
            gold_scores, [count, [[matches[j] for j in supervised]]]
        ) / (len(supervised) * spans)
        if alpha:
            length = schema["text_length"]
            text = batch.original_texts[i][:length]
            target = load_character_targets(cache, schema["row_id"], text)
            projected = character_logits(
                scores[0], batch.start_mappings[i], batch.end_mappings[i], length
            )
            target = torch.as_tensor(target.T.copy(), device=parameter.device)
            char = F.binary_cross_entropy_with_logits(projected, target)
            gold = (1 - alpha) * gold + alpha * char
        losses.append(gold)
    loss = torch.stack(losses).sum()
    if not torch.isfinite(loss).item():
        raise FloatingPointError("Non-finite student loss")
    return {"total_loss": loss, "batch_size": len(batch)}
