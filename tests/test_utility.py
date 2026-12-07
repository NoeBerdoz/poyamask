import hashlib
import io
import json
from http.client import IncompleteRead
from pathlib import Path

import pytest
import yaml

from pii_pseudonymizer import backend, engine, o2_checks, utility
from pii_pseudonymizer.spans import Span

PARAMS = Path(__file__).resolve().parents[1] / "params.yaml"


@pytest.mark.parametrize(
    ("answer", "passed"),
    [("The answer is 23.", True), ("230", False), ("x23", False), ("23é", False)],
)
def test_exact_requires_whole_tokens(answer, passed):
    assert o2_checks.passes(answer, {"type": "exact", "value": "23"}) is passed


def test_exact_normalizes_punctuation_between_digit_groups_and_unicode():
    check = {"type": "exact", "value": ["CH10 2117", "1’930", "Chloé"]}
    assert o2_checks.passes("Use ch102117 for CHF 1'930, ChLOE\u0301.", check)
    assert not o2_checks.passes("Use ch102117 for CHF 1'930, Chloette.", check)


@pytest.mark.parametrize(
    ("expected", "answer", "passed"),
    [
        ("210.6", "210.60", True),
        ("210.6", "Die Spesen betragen 210.60 Franken.", True),
        ("210.6", "210,60", True),
        ("23", "23.5", False),
        ("23", "-23", False),
        ("23", "−23", False),
        ("23", "- 23", True),
        ("23", "Il totale è - 23 ore.", False),
        ("23", "Il totale è − 23 ore.", False),
        ("-23", "Il totale è − 23 ore.", True),
        ("23", "1,023", False),
        ("23", "+23.", True),
        ("23", "01.02.2023", False),
        ("1930", "Le loyer est de 1\u202f930 francs.", True),
        ("01.02.2027", "Der Vertrag beginnt am 01.02.2027.", True),
        ("01.02.2027", "Der Vertrag beginnt am 1.2.2027.", False),
        ("062 783 62 41", "Call back on 0627836241.", True),
        ("062 783 62 41", "Call back on 627836241.", False),
        ("756.4790.9501.58", "Il numero AVS è 756.4790.9501.58.", True),
        ("756.4790.9501.58", "Il numero AVS è 7564790950158.", False),
    ],
)
def test_exact_distinguishes_quantities_from_formatted_values(expected, answer, passed):
    assert o2_checks.passes(answer, {"type": "exact", "value": expected}) is passed


@pytest.mark.parametrize("marker", ["-", "*", "+", "•"])
def test_exact_reads_list_items_as_quantities(marker):
    answer = (
        f"Dal prospetto di ottobre:\n"
        f"{marker} Dipendente: Giulia Bernasconi\n"
        f"{marker} 23 ore di straordinario"
    )
    assert o2_checks.passes(answer, {"type": "exact", "value": "23"})


@pytest.mark.parametrize(
    ("answer", "passed"),
    [
        ("marc.jaquier@ville-exemple.ch.com", False),
        ("new.marc.jaquier@ville-exemple.ch", False),
        ("Son adresse est marc.jaquier@ville-exemple.ch.", True),
        ("Écrivez à (marc.jaquier@ville-exemple.ch), merci.", True),
    ],
)
def test_exact_requires_the_complete_email_address(answer, passed):
    check = {"type": "exact", "value": "marc.jaquier@ville-exemple.ch"}
    assert o2_checks.passes(answer, check) is passed


@pytest.mark.parametrize("wrapper", ["'", "**", "*", "_", "`"])
def test_exact_accepts_email_wrappers_without_accepting_changed_addresses(wrapper):
    address = "marc.jaquier@ville-exemple.ch"
    check = {"type": "exact", "value": address}
    assert o2_checks.passes(f"Votre adresse e-mail est {wrapper}{address}{wrapper}.", check)
    assert not o2_checks.passes(f"Écrivez à {wrapper}new.{address}{wrapper}.", check)
    assert not o2_checks.passes(f"Écrivez à {wrapper}{address}.com{wrapper}.", check)


