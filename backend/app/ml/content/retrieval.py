"""Content retrieval engine implementing TF-IDF, dense Sentence Embeddings, and Hybrid ranking.

Retrieval Formulations:
1. TF-IDF Cosine:
   sim_tfidf(q, c) = (v_q . v_c) / (||v_q|| * ||v_c||)
2. Dense Embedding Cosine:
   sim_emb(q, c) = (e_q . e_c) / (||e_q|| * ||e_c||)
3. Min-Max Normalised Hybrid Score:
   norm(s) = (s - min(s)) / (max(s) - min(s) + 1e-8)
   score_hybrid = alpha * norm(sim_tfidf) + (1 - alpha) * norm(sim_emb)
"""

from typing import List, Dict, Any, Optional, Tuple, Callable
import json
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from app.config import settings
from app.logging_config import logger

# Lazy model loader for SentenceTransformer to allow fast startup and offline fallback
_sentence_transformer_model = None


def get_embedding_model():
    global _sentence_transformer_model
    if _sentence_transformer_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            cache_dir = str(settings.get_model_cache_path())
            logger.info(f"Loading SentenceTransformer model: {settings.EMBEDDING_MODEL_NAME}")
            try:
                _sentence_transformer_model = SentenceTransformer(
                    settings.EMBEDDING_MODEL_NAME,
                    device=settings.EMBEDDING_DEVICE,
                    cache_folder=cache_dir,
                    local_files_only=True,
                )
            except Exception:
                _sentence_transformer_model = SentenceTransformer(
                    settings.EMBEDDING_MODEL_NAME,
                    device=settings.EMBEDDING_DEVICE,
                    cache_folder=cache_dir,
                )
        except Exception as e:
            logger.warning(f"Could not load SentenceTransformer model ({e}). Dense retrieval fallback will be used.")
            _sentence_transformer_model = None
    return _sentence_transformer_model


def _parse_embedding(emb: Any, dim: int = 384) -> List[float]:
    if isinstance(emb, str) and emb:
        try:
            parsed = json.loads(emb)
            if isinstance(parsed, list) and len(parsed) > 0:
                return parsed
        except Exception:
            pass
    elif isinstance(emb, list) and len(emb) > 0:
        return emb
    return [0.0] * dim


