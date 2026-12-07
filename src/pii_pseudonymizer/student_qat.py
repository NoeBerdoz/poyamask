"""Fake quantization for the frozen one-epoch student continuation."""

from types import MethodType

import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils import parametrize

from pii_pseudonymizer.quantization import _keep_unfused
from pii_pseudonymizer.quantize_gliner2 import FLOAT_ACTIVATION_PATTERN, Int8SpanExtractor

SCHEME = {
    "linear_weights": "per-tensor symmetric qint8 [-128,127]",
    "linear_activations": "dynamic per-tensor affine quint8 [0,255]",
    "float_activation_pattern": FLOAT_ACTIVATION_PATTERN.pattern,
    "word_embedding_weights": "per-row affine quint8 [0,255], floating zero points, axis 0",
    "fake_quant_dtype": "float32",
}


def fake_weight(value):
    with torch.autocast(value.device.type, enabled=False):
        master = value.float()
        with torch.no_grad():
            scale = (master.abs().amax() / 127.5).clamp_min(torch.finfo(torch.float32).eps)
            result = (master * scale.reciprocal()).round().clamp(-128, 127) * scale
        return result + (master - master.detach())


def fake_activation(value):
    with torch.autocast(value.device.type, enabled=False):
        activation = value.float()
        with torch.no_grad():
            lo, hi = activation.aminmax()
            lo, hi = lo.clamp_max(0), hi.clamp_min(0)
            scale = (hi - lo) / 255
            scale = torch.where(torch.isinf(scale.reciprocal()), 0.1, scale)
            zero = (-lo / scale).round().clamp(0, 255)
            # Match the CPU dynamic kernel's floor for tiny nonzero ranges.
            scale = scale.clamp_min(6.1e-5)
            quantized = (activation * scale.reciprocal()).round().add(zero).clamp(0, 255)
            result = (quantized - zero) * scale
        return (result + (activation - activation.detach())).to(value.dtype)


def fake_embedding(value):
    # Each row is independent, so the forward only needs to quantize looked-up rows.
    with torch.autocast(value.device.type, enabled=False):
        master = value.float()
        with torch.no_grad():
            lo, hi = master.aminmax(dim=-1, keepdim=True)
            scale = (hi - lo) / 255
            scale = torch.where(scale > torch.finfo(torch.float32).eps, scale, 1.0)
            zero = -lo / scale
            quantized = torch.addcmul(zero, master, scale.reciprocal()).round().clamp(0, 255)
            result = (quantized - zero) * scale
        return result + (master - master.detach())


class LinearWeight(nn.Module):
    def forward(self, weight):
        return fake_weight(weight)


def dynamic_linear(module, value):
    return F.linear(fake_activation(value), module.weight, module.bias)


def float_linear(module, value):
    with torch.autocast(value.device.type, enabled=False):
        return F.linear(value.float(), module.weight, module.bias)


def word_embedding(module, indices):
    return fake_embedding(nn.Embedding.forward(module, indices))


class StudentQAT:
    def __init__(self, model):
        self.model = model
        self.embedding = model.encoder.get_input_embeddings()
        self.linears = {
            name: module for name, module in model.named_modules() if type(module) is nn.Linear
        }
        self.float_layers = {
            name for name in self.linears if FLOAT_ACTIVATION_PATTERN.fullmatch(name)
        }
        if type(self.embedding) is not nn.Embedding or not self.linears:
            raise ValueError("Unexpected QAT module inventory")
        if len(self.float_layers) != model.encoder.config.num_hidden_layers:
            raise ValueError("Expected a float-activation projection in each encoder layer")
        for name, module in self.linears.items():
            parametrize.register_parametrization(module, "weight", LinearWeight(), unsafe=True)
            forward = float_linear if name in self.float_layers else dynamic_linear
            module.forward = MethodType(forward, module)
        # Inference fast paths can fuse the query transformer and bypass its
        # Linear.forward calls. Match the int8 loader while QAT is installed.
        projections = set(self.linears.values())
        layers = {
            module
            for module in model.modules()
            if isinstance(module, nn.TransformerEncoderLayer)
            and (module.linear1 in projections or module.linear2 in projections)
        }
        self.transformer_hooks = [
            layer.register_forward_pre_hook(_keep_unfused) for layer in layers
        ]
        self.nested_tensor_settings = {
            module: module.use_nested_tensor
            for module in model.modules()
            if isinstance(module, nn.TransformerEncoder)
            and any(layer in layers for layer in module.layers)
        }
        for module in self.nested_tensor_settings:
            module.use_nested_tensor = False
        self.embedding.forward = MethodType(word_embedding, self.embedding)
        # Use the CPU deployment's unfactorized span path so activation fake quant
        # runs on the same tensors. Parametrization also covers direct weight reads.
        model._compute_span_scores_core = MethodType(
            Int8SpanExtractor._compute_span_scores_core, model
        )

    def strip(self):
        for hook in self.transformer_hooks:
            hook.remove()
        for module, enabled in self.nested_tensor_settings.items():
            module.use_nested_tensor = enabled
        for module in self.linears.values():
            del module.forward
            parametrize.remove_parametrizations(module, "weight", leave_parametrized=False)
        del self.embedding.forward
        del self.model._compute_span_scores_core
