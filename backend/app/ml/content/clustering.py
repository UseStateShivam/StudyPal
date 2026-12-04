"""Unsupervised concept discovery using K-Means clustering with K-Means++ initialization.

Features:
- Document chunk clustering on dense embeddings (adaptive K from single notes to full books).
- Silhouette score evaluation for cluster cohesion.
- Keyphrase-prioritized contrastive TF-IDF and TOC-aware topic labeling.
- Clean, complete-sentence topic definitions and extracted key takeaways per topic.
- Graceful fallback for small corpora (< 4 chunks).
"""

import json
import math
import re
from typing import List, Dict, Any, Tuple, Optional, Set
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
    "based", "include", "includes", "including", "provide", "provides",
    "identify", "identified", "identifies", "identifying", "reviewed", "reviews",
    "integrate", "integrated", "integrating", "possible", "possibly",
    "proposed", "propose", "proposes", "expected", "expect", "deliverable", "deliverables",
    "week", "weeks", "timeline", "conclusion", "abstract", "statement",
    "objective", "objectives", "outcome", "outcomes", "extension", "extensions",
    "additional", "area", "areas", "interest", "relevant", "certain", "normal",
    "brief", "simple", "various", "multiple", "several", "significant", "major",
    "main", "key", "core", "basic", "general", "specific", "overall", "current",
    "existing", "high", "low", "good", "better", "best", "helps", "help",
    "support", "supports", "present", "presents", "describe", "describes", "described",
    "explain", "explains", "explained", "discuss", "discusses", "discussed",
    "reduce", "reduces", "increase", "increases", "improve", "improves", "improved",
    "perform", "performs", "performed", "apply", "applies", "applied",
    "obtain", "obtained", "select", "selected", "setup", "access",
    "signs", "sign", "condition", "conditions", "level", "levels", "step", "steps",
    "http", "https", "www", "com", "org", "edu", "available", "page", "url",
    "mitigate", "mitigates", "optimize", "optimizes", "optimized", "install", "configure",
    "compute", "computes", "measure", "measures", "evaluate", "evaluates",
    "predict", "predicts", "generate", "generates", "within", "cluster", "sum",
    "poor", "bad", "weak", "strong", "heavy", "heavily", "wide", "widely",
    "total", "entire", "full", "common", "commonly", "frequently", "usually",
}

# Generic single nouns that read poorly alone as a topic title (still allowed inside multi-word phrases)
_GENERIC_SINGLE_TERMS = {
    "system", "systems", "model", "models", "data", "information", "feature", "features",
    "method", "methods", "approach", "approaches", "project", "projects", "process",
    "processes", "processing", "technique", "techniques", "application", "applications",
    "student", "students", "driver", "drivers", "user", "users", "time", "work", "works",
    "working", "detection", "analysis", "learning", "algorithm", "algorithms", "design",
    "implementation", "testing", "evaluation", "monitoring", "alert", "alerts",
}

_KNOWN_ACRONYMS = {
    "ai", "ml", "dl", "nlp", "cv", "bkt", "cpu", "gpu", "ram", "rom", "io",
    "tcp", "udp", "ip", "dns", "http", "https", "tls", "ssl", "sql", "db",
    "dbms", "os", "tlb", "mmu", "api", "rest", "ui", "ux", "id", "oop",
    "svm", "knn", "cnn", "rnn", "lstm", "svd", "pca", "roc", "auc", "f1",
}

_GENERIC_TOC_TITLES = {
    "abstract", "introduction", "preface", "foreword", "conclusion", "conclusions",
    "references", "bibliography", "appendix", "index", "glossary", "acknowledgments",
    "acknowledgements", "table of contents", "contents", "summary", "overview",
    "expected outcomes", "implementation timeline", "problem statement", "objectives",
}