@pytest.mark.parametrize(
    ("answer", "passed"),
    [
        (
            "Here it is:\n```json\n"
            '{"amount":342.60,"sender":"Petra Huber, Verwaltung Huber AG"}\n```',
            True,
        ),
        ('{"amount":"342.60","sender":"Petra Huber"}', True),
        ('{"amount":3.426e2,"sender":"Petra Huber"}', True),
        ('{"amount":1342.60,"sender":"Petra Huber"}', False),
        ('{"amount":"1342.60","sender":"Petra Huber"}', False),
        ('{"amount":342.61,"sender":"Petra Huber"}', False),
        ('{"amount":342.60,"sender":"Petra Hubermann"}', False),
        ('{"amount":342.60,"sender":["Petra Huber"]}', False),
        ('{"amount":342.60} {"amount":342.60,"sender":"Petra Huber"}', False),
        ("No JSON object here", False),
    ],
)
def test_json_compares_number_values_and_whole_string_tokens(answer, passed):
    check = {"type": "json", "fields": {"amount": "342.6", "sender": "Petra Huber"}}
    assert o2_checks.passes(answer, check) is passed


@pytest.mark.parametrize(
    ("answer", "passed"),
    [("  REFUSÉE. ", True), ("pas refusée", False), ("acceptée ou refusée", False)],
)
def test_label_scores_the_full_answer(answer, passed):
    check = {"type": "label", "options": ["acceptée", "refusée"], "expected": "refusée"}
    assert o2_checks.passes(answer, check) is passed


@pytest.fixture
def benchmark(tmp_path, monkeypatch):
    prompts = [
        ("keep", "Chloé", False),
        ("lose", "23", False),
        ("gain", "oui", False),
        ("stress-lose", "oui", True),
        ("stress-gain", "oui", True),
    ]
    manifest = tmp_path / "prompts.jsonl"
    manifest.write_text(
        "".join(
            json.dumps(
                {
                    "id": name,
                    "prompt": f"{name} Chloé" if name == "keep" else name,
                    "files": ["notes.csv"] if name == "keep" else [],
                    "stress": stress,
                    "check": {"type": "exact", "value": expected},
                }
            )
            + "\n"
            for name, expected, stress in prompts
        ),
        encoding="utf-8",
    )
    (tmp_path / "notes.csv").write_bytes("name;status\r\nChloé;active\r\n".encode())
    params = tmp_path / "params.yaml"
    config = yaml.safe_load(PARAMS.read_bytes())
    del config["o2"]["ollama_context_length"]
    params.write_text(yaml.safe_dump(config), encoding="utf-8")
    model = tmp_path / "model"
    model.mkdir()
    out = tmp_path / "results"
    frozen = out / f"baseline-{hashlib.sha256(manifest.read_bytes()).hexdigest()}.json"
    monkeypatch.setattr(engine, "MODEL_DIR", "")

    def run(*, baseline=False, params_file=params):
        return utility.run(
            manifest, model, out, baseline=baseline, params=params_file, checkpoint=not baseline
        )

    return run, frozen, manifest


def test_paired_run_verifies_delivery_before_contacting_ollama(benchmark, monkeypatch):
    run, frozen, manifest = benchmark
    monkeypatch.setattr(backend, "ask_llm", lambda *args, **kwargs: "Chloé")
    path, _ = run(baseline=True)
    path.rename(frozen)

    def unexpected_request(*args, **kwargs):
        pytest.fail("Contacted Ollama before verifying the delivered student")

    monkeypatch.setattr(utility, "find_ollama_model", unexpected_request)
    monkeypatch.setattr(backend, "ask_llm", unexpected_request)
    comparison = manifest.parent / "model"
    with pytest.raises(ValueError, match="Delivered student file inventory mismatch"):
        utility.run(
            manifest,
            comparison,
            frozen.parent,
            baseline=False,
            params=manifest.parent / "params.yaml",
        )


