"""EasyOCR, on CPU, loaded once with downloads switched off (models come from `make models`)."""

from __future__ import annotations

import numpy as np

from bubblesheet.config import OcrCfg
from bubblesheet.ocr.base import Word


class EasyOcrEngine:
    name = "easyocr"

    def __init__(self, cfg: OcrCfg) -> None:
        import easyocr

        self.charset = cfg.charset
        self.reader = easyocr.Reader(
            cfg.easyocr_languages,
            gpu=cfg.device == "auto",
            model_storage_directory=cfg.easyocr_model_dir,
            download_enabled=False,
            verbose=False,
        )

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]:
        """The whole crop read as one line (no text detection), with EasyOCR's confidence."""
        h, w = crop.shape[:2]
        results = self.reader.recognize(
            crop, horizontal_list=[[0, w, 0, h]], free_list=[], allowlist=self.charset.get(hint), detail=1
        )
        if not results:
            return "", 0.0
        _, text, conf = results[0]
        return text.strip(), float(conf)

    def read_page(self, image: np.ndarray) -> list[Word]:
        out = []
        for box, text, conf in self.reader.readtext(image, detail=1):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            out.append(Word(text, float(conf), (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))))
        return out
