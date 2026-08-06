"""Module xây dựng và truy vấn chỉ mục Dense Vector Embedding cho ICD-10 (Milestone 3.1 & Stage 3)."""

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

_ROOT = Path(__file__).resolve().parents[2]


class ICDDenseIndexer:
    def __init__(
        self,
        model_name: str = "intfloat/multilingual-e5-small",
        device: str | None = None,
    ):
        self.model_name = model_name
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._tokenizer = None
        self._model = None

    def _ensure_model_loaded(self):
        if self._model is None or self._tokenizer is None:
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self._model = AutoModel.from_pretrained(self.model_name)
            self._model.eval()
            self._model.to(self.device)

    def encode_passages(self, passages: list[str], batch_size: int = 128) -> np.ndarray:
        self._ensure_model_loaded()
        all_embeddings = []

        for i in range(0, len(passages), batch_size):
            batch = passages[i : i + batch_size]
            formatted_batch = [f"passage: {p}" if not p.startswith("passage:") else p for p in batch]
            inputs = self._tokenizer(
                formatted_batch,
                padding=True,
                truncation=True,
                max_length=128,
                return_tensors="pt",
            ).to(self.device)

            with torch.no_grad():
                outputs = self._model(**inputs)
                # Mean pooling
                mask = inputs["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
                sum_embeddings = torch.sum(outputs.last_hidden_state * mask, dim=1)
                sum_mask = torch.clamp(mask.sum(dim=1), min=1e-9)
                batch_emb = sum_embeddings / sum_mask
                batch_emb = torch.nn.functional.normalize(batch_emb, p=2, dim=1)
                all_embeddings.append(batch_emb.cpu().numpy().astype(np.float32))

        return np.vstack(all_embeddings)

    def encode_query(self, query: str) -> np.ndarray:
        self._ensure_model_loaded()
        formatted_query = f"query: {query}"
        inputs = self._tokenizer(
            [formatted_query],
            padding=True,
            truncation=True,
            max_length=64,
            return_tensors="pt",
        ).to(self.device)

        with torch.no_grad():
            outputs = self._model(**inputs)
            mask = inputs["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
            sum_embeddings = torch.sum(outputs.last_hidden_state * mask, dim=1)
            sum_mask = torch.clamp(mask.sum(dim=1), min=1e-9)
            emb = sum_embeddings / sum_mask
            emb = torch.nn.functional.normalize(emb, p=2, dim=1)

        return emb.cpu().numpy().astype(np.float32)[0]


def build_icd_dense_index(
    source_jsonl: Path | str,
    output_dir: Path | str,
    model_name: str = "intfloat/multilingual-e5-small",
    force: bool = False,
) -> dict:
    """Xây dựng chỉ mục Dense Vector Embedding cho catalog ICD-10."""
    source_file = Path(source_jsonl).resolve()
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    npy_file = out_dir / "icd10_embeddings.npy"
    ids_file = out_dir / "icd10_embedding_record_ids.json"
    meta_file = out_dir / "icd10_embedding_metadata.json"

    file_bytes = source_file.read_bytes()
    source_hash = hashlib.sha256(file_bytes).hexdigest()

    if not force and npy_file.exists() and ids_file.exists() and meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if meta.get("source_catalog_hash") == source_hash and meta.get("embedding_model") == model_name:
            return meta

    print(f"-> Khởi tạo xây dựng Dense Vector Index với {model_name}...")
    start_t = time.time()

    records = [json.loads(line) for line in source_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    record_ids = [r["record_id"] for r in records]

    passages = []
    for r in records:
        text = f"Mã: {r['code']} | Tên tiếng Việt: {r['name_vi']}"
        if r.get("name_en"):
            text += f" | Tên tiếng Anh: {r['name_en']}"
        if r.get("additional_coding_guidance_vi"):
            text += f" | Hướng dẫn: {r['additional_coding_guidance_vi']}"
        passages.append(text)

    indexer = ICDDenseIndexer(model_name=model_name)
    embeddings = indexer.encode_passages(passages, batch_size=128)

    np.save(npy_file, embeddings)
    ids_file.write_text(json.dumps(record_ids, ensure_ascii=False), encoding="utf-8")

    duration = time.time() - start_t
    metadata_dict = {
        "catalog_id": "ICD-10-VI",
        "source_catalog_hash": source_hash,
        "embedding_model": model_name,
        "embedding_dimension": int(embeddings.shape[1]),
        "record_count": int(embeddings.shape[0]),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "normalization": "l2",
        "schema_version": "v3.1",
        "build_duration_seconds": round(duration, 2),
    }

    meta_file.write_text(json.dumps(metadata_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"   Hoàn tất Dense Vector Indexing ({embeddings.shape[0]} records, {duration:.2f}s)")
    return metadata_dict


_GLOBAL_INDEXER = None
_GLOBAL_EMBEDDINGS = None
_GLOBAL_RECORD_IDS = None
_GLOBAL_INDEX_DIR = None


def retrieve_dense_candidates(
    query: str,
    index_dir: Path | str,
    db_path: Path | str,
    top_k: int = 50,
    indexer: ICDDenseIndexer | None = None,
) -> list[dict]:
    """Truy vấn top K ứng viên bằng NumPy exact cosine similarity với cached memory matrix."""
    global _GLOBAL_INDEXER, _GLOBAL_EMBEDDINGS, _GLOBAL_RECORD_IDS, _GLOBAL_INDEX_DIR

    in_dir = Path(index_dir).resolve()
    db_file = Path(db_path).resolve()

    npy_file = in_dir / "icd10_embeddings.npy"
    ids_file = in_dir / "icd10_embedding_record_ids.json"

    if not npy_file.exists() or not ids_file.exists():
        raise FileNotFoundError(f"Chỉ mục Dense Vector không tồn tại tại {in_dir}")

    if _GLOBAL_EMBEDDINGS is None or _GLOBAL_INDEX_DIR != str(in_dir):
        _GLOBAL_EMBEDDINGS = np.load(npy_file)
        _GLOBAL_RECORD_IDS = json.loads(ids_file.read_text(encoding="utf-8"))
        _GLOBAL_INDEX_DIR = str(in_dir)

    embeddings = _GLOBAL_EMBEDDINGS
    record_ids = _GLOBAL_RECORD_IDS

    if indexer is not None:
        active_indexer = indexer
    else:
        if _GLOBAL_INDEXER is None:
            meta_file = in_dir / "icd10_embedding_metadata.json"
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
            model_name = meta.get("embedding_model", "intfloat/multilingual-e5-small")
            _GLOBAL_INDEXER = ICDDenseIndexer(model_name=model_name)
        active_indexer = _GLOBAL_INDEXER

    query_emb = active_indexer.encode_query(query)

    # Cosine similarity bằng Ma trận Dot Product (vì đã L2-normalized)
    scores = np.dot(embeddings, query_emb)
    top_indices = np.argsort(-scores)[:top_k]

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    results = []
    for idx in top_indices:
        rid = record_ids[idx]
        score = float(scores[idx])
        cursor.execute("SELECT * FROM icd_entries WHERE record_id = ?", (rid,))
        row = cursor.fetchone()
        if row:
            r_dict = dict(row)
            r_dict["dense_score"] = round(score, 4)
            results.append(r_dict)

    conn.close()
    return results