def _clean_label_term(term: str) -> str:
    cleaned = re.sub(r"\s+", " ", term.strip())
    if not cleaned:
        return ""
    words = cleaned.split()
    out: List[str] = []
    for w in words:
        lw = w.lower()
        if lw in _KNOWN_ACRONYMS:
            out.append(lw.upper())
        elif lw == "k-means":
            out.append("K-Means")
        elif lw == "tf-idf":
            out.append("TF-IDF")
        elif "-" in w:
            parts = [p.upper() if p.lower() in _KNOWN_ACRONYMS else p.capitalize() for p in w.split("-")]
            out.append("-".join(parts))
        else:
            out.append(w.capitalize())
    return " ".join(out)


def _terms_overlap(a: str, b: str) -> bool:
    wa = [w for w in a.lower().split() if len(w) >= 3]
    wb = [w for w in b.lower().split() if len(w) >= 3]
    if not wa or not wb:
        return a.lower() == b.lower()
    for xa in wa:
        for xb in wb:
            if xa == xb or xa[:5] == xb[:5] or xa in xb or xb in xa:
                return True
    return False


def _clean_sentence_prefix(text: str) -> str:
    s = re.sub(r"\s+", " ", text).strip()
    # Strip leading bullet characters
    s = re.sub(r"^[•◦▪‣\-*]+\s*", "", s)
    # Strip leading section numbers like "1 ", "1.2 ", "12. "
    s = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+(?=[A-Z])", "", s)
    # Strip common heading words jammed before a real sentence (e.g. "Abstract Driver drowsiness...")
    s = re.sub(
        r"^(?:Abstract|Introduction|Conclusion|Overview|Summary|Problem Statement|Expected Outcomes|Proposed System)\s+(?=[A-Z][a-z])",
        "",
        s,
    )
    return s.strip()


def _split_clean_sentences(text: str) -> List[str]:
    if not text:
        return []
    candidates: List[str] = []
    for block in text.splitlines():
        block = block.strip()
        if not block:
            continue
        for raw_sent in re.split(r"(?<=[.!?])\s+", block):
            cleaned = _clean_sentence_prefix(raw_sent)
            if cleaned:
                candidates.append(cleaned)
    return candidates


def _score_explanatory_sentence(sent: str, keywords: List[str]) -> float:
    if not sent or not sent.endswith("."):
        return -1.0
    if not sent[0].isupper():
        return -1.0
    words = sent.split()
    if len(words) < 9 or len(words) > 38:
        return -1.0
    lower = sent.lower()
    bad_starts = (
        "and ", "or ", "but ", "however,", "therefore,", "furthermore,", "moreover,",
        "for example,", "in addition,", "in contrast,", "meanwhile,", "this ", "these ",
        "those ", "it ", "they ", "figure ", "table ", "see ", "page ",
    )
    if any(lower.startswith(b) for b in bad_starts):
        return -1.0
    if any(m in lower for m in ("http://", "https://", "www.", "isbn", "copyright", "submitted by")):
        return -1.0
    alpha_ratio = sum(1 for ch in sent if ch.isalpha() or ch == " ") / max(1, len(sent))
    if alpha_ratio < 0.78:
        return -1.0

    score = 1.0
    for kw in keywords[:8]:
        k = kw.strip().lower()
        if k and k in lower:
            score += 2.0 if " " in k else 1.2
    if re.search(r"\b(?:is|are|refers to|enables|allows|uses|monitors|measures|determines|provides|ensures|describes|defines|models|groups|maps)\b", lower):
        score += 1.5
    if 12 <= len(words) <= 28:
        score += 0.8
    return score


