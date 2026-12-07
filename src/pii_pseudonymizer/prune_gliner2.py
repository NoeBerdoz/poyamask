"""Freeze the training vocabulary or write a smaller local GLiNER2 checkpoint."""

import argparse
import json
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from pii_pseudonymizer.baselines import GLINER2_LABELS, disable_hf_telemetry
from pii_pseudonymizer.teacher_labels import TARGETS
from pii_pseudonymizer.vocab import token_counts

TRAINING_SUBSET = Path("data/train/teacher-v1.jsonl")
SUPPORTED_TOKENIZER_MODELS = ("Unigram", "WordLevel", "WordPiece")
TOKEN_ID_FIELDS = (
    "pad_token_id",
    "bos_token_id",
    "eos_token_id",
    "unk_token_id",
    "cls_token_id",
    "sep_token_id",
    "mask_token_id",
)


def _load_processor(source: Path):
    from gliner2.models.base import load_extractor_tokenizer
    from gliner2.processor import SchemaTransformer

    tokenizer = load_extractor_tokenizer(str(source))
    kind = type(tokenizer.backend_tokenizer.model).__name__
    if kind not in SUPPORTED_TOKENIZER_MODELS:
        supported = ", ".join(SUPPORTED_TOKENIZER_MODELS)
        raise ValueError(f"Unsupported tokenizer model {kind!r}. Supported models are {supported}.")
    return SchemaTransformer(tokenizer=tokenizer)


def _load_configs(source: Path):
    from gliner2 import ExtractorConfig
    from transformers import AutoConfig

    return (
        ExtractorConfig.from_pretrained(source, local_files_only=True),
        AutoConfig.from_pretrained(source / "encoder_config", local_files_only=True),
    )


def _tokenizer_sha256(tokenizer, spec: dict) -> str:
    """Hash the effective tokenizer, independent of checkpoint weights and file formatting."""
    state = {
        "backend": spec,
        "special_tokens": tokenizer.special_tokens_map,
        "split_special_tokens": tokenizer.split_special_tokens,
    }
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _required_ids(processor, source: Path, spec: dict, configs: tuple) -> set[int]:
    tokenizer = processor.tokenizer
    backend = tokenizer.backend_tokenizer
    labels = set(GLINER2_LABELS) | set(TARGETS)
    label_file = source / "labels.json"
    if label_file.is_file():
        labels.update(json.loads(label_file.read_bytes()))
    record = processor.transform_record(".", {"entities": dict.fromkeys(sorted(labels), [])})
    # Added tokens include the schema markers and the encoder's reserved tokens.
    ids = set(tokenizer.added_tokens_decoder) | set(tokenizer.all_special_ids)
    ids.update(record.input_ids)
    ids.update(backend.encode("").ids)
    ids.update(backend.encode("", "").ids)
    if backend.padding is not None:
        ids.add(backend.padding["pad_id"])
    # Other schema punctuation and the processor's fallback prompt.
    ids.update(token_counts((",", "|", "dummy", "entity", "label"), backend))
    model = spec["model"]
    if model["type"] == "Unigram":
        unknown = model["unk_id"]
        if model.get("byte_fallback"):
            for byte in range(256):
                index = backend.token_to_id(f"<0x{byte:02X}>")
                if index is not None:
                    ids.add(index)
    else:
        unknown = backend.token_to_id(model["unk_token"])
    if unknown is None:
        raise ValueError("The source tokenizer needs an unknown token for vocabulary pruning.")
    ids.add(unknown)
    # An encoder can name special IDs independently of the tokenizer.
    for config in configs:
        for field in TOKEN_ID_FIELDS:
            value = getattr(config, field, None)
            if isinstance(value, int):
                ids.add(value)
            elif isinstance(value, list):
                ids.update(value)
    return ids


def freeze_tokens(source: Path, destination: Path, revision: str, min_count: int = 1) -> None:
    """Count token IDs on the fixed training subset and freeze their token strings.

    A token counts once per occurrence in the texts and once per distinct word that uses it.
    Tokens counted fewer than `min_count` times are dropped, except the required ones.
    """
    digest = sha256()
    words = set()
    rows = 0
    processor = _load_processor(source)
    tokenizer = processor.tokenizer
    backend = tokenizer.backend_tokenizer
    spec = json.loads(backend.to_str())
    required = _required_ids(processor, source, spec, _load_configs(source))

    def training_texts():
        nonlocal rows
        with TRAINING_SUBSET.open("rb") as subset:
            for line in subset:
                digest.update(line)
                text = json.loads(line)["text"]
                # GLiNER2 lowercases and splits words before encoding each one separately.
                normalized = processor._normalize_text(text)
                words.update(word for word, _, _ in processor.word_splitter(normalized, lower=True))
                rows += 1
                yield text

    counts = token_counts(training_texts(), backend) + token_counts(words, backend)
    ids = required | {index for index, count in counts.items() if count >= min_count}
    artifact = {
        "training_subset": TRAINING_SUBSET.as_posix(),
        "training_sha256": digest.hexdigest(),
        "training_rows": rows,
        "tokenizer_revision": revision,
        "tokenizer_sha256": _tokenizer_sha256(tokenizer, spec),
        # Only for a reduced list, so the #71 list rebuilds byte for byte.
        **({"min_count": min_count} if min_count > 1 else {}),
        "tokens": [backend.id_to_token(index) for index in sorted(ids)],
    }
    # LF on every OS, so the DVC hash does not depend on who froze the list.
    with destination.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n")


