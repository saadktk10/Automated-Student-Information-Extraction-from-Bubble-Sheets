"""TrOCR (`microsoft/trocr-base-handwritten`) from the local copy in `models/`, on CPU.

It reads one line of handwriting. It cannot be limited to a set of characters, and it can invent
text in empty space, so crops are trimmed to the ink before it sees them (`recognise.prepare`).
"""

from __future__ import annotations

import numpy as np

from bubblesheet.config import REPO_ROOT, OcrCfg
from bubblesheet.ocr.base import Word


class TrOcrEngine:
    name = "trocr"

    def __init__(self, cfg: OcrCfg) -> None:
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        source = REPO_ROOT / cfg.trocr_model
        if not source.is_dir():
            raise RuntimeError(f"The TrOCR model is missing ({cfg.trocr_model}). Run `make models` first.")
        self._torch = torch
        self.processor = TrOCRProcessor.from_pretrained(str(source))
        self.model = VisionEncoderDecoderModel.from_pretrained(str(source)).eval()
        self.max_new_tokens = cfg.max_new_tokens

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]:
        """Text and the mean probability of its tokens (a rough score, not comparable with others)."""
        from PIL import Image

        image = Image.fromarray(crop).convert("RGB")
        pixels = self.processor(images=image, return_tensors="pt").pixel_values
        with self._torch.no_grad():
            out = self.model.generate(
                pixels, max_new_tokens=self.max_new_tokens, output_scores=True, return_dict_in_generate=True
            )
        text = self.processor.batch_decode(out.sequences, skip_special_tokens=True)[0].strip()
        probs = [self._torch.softmax(s, dim=-1).max().item() for s in out.scores]
        return text, float(np.mean(probs)) if probs else 0.0

    def read_page(self, image: np.ndarray) -> list[Word]:
        raise NotImplementedError("TrOCR reads single lines only.")