def extract_topic_summary(
    member_chunks: List[Dict[str, Any]],
    keywords: Optional[List[str]] = None,
    centroid: Optional[np.ndarray] = None,
    vectors: Optional[np.ndarray] = None,
    member_indices: Optional[List[int]] = None,
) -> str:
    """Build a clear, complete-sentence definition/overview for a topic cluster."""
    kw_list = keywords or []
    ordered_indices: List[int]
    if member_indices is not None:
        if centroid is not None and vectors is not None and vectors.shape[0] > max(member_indices):
            member_vecs = vectors[member_indices]
            dists = np.linalg.norm(member_vecs - centroid.reshape(1, -1), axis=1)
            order = np.argsort(dists)
            ordered_indices = [member_indices[int(i)] for i in order]
        else:
            ordered_indices = list(member_indices)
    else:
        ordered_indices = list(range(len(member_chunks)))

    if not ordered_indices:
        return ""

    scored_sents: List[Tuple[float, str]] = []
    seen_lower: Set[str] = set()
    for rank, idx in enumerate(ordered_indices[:12]):
        txt = member_chunks[idx].get("text_content", "")
        centrality_bonus = max(0.0, 1.5 - 0.2 * rank)
        for sent in _split_clean_sentences(txt):
            key = sent.lower()
            if key in seen_lower:
                continue
            seen_lower.add(key)
            sc = _score_explanatory_sentence(sent, kw_list)
            if sc > 0:
                scored_sents.append((sc + centrality_bonus, sent))

    if not scored_sents:
        fallback_txt = _clean_sentence_prefix(member_chunks[ordered_indices[0]].get("text_content", ""))
        sents = _split_clean_sentences(fallback_txt)
        if sents:
            return sents[0][:300]
        return fallback_txt[:240] + ("..." if len(fallback_txt) > 240 else "")

    scored_sents.sort(key=lambda x: x[0], reverse=True)
    chosen: List[str] = [scored_sents[0][1]]
    total_len = len(chosen[0])
    for _, cand in scored_sents[1:]:
        if len(chosen) >= 2:
            break
        # Skip near-duplicate sentences
        w_first = set(chosen[0].lower().split())
        w_cand = set(cand.lower().split())
        if len(w_first & w_cand) / max(1, min(len(w_first), len(w_cand))) > 0.65:
            continue
        if total_len + len(cand) + 1 <= 340:
            chosen.append(cand)
            total_len += len(cand) + 1

    summary = " ".join(chosen)
    if len(summary) > 360:
        summary = summary[:357].rsplit(" ", 1)[0] + "..."
    return summary


