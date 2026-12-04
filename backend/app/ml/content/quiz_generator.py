"""Extractive, book-grounded multiple-choice quiz generator.

Generates deterministic, verifiable questions directly from uploaded PDF/TXT chunks
with zero generative LLM APIs and full source-page provenance.
"""

import re
import random
from typing import List, Dict, Any, Tuple, Optional, Set
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from app.ml.content.clustering import BOOK_BOILERPLATE_STOPWORDS


_ANAPHORA_PREFIXES = (
    "it ", "this ", "these ", "those ", "they ", "he ", "she ", "we ", "you ",
    "such ", "however,", "therefore,", "furthermore,", "moreover,", "additionally,",
    "for example,", "in contrast,", "meanwhile,", "thus,", "hence,", "also,",
    "similarly,", "note that ", "recall that ", "see ", "figure ", "table ", "chapter ",
)

_GENERIC_SUBJECTS = {
    "it", "this", "that", "these", "those", "there", "here", "which", "what",
    "who", "whom", "whose", "one", "two", "some", "many", "most", "several",
    "each", "every", "all", "none", "both", "few", "other", "another",
    "something", "anything", "everything", "nothing", "example", "figure",
    "table", "section", "chapter", "page", "part", "way", "thing", "things",
    "step", "steps", "case", "cases", "method", "approach", "problem", "result",
    "value", "number", "system", "data", "information", "process", "model",
}

_DEF_PATTERN = re.compile(
    r"^(?:(?:A|An|The)\s+)?([A-Z][A-Za-z0-9\-/]*(?:\s+[A-Za-z0-9\-/]+){0,3})\s+"
    r"(is defined as|refers to|denotes|represents|is a type of|is a mechanism that|is a technique that|is an?|are)\s+"
    r"(.{25,180})\.$"
)


def _split_sentences(text: str) -> List[str]:
    if not text:
        return []
    flat = re.sub(r"\s+", " ", text).strip()
    out: List[str] = []
    for raw in re.split(r"(?<=[.!?])\s+", flat):
        s = raw.strip()
        s = re.sub(r"^[•◦▪‣\-*]+\s*", "", s)
        s = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+(?=[A-Z])", "", s)
        s = re.sub(
            r"^(?:Abstract|Introduction|Conclusion|Overview|Summary|Proposed System|Expected Outcomes)\s+(?=[A-Z][a-z])",
            "",
            s,
        )
        if s:
            out.append(s)
    return out


def _is_clean_sentence(sentence: str, relaxed: bool = False) -> bool:
    if not sentence or not sentence.endswith("."):
        return False
    if not sentence[0].isupper():
        return False
    min_chars = 38 if relaxed else 52
    min_words = 6 if relaxed else 9
    if len(sentence) < min_chars or len(sentence) > 260:
        return False

    words = sentence.split()
    if len(words) < min_words or len(words) > 42:
        return False

    lower = sentence.lower()
    if any(lower.startswith(pref) for pref in _ANAPHORA_PREFIXES):
        return False

    bad_markers = (
        "http://", "https://", "www.", "isbn", "copyright", "all rights reserved",
        "et al.", "pp.", "...", "•••", "fig.", "figure ", "table ", "eq.", "equation ",
        "exercise ", "homework ", "solution:", "answer:", "[", "]", "{", "}", "submitted by",
    )
    if any(m in lower for m in bad_markers):
        return False

    alpha_chars = sum(1 for ch in sentence if ch.isalpha() or ch == " ")
    if alpha_chars / max(1, len(sentence)) < 0.75:
        return False

    digits = sum(1 for ch in sentence if ch.isdigit())
    if digits > 8:
        return False

    return True


def _format_option(term: str) -> str:
    cleaned = re.sub(r"\s+", " ", term.strip(" .,;:()[]{}\"'"))
    if not cleaned:
        return cleaned
    if cleaned.isupper() and len(cleaned) <= 6:
        return cleaned
    words = cleaned.split()
    formatted = []
    for i, w in enumerate(words):
        if w.isupper() and len(w) <= 6:
            formatted.append(w)
        elif i == 0:
            formatted.append(w[0].upper() + w[1:])
        else:
            formatted.append(w)
    return " ".join(formatted)


def _is_valid_term(term: str) -> bool:
    t = term.strip(" .,;:()[]{}\"'")
    if len(t) < 3 or len(t) > 48:
        return False
    words = t.lower().split()
    if not (1 <= len(words) <= 4):
        return False
    if all(w in BOOK_BOILERPLATE_STOPWORDS or w in _GENERIC_SUBJECTS for w in words):
        return False
    if words[0] in _GENERIC_SUBJECTS and len(words) == 1:
        return False
    if any(ch.isdigit() for ch in t):
        return False
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9\-\s/]+", t):
        return False
    return True