class RetrievalEngine:
    def __init__(self):
        self.vectorizers: Dict[str, TfidfVectorizer] = {}
        self.course_cache: Dict[str, Dict[str, Any]] = {}

    def invalidate_course(self, course_id: str) -> None:
        """Clear cached sparse and dense matrices for a course after document changes."""
        self.vectorizers.pop(course_id, None)
        self.course_cache.pop(course_id, None)

    def fit_tfidf(self, course_id: str, texts: List[str]) -> Optional[TfidfVectorizer]:
        """Fit a course-scoped TF-IDF vectorizer."""
        if not texts:
            self.invalidate_course(course_id)
            return None
        vec = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            stop_words="english",
            max_df=1.0,
            min_df=1,
            sublinear_tf=True,
        )
        tfidf_matrix = vec.fit_transform(texts)
        self.vectorizers[course_id] = vec
        # Clear stale matrix cache so it rebuilds cleanly on next search
        self.course_cache.pop(course_id, None)
        self._last_fit_matrix = tfidf_matrix
        return vec

    def encode_embeddings(
        self,
        texts: List[str],
        batch_size: int = 64,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> List[List[float]]:
        """Encode texts in batches into dense unit-normalized embedding vectors."""
        if not texts:
            return []
        model = get_embedding_model()
        if model is None:
            return [[0.0] * 384 for _ in texts]

        total = len(texts)
        all_embeddings: List[List[float]] = []
        for start in range(0, total, batch_size):
            batch = texts[start:start + batch_size]
            emb_batch = model.encode(
                batch,
                batch_size=min(batch_size, len(batch)),
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            all_embeddings.extend(emb.tolist() for emb in emb_batch)
            if on_progress:
                on_progress(min(start + len(batch), total), total)
        return all_embeddings

    def encode_query(self, query: str) -> Optional[List[float]]:
        """Encode single query string into unit vector."""
        model = get_embedding_model()
        if model is None:
            return None
        emb = model.encode([query], normalize_embeddings=True, show_progress_bar=False)
        return emb[0].tolist()

    def _get_or_build_matrices(
        self,
        course_id: str,
        chunks: List[Dict[str, Any]],
        need_tfidf: bool,
        need_dense: bool,
    ) -> Tuple[Optional[TfidfVectorizer], Any, Optional[np.ndarray]]:
        """Cache course-level TF-IDF matrix and parsed dense numpy matrix to avoid O(N) JSON parsing per search."""
        chunk_ids = tuple(c.get("id", idx) for idx, c in enumerate(chunks))
        cached = self.course_cache.get(course_id)

        if cached and cached.get("chunk_ids") == chunk_ids:
            vec = self.vectorizers.get(course_id)
            tfidf_matrix = cached.get("tfidf_matrix")
            dense_matrix = cached.get("dense_matrix")
        else:
            vec = self.vectorizers.get(course_id)
            tfidf_matrix = None
            dense_matrix = None
            cached = {"chunk_ids": chunk_ids}
            self.course_cache[course_id] = cached

        if need_tfidf:
            chunk_texts = [c["text_content"] for c in chunks]
            if vec is None:
                vec = self.fit_tfidf(course_id, chunk_texts)
                self.course_cache[course_id] = cached
            if tfidf_matrix is None and vec is not None:
                tfidf_matrix = vec.transform(chunk_texts)
                cached["tfidf_matrix"] = tfidf_matrix

        if need_dense and dense_matrix is None:
            dense_matrix = np.asarray(
                [_parse_embedding(c.get("embedding_vector")) for c in chunks],
                dtype=np.float32,
            )
            cached["dense_matrix"] = dense_matrix

        return vec, tfidf_matrix, dense_matrix

    def search_hybrid(
        self,
        course_id: str,
        query: str,
        chunks: List[Dict[str, Any]],
        alpha: float = settings.HYBRID_ALPHA,
        top_k: int = settings.TOP_K_RETRIEVAL,
        mode: str = "hybrid",
        diversify: bool = False,
    ) -> List[Tuple[Dict[str, Any], float]]:
        """
        Execute query retrieval against candidate course chunks.
        Modes: 'tfidf', 'embedding', 'hybrid'
        Returns list of (chunk_dict, score) sorted descending by score.
        """
        if not chunks:
            return []

        n_chunks = len(chunks)
        dense_model_ready = get_embedding_model() is not None
        need_dense = mode in ("embedding", "hybrid") and dense_model_ready
        need_tfidf = mode in ("tfidf", "hybrid") or (mode == "embedding" and not dense_model_ready)

        vec, tfidf_matrix, dense_matrix = self._get_or_build_matrices(
            course_id=course_id,
            chunks=chunks,
            need_tfidf=need_tfidf,
            need_dense=need_dense,
        )

        # 1. TF-IDF Cosine Scores
        tfidf_scores = np.zeros(n_chunks, dtype=np.float64)
        if need_tfidf and vec is not None and tfidf_matrix is not None:
            try:
                q_vec = vec.transform([query])
                sims = cosine_similarity(q_vec, tfidf_matrix)[0]
                tfidf_scores = np.nan_to_num(sims, nan=0.0)
            except Exception as e:
                logger.error(f"TF-IDF scoring failed: {e}")

        # 2. Dense Semantic Cosine Scores
        dense_scores = np.zeros(n_chunks, dtype=np.float64)
        has_dense = False
        if need_dense and dense_matrix is not None:
            q_emb = self.encode_query(query)
            if q_emb is not None and dense_matrix.shape[0] == n_chunks and dense_matrix.shape[1] > 0:
                has_dense = True
                q_vec = np.asarray(q_emb, dtype=np.float32).reshape(1, -1)
                # Check if vectors are non-zero; handle mixed zero-fallback vectors safely
                norms = np.linalg.norm(dense_matrix, axis=1, keepdims=True)
                q_norm = np.linalg.norm(q_vec)
                if q_norm > 1e-9:
                    safe_norms = np.where(norms > 1e-9, norms, 1.0)
                    normalized_c = dense_matrix / safe_norms
                    sims = (normalized_c @ (q_vec / q_norm).T).ravel()
                    sims = np.where(norms.ravel() > 1e-9, sims, 0.0)
                    dense_scores = np.nan_to_num(sims.astype(np.float64), nan=0.0)

        # 3. Score Normalisation & Fusion
        if mode == "tfidf" or not has_dense:
            final_scores = tfidf_scores
        elif mode == "embedding":
            final_scores = dense_scores
        else:  # hybrid with both
            def min_max_norm(arr: np.ndarray) -> np.ndarray:
                mn, mx = np.min(arr), np.max(arr)
                if mx - mn < 1e-9:
                    return np.zeros_like(arr) if mx <= 0 else np.ones_like(arr) * 0.5
                return (arr - mn) / (mx - mn)

            norm_tfidf = min_max_norm(tfidf_scores)
            norm_dense = min_max_norm(dense_scores)
            final_scores = alpha * norm_tfidf + (1.0 - alpha) * norm_dense

        ranked_indices = np.argsort(final_scores)[::-1]

        if not diversify or n_chunks <= top_k:
            return [(chunks[idx], float(final_scores[idx])) for idx in ranked_indices[:top_k]]

        # Diversity-aware selection for large books: avoid filling Top-K with adjacent overlapping chunks from the same page
        candidate_limit = min(n_chunks, max(top_k * 5, 25))
        selected: List[Tuple[Dict[str, Any], float]] = []
        deferred: List[Tuple[Dict[str, Any], float]] = []
        page_counts: Dict[Tuple[Any, Any], int] = {}

        for idx in ranked_indices[:candidate_limit]:
            c = chunks[idx]
            score = float(final_scores[idx])
            page_key = (c.get("document_id"), c.get("page_number"))
            seen_on_page = page_counts.get(page_key, 0)
            if page_key[1] is not None and seen_on_page >= 1 and len(selected) + len(deferred) < candidate_limit:
                deferred.append((c, score))
            else:
                selected.append((c, score))
                page_counts[page_key] = seen_on_page + 1
            if len(selected) >= top_k:
                break

        if len(selected) < top_k:
            for item in deferred:
                selected.append(item)
                if len(selected) >= top_k:
                    break

        return selected[:top_k]


retrieval_engine = RetrievalEngine()