def extract_topic_key_points(
    chunks: List[Dict[str, Any]],
    keywords: Optional[List[str]] = None,
    max_points: int = 5,
    exclude_summary: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Extract 3-5 clean, source-attributed takeaway points from chunks under a topic."""
    kw_list = keywords or []
    excl_lower = (exclude_summary or "").lower()
    scored: List[Tuple[float, Dict[str, Any]]] = []
    seen_sents: Set[str] = set()

    for c in chunks:
        doc_id = c.get("document_id") or ""
        doc_title = c.get("document_title") or "Course Document"
        page_num = c.get("page_number")
        for sent in _split_clean_sentences(c.get("text_content", "")):
            sl = sent.lower()
            if sl in seen_sents:
                continue
            sc = _score_explanatory_sentence(sent, kw_list)
            if sc <= 0:
                continue
            # Strongly prefer distinct takeaways not already shown verbatim in the summary
            if sl in excl_lower:
                sc -= 10.0
            seen_sents.add(sl)
            scored.append((
                sc,
                {
                    "text": sent,
                    "document_id": doc_id,
                    "document_title": doc_title,
                    "page_number": page_num,
                },
            ))

    scored.sort(key=lambda x: x[0], reverse=True)
    picked: List[Dict[str, Any]] = []
    for sc, item in scored:
        if sc < -2.0 and picked:
            continue
        w_item = set(item["text"].lower().split())
        if any(
            len(w_item & set(p["text"].lower().split())) / max(1, min(len(w_item), len(p["text"].split()))) > 0.65
            for p in picked
        ):
            continue
        picked.append(item)
        if len(picked) >= max_points:
            break

    # Fallback if chunk only contained one long sentence or cover-page prose
    if not picked and chunks:
        for c in chunks[:2]:
            sents = _split_clean_sentences(c.get("text_content", ""))
            for sent in sents:
                if len(sent.split()) >= 6 and sent.lower() not in excl_lower:
                    picked.append({
                        "text": sent[:260] + ("..." if len(sent) > 260 else ""),
                        "document_id": c.get("document_id") or "",
                        "document_title": c.get("document_title") or "Course Document",
                        "page_number": c.get("page_number"),
                    })
                    break
            if picked:
                break
    return picked


def _build_label_from_ranked_terms(ranked_terms: List[Tuple[str, float]], used_labels: Set[str]) -> Tuple[str, List[str]]:
    """Choose a clean, non-redundant topic label prioritizing meaningful bigrams over generic unigrams."""
    if not ranked_terms:
        return "Course Concepts", []

    # Re-rank for title selection: boost 2-word phrases, penalize generic single nouns
    title_scored: List[Tuple[float, str]] = []
    all_keywords: List[str] = []

    for term, score in ranked_terms:
        if len(all_keywords) < 6:
            if not any(_terms_overlap(term, prev) and term != prev for prev in all_keywords if len(term.split()) == 1 and len(prev.split()) == 1):
                if term not in all_keywords:
                    all_keywords.append(term)

        words = term.split()
        adj = score
        if len(words) >= 2:
            adj *= 1.65
        elif words[0].lower() in _GENERIC_SINGLE_TERMS:
            adj *= 0.45
        title_scored.append((adj, term))

    title_scored.sort(key=lambda x: x[0], reverse=True)

    title_parts: List[str] = []
    for _, term in title_scored:
        if any(_terms_overlap(term, existing) for existing in title_parts):
            continue
        title_parts.append(term)
        if len(title_parts) == 2:
            break
        # If first term is already a descriptive 2-word phrase, still look for 1 distinct companion phrase
        if len(title_parts) == 1 and len(title_parts[0].split()) >= 2:
            continue

    if not title_parts:
        title_parts = [ranked_terms[0][0]]

    candidate = " & ".join(_clean_label_term(p) for p in title_parts)[:95]
    if candidate in used_labels:
        for _, extra in title_scored:
            if not any(_terms_overlap(extra, p) for p in title_parts[:1]):
                alt = " & ".join([_clean_label_term(title_parts[0]), _clean_label_term(extra)])[:95]
                if alt not in used_labels:
                    candidate = alt
                    break

    used_labels.add(candidate)
    return candidate, all_keywords[:6]


def _preprocess_for_keyphrases(text: str) -> str:
    """Strip URLs and insert sentence boundary markers so bigrams never cross punctuation or clauses."""
    cleaned = re.sub(r"https?://\S+|www\.\S+", " _br_ ", text)
    cleaned = re.sub(r"[,.;:!?()\[\]{}\n•◦▪‣/]+", " _br_ ", cleaned)
    return cleaned


def _is_clean_candidate_term(term: str) -> bool:
    words = term.lower().split()
    if not words:
        return False
    if any(w == "_br_" or w.startswith("_") for w in words):
        return False
    if len(words) == 1:
        return words[0] not in BOOK_BOILERPLATE_STOPWORDS and len(words[0]) >= 3
    # For bigrams: neither edge word may be a stopword/boilerplate, and words must be distinct
    if words[0] in BOOK_BOILERPLATE_STOPWORDS or words[-1] in BOOK_BOILERPLATE_STOPWORDS:
        return False
    if words[0] == words[-1]:
        return False
    return True


def extract_keywords_per_cluster(
    cluster_texts: List[str],
    top_n: int = 6,
) -> Tuple[str, List[str]]:
    """Extract representative keywords and title from a single cluster's text using TF-IDF."""
    if not cluster_texts:
        return "Course Overview", []

    try:
        prepped = [_preprocess_for_keyphrases(t) for t in cluster_texts]
        vec = TfidfVectorizer(
            stop_words=None,
            max_features=300,
            ngram_range=(1, 2),
            sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z_][a-zA-Z0-9_-]{2,}\b",
        )
        matrix = vec.fit_transform(prepped)
        scores = np.asarray(matrix.sum(axis=0)).ravel()
        features = vec.get_feature_names_out()

        top_indices = np.argsort(scores)[::-1]
        ranked_terms: List[Tuple[str, float]] = []
        for idx in top_indices:
            if scores[idx] <= 0:
                break
            term = str(features[idx])
            if not _is_clean_candidate_term(term):
                continue
            ranked_terms.append((term, float(scores[idx])))
            if len(ranked_terms) >= 24:
                break

        used: Set[str] = set()
        label, chosen = _build_label_from_ranked_terms(ranked_terms, used)
        return label, chosen[:top_n]
    except Exception as e:
        logger.warning(f"Keyword extraction fallback: {e}")
        return "Study Module", ["study", "concepts", "overview"]


