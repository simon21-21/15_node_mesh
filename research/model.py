from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F


def observed_state(x, mask):
    """Only revealed observations determine last values and observation age."""
    b, length, n, c = x.shape
    clock = torch.arange(length, device=x.device).view(1, length, 1, 1)
    idx = torch.where(mask > 0, clock, -60).cummax(dim=1).values
    age = ((clock - idx).clamp(0, 60) / 60.).float()
    last_idx = idx[:, -1].clamp_min(0).unsqueeze(1)
    last = x.gather(1, last_idx).squeeze(1)
    last = torch.where(idx[:, -1] >= 0, last, 0.)
    return last, age


class VectorQuantizer(nn.Module):
    def __init__(self, width, codes=32):
        super().__init__()
        self.codebook = nn.Embedding(codes, width)
        nn.init.normal_(self.codebook.weight, std=.15)

    def forward(self, x):
        d = (x.square().sum(-1, keepdim=True) + self.codebook.weight.square().sum(-1)
             - 2 * x @ self.codebook.weight.T)
        indices = d.argmin(-1)
        quantized = self.codebook(indices)
        loss = F.mse_loss(quantized, x.detach()) + .25 * F.mse_loss(x, quantized.detach())
        return x + (quantized - x).detach(), indices, loss


class ActiveGraph(nn.Module):
    """Query temporal encoding + statistical graph + probabilistic task/quality heads.

    This is a project-specific model inspired by the reviewed ideas, not an
    implementation or claimed reproduction of QuITE or any other named paper.
    """
    def __init__(self, width=64, graph=True, quality=True, quantize=True):
        super().__init__()
        self.settings = dict(width=width, graph=graph, quality=quality, quantize=quantize)
        self.use_graph, self.use_quality, self.use_vq = graph, quality, quantize
        self.encoder = nn.Sequential(nn.Linear(60, width), nn.GELU(), nn.Linear(width, width))
        self.node_embedding = nn.Embedding(15, width)
        self.modality_encoders = nn.ModuleList([nn.Linear(3 * k, width) for k in [13, 1, 3, 2, 1]])
        self.modality_slices = [(0, 13), (13, 14), (14, 17), (17, 19), (19, 20)]
        self.gates = nn.Linear(width, 1)
        self.quality = nn.Sequential(nn.Linear(60, width), nn.GELU(), nn.Linear(width, 20))
        self.queries = nn.Parameter(torch.randn(4, width) * .02)
        self.temporal = nn.MultiheadAttention(width, 4, dropout=.05, batch_first=True)
        self.graph = nn.MultiheadAttention(width, 4, dropout=.05, batch_first=True)
        self.norm = nn.LayerNorm(width)
        self.post = nn.Sequential(nn.Linear(width, width * 4), nn.GELU(),
                                  nn.Dropout(.05), nn.Linear(width * 4, width))
        self.vq = VectorQuantizer(width)
        self.head = nn.Sequential(nn.Linear(width + 40, width * 2), nn.GELU(), nn.Linear(width * 2, 40))
        self.reconstruction = nn.Linear(width, 20)
        nn.init.zeros_(self.head[-1].weight); nn.init.zeros_(self.head[-1].bias)

    def forward(self, x, mask, age=None):
        x = x * mask
        last, age = observed_state(x, mask)
        inp = torch.cat([x.clamp(-15, 15), mask, age], -1)
        fault_logits = self.quality(inp)
        reliability = 1 - torch.sigmoid(fault_logits) if self.use_quality else torch.ones_like(x)
        parts = []
        for encoder, (a, b) in zip(self.modality_encoders, self.modality_slices):
            parts.append(encoder(torch.cat([x[..., a:b].clamp(-15, 15) * reliability[..., a:b],
                                             mask[..., a:b], age[..., a:b]], -1)))
        modalities = torch.stack(parts, -2)
        present = torch.stack([mask[..., a:b].any(-1) for a, b in self.modality_slices], -1)
        scores = self.gates(modalities).squeeze(-1).masked_fill(~present, -1e4)
        gates = scores.softmax(-1) * present.float()
        token = self.encoder(inp) + (modalities * gates.unsqueeze(-1)).sum(-2)
        b, length, n, width = token.shape
        tau = torch.arange(length, device=x.device).float() / max(1, length - 1)
        freq = torch.exp(torch.arange(0, width, 2, device=x.device).float() * (-9.21 / width))
        pos = torch.zeros(length, width, device=x.device)
        pos[:, 0::2] = torch.sin(tau[:, None] * 60 * freq)
        pos[:, 1::2] = torch.cos(tau[:, None] * 60 * freq)
        token = token + pos[None, :, None] + self.node_embedding.weight[None, None]
        seq = token.permute(0, 2, 1, 3).reshape(b * n, length, width)
        missing = ~mask.any(-1).permute(0, 2, 1).reshape(b * n, length)
        all_missing = missing.all(-1)
        missing = missing.clone(); missing[all_missing, 0] = False
        query = self.queries.unsqueeze(0).expand(b * n, -1, -1)
        latent, _ = self.temporal(query, seq, seq, key_padding_mask=missing, need_weights=False)
        latent = latent.mean(1).reshape(b, n, width)
        available = mask.any(1).any(-1)
        if self.use_graph:
            padding = ~available
            padding = padding.clone(); padding[padding.all(-1), 0] = False
            message, _ = self.graph(latent, latent, latent, key_padding_mask=padding, need_weights=False)
            latent = self.norm(latent + message)
        latent = self.norm(latent + self.post(latent))
        quantized, codes, vqloss = self.vq(latent)
        representation = (latent + quantized) / 2 if self.use_vq else latent
        raw = self.head(torch.cat([representation, last.clamp(-15, 15), age[:, -1]], -1))
        delta, logscale = raw.chunk(2, -1)
        mean = last + delta
        scale = F.softplus(logscale.clamp(-6, 5)) + .01
        return dict(mean=mean, scale=scale, fault_logits=fault_logits,
                    reconstruction=self.reconstruction(representation), latent=latent,
                    codes=codes, vqloss=vqloss, modality_gates=gates)