def test_paired_run_uses_two_of_three_and_keeps_stress_separate(benchmark, monkeypatch, capsys):
    run, frozen, _ = benchmark
    baseline_answers = [
        ("Chloé", "Chloé", "Claire"),
        ("23", "23", "23"),
        ("non", "oui", "non"),
        ("oui", "oui", "oui"),
        ("non", "non", "non"),
    ]
    paired_answers = [
        ("<PERSON_1>", "Claire", "<PERSON_1>"),
        ("230", "23", "0"),
        ("oui", "oui", "oui"),
        ("oui", "non", "non"),
        ("oui", "oui", "oui"),
    ]
    answers = iter(answer for group in baseline_answers + paired_answers for answer in group)
    sent = []
    detections = []

    def reply(text, **kwargs):
        sent.append((text, kwargs))
        return next(answers)

    def model(text):
        detections.append(text)
        if "Chloé" in text:
            start = text.index("Chloé")
            return [Span(start, start + len("Chloé"), "PERSON")]
        return []

    monkeypatch.setattr(backend, "ask_llm", reply)
    monkeypatch.setattr(engine, "ask_model", model)
    candidate, baseline = run(baseline=True)
    assert detections == []
    assert sent[0][0] == "keep Chloé\n\nname;status\r\nChloé;active\r\n"
    assert baseline["summary"]["test"]["solved_without"] == 2
    assert baseline["summary"]["stress"]["solved_without"] == 1
    assert candidate.name.startswith("baseline-candidate-")
    assert not frozen.exists()
    candidate.rename(frozen)

    result, paired = run()
    assert len(sent) == 30
    assert sent[15][0] == "keep <PERSON_1>\n\nname;status\r\n<PERSON_1>;active\r\n"
    assert (
        sent[0][1]
        == sent[15][1]
        == {
            "base_url": paired["llm"]["base_url"],
            "model": paired["llm"]["model"],
            "settings": paired["llm"]["settings"],
        }
    )
    assert paired["summary"] == {
        "test": {
            "total": 3,
            "solved_without": 2,
            "solved_with": 2,
            "solved_in_both": 1,
            "utility": 0.5,
        },
        "stress": {
            "total": 2,
            "solved_without": 1,
            "solved_with": 1,
            "solved_in_both": 0,
            "utility": 0.0,
        },
    }
    assert paired["prompts"][0]["attempts"] == [
        {"answer": "Chloé", "passed": True},
        {"answer": "Claire", "passed": False},
        {"answer": "Chloé", "passed": True},
    ]
    assert json.loads(result.read_bytes()) == paired
    assert json.loads(frozen.read_bytes()) == baseline
    utility.print_summary(paired)
    assert capsys.readouterr().out.splitlines() == [
        "Test prompts (3)",
        "  Solved without: 2",
        "  Solved with: 2",
        "  Solved in both: 1",
        "  Utility: 50.0%",
        "Stress prompts (2)",
        "  Solved without: 1",
        "  Solved with: 1",
        "  Solved in both: 0",
        "  Utility: 0.0%",
    ]


def test_refuses_missing_candidate_only_or_wrong_hash_before_calling_backend(
    benchmark, monkeypatch
):
    run, frozen, _ = benchmark
    monkeypatch.setattr(backend, "ask_llm", lambda *a, **kw: pytest.fail("Backend was called"))
    with pytest.raises(ValueError, match="Missing frozen baseline"):
        run()

    monkeypatch.setattr(backend, "ask_llm", lambda *a, **kw: "no")
    candidate, baseline = run(baseline=True)
    with pytest.raises(ValueError, match="Missing frozen baseline"):
        run()
    assert candidate.exists()
    baseline["prompts_sha256"] = "0" * 64
    frozen.write_text(json.dumps(baseline), encoding="utf-8")
    monkeypatch.setattr(backend, "ask_llm", lambda *a, **kw: pytest.fail("Backend was called"))
    with pytest.raises(ValueError, match="Invalid frozen baseline.*prompts hash"):
        run()


def test_refuses_a_frozen_baseline_after_attachment_edit(benchmark, monkeypatch):
    run, frozen, manifest = benchmark
    monkeypatch.setattr(backend, "ask_llm", lambda *a, **kw: "no")
    candidate, _ = run(baseline=True)
    candidate.rename(frozen)
    (manifest.parent / "notes.csv").write_text("New text", encoding="utf-8")
    monkeypatch.setattr(backend, "ask_llm", lambda *a, **kw: pytest.fail("Backend was called"))
    with pytest.raises(ValueError, match="Invalid frozen baseline.*input texts differ"):
        run()


def test_failed_backend_attempts_are_saved_and_cannot_be_frozen(benchmark, monkeypatch):
    run, frozen, _ = benchmark

    def fail(*args, **kwargs):
        raise OSError("request failed")

    monkeypatch.setattr(backend, "ask_llm", fail)
    candidate, report = run(baseline=True)
    assert report["errors"] == 15
    assert report["summary"] is None
    assert (
        report["prompts"][0]["attempts"]
        == [
            {"answer": None, "passed": False, "error": "OSError"},
        ]
        * 3
    )
    candidate.rename(frozen)
    with pytest.raises(ValueError, match="Invalid frozen baseline.*three answered"):
        run()


def reply_json(data):
    return io.BytesIO(json.dumps(data).encode())


