"""The off-the-shelf detectors of the baselines (issue #6): regex, Presidio, GLiNER2-PII and
OpenAI Privacy Filter, and `regex+gliner2` and `regex+privacy-filter`, the regex with a model.
Also `engine`, the detector of our app today (issue #29).

Each `load_*` function imports its libraries itself, so that importing this module stays
light and the evaluation script can set the thread variables before a runtime starts.
Presidio and the two models need the `baselines` dependency group (`uv sync --group baselines`).
See docs/baselines.md.
"""

import json
import os
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from typing import Literal

from pii_pseudonymizer import operating_points
from pii_pseudonymizer.model_identity import ModelArchiveError, model_files
from pii_pseudonymizer.operating_points import DEFAULT_THRESHOLD
from pii_pseudonymizer.spans import Span

# Presidio: one spaCy large model per language of our test sets.
SPACY_MODELS = {
    "en": "en_core_web_lg",
    "fr": "fr_core_news_lg",
    "de": "de_core_news_lg",
    "it": "it_core_news_lg",
}

GLINER2_MODEL = "fastino/gliner2-privacy-filter-PII-multi"
# The commit of the model repo we score. Without it, `snapshot_download` takes the latest
# `main`, and an update of the model would change the numbers in results/ without a trace.
GLINER2_REVISION = "1cb4166094dc58fa8d836429f060d6c95f62b495"
# Fingerprint of model.safetensors at that revision, also valid outside the Hub cache.
GLINER2_WEIGHTS_SIZE = 1_228_421_964
GLINER2_WEIGHTS_SHA256 = "0280f6f39f6012da50b6640bad438d9b7e763a1b0102094115d1b710c4dd79b6"
# The 42 labels listed on the model card, in its order. The model only looks for the labels
# it receives, so we give it all of them.
GLINER2_LABELS = [
    # Person and names
    "person",
    "full_name",
    "first_name",
    "middle_name",
    "last_name",
    "date_of_birth",
    # Contact and address
    "email",
    "phone_number",
    "address",
    "street_address",
    "city",
    "state_or_region",
    "postal_code",
    "country",
    # Government and tax IDs
    "government_id",
    "national_id_number",
    "passport_number",
    "drivers_license_number",
    "license_number",
    "tax_id",
    "tax_number",
    # Banking and payment
    "bank_account",
    "account_number",
    "routing_number",
    "iban",
    "payment_card",
    "card_number",
    "card_expiry",
    "card_cvv",
    # Digital identity
    "username",
    "ip_address",
    "account_id",
    "sensitive_account_id",
    # Secrets and credentials
    "password",
    "secret",
    "api_key",
    "access_token",
    "recovery_code",
    # Sensitive dates
    "sensitive_date",
    "document_date",
    "expiration_date",
    "transaction_date",
]
# The files the model needs to run: weights, configs and tokenizer (not the card or images).
GLINER2_FILES = ["*.json", "*.safetensors"]
# The published model's default threshold.
GLINER2_THRESHOLD = DEFAULT_THRESHOLD

PRIVACY_FILTER_MODEL = "openai/privacy-filter"
# The commit of the model repo we score, pinned for the same reason as GLINER2_REVISION.
PRIVACY_FILTER_REVISION = "7ffa9a043d54d1be65afb281eddf0ffbe629385b"
# The files the transformers route needs: the weights, the config and the tokenizer. The repo
# also holds ONNX exports and an `original/` copy of the weights, which we do not use.
PRIVACY_FILTER_FILES = [
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
]


def disable_hf_telemetry() -> None:
    """Turn off Hugging Face telemetry. Call it before any Hugging Face import."""
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def published_gliner2_snapshot() -> Path:
    disable_hf_telemetry()
    from huggingface_hub import snapshot_download

    return Path(
        snapshot_download(GLINER2_MODEL, revision=GLINER2_REVISION, allow_patterns=GLINER2_FILES)
    )


def set_torch_threads(torch) -> None:
    """Apply the protocol's thread counts (docs/benchmark-protocol.md).

    torch accepts the inter-op count only once per process, so a second model loaded in the
    same process (as in the tests) skips it when it is already right.
    """
    torch.set_num_threads(4)
    if torch.get_num_interop_threads() != 1:
        torch.set_num_interop_threads(1)


def load_regex():
    from pii_pseudonymizer.rules import RegexDetector

    return RegexDetector()