def _remap_post_processor(processor: dict | None, ids: dict[int, int]) -> None:
    if processor is None:
        return
    match processor["type"]:
        case "TemplateProcessing":
            for token in processor["special_tokens"].values():
                token["ids"] = [ids[index] for index in token["ids"]]
        case "BertProcessing" | "RobertaProcessing":
            for key in ("cls", "sep"):
                processor[key][1] = ids[processor[key][1]]
        case "Sequence":
            for child in processor["processors"]:
                _remap_post_processor(child, ids)


def _prune_tokenizer(spec: dict, vocab: dict[str, int], kept: set[str]):
    from tokenizers import Tokenizer

    model = spec["model"]
    ordered = sorted(kept, key=vocab.__getitem__)
    ids = {vocab[token]: index for index, token in enumerate(ordered)}
    if model["type"] == "Unigram":
        model["vocab"] = [entry for entry in model["vocab"] if entry[0] in kept]
        model["unk_id"] = ids[model["unk_id"]]
    else:
        model["vocab"] = {
            token: ids[old_id] for token, old_id in model["vocab"].items() if token in kept
        }
    for token in spec["added_tokens"]:
        token["id"] = ids[token["id"]]
    if spec["padding"] is not None:
        spec["padding"]["pad_id"] = ids[spec["padding"]["pad_id"]]
    _remap_post_processor(spec["post_processor"], ids)
    pruned = Tokenizer.from_str(json.dumps(spec, ensure_ascii=False))
    return pruned, ids


def _remap_config(config, ids: dict[int, int]) -> None:
    for name in TOKEN_ID_FIELDS:
        value = getattr(config, name, None)
        if isinstance(value, int):
            setattr(config, name, ids[value])
        elif isinstance(value, list):
            setattr(config, name, [ids[index] for index in value])


def write_pruned_model(source: Path, token_file: Path, destination: Path) -> None:
    """Select kept embedding rows and write a checkpoint that reloads offline."""
    import torch
    from gliner2 import AutoExtractor
    from gliner2.models.loading import load_checkpoint_state_dict
    from safetensors.torch import save_file

    if not source.is_dir():
        raise NotADirectoryError(source)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    processor = _load_processor(source)
    tokenizer = processor.tokenizer
    spec = json.loads(tokenizer.backend_tokenizer.to_str())
    artifact = json.loads(token_file.read_bytes())
    if artifact.get("tokenizer_sha256") != _tokenizer_sha256(tokenizer, spec):
        raise ValueError("The frozen list's tokenizer fingerprint does not match this checkpoint.")
    vocab = tokenizer.get_vocab()
    kept = set(artifact["tokens"])
    if len(kept) != len(artifact["tokens"]) or not kept <= vocab.keys():
        raise ValueError("The frozen list contains duplicate or unknown tokens.")
    config, encoder_config = _load_configs(source)
    required = _required_ids(processor, source, spec, (config, encoder_config))
    if required - {vocab[token] for token in kept}:
        raise ValueError("The frozen list is missing special or prompt tokens for this checkpoint.")

    with torch.device("meta"):
        model = AutoExtractor.from_config(
            config, encoder_config=encoder_config, tokenizer=tokenizer, use_flashdeberta=False
        )
    embedding = model.encoder.get_input_embeddings().weight
    name = next(name for name, param in model.named_parameters() if param is embedding)
    pruned, ids = _prune_tokenizer(spec, vocab, kept)
    state = load_checkpoint_state_dict(str(source))
    state[name] = state[name].index_select(0, torch.tensor(list(ids)))
    encoder_config.vocab_size = len(ids)
    _remap_config(encoder_config, ids)
    _remap_config(config, ids)
    config.architecture = model.architecture

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp) / "model"
        folder.mkdir()
        config.save_pretrained(folder)
        encoder_config.save_pretrained(folder / "encoder_config")
        tokenizer.save_pretrained(folder, legacy_format=False)
        pruned.save(str(folder / "tokenizer.json"))
        tokenizer_config = folder / "tokenizer_config.json"
        metadata = json.loads(tokenizer_config.read_bytes())
        if "unk_id" in metadata:
            metadata["unk_id"] = ids[metadata["unk_id"]]
        if "added_tokens_decoder" in metadata:
            metadata["added_tokens_decoder"] = {
                str(ids[int(index)]): token
                for index, token in metadata["added_tokens_decoder"].items()
            }
        tokenizer_config.write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        saved = _load_processor(folder).tokenizer.get_vocab()
        if saved != {token: ids[vocab[token]] for token in kept}:
            raise ValueError("The saved tokenizer does not match the frozen vocabulary and IDs.")
        if (source / "labels.json").is_file():
            copyfile(source / "labels.json", folder / "labels.json")
        if (source / "model.safetensors").is_file():
            save_file(state, folder / "model.safetensors")
        else:
            torch.save(state, folder / "pytorch_model.bin")
        folder.rename(destination)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze", help="Count tokens on data/train/teacher-v1.jsonl")
    freeze.add_argument("source", type=Path)
    freeze.add_argument("destination", type=Path)
    freeze.add_argument("--tokenizer-revision", required=True)
    freeze.add_argument("--min-count", type=int, default=1, help="drop rarer tokens")
    prune = commands.add_parser("prune", help="Write a local checkpoint with the frozen vocabulary")
    prune.add_argument("source", type=Path)
    prune.add_argument("tokens", type=Path)
    prune.add_argument("destination", type=Path)
    args = parser.parse_args(argv)
    disable_hf_telemetry()
    if args.command == "freeze":
        freeze_tokens(args.source, args.destination, args.tokenizer_revision, args.min_count)
    else:
        write_pruned_model(args.source, args.tokens, args.destination)


if __name__ == "__main__":
    main()
