"""What texts mean, as vectors: EmbeddingGemma-300m (ONNX, quantized, CPU).

Used to find the memories that have to do with what you say, to pick the tools for an order and to search documents.
Vectors are unit length (cosine similarity = dot product) and cached on disk by text, so the same text is embedded once.
The model is downloaded on first use to models/embeddinggemma/ (about 315 MB).
"""
from __future__ import annotations

import hashlib
import logging
import threading

import numpy as np

from .config import model_dir
from .store import DATA_DIR

LOG = logging.getLogger("echo")
REPO = "onnx-community/embeddinggemma-300m-ONNX"
REVISION = "5090578d9565bb06545b4552f76e6bc2c93e4a66"
FILES = ["onnx/model_quantized.onnx", "onnx/model_quantized.onnx_data", "tokenizer.json"]
MODEL_DIR = model_dir("embeddinggemma", "Texto/EmbeddingGemma 300M")
CACHE_FILE = DATA_DIR / "vectors.npz"
MAX_TOKENS = 256

# EmbeddingGemma expects a task prefix: what is searched for vs. what is searched in; or two texts compared as equals
PROMPTS = {
    "query": "task: search result | query: ",
    "document": "title: none | text: ",
    "similar": "task: sentence similarity | query: ",
}


class Meaning:
    def __init__(self):
        self._session = None
        self._tok = None
        self._lock = threading.Lock()         # one inference at a time (it uses all cores anyway)
        self._cache: dict[str, np.ndarray] = {}
        self._dirty = 0
        self._load_cache()

    # ---------- model ----------
    def ready(self) -> bool:
        return all((MODEL_DIR / f).exists() for f in FILES)

    def download(self):
        from huggingface_hub import hf_hub_download
        for f in FILES:
            hf_hub_download(REPO, f, revision=REVISION, local_dir=MODEL_DIR)

    def _open(self):
        if self._session is not None:
            return
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if not self.ready():
            LOG.info("meaning: downloading EmbeddingGemma…")
            self.download()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self._session = ort.InferenceSession(str(MODEL_DIR / FILES[0]), opts, providers=["CPUExecutionProvider"])
        self._tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self._tok.enable_truncation(MAX_TOKENS)
        LOG.info("meaning: EmbeddingGemma ready")

    # ---------- vectors ----------
    @staticmethod
    def _key(kind: str, text: str) -> str:
        return hashlib.sha1(f"{kind}\x00{text}".encode("utf-8")).hexdigest()[:20]

    def embed(self, texts: list[str], kind: str = "document") -> np.ndarray:
        """Unit vectors (len(texts) x 768), from the cache when known."""
        out: list[np.ndarray | None] = []
        todo: list[tuple[int, str]] = []
        for i, t in enumerate(texts):
            v = self._cache.get(self._key(kind, t))
            out.append(v)
            if v is None:
                todo.append((i, t))
        if todo:
            with self._lock:
                self._open()
                for start in range(0, len(todo), 16):
                    batch = todo[start:start + 16]
                    vecs = self._run([PROMPTS[kind] + t for _, t in batch])
                    for (i, t), v in zip(batch, vecs):
                        out[i] = v
                        self._cache[self._key(kind, t)] = v
                self._dirty += len(todo)
            if self._dirty >= 16:
                self.save_cache()
        return np.stack(out) if out else np.zeros((0, 768), np.float32)

    def _run(self, texts: list[str]) -> np.ndarray:
        enc = self._tok.encode_batch(texts)
        n = max(len(e.ids) for e in enc)
        ids = np.zeros((len(enc), n), np.int64)
        mask = np.zeros((len(enc), n), np.int64)
        for r, e in enumerate(enc):
            ids[r, :len(e.ids)] = e.ids
            mask[r, :len(e.ids)] = 1
        v = self._session.run(["sentence_embedding"], {"input_ids": ids, "attention_mask": mask})[0].astype(np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    def similarity(self, query: str, texts: list[str], kind: str = "document") -> np.ndarray:
        """Cosine similarity of one query to each text."""
        if not texts:
            return np.zeros(0, np.float32)
        q = self.embed([query], "query" if kind == "document" else kind)[0]
        return self.embed(texts, kind) @ q

    # ---------- cache on disk ----------
    def _load_cache(self):
        try:
            with np.load(CACHE_FILE) as z:
                self._cache = {k: z[k] for k in z.files}
        except (OSError, ValueError):
            self._cache = {}

    def save_cache(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CACHE_FILE.with_suffix(".tmp.npz")
            np.savez(tmp, **self._cache)
            tmp.replace(CACHE_FILE)
            self._dirty = 0
        except OSError as e:
            LOG.warning("meaning: cache not saved: %s", e)


def zscores(values: np.ndarray) -> np.ndarray:
    """How much each similarity stands out from the rest (models score on their own scales)."""
    if len(values) < 2:
        return np.zeros_like(values)
    sd = float(values.std())
    return (values - values.mean()) / sd if sd > 1e-6 else np.zeros_like(values)
