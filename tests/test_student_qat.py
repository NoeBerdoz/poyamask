import json

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("gliner2")

from gliner2 import AutoExtractor  # noqa: E402
from test_quantize_gliner2 import tiny_model  # noqa: E402
from torch import nn  # noqa: E402
from torch.ao.quantization import default_dynamic_qconfig, float_qparams_weight_only_qconfig  # noqa: E402
from torch.nn.utils import parametrize  # noqa: E402

from pii_pseudonymizer.quantization import _supports_full_range, use_quantized_engine  # noqa: E402
from pii_pseudonymizer.quantize_gliner2 import load_int8_model, write_int8_model  # noqa: E402
from pii_pseudonymizer.student_qat import StudentQAT, fake_activation, fake_embedding, fake_weight  # noqa: E402
from pii_pseudonymizer.teacher_labels import POLICY31  # noqa: E402

pytestmark = pytest.mark.usefixtures("isolate_quantized_engine")


def test_fake_quant_ranges_match_observers():
    weights = torch.randn(256, 768, generator=torch.Generator().manual_seed(1)) * 0.02
    weights[0].fill_(0.5)
    observer = default_dynamic_qconfig.weight()
    observer(weights)
    scale, zero = observer.calculate_qparams()
    assert (observer.quant_min, observer.quant_max) == (-128, 127)
    packed = torch.quantize_per_tensor(weights, scale, zero, torch.qint8)
    torch.testing.assert_close(fake_weight(weights), packed.dequantize(), rtol=0, atol=0)

    observer = float_qparams_weight_only_qconfig.weight()
    observer(weights)
    scale, zero = observer.calculate_qparams()
    assert (observer.quant_min, observer.quant_max, observer.ch_axis) == (0, 255, 0)
    packed = torch.quantize_per_channel(weights, scale, zero, 0, torch.quint8)
    fake = fake_embedding(weights)
    dequantized = packed.dequantize()
    difference = (fake - dequantized).abs()
    # CPU kernels can evaluate the affine transform with different float32 rounding
    # near a half-step, so a few embedding values can land in an adjacent bin.
    roundoff = torch.finfo(fake.dtype).eps * (fake.abs() + dequantized.abs())
    assert torch.all(difference <= scale[:, None] + roundoff)
    assert difference.count_nonzero().item() / difference.numel() <= 0.0001

    activations = torch.tensor([[-128.0, 126.0], [127.0, 0.75]])
    assert torch.equal(fake_activation(activations), torch.tensor([[-128.0, 126], [127, 1]]))