class PresidioDetector:
    """Presidio's AnalyzerEngine with its default recognizers and score threshold.

    Presidio needs the language of the text, so `detect` must receive `lang`.
    """

    def __init__(self) -> None:
        from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_analyzer.predefined_recognizers import CreditCardRecognizer

        languages = list(SPACY_MODELS)
        configuration = {
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": k, "model_name": v} for k, v in SPACY_MODELS.items()],
        }
        nlp_engine = NlpEngineProvider(nlp_configuration=configuration).create_engine()

        registry = RecognizerRegistry(supported_languages=languages)
        registry.load_predefined_recognizers(languages=languages, nlp_engine=nlp_engine)
        # The default configuration already gives the language-independent pattern
        # recognizers (e-mail, IBAN, phone, IP, URL, date, crypto...) to every language,
        # except the credit card, which it lists for English and Italian only.
        loaded = {(type(r).__name__, r.supported_language) for r in registry.recognizers}
        for lang in languages:
            if ("CreditCardRecognizer", lang) not in loaded:
                registry.add_recognizer(CreditCardRecognizer(supported_language=lang))

        self.analyzer = AnalyzerEngine(
            registry=registry, nlp_engine=nlp_engine, supported_languages=languages
        )
        self.runtime = f"presidio-analyzer {version('presidio-analyzer')}"
        self.files = [_package_dir(name) for name in SPACY_MODELS.values()]

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        if lang not in SPACY_MODELS:
            raise ValueError(f"Presidio needs a language among {list(SPACY_MODELS)}, got {lang!r}")
        results = self.analyzer.analyze(text=text, language=lang)
        return [Span(r.start, r.end, r.entity_type) for r in results]


def _package_dir(name: str) -> Path:
    """The installed folder of a Python package, for example a spaCy model."""
    from importlib.util import find_spec

    spec = find_spec(name)
    if spec is None or spec.origin is None:
        raise ModuleNotFoundError(name)
    return Path(spec.origin).parent


def load_presidio():
    return PresidioDetector()


class Gliner2Detector:
    """GLiNER2-PII with the model card's detection settings.

    Long texts go through `extract_entities_long`, the library's documented way: it scans
    overlapping word chunks and gives offsets into the whole text.
    """

    def __init__(
        self,
        int8_dir: Path | None = None,
        *,
        checkpoint_dir: Path | None = None,
        published_snapshot: Path | None = None,
        labels: list[str] | None = None,
        threshold: float | None = None,
        archive_sha256: str | None = None,
        activation_range: Literal["reduced"] | None = None,
        _operating_point: operating_points.OperatingPoint | None = None,
    ) -> None:
        if published_snapshot is not None and (checkpoint_dir is not None or int8_dir is not None):
            raise ValueError("Provide only one model directory")
        if activation_range is not None and int8_dir is None:
            raise ValueError("An activation range applies only to an int8 folder")
        if _operating_point is not None:
            self.operating_point = _operating_point
        elif (folder := checkpoint_dir or int8_dir) is not None:
            self.operating_point = checkpoint_operating_point(
                folder,
                fallback_labels=GLINER2_LABELS,
                archive_sha256=archive_sha256,
                # Direct export evaluations identify int8 by its export digest.
                include_demo_students=int8_dir is None or archive_sha256 is not None,
                labels=labels,
                threshold=threshold,
            )
        else:
            if archive_sha256 is not None:
                raise ModelArchiveError("An archive SHA-256 requires a local model folder")
            self.operating_point = operating_points.resolve(
                None, GLINER2_LABELS, prompts=labels, threshold=threshold
            )
        self.labels = list(self.operating_point.prompts)
        disable_hf_telemetry()
        import torch

        set_torch_threads(torch)

        if int8_dir is None:
            from gliner2 import AutoExtractor, GLiNER2

            local_dir = checkpoint_dir or published_snapshot or published_gliner2_snapshot()
            loader = AutoExtractor if checkpoint_dir else GLiNER2
            self.model = loader.from_pretrained(str(local_dir))
            self.model.to("cpu")
            self.model.eval()
            source = "local checkpoint" if checkpoint_dir else f"model@{GLINER2_REVISION[:7]}"
            self.runtime = f"torch {torch.__version__} {source}"
            # `hf download --local-dir` keeps its own records in .cache, next to the model.
            self.files = model_files(local_dir)
        else:
            from pii_pseudonymizer.quantize_gliner2 import load_int8_model, read_int8_artifact

            artifact = read_int8_artifact(int8_dir)
            self.model = load_int8_model(int8_dir, activation_range=activation_range)
            policy = self.model.quantization_runtime
            self.runtime = (
                f"torch {torch.__version__} int8 {policy.engine} "
                f"activation_range={policy.activation_range} "
                f"float_activation_layers={policy.float_activation_layers} "
                f"source={artifact.source_model} sha256:{artifact.artifact_sha256}"
            )
            self.files = artifact.files
        self._no_grad = torch.inference_mode

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        return self.detect_at(text, self.labels, self.operating_point.threshold)

    def detect_at(self, text: str, labels: list[str], threshold: float) -> list[Span]:
        with self._no_grad():
            result = self.model.extract_entities_long(
                text, labels, threshold=threshold, include_spans=True
            )
        return gliner2_spans(result, text)


