"""Document chunking and text extraction pipeline with book-scale PDF support."""

import re
import hashlib
from collections import Counter
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path
import pymupdf
from app.config import settings
from app.logging_config import logger


_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00ad": "",  # soft hyphen
    "\u200b": "",  # zero-width space
}


def compute_sha256(file_path: Path) -> str:
    """Compute SHA256 checksum of a file."""
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            sha.update(chunk)
    return sha.hexdigest()


def normalize_text(text: str) -> str:
    """Normalize extracted text by cleaning ligatures, hyphen wraps, tabs, and excess whitespace."""
    if not text:
        return ""
    for bad, good in _LIGATURES.items():
        text = text.replace(bad, good)
    # Rejoin words hyphenated across line breaks (e.g. "algo-\nrithm" -> "algorithm")
    text = re.sub(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})", r"\1\2", text)
    # Replace non-breaking spaces and tabs
    text = text.replace("\u00a0", " ").replace("\t", " ")
    # Remove non-printable control chars except newline
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Replace multiple spaces with a single space
    text = re.sub(r"[ ]{2,}", " ", text)
    # Collapse trailing spaces before newlines
    text = re.sub(r" +\n", "\n", text)
    # Normalize multiple newlines to double newlines (paragraph boundary)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_page_text_ordered(page: pymupdf.Page) -> str:
    """Extract text from a PDF page preserving block paragraph breaks."""
    blocks = page.get_text("blocks")
    if not blocks:
        return page.get_text("text") or ""

    # Filter text blocks (type == 0) and keep natural reading flow
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and (b[4] or "").strip()]
    if not text_blocks:
        return page.get_text("text") or ""

    # Sort primarily top-to-bottom; for side-by-side columns with wide horizontal separation, preserve column flow
    page_width = page.rect.width or 600.0
    is_two_column = False
    left_blocks = [b for b in text_blocks if b[2] < page_width * 0.49]
    right_blocks = [b for b in text_blocks if b[0] > page_width * 0.51]
    if len(left_blocks) >= 2 and len(right_blocks) >= 2:
        is_two_column = True

    if is_two_column:
        center_blocks = [b for b in text_blocks if b not in left_blocks and b not in right_blocks]
        # Top spanning headers first, then left column, then right column, then bottom spanning
        top_y = min(min(b[1] for b in left_blocks), min(b[1] for b in right_blocks))
        bot_y = max(max(b[3] for b in left_blocks), max(b[3] for b in right_blocks))
        top_span = sorted([b for b in center_blocks if b[3] <= top_y + 20], key=lambda b: (round(b[1], 1), b[0]))
        bot_span = sorted([b for b in center_blocks if b[1] >= bot_y - 20], key=lambda b: (round(b[1], 1), b[0]))
        mid_span = [b for b in center_blocks if b not in top_span and b not in bot_span]
        ordered = (
            top_span
            + sorted(left_blocks, key=lambda b: (round(b[1], 1), b[0]))
            + sorted(mid_span, key=lambda b: (round(b[1], 1), b[0]))
            + sorted(right_blocks, key=lambda b: (round(b[1], 1), b[0]))
            + bot_span
        )
    else:
        ordered = sorted(text_blocks, key=lambda b: (round(b[1], 1), b[0]))

    parts = []
    for b in ordered:
        lines = [ln.strip() for ln in b[4].splitlines() if ln.strip()]
        if not lines:
            continue
        merged: List[str] = []
        for ln in lines:
            is_bullet = bool(re.match(r"^(?:[•◦▪‣\-*]|\d+[.)])\s+", ln))
            if merged and not is_bullet:
                if len(merged[-1]) <= 70 and merged[-1].endswith(":"):
                    merged.append(ln)
                else:
                    merged[-1] = f"{merged[-1]} {ln}"
            else:
                merged.append(ln)
        parts.append("\n".join(merged))
    return "\n\n".join(parts)


