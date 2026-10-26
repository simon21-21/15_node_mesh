from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from .common import ART, TARGETS, write_json, sha256
from .dataset import Windows
from .model import make_model, corrupt_inputs, objective, observed_state


def seed_all(seed):
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.set_num_threads(2)


@torch.no_grad()
def validate(model, loader, device):
    model.eval(); sums = {k: [0., 0.] for k in TARGETS}
    for x, m, age, y, ym, ends in loader:
        x, m, age, y, ym = [v.to(device) for v in [x, m, age, y, ym]]
        pred = model(x, m, age)['mean']
        for name, channels in TARGETS.items():
            sums[name][0] += ((pred[..., channels] - y[..., channels]).abs() * ym[..., channels]).sum().item()
            sums[name][1] += ym[..., channels].sum().item()
    return float(np.mean([s / n for s, n in sums.values() if n]))


def train(name, kind='active', seed=11, epochs=35, batch=64, device='auto',
          graph=True, quality=True, quantize=True, drop=.15, width=64):
    seed_all(seed)
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if device == 'auto' else device
    if device.startswith('cuda'):
        torch.cuda.set_per_process_memory_fraction(.42)
    settings = dict(width=width)
    if kind != 'gru':
        settings.update(graph=graph, quality=quality, quantize=quantize)
    model = make_model(kind, settings).to(device)
    tr, va = Windows(0), Windows(1)
    train_loader = DataLoader(tr, batch_size=batch, shuffle=True, num_workers=0,
                              generator=torch.Generator().manual_seed(seed))
    valid_loader = DataLoader(va, batch_size=batch * 2, num_workers=0)
    optimizer = torch.optim.AdamW(model.parameters(), lr=4e-4, weight_decay=.001)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs)
    dest = ART / 'models' / name; dest.mkdir(parents=True, exist_ok=True)
    best, best_epoch = float('inf'), 0; history = []; start = time.time()
    for epoch in range(epochs):
        model.train(); losses = []
        for x, m, age, y, ym, ends in train_loader:
            x, m, age, y, ym = [v.to(device) for v in [x, m, age, y, ym]]
            inp, mask, fault = corrupt_inputs(x, m, rate=drop)
            out = model(inp, mask, age)
            loss = objective(out, inp, mask, y, ym, fault, x)
            if not torch.isfinite(loss):
                raise RuntimeError('Non-finite training objective')
            optimizer.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.)
            optimizer.step(); losses.append(loss.item())
        scheduler.step()
        error = validate(model, valid_loader, device)
        row = dict(epoch=epoch + 1, loss=float(np.mean(losses)), validation_mae=error,
                   elapsed_seconds=time.time() - start)
        history.append(row)
        if error < best:
            best, best_epoch = error, epoch + 1
            torch.save(dict(state=model.state_dict(), kind=kind, settings=settings, seed=seed,
                            epoch=best_epoch, validation_mae=best,
                            dataset_sha256=sha256(ART / 'dataset' / 'observations.npz')),
                       dest / 'best.pt')
        write_json(dest / 'history.json', history)
        print(json.dumps(dict(name=name, **row)), flush=True)
        if epoch - best_epoch > 9 and epoch >= 15:
            break
    write_json(dest / 'run.json', dict(name=name, kind=kind, settings=settings, seed=seed,
               epochs=len(history), selected_epoch=best_epoch, validation_mae=best,
               device=device, parameters=sum(p.numel() for p in model.parameters()),
               elapsed_seconds=time.time() - start, torch=torch.__version__,
               train_windows=len(tr), validation_windows=len(va), input_outage_rate=drop,
               dataset_sha256=sha256(ART / 'dataset' / 'observations.npz')))
    return dest


def load_model(path, device='cpu'):
    ckpt = torch.load(Path(path), map_location=device, weights_only=True)
    if ckpt['dataset_sha256'] != sha256(ART / 'dataset' / 'observations.npz'):
        raise RuntimeError('Checkpoint does not match frozen dataset')
    model = make_model(ckpt['kind'], ckpt['settings']).to(device)
    model.load_state_dict(ckpt['state']); model.eval()
    return model