def test_truncated_fourth_response_keeps_the_completed_attempts(benchmark, monkeypatch):
    run, frozen, _ = benchmark
    completed = {"answer": "Chloé", "passed": True}
    calls = 0

    class TruncatedResponse(io.BytesIO):
        def read(self, *args):
            raise IncompleteRead(b"partial", 8)

    def open_response(request, timeout):
        nonlocal calls
        calls += 1
        if calls == 4:
            (candidate,) = frozen.parent.glob("baseline-candidate-*.json")
            checkpoint = json.loads(candidate.read_bytes())
            assert checkpoint["summary"] is None
            assert checkpoint["prompts"][0]["attempts"] == [completed] * 3
            return TruncatedResponse()
        return reply_json({"choices": [{"message": {"content": "Chloé"}}]})

    monkeypatch.setattr(backend._opener, "open", open_response)
    path, report = run(baseline=True)
    assert calls == 15
    assert report["errors"] == 1
    assert report["summary"] is None
    assert report["prompts"][0]["attempts"] == [completed] * 3
    assert report["prompts"][1]["attempts"][0] == {
        "answer": None,
        "passed": False,
        "error": "IncompleteRead",
    }
    assert json.loads(path.read_bytes()) == report


@pytest.mark.parametrize("matching_attempts", [0, 3])
def test_ollama_context_mismatch_invalidates_paired_run(
    benchmark, monkeypatch, capsys, matching_attempts
):
    run, frozen, _ = benchmark
    config = yaml.safe_load(PARAMS.read_bytes())["o2"]
    installed = {
        "name": config["model"],
        "digest": config["model_version"].removeprefix("sha256:"),
    }
    loaded_context = config["ollama_context_length"]
    context = loaded_context
    paired = False
    chat_calls = 0
    events = []

    class Ollama:
        def open(self, url, timeout):
            endpoint = url.rsplit("/", 1)[1]
            events.append(endpoint)
            if endpoint == "tags":
                return reply_json({"models": [installed]})
            assert endpoint == "ps"
            return reply_json({"models": [{**installed, "context_length": context}]})

    def answer(text, **kwargs):
        nonlocal chat_calls, context
        if paired and chat_calls == matching_attempts:
            context = 4096
        chat_calls += 1
        events.append("chat")
        return "Chloé"

    monkeypatch.setattr(utility.urllib.request, "build_opener", lambda *args: Ollama())
    monkeypatch.setattr(backend, "ask_llm", answer)
    monkeypatch.setattr(engine, "ask_model", lambda text: [])

    candidate, baseline = run(baseline=True, params_file=PARAMS)
    assert events == ["tags"] + ["chat", "ps"] * 15
    assert baseline["llm"]["ollama_context_length"] == loaded_context
    assert all(
        attempt["ollama_context_length"] == loaded_context
        for prompt in baseline["prompts"]
        for attempt in prompt["attempts"]
    )
    assert baseline["summary"] is not None
    candidate.rename(frozen)

    paired = True
    chat_calls = 0
    events.clear()
    path, report = run(params_file=PARAMS)
    assert events == ["tags"] + ["chat", "ps"] * (matching_attempts + 1)
    assert report["llm"]["ollama_context_length"] == 4096
    assert report["summary"] is None
    attempts = [attempt for prompt in report["prompts"] for attempt in prompt["attempts"]]
    assert [attempt["answer"] for attempt in attempts] == ["Chloé"] * (matching_attempts + 1)
    assert [attempt["ollama_context_length"] for attempt in attempts] == (
        [loaded_context] * matching_attempts + [4096]
    )
    assert json.loads(path.read_bytes()) == report
    utility.print_summary(report)
    assert "Ollama is using 4096 context tokens. The benchmark requires 16384." in (
        capsys.readouterr().out
    )


def test_backend_sends_pinned_settings_over_chat_completions(monkeypatch):
    llm = yaml.safe_load(PARAMS.read_bytes())["o2"]
    monkeypatch.setattr(backend, "LLM_BASE_URL", "https://ignored.example")
    monkeypatch.setattr(backend, "LLM_MODEL", "ignored")
    monkeypatch.setattr(backend, "LLM_API_KEY", "local-key")

    def reply(request, timeout):
        assert request.full_url == f"{llm['base_url']}/chat/completions"
        assert request.get_header("Authorization") == "Bearer local-key"
        assert json.loads(request.data) == {
            **llm["settings"],
            "model": llm["model"],
            "messages": [
                {"role": "system", "content": backend.ANSWER_PROMPT},
                {"role": "user", "content": "<PERSON_1>\n\nattached text"},
            ],
        }
        return io.BytesIO(b'{"choices":[{"message":{"content":"<PERSON_1>"}}]}')

    monkeypatch.setattr(backend._opener, "open", reply)
    assert utility.ask(["<PERSON_1>", "attached text"], llm) == "<PERSON_1>"