def _strip_repeated_headers_footers(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove running page headers/footers and isolated page numbers across large multi-page books."""
    if len(pages) < 6:
        return pages

    first_lines: Counter[str] = Counter()
    last_lines: Counter[str] = Counter()

    for p in pages:
        lines = [ln.strip() for ln in p["text"].splitlines() if ln.strip()]
        if not lines:
            continue
        if len(lines[0]) <= 90:
            norm_first = re.sub(r"\d+", "#", lines[0].lower())
            first_lines[norm_first] += 1
        if len(lines) > 1 and len(lines[-1]) <= 90:
            norm_last = re.sub(r"\d+", "#", lines[-1].lower())
            last_lines[norm_last] += 1

    threshold = max(3, int(len(pages) * 0.40))
    repeated_headers = {k for k, v in first_lines.items() if v >= threshold}
    repeated_footers = {k for k, v in last_lines.items() if v >= threshold}

    cleaned_pages = []
    for p in pages:
        lines = p["text"].splitlines()
        # Trim leading/trailing empty lines while inspecting first/last non-empty lines
        non_empty_indices = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if non_empty_indices:
            first_idx = non_empty_indices[0]
            first_norm = re.sub(r"\d+", "#", lines[first_idx].strip().lower())
            if first_norm in repeated_headers or re.fullmatch(r"[\d\s\-–|ivxlcdm]+", lines[first_idx].strip().lower()):
                lines[first_idx] = ""

            if len(non_empty_indices) > 1:
                last_idx = non_empty_indices[-1]
                last_norm = re.sub(r"\d+", "#", lines[last_idx].strip().lower())
                if last_norm in repeated_footers or re.fullmatch(r"[\d\s\-–|ivxlcdm]+", lines[last_idx].strip().lower()):
                    lines[last_idx] = ""

        cleaned_pages.append({
            "page_number": p["page_number"],
            "text": normalize_text("\n".join(lines)),
        })
    return cleaned_pages


def extract_pdf_book(
    pdf_path: Path,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Dict[str, Any]:
    """
    Extract text page-by-page and Table of Contents metadata from a PDF (supports full books).
    Returns {"pages": [...], "toc": [...], "total_pages": int}.
    """
    pages_content: List[Dict[str, Any]] = []
    toc_entries: List[Dict[str, Any]] = []
    try:
        doc = pymupdf.open(pdf_path)
        if getattr(doc, "needs_pass", False):
            doc.close()
            raise ValueError("PDF is password-protected or encrypted and cannot be extracted without decryption.")

        total_pages = len(doc)
        try:
            raw_toc = doc.get_toc(simple=True) or []
            for item in raw_toc[:500]:
                if len(item) >= 3 and str(item[1]).strip():
                    toc_entries.append({
                        "level": int(item[0]),
                        "title": str(item[1]).strip()[:200],
                        "page": max(1, int(item[2])),
                    })
        except Exception as toc_err:
            logger.debug(f"Could not read PDF TOC for {pdf_path}: {toc_err}")

        for page_idx in range(total_pages):
            page = doc[page_idx]
            raw_text = _extract_page_text_ordered(page)
            pages_content.append({
                "page_number": page_idx + 1,
                "text": normalize_text(raw_text),
            })
            if on_progress and (page_idx % 15 == 0 or page_idx == total_pages - 1):
                on_progress(page_idx + 1, total_pages)
        doc.close()
    except ValueError:
        raise
    except Exception as e:
        logger.error(f"Failed to extract PDF {pdf_path}: {e}")
        raise ValueError(f"Could not read PDF: {str(e)}")

    pages_content = _strip_repeated_headers_footers(pages_content)
    return {
        "pages": pages_content,
        "toc": toc_entries,
        "total_pages": len(pages_content),
    }


def extract_text_from_pdf(pdf_path: Path) -> List[Dict[str, Any]]:
    """
    Extract text page-by-page using PyMuPDF.
    Returns list of {"page_number": int, "text": str}.
    """
    return extract_pdf_book(pdf_path)["pages"]


def extract_text_from_txt(txt_path: Path) -> List[Dict[str, Any]]:
    """Extract text from plain-text file."""
    try:
        with open(txt_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        return [{"page_number": 1, "text": normalize_text(text)}]
    except Exception as e:
        logger.error(f"Failed to read TXT {txt_path}: {e}")
        raise ValueError(f"Could not read TXT file: {str(e)}")


def _split_oversized_paragraph(para: str, target_words: int, max_words: int) -> List[str]:
    """Split a long single-block paragraph along sentence boundaries (or word windows if unpunctuated)."""
    words = para.split()
    if len(words) <= max_words:
        return [para]

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", para) if s.strip()]
    if len(sentences) <= 1:
        # Unpunctuated block: slice into target_words segments cleanly
        return [" ".join(words[i:i + target_words]) for i in range(0, len(words), target_words)]

    segments: List[str] = []
    buf: List[str] = []
    for sent in sentences:
        sent_words = sent.split()
        if len(sent_words) > max_words:
            if buf:
                segments.append(" ".join(buf))
                buf = []
            segments.extend(
                " ".join(sent_words[i:i + target_words])
                for i in range(0, len(sent_words), target_words)
            )
            continue

        if len(buf) + len(sent_words) > target_words and buf:
            segments.append(" ".join(buf))
            buf = list(sent_words)
        else:
            buf.extend(sent_words)

    if buf:
        segments.append(" ".join(buf))
    return segments


def chunk_document(
    pages: List[Dict[str, Any]],
    target_words: int = settings.CHUNK_TARGET_WORDS,
    min_words: int = settings.CHUNK_MIN_WORDS,
    max_words: int = settings.CHUNK_MAX_WORDS,
    overlap_words: int = settings.CHUNK_OVERLAP_WORDS,
) -> List[Dict[str, Any]]:
    """
    Paragraph-aware chunking preserving page metadata and splitting oversized PDF blocks.
    Splits text along paragraph boundaries and joins sentences to achieve target word count.
    """
    chunks: List[Dict[str, Any]] = []
    chunk_index = 0

    for page_data in pages:
        page_num = page_data["page_number"]
        page_text = page_data["text"]
        if not page_text or len(page_text.strip()) == 0:
            continue

        raw_paragraphs = [p.strip() for p in page_text.split("\n\n") if p.strip()]
        paragraphs: List[str] = []
        for p in raw_paragraphs:
            paragraphs.extend(_split_oversized_paragraph(p, target_words=target_words, max_words=max_words))

        current_paras: List[str] = []
        current_word_count = 0
        current_start_char = 0

        for para in paragraphs:
            para_words = para.split()
            if not para_words:
                continue

            # If adding this paragraph exceeds max_words (or target_words once already substantial), flush chunk
            if (current_word_count + len(para_words) > max_words and current_word_count >= min_words) or (
                current_word_count >= target_words and current_word_count + len(para_words) > int(target_words * 1.35)
            ):
                chunk_str = "\n\n".join(current_paras)
                chunks.append({
                    "chunk_index": chunk_index,
                    "text_content": chunk_str,
                    "word_count": current_word_count,
                    "page_number": page_num,
                    "start_char": current_start_char,
                    "end_char": current_start_char + len(chunk_str),
                })
                chunk_index += 1
                current_start_char += len(chunk_str) + 1
                if overlap_words > 0 and overlap_words < current_word_count:
                    tail_words = chunk_str.split()[-overlap_words:]
                    current_paras = [" ".join(tail_words)]
                    current_word_count = len(tail_words)
                else:
                    current_paras = []
                    current_word_count = 0

            current_paras.append(para)
            current_word_count += len(para_words)

        # Flush any remaining words for the page
        if current_word_count >= min_words:
            chunk_str = "\n\n".join(current_paras)
            chunks.append({
                "chunk_index": chunk_index,
                "text_content": chunk_str,
                "word_count": current_word_count,
                "page_number": page_num,
                "start_char": current_start_char,
                "end_char": current_start_char + len(chunk_str),
            })
            chunk_index += 1
        elif current_paras and chunks:
            # Append short trailing fragment (e.g. from same or adjacent page) if within max bounds
            last_chunk = chunks[-1]
            if last_chunk["word_count"] + current_word_count <= max_words + 60:
                last_chunk["text_content"] += "\n\n" + "\n\n".join(current_paras)
                last_chunk["word_count"] += current_word_count
            else:
                chunk_str = "\n\n".join(current_paras)
                chunks.append({
                    "chunk_index": chunk_index,
                    "text_content": chunk_str,
                    "word_count": current_word_count,
                    "page_number": page_num,
                    "start_char": current_start_char,
                    "end_char": current_start_char + len(chunk_str),
                })
                chunk_index += 1

    return chunks
