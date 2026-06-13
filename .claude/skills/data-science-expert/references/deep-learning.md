# Deep Learning Patterns — PyTorch, Training, Architectures & Fine-tuning

## 1. Pre-training checklist

Before starting any training run:

- [ ] Data normalized correctly for the architecture (BatchNorm, LayerNorm, etc.)
- [ ] All seeds fixed (torch, numpy, random, CUDA)
- [ ] Gradient clipping configured
- [ ] Learning rate scheduler defined
- [ ] Early stopping with sensible patience
- [ ] Metrics logged per epoch (train and val separately)
- [ ] Best model checkpoint saved by val_loss or target metric

---

## 2. Seed setup

```python
import torch
import numpy as np
import random

def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
```

Call `set_seed()` before dataset creation, model initialization, and DataLoader.

---

## 3. Standard PyTorch training loop

```python
import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from pathlib import Path

def train_epoch(
    model: nn.Module,
    loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    criterion: nn.Module,
    device: torch.device,
    grad_clip: float = 1.0,
) -> float:
    model.train()
    total_loss = 0.0
    for batch in loader:
        optimizer.zero_grad()
        loss = criterion(model(batch["x"].to(device)), batch["y"].to(device))
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
        optimizer.step()
        total_loss += loss.item()
    return total_loss / len(loader)


def eval_epoch(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
) -> float:
    model.eval()
    total_loss = 0.0
    with torch.no_grad():
        for batch in loader:
            loss = criterion(model(batch["x"].to(device)), batch["y"].to(device))
            total_loss += loss.item()
    return total_loss / len(loader)


def train(
    model: nn.Module,
    train_loader: DataLoader,
    val_loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    scheduler,
    criterion: nn.Module,
    device: torch.device,
    epochs: int,
    patience: int = 10,
    checkpoint_path: Path = Path("best_model.pt"),
) -> dict:
    best_val_loss = float("inf")
    patience_counter = 0
    history: dict[str, list] = {"train_loss": [], "val_loss": []}

    for epoch in range(epochs):
        train_loss = train_epoch(model, train_loader, optimizer, criterion, device)
        val_loss = eval_epoch(model, val_loader, criterion, device)
        scheduler.step()

        history["train_loss"].append(train_loss)
        history["val_loss"].append(val_loss)

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            patience_counter = 0
            torch.save(model.state_dict(), checkpoint_path)
        else:
            patience_counter += 1
            if patience_counter >= patience:
                print(f"Early stopping at epoch {epoch + 1}")
                break

        print(f"Epoch {epoch + 1}/{epochs} — train: {train_loss:.4f} val: {val_loss:.4f}")

    model.load_state_dict(torch.load(checkpoint_path))
    return history
```

---

## 4. Learning rate scheduling

```python
from torch.optim.lr_scheduler import OneCycleLR, CosineAnnealingLR, ReduceLROnPlateau

# OneCycleLR — recommended for most cases (includes warmup)
scheduler = OneCycleLR(
    optimizer,
    max_lr=1e-3,
    steps_per_epoch=len(train_loader),
    epochs=num_epochs,
    pct_start=0.1,  # 10% warmup
)

# CosineAnnealingLR — good for long training runs
scheduler = CosineAnnealingLR(optimizer, T_max=num_epochs, eta_min=1e-6)

# ReduceLROnPlateau — reactive, use when loss is unpredictable
scheduler = ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=5)
```

---

## 5. Training debugging — symptoms and fixes

| Symptom | Likely cause | Action |
|---------|-------------|--------|
| Loss doesn't decrease from epoch 1 | LR too high, bug in forward pass | Lower LR 10x, check tensor shapes |
| Train loss drops, val diverges | Overfitting | More dropout, weight decay, more data, augmentation |
| Loss is NaN | Gradient explosion, LR too high | Gradient clipping, lower LR, check for log(0) |
| Loss oscillates without converging | LR too high | LR finder, use scheduler |
| Train and val both high/flat | Underfitting | Larger model, less regularization, more epochs |
| Validation plateaus quickly | Learning rate too low or too high | LR range test |
| GPU memory OOM | Batch too large, model too large | Gradient accumulation, mixed precision |

### LR range test (quick sanity check)