def test_zero_update_export(tmp_path):
    torch.manual_seed(1)
    model = tiny_model("span")
    inventory = {name for name, module in model.named_modules() if type(module) is nn.Linear}
    original = {name: weight.detach().clone() for name, weight in model.state_dict().items()}
    qat = StudentQAT(model)
    assert set(qat.linears) == inventory
    assert qat.float_layers == {"encoder.encoder.layer.0.output.dense"}
    assert any(name.startswith("span_rep.") for name in inventory)
    assert all(parametrize.is_parametrized(module, "weight") for module in qat.linears.values())
    assert sum(module.forward.__name__ == "word_embedding" for module in model.modules()) == 1

    tokens = torch.tensor([[2, 5, 6, 3]])
    queries = torch.randn(1, 2, 8)
    lengths = torch.tensor([4])

    def score(model):
        words = model.encoder(tokens).last_hidden_state
        return model._compute_span_scores_core(words, queries, lengths, False)

    with torch.no_grad():
        simulated = score(model)
        simulated_weights = {name: module.weight for name, module in qat.linears.items()}
        embedding = fake_embedding(qat.embedding.weight)

    model.train()
    with torch.autocast("cpu", dtype=torch.float16):
        loss = score(model).float().square().mean()
        float_projection = model.get_submodule(next(iter(qat.float_layers)))
        assert (
            float_projection(torch.randn(1, float_projection.in_features).half()).dtype
            is torch.float32
        )
    loss.backward()
    assert torch.isfinite(loss)
    gradients = {
        name: parameter.grad
        for name, parameter in model.named_parameters()
        if parameter.grad is not None
    }
    assert any(
        grad.count_nonzero() for name, grad in gradients.items() if name.startswith("span_rep.")
    )
    assert all(torch.isfinite(grad).all() for grad in gradients.values())

    qat.strip()
    assert model.state_dict().keys() == original.keys()
    for name, weight in model.state_dict().items():
        torch.testing.assert_close(weight, original[name], rtol=0, atol=0)
    source = tmp_path / "fp32"
    model.save_pretrained(source)
    (source / "labels.json").write_text(json.dumps(POLICY31))
    clean = AutoExtractor.from_pretrained(str(source), attention_backend="standard")
    assert clean.state_dict().keys() == original.keys()
    assert not any(parametrize.is_parametrized(module) for module in clean.modules())
    destination = tmp_path / "int8"
    write_int8_model(source, destination)
    exported = load_int8_model(destination)
    assert json.loads((destination / "labels.json").read_bytes()) == POLICY31
    runtime = exported.quantization_runtime
    # The mixed loader enables full range only when the selected engine passes its probe.
    with use_quantized_engine(runtime.engine):
        expected_range = "full" if _supports_full_range(runtime.engine) else "reduced"
    assert runtime.activation_range == expected_range
    for name, fake in simulated_weights.items():
        projection = exported.get_submodule(name)
        weight = projection.weight if name in qat.float_layers else projection.weight()
        if name not in qat.float_layers:
            assert weight.dtype == torch.qint8
            assert weight.qscheme() == torch.per_tensor_affine
            assert weight.q_zero_point() == 0
            weight = weight.dequantize()
        torch.testing.assert_close(fake, weight, rtol=0, atol=0)
    packed_embedding = exported.encoder.get_input_embeddings().weight()
    assert packed_embedding.dtype == torch.quint8
    assert packed_embedding.qscheme() == torch.per_channel_affine_float_qparams
    assert packed_embedding.q_per_channel_axis() == 0
    torch.testing.assert_close(embedding, packed_embedding.dequantize(), rtol=0, atol=0)
    with torch.no_grad():
        converted = score(exported)
    # CPU int8 uses integer accumulation and backend-specific activation rounding.
    torch.testing.assert_close(simulated, converted, rtol=0, atol=0.01)


def test_zero_update_entity_extraction(tmp_path, monkeypatch):
    from pii_pseudonymizer import student_qat

    torch.manual_seed(1)
    model = tiny_model("span", counting_layer="count_lstm_v2", max_width=1)
    query_projection = model.count_embed.transformer.transformer.layers[0].linear1
    visited = []
    original = student_qat.dynamic_linear

    def observed(projection, value):
        if projection is query_projection:
            visited.append(projection)
        return original(projection, value)

    monkeypatch.setattr(student_qat, "dynamic_linear", observed)
    with torch.no_grad():
        count = model.count_pred[-1]
        count.bias[1] = 10
        for projection in (
            model.count_embed.transformer.out_projector[-1],
            model.span_rep.span_rep_layer.out_project[-1],
        ):
            projection.weight.mul_(0.1)
            projection.bias.fill_(1)

    def entities(extractor):
        queries = []
        with extractor.count_embed.register_forward_hook(
            lambda _module, _inputs, output: queries.append(output.detach())
        ):
            result = extractor.extract_entities(
                "Alice writes", ["person"], include_spans=True, include_confidence=True
            )
        return result["entities"]["person"], queries

    transformer = model.count_embed.transformer.transformer
    nested_tensor = transformer.use_nested_tensor
    qat = StudentQAT(model)
    simulated, simulated_queries = entities(model)
    assert visited and simulated
    qat.strip()
    assert transformer.use_nested_tensor == nested_tensor
    assert not transformer.layers[0]._forward_pre_hooks
    source, destination = tmp_path / "fp32", tmp_path / "int8"
    model.save_pretrained(source)
    write_int8_model(source, destination)
    converted, converted_queries = entities(load_int8_model(destination))
    assert converted
    assert simulated_queries
    torch.testing.assert_close(simulated_queries, converted_queries, rtol=0, atol=0.01)
    for before, after in zip(simulated, converted, strict=True):
        assert (before["text"], before["start"], before["end"]) == (
            after["text"],
            after["start"],
            after["end"],
        )
        assert before["confidence"] == pytest.approx(after["confidence"], abs=1e-3)