def gliner2_spans(result: dict, text: str) -> list[Span]:
    spans = []
    for label, found in result["entities"].items():
        for entity in found:
            # The last word of a long text can have an end one past the text.
            end = min(entity["end"], len(text))
            if entity["start"] < end:
                spans.append(Span(entity["start"], end, label))
    return sorted(spans, key=lambda span: (span.start, span.end))


def load_gliner2():
    return Gliner2Detector()


def _is_published_gliner2(model_dir: Path) -> bool:
    weights = model_dir / "model.safetensors"
    try:
        if weights.stat().st_size != GLINER2_WEIGHTS_SIZE:
            return False
        with weights.open("rb") as source:
            return file_digest(source, "sha256").hexdigest() == GLINER2_WEIGHTS_SHA256
    except FileNotFoundError:
        return False


def resolve_gliner2_labels(
    model_dir: Path, *, fallback_labels: list[str] | None = None
) -> list[str]:
    """Use packaged labels, the published model's labels, or a fallback for older checkpoints."""
    path = model_dir / "labels.json"
    try:
        labels = json.loads(path.read_bytes())
    except FileNotFoundError:
        if _is_published_gliner2(model_dir):
            labels = GLINER2_LABELS
        elif fallback_labels is None:
            raise
        else:
            labels = fallback_labels
    if (
        not isinstance(labels, list)
        or not labels
        or any(not isinstance(label, str) or not label.strip() for label in labels)
    ):
        raise ValueError(f"{path} must contain a non-empty list of label names")
    return labels


def checkpoint_operating_point(
    model_dir: Path,
    *,
    fallback_labels: list[str] | None = None,
    archive_sha256: str | None = None,
    model_file: Path | None = None,
    labels: list[str] | None = None,
    threshold: float | None = None,
    include_demo_students: bool = True,
) -> operating_points.OperatingPoint:
    identity = operating_points.identify_folder(
        model_dir,
        archive_sha256=archive_sha256,
        model_file=model_file,
        include_demo_students=include_demo_students,
    )
    fallback = (
        []
        if identity.archive_sha256 in operating_points.MAPPING or labels is not None
        else resolve_gliner2_labels(model_dir, fallback_labels=fallback_labels)
    )
    return operating_points.resolve(
        identity.archive_sha256,
        fallback,
        files_sha256=identity.files_sha256,
        prompts=labels,
        threshold=threshold,
    )


def load_gliner2_checkpoint(
    model_dir: Path,
    *,
    fallback_labels: list[str] | None = None,
    archive_sha256: str | None = None,
    model_file: Path | None = None,
    labels: list[str] | None = None,
    threshold: float | None = None,
):
    point = checkpoint_operating_point(
        model_dir,
        fallback_labels=fallback_labels,
        archive_sha256=archive_sha256,
        model_file=model_file,
        labels=labels,
        threshold=threshold,
    )
    return checkpoint_detector(model_dir, point)


def checkpoint_detector(model_dir: Path, point: operating_points.OperatingPoint):
    if (model_dir / "model-int8.pt").exists() or (model_dir / "quantization.json").exists():
        if point.archive_sha256 not in operating_points.DEMO_STUDENT_MAPPING:
            raise ModelArchiveError("Int8 checkpoint differs from the locked demonstration exports")
        return Gliner2Detector(int8_dir=model_dir, _operating_point=point)
    return Gliner2Detector(checkpoint_dir=model_dir, _operating_point=point)


def load_teacher(variable: str, *, archive_sha256: str | None = None):
    """The fine-tuned teacher v1 (#46), from the unpacked checkpoint folder in `variable`."""
    model_dir = os.environ.get(variable)
    if not model_dir:
        raise ValueError(f"Set {variable} to the unpacked teacher checkpoint folder")
    from pii_pseudonymizer.teacher_labels import TARGETS

    digest_variable = f"{variable.removesuffix('_DIR')}_ARCHIVE_SHA256"
    return load_gliner2_checkpoint(
        Path(model_dir),
        fallback_labels=TARGETS,
        archive_sha256=archive_sha256 or os.getenv(digest_variable),
    )