def _terms_conflict(a: str, b: str) -> bool:
    al, bl = a.lower().strip(), b.lower().strip()
    if al == bl or al in bl or bl in al:
        return True
    at = set(al.split())
    bt = set(bl.split())
    if not at or not bt:
        return True
    overlap = len(at & bt) / max(len(at), len(bt))
    return overlap >= 0.5


def _extract_topic_key_terms(chunks: List[Dict[str, Any]], max_terms: int = 40) -> List[str]:
    texts = [c["text_content"] for c in chunks if c.get("text_content")]
    if not texts:
        return []
    try:
        vec = TfidfVectorizer(
            stop_words=list(BOOK_BOILERPLATE_STOPWORDS),
            ngram_range=(1, 2),
            max_features=350,
            sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z\-]{2,}\b",
        )
        mat = vec.fit_transform(texts)
        scores = np.asarray(mat.sum(axis=0)).ravel()
        features = vec.get_feature_names_out()
        ranked = [str(features[i]) for i in np.argsort(scores)[::-1]]
        return [t for t in ranked if _is_valid_term(t)][:max_terms]
    except Exception:
        return []


class BookQuizGenerator:
    """Deterministic, extractive MCQ generator grounded in uploaded course/book chunks."""

    def generate_for_course(
        self,
        topics: List[Dict[str, Any]],
        chunks_by_topic: Dict[str, List[Dict[str, Any]]],
        doc_titles: Dict[str, str],
        questions_per_topic: int = 6,
        existing_questions: Optional[Set[str]] = None,
        target_topic_id: Optional[str] = None,
        seed: int = 42,
    ) -> List[Dict[str, Any]]:
        """
        Generate verifiable MCQs across topics using definitional extraction, key-concept cloze,
        and fallback excerpt identification so every topic with text yields quiz questions.
        """
        rng = random.Random(seed)
        seen_questions: Set[str] = set(existing_questions or set())

        # 1. Build a rich global pool of valid technical concepts and subjects across the whole course
        global_subjects: List[str] = []
        topic_terms_map: Dict[str, List[str]] = {}

        for t in topics:
            t_id = t["id"]
            t_chunks = chunks_by_topic.get(t_id, [])
            terms = _extract_topic_key_terms(t_chunks, max_terms=45)
            topic_terms_map[t_id] = terms
            for term in terms:
                fmt = _format_option(term)
                if fmt and not any(_terms_conflict(fmt, s) for s in global_subjects):
                    global_subjects.append(fmt)

            for c in t_chunks[:80]:
                for sent in _split_sentences(c["text_content"]):
                    m = _DEF_PATTERN.match(sent)
                    if m:
                        subj = _format_option(m.group(1))
                        if _is_valid_term(subj) and not any(_terms_conflict(subj, s) for s in global_subjects):
                            global_subjects.append(subj)

        # Supplement from topic keywords or raw capitalized words if document corpus is small
        if len(global_subjects) < 8:
            for t in topics:
                for kw in (t.get("keywords") or "").split(","):
                    fmt = _format_option(kw)
                    if _is_valid_term(fmt) and not any(_terms_conflict(fmt, s) for s in global_subjects):
                        global_subjects.append(fmt)

        if len(global_subjects) < 8:
            for t_chunks in chunks_by_topic.values():
                for c in t_chunks[:25]:
                    for token in re.findall(r"\b[A-Za-z][a-zA-Z\-]{3,20}\b", c.get("text_content", "")):
                        fmt = _format_option(token)
                        if _is_valid_term(fmt) and not any(_terms_conflict(fmt, s) for s in global_subjects):
                            global_subjects.append(fmt)
                        if len(global_subjects) >= 24:
                            break

        generated: List[Dict[str, Any]] = []
        active_topics = [t for t in topics if target_topic_id is None or t["id"] == target_topic_id]

        for t in active_topics:
            t_id = t["id"]
            t_chunks = chunks_by_topic.get(t_id, [])
            if not t_chunks:
                continue

            if len(t_chunks) > 45:
                step = max(1, len(t_chunks) // 45)
                sampled_chunks = t_chunks[::step][:45]
            else:
                sampled_chunks = list(t_chunks)

            t_terms = topic_terms_map.get(t_id, [])
            topic_generated: List[Dict[str, Any]] = []
            used_answers_in_topic: List[str] = []

            # Pass A: Definitional Concept Questions (highest clarity)
            for c in sampled_chunks:
                if len(topic_generated) >= questions_per_topic:
                    break
                doc_name = doc_titles.get(c["document_id"], "Course Book")
                page_num = c.get("page_number")
                page_ref = f"p. {page_num}" if page_num else "notes"

                for sent in _split_sentences(c["text_content"]):
                    if len(topic_generated) >= max(2, questions_per_topic // 2 + 1):
                        break
                    if not _is_clean_sentence(sent):
                        continue
                    m = _DEF_PATTERN.match(sent)
                    if not m:
                        continue

                    subj_raw, verb, pred = m.group(1), m.group(2), m.group(3).strip()
                    answer = _format_option(subj_raw)
                    if not _is_valid_term(answer):
                        continue
                    if answer.lower() in pred.lower():
                        continue
                    if any(_terms_conflict(answer, ua) for ua in used_answers_in_topic):
                        continue

                    distractors = self._pick_distractors(
                        answer=answer,
                        sentence_context=sent,
                        preferred_pool=[_format_option(x) for x in global_subjects if x not in t_terms],
                        fallback_pool=global_subjects,
                        rng=rng,
                    )
                    if len(distractors) < 3:
                        continue

                    prompt_verb = "is" if verb in ("is", "is a", "is an", "are") else verb
                    q_text = (
                        f"According to {doc_name} ({page_ref}), which concept {prompt_verb} "
                        f"described as: \"{pred}\"?"
                    )
                    if q_text in seen_questions:
                        continue

                    options = distractors[:3] + [answer]
                    rng.shuffle(options)
                    seen_questions.add(q_text)
                    used_answers_in_topic.append(answer)
                    topic_generated.append({
                        "topic_id": t_id,
                        "question_text": q_text,
                        "options": options,
                        "correct_option_index": options.index(answer),
                        "explanation": f"Source: {doc_name} ({page_ref}) — \"{sent}\"",
                        "difficulty": "easy" if len(sent.split()) <= 20 else "medium",
                        "provenance": "extracted",
                    })
                    break

            # Pass B (strict) & Pass B2 (relaxed sentence threshold) Key-Term Contextual Cloze Questions
            sorted_terms = sorted(
                list(dict.fromkeys(t_terms + [x.lower() for x in global_subjects])),
                key=lambda s: (-len(s.split()), -len(s)),
            )
            for relaxed_mode in (False, True):
                if len(topic_generated) >= questions_per_topic:
                    break
                for c in sampled_chunks:
                    if len(topic_generated) >= questions_per_topic:
                        break
                    doc_name = doc_titles.get(c["document_id"], "Course Book")
                    page_num = c.get("page_number")
                    page_ref = f"p. {page_num}" if page_num else "notes"

                    for sent in _split_sentences(c["text_content"]):
                        if len(topic_generated) >= questions_per_topic:
                            break
                        if not _is_clean_sentence(sent, relaxed=relaxed_mode):
                            continue

                        matched_term = None
                        matched_span = None
                        for term in sorted_terms:
                            if any(_terms_conflict(term, ua) for ua in used_answers_in_topic):
                                continue
                            pat = re.compile(rf"(?<!\w)({re.escape(term)})(?!\w)", re.IGNORECASE)
                            matches = list(pat.finditer(sent))
                            if len(matches) == 1 and matches[0].start() > 4:
                                matched_term = term
                                matched_span = matches[0]
                                break

                        if not matched_term or not matched_span:
                            continue

                        answer = _format_option(matched_span.group(1))
                        if not _is_valid_term(answer):
                            continue

                        masked = sent[:matched_span.start()] + "__________" + sent[matched_span.end():]
                        q_text = f"In {doc_name} ({page_ref}), which term completes this statement: \"{masked}\""
                        if q_text in seen_questions:
                            continue

                        distractors = self._pick_distractors(
                            answer=answer,
                            sentence_context=sent,
                            preferred_pool=[_format_option(x) for x in global_subjects],
                            fallback_pool=[_format_option(x) for x in t_terms],
                            rng=rng,
                        )
                        if len(distractors) < 3:
                            continue

                        options = distractors[:3] + [answer]
                        rng.shuffle(options)
                        seen_questions.add(q_text)
                        used_answers_in_topic.append(answer)
                        topic_generated.append({
                            "topic_id": t_id,
                            "question_text": q_text,
                            "options": options,
                            "correct_option_index": options.index(answer),
                            "explanation": f"Source: {doc_name} ({page_ref}) — \"{sent}\"",
                            "difficulty": "hard" if len(sent.split()) > 24 else "medium",
                            "provenance": "extracted",
                        })
                        break

            # Pass C: Topic-to-Excerpt Matching Fallback
            if len(topic_generated) < min(3, questions_per_topic) and len(topics) >= 2:
                other_topic_labels = [ot["label"] for ot in topics if ot["id"] != t_id]
                if len(other_topic_labels) >= 3:
                    for c in sampled_chunks[:4]:
                        if len(topic_generated) >= questions_per_topic:
                            break
                        doc_name = doc_titles.get(c["document_id"], "Course Book")
                        page_num = c.get("page_number")
                        page_ref = f"p. {page_num}" if page_num else "notes"
                        excerpt = re.sub(r"\s+", " ", c["text_content"]).strip()[:180]
                        if len(excerpt) < 40:
                            continue
                        q_text = f"Which course topic best matches this passage from {doc_name} ({page_ref}): \"{excerpt}...\"?"
                        if q_text in seen_questions:
                            continue
                        distractors = rng.sample(other_topic_labels, 3)
                        answer = t["label"]
                        options = distractors + [answer]
                        rng.shuffle(options)
                        seen_questions.add(q_text)
                        topic_generated.append({
                            "topic_id": t_id,
                            "question_text": q_text,
                            "options": options,
                            "correct_option_index": options.index(answer),
                            "explanation": f"Source: {doc_name} ({page_ref}) belongs to topic '{answer}'.",
                            "difficulty": "easy",
                            "provenance": "extracted",
                        })

            # Pass D: Guaranteed Concept Identification Fallback (even for 1-topic or sparse-bullet PDFs)
            if len(topic_generated) < min(3, questions_per_topic) and len(global_subjects) >= 4:
                for c in sampled_chunks:
                    if len(topic_generated) >= min(3, questions_per_topic):
                        break
                    doc_name = doc_titles.get(c["document_id"], "Course Book")
                    page_num = c.get("page_number")
                    page_ref = f"p. {page_num}" if page_num else "notes"
                    excerpt = re.sub(r"\s+", " ", c["text_content"]).strip()[:190]
                    if len(excerpt) < 40:
                        continue
                    excerpt_lower = excerpt.lower()
                    present = [
                        _format_option(term)
                        for term in (t_terms + global_subjects)
                        if _is_valid_term(term)
                        and term.lower() in excerpt_lower
                        and not any(_terms_conflict(term, ua) for ua in used_answers_in_topic)
                    ]
                    if not present:
                        continue
                    answer = present[0]
                    distractors = self._pick_distractors(
                        answer=answer,
                        sentence_context=excerpt,
                        preferred_pool=global_subjects,
                        fallback_pool=[_format_option(x) for x in t_terms],
                        rng=rng,
                    )
                    if len(distractors) < 3:
                        continue
                    q_text = f"Which key concept is explicitly covered in this excerpt from {doc_name} ({page_ref}): \"{excerpt}...\"?"
                    if q_text in seen_questions:
                        continue
                    options = distractors[:3] + [answer]
                    rng.shuffle(options)
                    seen_questions.add(q_text)
                    used_answers_in_topic.append(answer)
                    topic_generated.append({
                        "topic_id": t_id,
                        "question_text": q_text,
                        "options": options,
                        "correct_option_index": options.index(answer),
                        "explanation": f"Source: {doc_name} ({page_ref}) explicitly discusses '{answer}'.",
                        "difficulty": "easy",
                        "provenance": "extracted",
                    })

            generated.extend(topic_generated)

        return generated

    def _pick_distractors(
        self,
        answer: str,
        sentence_context: str,
        preferred_pool: List[str],
        fallback_pool: List[str],
        rng: random.Random,
    ) -> List[str]:
        ctx_lower = sentence_context.lower()
        answer_words = len(answer.split())

        def eligible(candidate: str, chosen: List[str]) -> bool:
            if not candidate or len(candidate) < 3:
                return False
            if _terms_conflict(answer, candidate):
                return False
            if candidate.lower() in ctx_lower:
                return False
            if any(_terms_conflict(candidate, c) for c in chosen):
                return False
            return True

        pool = list(preferred_pool)
        rng.shuffle(pool)
        pool.sort(key=lambda c: abs(len(c.split()) - answer_words))

        chosen: List[str] = []
        for cand in pool:
            if eligible(cand, chosen):
                chosen.append(cand)
                if len(chosen) == 3:
                    return chosen

        fb = list(fallback_pool)
        rng.shuffle(fb)
        for cand in fb:
            if eligible(cand, chosen):
                chosen.append(cand)
                if len(chosen) == 3:
                    return chosen

        return chosen


book_quiz_generator = BookQuizGenerator()