def extract_contrastive_keywords(
    clusters_texts: List[List[str]],
    top_n: int = 6,
) -> List[Tuple[str, List[str]]]:
    """
    Extract distinctive keywords per cluster using cluster-pooled TF-IDF (c-TF-IDF)
    with genuine adjacent keyphrase prioritization so topic titles read cleanly.
    """
    if len(clusters_texts) <= 1:
        return [extract_keywords_per_cluster(t, top_n=top_n) for t in clusters_texts]

    pooled_docs = [_preprocess_for_keyphrases(" _br_ ".join(texts)) if texts else "" for texts in clusters_texts]
    if all(not d.strip() for d in pooled_docs):
        return [("General Topic", []) for _ in clusters_texts]

    try:
        vec = TfidfVectorizer(
            stop_words=None,
            max_features=3000,
            ngram_range=(1, 2),
            sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z_][a-zA-Z0-9_-]{2,}\b",
        )
        matrix = vec.fit_transform(pooled_docs)
        features = vec.get_feature_names_out()

        results: List[Tuple[str, List[str]]] = []
        used_labels: Set[str] = set()

        for row_idx in range(len(clusters_texts)):
            if not pooled_docs[row_idx].strip():
                results.append(("General Topic", []))
                continue
            row_scores = matrix[row_idx].toarray().ravel()
            top_indices = np.argsort(row_scores)[::-1]

            ranked_terms: List[Tuple[str, float]] = []
            for idx in top_indices:
                if row_scores[idx] <= 0:
                    break
                term = str(features[idx])
                if not _is_clean_candidate_term(term):
                    continue
                ranked_terms.append((term, float(row_scores[idx])))
                if len(ranked_terms) >= 30:
                    break

            if not ranked_terms:
                results.append(extract_keywords_per_cluster(clusters_texts[row_idx], top_n=top_n))
                continue

            label, chosen = _build_label_from_ranked_terms(ranked_terms, used_labels)
            results.append((label, chosen[:top_n]))
        return results
    except Exception as e:
        logger.warning(f"Contrastive keyword extraction fallback: {e}")
        return [extract_keywords_per_cluster(t, top_n=top_n) for t in clusters_texts]


def _clean_toc_heading(raw_title: str) -> str:
    title = re.sub(r"^(?:Chapter|Section|Unit|Module)\s+\d+[:.\s-]+", "", raw_title.strip(), flags=re.IGNORECASE)
    title = re.sub(r"^\d+(?:\.\d+)*[:.\s-]+", "", title).strip()
    title = re.sub(r"\s+\band\b\s+", " & ", title, flags=re.IGNORECASE)
    return title[:95]


def _match_dominant_toc_title(
    member_chunks: List[Dict[str, Any]],
    doc_tocs: Optional[Dict[str, List[Dict[str, Any]]]],
    used_labels: Set[str],
) -> Optional[str]:
    """Use a clean PDF TOC chapter title when >= 70% of chunks clearly fall inside one multi-page section."""
    if not doc_tocs or not member_chunks:
        return None

    # Build page ranges per TOC section for each doc
    section_ranges_by_doc: Dict[str, List[Tuple[int, int, str]]] = {}
    for doc_id, entries in doc_tocs.items():
        top_entries = sorted(
            [e for e in entries if e.get("title") and e.get("page")],
            key=lambda e: int(e["page"]),
        )
        # Prefer level 1 headings when available
        lvl1 = [e for e in top_entries if int(e.get("level", 1)) == 1]
        chosen_entries = lvl1 if len(lvl1) >= 2 else top_entries
        ranges: List[Tuple[int, int, str]] = []
        for idx, entry in enumerate(chosen_entries):
            start_p = int(entry["page"])
            end_p = int(chosen_entries[idx + 1]["page"]) - 1 if idx + 1 < len(chosen_entries) else 10**6
            # Only treat as a distinct multi-page chapter/section if it spans >= 2 pages
            if end_p - start_p >= 1:
                ranges.append((start_p, end_p, str(entry["title"])))
        if ranges:
            section_ranges_by_doc[doc_id] = ranges

    if not section_ranges_by_doc:
        return None

    counts: Dict[str, int] = {}
    matched_total = 0
    for c in member_chunks:
        doc_id = c.get("document_id")
        page = c.get("page_number")
        if not doc_id or not page or doc_id not in section_ranges_by_doc:
            continue
        for start_p, end_p, raw_title in section_ranges_by_doc[doc_id]:
            if start_p <= int(page) <= end_p:
                cleaned = _clean_toc_heading(raw_title)
                if cleaned and cleaned.lower() not in _GENERIC_TOC_TITLES:
                    counts[cleaned] = counts.get(cleaned, 0) + 1
                    matched_total += 1
                break

    if not counts or matched_total == 0:
        return None

    best_title, best_count = max(counts.items(), key=lambda kv: kv[1])
    if best_count / len(member_chunks) >= 0.70 and best_title not in used_labels:
        used_labels.add(best_title)
        return best_title
    return None