def load_teacher_v1(*, archive_sha256: str | None = None):
    return load_teacher("TEACHER_V1_DIR", archive_sha256=archive_sha256)


def load_teacher_v1_epoch_1(*, archive_sha256: str | None = None):
    return load_teacher("TEACHER_V1_EPOCH_1_DIR", archive_sha256=archive_sha256)


def load_gliner2_int8():
    model_dir = os.environ.get("GLINER2_INT8_DIR")
    if not model_dir:
        raise ValueError("Set GLINER2_INT8_DIR to the int8 model folder")
    return Gliner2Detector(Path(model_dir))


def privacy_filter_spans(entities, text: str) -> list[Span]:
    """Turn the grouped output of the token-classification pipeline into clean spans.

    The pipeline's "simple" grouping knows the B- and I- tags only. The model writes BIOES
    tags, so the E- token of an entity comes out as a group of its own, right after the rest
    (" Harry" then " Potter"). We join groups of the same label that touch. The tokens also
    carry the space before a word, so we strip the spaces at both ends, and we clip the
    span to the text.
    """
    merged: list[list] = []
    for entity in sorted(entities, key=lambda e: (e["start"], e["end"])):
        start, end = int(entity["start"]), min(int(entity["end"]), len(text))
        label = entity["entity_group"]
        if merged and merged[-1][2] == label and merged[-1][1] == start:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, label])
    spans = []
    for start, end, label in merged:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < end:
            spans.append(Span(start, end, label))
    return spans


class PrivacyFilterDetector:
    """OpenAI Privacy Filter as published, on the CPU, through the transformers pipeline.

    We use the documented token-classification pipeline with `aggregation_strategy="simple"`:
    it takes the most likely tag of each token and groups the tokens into spans with
    character offsets. It does not run the constrained Viterbi decoder of OpenAI's own repo,
    so the operating points of the model card are not available here.
    """

    def __init__(self) -> None:
        disable_hf_telemetry()
        import torch
        import transformers
        from huggingface_hub import snapshot_download
        from transformers import pipeline

        set_torch_threads(torch)

        local_dir = Path(
            snapshot_download(
                PRIVACY_FILTER_MODEL,
                revision=PRIVACY_FILTER_REVISION,
                allow_patterns=PRIVACY_FILTER_FILES,
            )
        )
        self.pipeline = pipeline(
            "token-classification",
            model=str(local_dir),
            device="cpu",
            aggregation_strategy="simple",
        )
        self.runtime = (
            f"transformers {transformers.__version__} model@{PRIVACY_FILTER_REVISION[:7]}"
        )
        self.files = [local_dir / name for name in PRIVACY_FILTER_FILES]

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        if not text.strip():
            return []
        return privacy_filter_spans(self.pipeline(text), text)


def load_privacy_filter():
    return PrivacyFilterDetector()


class UnionDetector:
    """Several detectors run one after the other. It masks every span that any of them finds.

    Goal O1 measures the Swiss identifiers caught by the regex and the model together, so
    the union is what it scores. The size counts only the files of `files_from`, the
    detector that has model files (the regex has none).
    """

    def __init__(self, detectors, files_from) -> None:
        self.detectors = list(detectors)
        self.runtime = " + ".join(d.runtime for d in self.detectors)
        self.files = list(files_from.files)
        self.operating_point = getattr(files_from, "operating_point", None)

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        spans = set()
        for detector in self.detectors:
            spans.update(detector.detect(text, lang=lang))
        return sorted(spans, key=lambda s: (s.start, s.end, s.label))


def load_regex_gliner2():
    gliner2 = load_gliner2()
    return UnionDetector([load_regex(), gliner2], files_from=gliner2)


def load_regex_privacy_filter():
    privacy_filter = load_privacy_filter()
    return UnionDetector([load_regex(), privacy_filter], files_from=privacy_filter)


class EngineDetector:
    """The detector of our app: `engine.detect()`, the rules of rules.py and the model of the
    PII_MODEL_DIR folder, merged as the app merges them.

    The model loads here, before any timing. Its runtime and files are the model's.
    """

    def __init__(self) -> None:
        from pii_pseudonymizer import engine

        model = engine._model()
        self._detect = engine.detect
        self.runtime = f"engine {model.runtime}"
        self.files = model.files
        self.operating_point = getattr(model, "operating_point", None)

    def detect(self, text: str, lang: str | None = None) -> list[Span]:
        return self._detect(text)


def load_engine():
    return EngineDetector()
