import json

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor, ExtractorConfig  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from tokenizers.models import BPE, Unigram, WordLevel, WordPiece  # noqa: E402
from tokenizers.normalizers import Lowercase  # noqa: E402
from tokenizers.pre_tokenizers import ByteLevel, Whitespace  # noqa: E402
from tokenizers.processors import TemplateProcessing  # noqa: E402
from transformers import DebertaV2Config, PreTrainedTokenizerFast  # noqa: E402

from pii_pseudonymizer import prune_gliner2  # noqa: E402


def _tokenizer(kind):
    words = ["[PAD]", "removed", "[UNK]", "[CLS]", "[SEP]", "alice", "writes", "person", "custom"]
    vocab = {word: index for index, word in enumerate(words)}
    if kind is Unigram:
        backend_model = Unigram([(word, 0.0) for word in words], unk_id=vocab["[UNK]"])
    else:
        backend_model = kind(vocab, unk_token="[UNK]")
    backend = Tokenizer(backend_model)
    backend.pre_tokenizer = Whitespace()
    backend.post_processor = TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", vocab["[CLS]"]), ("[SEP]", vocab["[SEP]"])],
    )
    return PreTrainedTokenizerFast(
        tokenizer_object=backend,
        pad_token="[PAD]",
        unk_token="[UNK]",
        cls_token="[CLS]",
        sep_token="[SEP]",
    )


def _tiny_model(tokenizer, layers=1):
    encoder = DebertaV2Config(
        vocab_size=len(tokenizer),
        hidden_size=8,
        intermediate_size=16,
        num_hidden_layers=layers,
        num_attention_heads=2,
        relative_attention=True,
    )
    config = ExtractorConfig(
        model_name="local-encoder", counting_layer="count_lstm_v2", max_width=1
    )
    return AutoExtractor.from_config(config, encoder_config=encoder, tokenizer=tokenizer).eval()


def _freeze(tmp_path, monkeypatch, source):
    subset = tmp_path / "train.jsonl"
    subset.write_text('{"text": "Alice writes"}\n', encoding="utf-8")
    monkeypatch.setattr(prune_gliner2, "TRAINING_SUBSET", subset)
    token_file = tmp_path / "tokens.json"
    prune_gliner2.freeze_tokens(source, token_file, "test")
    return token_file


@pytest.mark.parametrize("kind", [WordLevel, Unigram, WordPiece], ids=lambda kind: kind.__name__)
def test_pruned_checkpoint_remaps_tokens_and_still_extracts_spans(tmp_path, monkeypatch, kind):
    tokenizer = _tokenizer(kind)
    model = _tiny_model(tokenizer)
    with torch.no_grad():
        count = model.count_pred[-1]
        count.weight.zero_()
        count.bias.zero_()
        count.bias[1] = 10
        # Force the span and query to agree independently of the random encoder weights.
        for layer in (
            model.count_embed.transformer.out_projector[-1],
            model.span_rep.span_rep_layer.out_project[-1],
        ):
            layer.weight.zero_()
            layer.bias.fill_(1)
    text = "Alice writes"
    labels = ["person", "custom"]
    expected = model.extract_entities(text, labels, include_spans=True)
    assert expected["entities"]["person"]

    source = tmp_path / "source"
    model.save_pretrained(source)
    (source / "labels.json").write_text(json.dumps(labels))
    token_file = _freeze(tmp_path, monkeypatch, source)
    frozen = json.loads(token_file.read_bytes())
    destination = tmp_path / "pruned"
    prune_gliner2.write_pruned_model(source, token_file, destination)
    pruned = AutoExtractor.from_pretrained(str(destination), local_files_only=True).eval()
    pruned_tokenizer = pruned.processor.tokenizer

    assert pruned_tokenizer.get_vocab().keys() == set(frozen["tokens"])
    assert "removed" not in frozen["tokens"]
    assert pruned_tokenizer("alice removed", add_special_tokens=True).input_ids == [
        pruned_tokenizer.cls_token_id,
        pruned_tokenizer.convert_tokens_to_ids("alice"),
        pruned_tokenizer.unk_token_id,
        pruned_tokenizer.sep_token_id,
    ]
    assert pruned_tokenizer.unk_token_id != tokenizer.unk_token_id
    assert pruned.encoder.config.vocab_size == len(pruned_tokenizer)
    old_weights = model.encoder.get_input_embeddings().weight
    new_weights = pruned.encoder.get_input_embeddings().weight
    for token, index in pruned_tokenizer.get_vocab().items():
        torch.testing.assert_close(new_weights[index], old_weights[tokenizer.get_vocab()[token]])
    assert json.loads((destination / "labels.json").read_bytes()) == labels
    assert pruned.extract_entities(text, labels, include_spans=True) == expected


