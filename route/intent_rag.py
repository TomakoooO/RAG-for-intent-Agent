import os
import json
import hashlib
import re
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer
from pathlib import Path
from logger import get_logger

logger = get_logger("intent_rag")

class IntentRAG:
    def __init__(self, model_name="BAAI/bge-small-zh-v1.5", data_dir="data"):
        self.data_dir = Path(data_dir)
        self.corpus_path = self.data_dir / "intent_corpus.json"
        self.index_path = self.data_dir / "intent_index.faiss"
        self.meta_path = self.data_dir / "intent_index_meta.json"
        self.model_name = model_name
        self.model = None
        self.index = None
        self.corpus = []

    @staticmethod
    def normalize_text(text: str) -> str:
        normalized = (text or "").strip().lower()
        normalized = re.sub(r"[vt]\d{5,}", "<user_id>", normalized)
        normalized = re.sub(r"[a-z]\d{5,}", "<id>", normalized)
        normalized = re.sub(r"\d+(?:\.\d+)?%", "<percent>", normalized)
        normalized = re.sub(r"\d+(?:\.\d+)?", "<num>", normalized)
        normalized = re.sub(r"\s+", " ", normalized)
        return normalized.strip()

    def _corpus_signature(self) -> str:
        payload = [
            {
                "intent": item["intent"],
                "normalized_query": item.get("normalized_query") or self.normalize_text(item["query"]),
            }
            for item in self.corpus
        ]
        return hashlib.md5(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        
    def _lazy_init_model(self):
        if self.model is None:
            logger.info(f"Loading SentenceTransformer model: {self.model_name}")
            self.model = SentenceTransformer(self.model_name)
            
    def build_or_load_index(self):
        if not self.corpus_path.exists():
            logger.warning(f"Corpus file not found: {self.corpus_path}")
            return
            
        with open(self.corpus_path, "r", encoding="utf-8") as f:
            self.corpus = json.load(f)

        signature = self._corpus_signature()
        cached_signature = None
        if self.meta_path.exists():
            try:
                cached_signature = json.loads(self.meta_path.read_text(encoding="utf-8")).get("signature")
            except Exception:
                cached_signature = None

        if self.index_path.exists() and cached_signature == signature:
            logger.info(f"Loading FAISS index from {self.index_path}")
            self.index = faiss.read_index(str(self.index_path))
        else:
            logger.info("Building FAISS index...")
            self._lazy_init_model()
            queries = [
                item.get("normalized_query") or self.normalize_text(item["query"])
                for item in self.corpus
            ]
            embeddings = self.model.encode(queries, normalize_embeddings=True)
            dimension = embeddings.shape[1]
            self.index = faiss.IndexFlatIP(dimension) # Inner Product for cosine similarity (normalized)
            self.index.add(np.array(embeddings).astype("float32"))
            faiss.write_index(self.index, str(self.index_path))
            self.meta_path.write_text(
                json.dumps({"signature": signature}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.info(f"FAISS index built and saved to {self.index_path}")
            
    def retrieve_intent(self, question: str, top_k: int = 3):
        if self.index is None or not self.corpus:
            logger.warning("Index or corpus is not loaded. Cannot retrieve.")
            return []
            
        self._lazy_init_model()
        normalized_question = self.normalize_text(question)
        q_embedding = self.model.encode([normalized_question], normalize_embeddings=True)
        scores, indices = self.index.search(np.array(q_embedding).astype("float32"), top_k)
        
        results = []
        for i, idx in enumerate(indices[0]):
            if idx < len(self.corpus):
                results.append({
                    "query": self.corpus[idx]["query"],
                    "normalized_query": self.corpus[idx].get("normalized_query") or self.normalize_text(self.corpus[idx]["query"]),
                    "intent": self.corpus[idx]["intent"],
                    "score": float(scores[0][i])
                })
        return results

# Singleton instance
_intent_rag = None

def get_intent_rag():
    global _intent_rag
    if _intent_rag is None:
        data_dir = Path(__file__).parent.parent / "data"
        _intent_rag = IntentRAG(data_dir=data_dir)
        _intent_rag.build_or_load_index()
    return _intent_rag