```python
# Increase LR exponentially for one epoch and find where loss starts rising
lrs = np.logspace(-6, 0, 100)
losses = []
for lr in lrs:
    for pg in optimizer.param_groups:
        pg["lr"] = lr
    loss = train_one_step(model, batch, optimizer, criterion)
    losses.append(loss)
# Plot losses vs lrs — pick LR just before minimum
```

---

## 6. Mixed precision training

```python
from torch.cuda.amp import autocast, GradScaler

scaler = GradScaler()

def train_epoch_amp(model, loader, optimizer, criterion, device):
    model.train()
    total_loss = 0.0
    for batch in loader:
        optimizer.zero_grad()
        with autocast():
            loss = criterion(model(batch["x"].to(device)), batch["y"].to(device))
        scaler.scale(loss).backward()
        scaler.unscale_(optimizer)
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(optimizer)
        scaler.update()
        total_loss += loss.item()
    return total_loss / len(loader)
```

Use when GPU memory is the bottleneck. Typically 2x speedup with minimal accuracy loss.

---

## 7. Architecture reference

| Domain | Base architecture | Library |
|--------|-----------------|---------|
| Tabular | MLP, TabNet, FT-Transformer | PyTorch, pytorch-tabnet |
| Vision | ResNet, EfficientNet, ViT | torchvision, timm |
| Text / NLP | BERT, RoBERTa, LLaMA (fine-tuning) | HuggingFace Transformers |
| Time series | Temporal Fusion Transformer, PatchTST | pytorch-forecasting |
| Graphs | GCN, GAT, GraphSAGE | PyTorch Geometric |
| Generative | VAE, Diffusion Models | PyTorch + diffusers |
| Audio | Wav2Vec2, Whisper | HuggingFace |

### Loading pretrained models with timm (vision)

```python
import timm

model = timm.create_model(
    "efficientnet_b0",
    pretrained=True,
    num_classes=num_classes,
    drop_rate=0.3,
)
# Freeze backbone, train head first
for name, param in model.named_parameters():
    if "classifier" not in name:
        param.requires_grad = False
```

---

## 8. HuggingFace fine-tuning

```python
from transformers import (
    AutoTokenizer,
    AutoModelForSequenceClassification,
    TrainingArguments,
    Trainer,
    EarlyStoppingCallback,
)
import evaluate

tokenizer = AutoTokenizer.from_pretrained("bert-base-uncased")
model = AutoModelForSequenceClassification.from_pretrained(
    "bert-base-uncased", num_labels=num_labels
)

metric = evaluate.load("f1")

def compute_metrics(eval_pred):
    logits, labels = eval_pred
    predictions = np.argmax(logits, axis=-1)
    return metric.compute(predictions=predictions, references=labels, average="weighted")

args = TrainingArguments(
    output_dir="./results",
    num_train_epochs=3,
    per_device_train_batch_size=16,
    per_device_eval_batch_size=32,
    warmup_ratio=0.1,
    learning_rate=2e-5,
    weight_decay=0.01,
    eval_strategy="epoch",
    save_strategy="epoch",
    load_best_model_at_end=True,
    metric_for_best_model="f1",
    fp16=torch.cuda.is_available(),
    report_to="wandb",
)

trainer = Trainer(
    model=model,
    args=args,
    train_dataset=train_dataset,
    eval_dataset=val_dataset,
    compute_metrics=compute_metrics,
    callbacks=[EarlyStoppingCallback(early_stopping_patience=3)],
)
trainer.train()
```

### PEFT / LoRA for large models

```python
from peft import LoraConfig, get_peft_model, TaskType

lora_config = LoraConfig(
    task_type=TaskType.SEQ_CLS,
    r=16,
    lora_alpha=32,
    lora_dropout=0.1,
    target_modules=["query", "value"],
)
model = get_peft_model(model, lora_config)
model.print_trainable_parameters()
# Typically <1% of parameters trainable
```

---

## 9. Inference and model export

```python
# Export to ONNX for deployment
torch.onnx.export(
    model,
    dummy_input,
    "model.onnx",
    export_params=True,
    opset_version=17,
    input_names=["input"],
    output_names=["output"],
    dynamic_axes={"input": {0: "batch_size"}, "output": {0: "batch_size"}},
)

# TorchScript for production
scripted = torch.jit.script(model)
scripted.save("model_scripted.pt")
```
