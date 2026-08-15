"""Resume parsing — pull text and skills out of an uploaded file.

Supports PDF (pypdf), DOCX (python-docx) and plain text. The extracted skills
and years-of-experience feed the relevancy score, so a good match reflects what
is actually on the candidate's resume, not only what they said out loud.

The heavy parsers are imported lazily: if a library isn't installed, that format
degrades to a clear message instead of crashing the whole app.
"""

import io
import re

# Matches "5 years", "5+ yrs", "over 7 years of experience", etc.
_YEARS_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+experience)?", re.I)


def extract_text(filename, data):
    """Return plain text from an uploaded resume (bytes `data`)."""
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return _pdf_text(data)
    if name.endswith(".docx"):
        return _docx_text(data)
    if name.endswith((".txt", ".md", ".rtf")):
        return data.decode("utf-8", errors="replace")
    # Unknown extension: try text, then PDF, then DOCX as a last resort.
    try:
        text = data.decode("utf-8")
        if text.strip():
            return text
    except UnicodeDecodeError:
        pass
    return _pdf_text(data) or _docx_text(data)


def _pdf_text(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        return "[Could not read PDF: install pypdf to enable resume parsing.]"
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


def _docx_text(data):
    try:
        import docx
    except ImportError:
        return "[Could not read DOCX: install python-docx to enable resume parsing.]"
    try:
        document = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in document.paragraphs)
    except Exception:
        return ""


def extract_years(text):
    """Largest plausible years-of-experience figure mentioned in the text."""
    if not text:
        return None
    vals = [int(m) for m in _YEARS_RE.findall(text) if 0 < int(m) <= 45]
    return max(vals) if vals else None


def extract_skills(text, vocabulary):
    """Skills from `vocabulary` that appear in the text (word-boundary match)."""
    if not text:
        return []
    low = text.lower()
    found = []
    for skill in vocabulary:
        s = skill.lower()
        # Word boundaries for alnum skills; substring for symbol-y ones (c++, c#).
        if re.search(r"[^\w+#]", s) or not s[-1].isalnum():
            if s in low:
                found.append(skill)
        elif re.search(r"\b" + re.escape(s) + r"\b", low):
            found.append(skill)
    # Preserve vocabulary order, drop dups.
    seen = set()
    return [x for x in found if not (x in seen or seen.add(x))]