def test_bpe_tokenizer_rejected_at_freeze_and_prune(tmp_path):
    backend = Tokenizer(BPE({"a": 0, "b": 1, "ab": 2}, [("a", "b")]))
    backend.pre_tokenizer = ByteLevel()
    source = tmp_path / "source"
    PreTrainedTokenizerFast(tokenizer_object=backend).save_pretrained(source)
    token_file = tmp_path / "tokens.json"
    destination = tmp_path / "pruned"

    with pytest.raises(ValueError, match="Unsupported tokenizer model 'BPE'"):
        prune_gliner2.freeze_tokens(source, token_file, "test")
    assert not token_file.exists()
    token_file.write_text('{"tokens": ["ab"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported tokenizer model 'BPE'"):
        prune_gliner2.write_pruned_model(source, token_file, destination)
    assert not destination.exists()


def test_tokenizer_fingerprint_allows_changed_weights_and_layers(tmp_path, monkeypatch):
    tokenizer = _tokenizer(WordLevel)
    source = tmp_path / "source"
    _tiny_model(tokenizer).save_pretrained(source)
    token_file = _freeze(tmp_path, monkeypatch, source)

    different_model = tmp_path / "different_model"
    _tiny_model(tokenizer, layers=2).save_pretrained(different_model)
    destination = tmp_path / "pruned"
    prune_gliner2.write_pruned_model(different_model, token_file, destination)
    reloaded = AutoExtractor.from_pretrained(str(destination), local_files_only=True)
    assert reloaded.encoder.config.num_hidden_layers == 2

    # The token strings and IDs still match, but normalization changes what text produces them.
    tokenizer.backend_tokenizer.normalizer = Lowercase()
    tokenizer.save_pretrained(different_model)
    mismatch = tmp_path / "mismatch"
    with pytest.raises(ValueError, match="tokenizer fingerprint does not match"):
        prune_gliner2.write_pruned_model(different_model, token_file, mismatch)
    assert not mismatch.exists()


def test_min_count_drops_rare_tokens_but_keeps_required_ones(tmp_path, monkeypatch):
    source = tmp_path / "source"
    _tiny_model(_tokenizer(WordLevel)).save_pretrained(source)
    subset = tmp_path / "train.jsonl"
    # alice: 2 in the text + 1 as a word = 3; writes: 1 + 1 = 2.
    subset.write_text('{"text": "alice writes alice"}\n', encoding="utf-8")
    monkeypatch.setattr(prune_gliner2, "TRAINING_SUBSET", subset)
    token_file = tmp_path / "tokens.json"
    prune_gliner2.freeze_tokens(source, token_file, "test", min_count=3)
    frozen = json.loads(token_file.read_bytes())

    assert frozen["min_count"] == 3
    assert b"\r\n" not in token_file.read_bytes()
    assert "alice" in frozen["tokens"] and "writes" not in frozen["tokens"]
    assert {"[CLS]", "[SEP]", "[UNK]", "[PAD]"} <= set(frozen["tokens"])
    (tmp_path / "default").mkdir()
    default = _freeze(tmp_path / "default", monkeypatch, source)
    assert "min_count" not in json.loads(default.read_bytes())
