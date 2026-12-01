"""Unsupervised concept discovery using K-Means clustering with K-Means++ initialization.

Features:
- Document chunk clustering on dense embeddings (adaptive K for full-book scale).
- Silhouette score evaluation for cluster cohesion.
- Corpus-contrastive TF-IDF topic labeling filtering textbook boilerplate.
- Centroid-nearest extractive summary generation per topic.
- Graceful fallback for small corpora (< 4 chunks).
"""

import json
import math
import re
from typing import List, Dict, Any, Tuple, Optional
import numpy as np
from sklearn.cluster import KMeans, MiniBatchKMeans
from sklearn.metrics import silhouette_score
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from app.config import settings
from app.logging_config import logger


BOOK_BOILERPLATE_STOPWORDS = set(ENGLISH_STOP_WORDS) | {
    "chapter", "chapters", "section", "sections", "subsection", "figure", "figures",
    "fig", "table", "tables", "page", "pages", "example", "examples", "exercise",
    "exercises", "problem", "problems", "solution", "solutions", "note", "notes",
    "book", "books", "edition", "university", "press", "copyright", "isbn", "author",
    "appendix", "index", "preface", "introduction", "overview", "summary", "review",
    "using", "used", "use", "uses", "given", "following", "shown", "shows", "show",
    "consider", "define", "defined", "called", "known", "means", "let", "suppose",
    "thus", "therefore", "hence", "however", "moreover", "furthermore", "also",
    "one", "two", "three", "four", "five", "first", "second", "third", "new",
    "may", "can", "could", "would", "should", "must", "need", "like", "way",
    "different", "similar", "important", "large", "small", "number", "value", "values",
    "case", "cases", "type", "types", "set", "form", "result", "results", "make",
    "based", "called", "include", "includes", "including", "provide", "provides",
}


def _clean_label_term(term: str) -> str:
    return re.sub(r"\s+", " ", term.strip()).title()


def extract_keywords_per_cluster(
    cluster_texts: List[str],
    top_n: int = 5,
) -> Tuple[str, List[str]]:
    """Extract representative keywords and title from a single cluster's text using TF-IDF."""
    if not cluster_texts:
        return "Topic General", []

    try:
        vec = TfidfVectorizer(
            stop_words=list(BOOK_BOILERPLATE_STOPWORDS),
            max_features=120,
            ngram_range=(1, 2),
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9-]{2,}\b",
        )
        matrix = vec.fit_transform(cluster_texts)
        scores = np.asarray(matrix.sum(axis=0)).ravel()
        features = np.array(vec.get_feature_names_out())

        top_indices = np.argsort(scores)[::-1]
        chosen: List[str] = []
        for idx in top_indices:
            w = features[idx]
            # Avoid selecting a unigram if a bigram containing it is already chosen (or vice versa)
            if any(w in prev or prev in w for prev in chosen):
                continue
            chosen.append(w)
            if len(chosen) >= top_n:
                break

        label = " & ".join([_clean_label_term(w) for w in chosen[:2]]) if chosen else "General Topic"
        return label[:95], chosen
    except Exception as e:
        logger.warning(f"Keyword extraction fallback: {e}")
        return "Study Module", ["study", "concepts", "overview"]


def extract_contrastive_keywords(
    clusters_texts: List[List[str]],
    top_n: int = 6,
) -> List[Tuple[str, List[str]]]:
    """
    Extract distinctive keywords per cluster using cluster-pooled TF-IDF (c-TF-IDF)
    so book-wide generic words do not dominate every topic label.
    """
    if len(clusters_texts) <= 1:
        return [extract_keywords_per_cluster(t, top_n=top_n) for t in clusters_texts]

    pooled_docs = [" ".join(texts) if texts else "" for texts in clusters_texts]
    if all(not d.strip() for d in pooled_docs):
        return [("General Topic", []) for _ in clusters_texts]

    try:
        vec = TfidfVectorizer(
            stop_words=list(BOOK_BOILERPLATE_STOPWORDS),
            max_features=1500,
            ngram_range=(1, 2),
            sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9-]{2,}\b",
        )
        matrix = vec.fit_transform(pooled_docs)
        features = np.array(vec.get_feature_names_out())

        results: List[Tuple[str, List[str]]] = []
        used_labels: set[str] = set()

        for row_idx in range(len(clusters_texts)):
            if not pooled_docs[row_idx].strip():
                results.append(("General Topic", []))
                continue
            row_scores = matrix[row_idx].toarray().ravel()
            top_indices = np.argsort(row_scores)[::-1]

            chosen: List[str] = []
            for idx in top_indices:
                if row_scores[idx] <= 0:
                    break
                w = str(features[idx])
                if any(w == prev or (len(w.split()) == 1 and w in prev.split()) or (len(prev.split()) == 1 and prev in w.split()) for prev in chosen):
                    continue
                chosen.append(w)
                if len(chosen) >= top_n:
                    break

            if not chosen:
                results.append(extract_keywords_per_cluster(clusters_texts[row_idx], top_n=top_n))
                continue

            # Pick 2 clean terms for title, ensuring uniqueness across topics
            title_terms = chosen[:2]
            candidate_label = " & ".join([_clean_label_term(w) for w in title_terms])[:95]
            if candidate_label in used_labels and len(chosen) >= 3:
                candidate_label = " & ".join([_clean_label_term(chosen[0]), _clean_label_term(chosen[2])])[:95]
            used_labels.add(candidate_label)
            results.append((candidate_label, chosen))
        return results
    except Exception as e:
        logger.warning(f"Contrastive keyword extraction fallback: {e}")
        return [extract_keywords_per_cluster(t, top_n=top_n) for t in clusters_texts]