class TemporalBaseline(nn.Module):
    """Per-node GRU without cross-node fusion, with the same last-value skip."""
    def __init__(self, width=64):
        super().__init__()
        self.settings = dict(width=width)
        self.gru = nn.GRU(60, width, batch_first=True)
        self.head = nn.Linear(width, 40)
        nn.init.zeros_(self.head.weight); nn.init.zeros_(self.head.bias)

    def forward(self, x, mask, age=None):
        last, age = observed_state(x, mask)
        inp = torch.cat([(x * mask).clamp(-15, 15), mask, age], -1)
        b, t, n, c = inp.shape
        z, _ = self.gru(inp.permute(0, 2, 1, 3).reshape(b * n, t, c))
        raw = self.head(z[:, -1]).reshape(b, n, 40)
        delta, logscale = raw.chunk(2, -1)
        return dict(mean=last + delta, scale=F.softplus(logscale) + .01,
                    fault_logits=torch.zeros_like(x), latent=z[:, -1].reshape(b, n, -1),
                    vqloss=raw.sum() * 0, reconstruction=last)


def make_model(kind='active', settings=None):
    return TemporalBaseline(**(settings or {})) if kind == 'gru' else ActiveGraph(**(settings or {}))


def corrupt_inputs(x, m, rate=.15, generator=None):
    """Structured outages and synthetic faults; original targets remain independent."""
    keep = (torch.rand((len(x), 1, 15, 1), device=x.device) > rate).float()
    keep = keep * (torch.rand(x.shape, device=x.device) > rate).float()
    reveal = m * keep
    changed = x.clone()
    fault = (torch.rand(x.shape, device=x.device) < .015) & (reveal > 0)
    changed += fault * (torch.randn_like(x) * 5)
    # No artificial continuous values for the binary water modality.
    changed[..., 19] = x[..., 19]; fault[..., 19] = False
    return changed * reveal, reveal, fault.float()


def objective(out, x, m, target, target_mask, fault, original):
    # Student-t(3) negative log likelihood (constant omitted), continuous channels.
    residual = (out['mean'][..., :19] - target[..., :19]) / out['scale'][..., :19]
    nll = torch.log(out['scale'][..., :19]) + 2 * torch.log1p(residual.square() / 3)
    valid = target_mask[..., :19]
    loss = (nll * valid).sum() / valid.sum().clamp_min(1)
    loss += .15 * (F.smooth_l1_loss(out['mean'], target, reduction='none') * target_mask).sum() / target_mask.sum().clamp_min(1)
    q = F.binary_cross_entropy_with_logits(out['fault_logits'], fault, reduction='none',
                                           pos_weight=torch.tensor(15., device=x.device))
    loss += .1 * (q * m).sum() / m.sum().clamp_min(1)
    original_last, _ = observed_state(original, m)
    loss += .03 * F.smooth_l1_loss(out['reconstruction'], original_last)
    loss += .01 * out['vqloss']
    return loss