class TopicClusterer:
    def __init__(self, random_state: int = settings.CLUSTERING_RANDOM_STATE):
        self.random_state = random_state

    def _choose_k_for_corpus(self, X: np.ndarray, n_chunks: int) -> Tuple[int, np.ndarray, Optional[np.ndarray], float]:
        """Select an appropriate cluster count K for anything from short notes to a full 1000-page book."""
        if n_chunks < 6:
            k = min(settings.DEFAULT_N_CLUSTERS, max(2, n_chunks // 2), n_chunks - 1)
            km = KMeans(n_clusters=k, init="k-means++", random_state=self.random_state, n_init=10)
            labels = km.fit_predict(X)
            sil = 0.0
            if 1 < len(set(labels)) < n_chunks:
                try:
                    sil = float(silhouette_score(X, labels))
                except Exception:
                    sil = 0.0
            return k, labels, km.cluster_centers_, sil

        if n_chunks <= 15:
            candidates = sorted({
                k_val for k_val in range(2, min(5, n_chunks // 2) + 1)
                if 2 <= k_val < n_chunks
            })
            if not candidates:
                candidates = [min(2, n_chunks - 1)]
        else:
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

            # Gentle granularity preference so distinct subtopics don't collapse on flat silhouette plateaus
            granularity_bonus = 0.018 * min(k, 4) if n_chunks <= 15 else 0.012 * min(k, 10)
            objective = sil + granularity_bonus
            if objective > best_score:
                best_score = objective
                best_res = (k, labels, km.cluster_centers_, sil)

        assert best_res is not None
        return best_res

    def discover_topics(
        self,
        chunks: List[Dict[str, Any]],
        n_clusters: Optional[int] = None,
        doc_tocs: Optional[Dict[str, List[Dict[str, Any]]]] = None,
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
            summary = extract_topic_summary(chunks, keywords=words)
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

        has_dense = any(c.get("embedding_vector") for c in chunks)
        X: Optional[np.ndarray] = None
        if has_dense:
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
            candidate_X = np.asarray(vectors, dtype=np.float32)
            if candidate_X.shape[0] == n_chunks and not np.allclose(candidate_X, 0.0):
                X = candidate_X

        # Fallback to TF-IDF + TruncatedSVD (LSA) when dense embeddings are unavailable (e.g. serverless)
        if X is None:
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
        used_toc_labels: Set[str] = set()

        topics = []
        for out_idx, ((orig_idx, member_indices, _), (topic_label, keywords)) in enumerate(zip(cluster_groups, labeled)):
            member_chunk_objs = [chunks[i] for i in member_indices]
            toc_label = _match_dominant_toc_title(member_chunk_objs, doc_tocs, used_toc_labels)
            final_label = toc_label or topic_label
            centroid = centers[orig_idx] if centers is not None and orig_idx < len(centers) else None
            summary = extract_topic_summary(
                chunks,
                keywords=keywords,
                centroid=centroid,
                vectors=X,
                member_indices=member_indices,
            )
            topics.append({
                "cluster_index": out_idx,
                "label": final_label,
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