def _extract_topic_summary(member_chunks: List[Dict[str, Any]], centroid: Optional[np.ndarray], vectors: np.ndarray, member_indices: List[int]) -> str:
    """Pick a clean representative sentence from the centroid-nearest chunk in the cluster."""
    if not member_indices:
        return ""
    best_idx = member_indices[0]
    if centroid is not None and vectors.shape[0] > max(member_indices):
        member_vecs = vectors[member_indices]
        dists = np.linalg.norm(member_vecs - centroid.reshape(1, -1), axis=1)
        best_idx = member_indices[int(np.argmin(dists))]

    text = member_chunks[best_idx]["text_content"].strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 8]
    if sentences:
        snippet = " ".join(sentences[:2])
        return snippet[:280] + ("..." if len(snippet) > 280 else "")
    return text[:240] + ("..." if len(text) > 240 else "")


class TopicClusterer:
    def __init__(self, random_state: int = settings.CLUSTERING_RANDOM_STATE):
        self.random_state = random_state

    def _choose_k_for_corpus(self, X: np.ndarray, n_chunks: int) -> Tuple[int, np.ndarray, Optional[np.ndarray], float]:
        """Select an appropriate cluster count K for anything from short notes to a full 1000-page book."""
        if n_chunks <= 15:
            k = min(settings.DEFAULT_N_CLUSTERS, max(2, n_chunks // 3))
            k = min(k, n_chunks - 1)
            km = KMeans(n_clusters=k, init="k-means++", random_state=self.random_state, n_init=10)
            labels = km.fit_predict(X)
            sil = 0.0
            if 1 < len(set(labels)) < n_chunks:
                try:
                    sil = float(silhouette_score(X, labels))
                except Exception:
                    sil = 0.0
            return k, labels, km.cluster_centers_, sil

        # Adaptive range for books/large multi-document courses
        ideal_mid = max(4, min(settings.MAX_BOOK_CLUSTERS, int(round(math.sqrt(n_chunks / 2.5)))))
        candidates = sorted({
            k for k in [
                max(4, ideal_mid - 2),
                ideal_mid,
                min(settings.MAX_BOOK_CLUSTERS, ideal_mid + 2),
                min(settings.MAX_BOOK_CLUSTERS, ideal_mid + 4),
            ]
            if 2 <= k < n_chunks - 1
        })
        if not candidates:
            candidates = [min(settings.DEFAULT_N_CLUSTERS, n_chunks - 1)]

        # Subsample for silhouette evaluation on very large books (>900 chunks)
        eval_indices = None
        if n_chunks > 900:
            rng = np.random.RandomState(self.random_state)
            eval_indices = rng.choice(n_chunks, size=900, replace=False)

        best_score = -10.0
        best_res: Optional[Tuple[int, np.ndarray, np.ndarray, float]] = None

        for k in candidates:
            if n_chunks > 1200:
                km = MiniBatchKMeans(n_clusters=k, init="k-means++", random_state=self.random_state, n_init=5, batch_size=256)
            else:
                km = KMeans(n_clusters=k, init="k-means++", random_state=self.random_state, n_init=8)
            labels = km.fit_predict(X)

            sil = 0.0
            if 1 < len(set(labels)) < n_chunks:
                try:
                    if eval_indices is not None:
                        sil = float(silhouette_score(X[eval_indices], labels[eval_indices]))
                    else:
                        sil = float(silhouette_score(X, labels))
                except Exception:
                    sil = 0.0

            # Gentle granularity preference so full books don't collapse into just 4 broad clusters on flat ties
            objective = sil + 0.012 * min(k, 10)
            if objective > best_score:
                best_score = objective
                best_res = (k, labels, km.cluster_centers_, sil)

        assert best_res is not None
        return best_res

    def discover_topics(
        self,
        chunks: List[Dict[str, Any]],
        n_clusters: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Cluster chunks into educational topics.
        Returns:
        {
            "status": "success" | "fallback",
            "n_clusters": int,
            "silhouette_score": float,
            "topics": [
                {
                    "cluster_index": int,
                    "label": str,
                    "keywords": str,
                    "summary": str,
                    "chunk_indices": List[int]
                }
            ]
        }
        """
        n_chunks = len(chunks)
        if n_chunks < settings.MIN_CHUNKS_FOR_CLUSTERING:
            logger.info(f"Corpus size ({n_chunks}) too small for K-Means clustering. Using single fallback topic.")
            texts = [c["text_content"] for c in chunks]
            label, words = extract_keywords_per_cluster(texts)
            summary = texts[0][:240] + ("..." if len(texts[0]) > 240 else "") if texts else ""
            return {
                "status": "fallback",
                "n_clusters": 1,
                "silhouette_score": 0.0,
                "topics": [
                    {
                        "cluster_index": 0,
                        "label": label or "Course Overview",
                        "keywords": ", ".join(words),
                        "summary": summary,
                        "chunk_indices": list(range(n_chunks)),
                    }
                ],
            }

        vectors = []
        for c in chunks:
            emb = c.get("embedding_vector")
            if isinstance(emb, str) and emb:
                try:
                    vectors.append(json.loads(emb))
                except Exception:
                    vectors.append([0.0] * 384)
            elif isinstance(emb, list):
                vectors.append(emb)
            else:
                vectors.append([0.0] * 384)

        X = np.asarray(vectors, dtype=np.float32)

        # Fallback to TF-IDF + TruncatedSVD (LSA) when dense embeddings are unavailable (e.g. serverless)
        if X.shape[0] == n_chunks and np.allclose(X, 0.0):
            logger.info("Dense embeddings unavailable; using TF-IDF + SVD representations for topic clustering.")
            texts = [c["text_content"] for c in chunks]
            tfidf_vec = TfidfVectorizer(
                stop_words=list(BOOK_BOILERPLATE_STOPWORDS),
                max_features=2000,
                ngram_range=(1, 2),
                sublinear_tf=True,
            )
            tfidf_mat = tfidf_vec.fit_transform(texts)
            n_comp = min(64, tfidf_mat.shape[0] - 1, tfidf_mat.shape[1] - 1)
            if n_comp >= 2:
                from sklearn.decomposition import TruncatedSVD
                from sklearn.preprocessing import normalize
                svd = TruncatedSVD(n_components=n_comp, random_state=self.random_state)
                X = normalize(svd.fit_transform(tfidf_mat)).astype(np.float32)
            else:
                X = tfidf_mat.toarray().astype(np.float32)

        if n_clusters is not None:
            k = min(max(2, n_clusters), n_chunks - 1)
            km = KMeans(
                n_clusters=k,
                init="k-means++",
                random_state=self.random_state,
                n_init=10,
            )
            labels = km.fit_predict(X)
            centers = km.cluster_centers_
            sil_score = 0.0
            if 1 < len(set(labels)) < n_chunks:
                try:
                    sil_score = float(silhouette_score(X, labels))
                except Exception:
                    sil_score = 0.0
        else:
            k, labels, centers, sil_score = self._choose_k_for_corpus(X, n_chunks)

        # Group member indices & texts per cluster, omitting empty clusters if any
        cluster_groups: List[Tuple[int, List[int], List[str]]] = []
        for c_idx in range(k):
            member_indices = [i for i, lbl in enumerate(labels) if lbl == c_idx]
            if not member_indices:
                continue
            member_texts = [chunks[i]["text_content"] for i in member_indices]
            cluster_groups.append((c_idx, member_indices, member_texts))

        labeled = extract_contrastive_keywords([grp[2] for grp in cluster_groups])

        topics = []
        for out_idx, ((orig_idx, member_indices, _), (topic_label, keywords)) in enumerate(zip(cluster_groups, labeled)):
            centroid = centers[orig_idx] if centers is not None and orig_idx < len(centers) else None
            summary = _extract_topic_summary(chunks, centroid, X, member_indices)
            topics.append({
                "cluster_index": out_idx,
                "label": topic_label,
                "keywords": ", ".join(keywords),
                "summary": summary,
                "chunk_indices": member_indices,
            })

        return {
            "status": "success",
            "n_clusters": len(topics),
            "silhouette_score": sil_score,
            "topics": topics,
        }


topic_clusterer = TopicClusterer()
