"""
Text extraction from uploaded PDF and DOCX files.
Includes magic bytes verification, corrupted/password-protected file handling,
scanned-image detection, and robust annotation offset mapping.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Tuple


MAX_EXTRACT_CHARS = 12000  # Cap at ~10 pages of text for model safety


def validate_file_signature(file_bytes: bytes, filename: str) -> str:
    """
    Validate magic bytes / file signature to ensure the file contents
    match a legitimate PDF or DOCX file (prevents renamed .exe or .png attacks).
    Returns 'pdf' or 'docx', or raises ValueError with a friendly message.
    """
    if len(file_bytes) < 4:
        raise ValueError("The uploaded file is empty or corrupted. Please upload a valid resume.")

    # PDF magic byte check (%PDF)
    if file_bytes.startswith(b"%PDF"):
        return "pdf"

    # Check for presentation slides (.ppt / .pptx / .odp)
    fn_lower = (filename or "").lower()
    if fn_lower.endswith((".ppt", ".pptx", ".pps", ".ppsx", ".key", ".odp")):
        raise ValueError(
            "Presentation slides (.ppt/.pptx) are not accepted. Resume Roast only grades candidate resumes in PDF or Word (DOCX) format."
        )

    # DOCX magic byte check (Zip container PK\x03\x04 or PK\x05\x06 or PK\x07\x08)
    if file_bytes.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        # Verify it actually contains Word document structure, not PowerPoint or Excel
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                namelist = zf.namelist()
                if any(name.startswith("ppt/") for name in namelist):
                    raise ValueError(
                        "Presentation slides (.ppt/.pptx) are not accepted. Resume Roast only grades candidate resumes in PDF or Word (DOCX) format."
                    )
                if any(name.startswith("xl/") for name in namelist):
                    raise ValueError(
                        "Spreadsheets (.xls/.xlsx) are not accepted. Resume Roast only grades candidate resumes in PDF or Word (DOCX) format."
                    )
                if "word/document.xml" in namelist:
                    return "docx"
        except ValueError:
            raise
        except Exception:
            raise ValueError(
                "This Word document appears corrupted or invalid. Try re-exporting it from Word or Google Docs."
            )
        raise ValueError(
            "This file appears to be a zip archive or non-Word document. Please upload your resume in PDF or standard DOCX format."
        )

    # If extension claims to be pdf/docx but signature fails:
    if fn_lower.endswith(".pdf"):
        raise ValueError(
            "This file has a .pdf extension, but does not appear to be a valid PDF. Make sure it wasn't renamed from another format."
        )
    elif fn_lower.endswith(".docx"):
        raise ValueError(
            "This file has a .docx extension, but does not appear to be a valid Word document. Make sure it wasn't renamed from another format."
        )
    else:
        raise ValueError("Only PDF and DOCX formats are accepted. Please upload a valid document.")


def extract_text_from_pdf(file_bytes: bytes) -> tuple[str, bool]:
    """
    Extract text from PDF bytes using pdfplumber.
    Returns (extracted_text, was_truncated).
    Catches password-protected or unreadable PDFs cleanly.
    """
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        raise RuntimeError("pdfplumber is not installed on server.")

    text_parts: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            # Check for encrypted / password protected PDF
            if getattr(pdf, "is_encrypted", False):
                raise ValueError(
                    "This PDF is password-protected. Please remove the password protection and upload again."
                )

            if len(pdf.pages) == 0:
                raise ValueError("This PDF does not contain any pages. Please upload a valid resume.")

            for page_idx, page in enumerate(pdf.pages):
                try:
                    page_text = page.extract_text(x_tolerance=3, y_tolerance=3)
                    if page_text and page_text.strip():
                        text_parts.append(page_text.strip())
                except Exception:
                    continue

    except ValueError:
        raise
    except Exception as e:
        err_msg = str(e).lower()
        if "password" in err_msg or "encrypt" in err_msg:
            raise ValueError(
                "This PDF is password-protected. Please remove the password protection and upload again."
            )
        raise ValueError(
            "Couldn't read that PDF — it may be damaged or formatted unusually. Try exporting it fresh from Word or Docs."
        )

    full_text = "\n\n".join(text_parts).strip()

    # Detect scanned image PDF with no selectable text
    if len(full_text) < 100 or len(full_text.split()) < 20:
        raise ValueError(
            "Couldn't extract readable text from this PDF. Make sure your resume is an exported text PDF, not a scanned image or photo."
        )

    was_truncated = False
    if len(full_text) > MAX_EXTRACT_CHARS:
        truncated = full_text[:MAX_EXTRACT_CHARS]
        if "\n" in truncated:
            chopped = truncated.rsplit("\n", 1)[0]
            full_text = chopped if chopped.strip() else truncated
        else:
            full_text = truncated
        was_truncated = True

    return full_text, was_truncated


def extract_text_from_docx(file_bytes: bytes) -> tuple[str, bool]:
    """
    Extract text from DOCX bytes using python-docx.
    Returns (extracted_text, was_truncated).
    """
    try:
        from docx import Document  # type: ignore
    except ImportError:
        raise RuntimeError("python-docx is not installed on server.")

    try:
        doc = Document(io.BytesIO(file_bytes))
    except Exception:
        raise ValueError(
            "Couldn't read that DOCX file. Try re-saving or exporting it as a PDF from Word or Google Docs."
        )

    lines: list[str] = []
    # Extract from paragraphs
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            lines.append(text)
        else:
            if lines and lines[-1] != "":
                lines.append("")

    # Also extract from tables if paragraphs were sparse (deduplicate merged cells by XML element, not text)
    for table in doc.tables:
        for row in table.rows:
            seen_tcs = set()
            row_texts: list[str] = []
            for cell in row.cells:
                tc_id = id(getattr(cell, "_tc", cell))
                if tc_id in seen_tcs:
                    continue
                seen_tcs.add(tc_id)
                ctext = cell.text.strip()
                if ctext:
                    row_texts.append(ctext)
            if row_texts:
                lines.append(" | ".join(row_texts))

    full_text = "\n".join(lines).strip()

    # Detect image-only / empty DOCX
    if len(full_text) < 100 or len(full_text.split()) < 20:
        raise ValueError(
            "This Word document doesn't contain enough readable text. Ensure your resume content is written as text rather than embedded in images."
        )

    was_truncated = False
    if len(full_text) > MAX_EXTRACT_CHARS:
        truncated = full_text[:MAX_EXTRACT_CHARS]
        if "\n" in truncated:
            chopped = truncated.rsplit("\n", 1)[0]
            full_text = chopped if chopped.strip() else truncated
        else:
            full_text = truncated
        was_truncated = True

    return full_text, was_truncated


def extract_text(filename: str, content_type: str, file_bytes: bytes) -> tuple[str, bool]:
    """
    Validate signature and dispatch to the correct extractor.
    Returns (extracted_text, was_truncated).
    """
    doc_type = validate_file_signature(file_bytes, filename)

    if doc_type == "pdf":
        return extract_text_from_pdf(file_bytes)
    elif doc_type == "docx":
        return extract_text_from_docx(file_bytes)
    else:
        raise ValueError("Unsupported file type. Please upload a PDF or DOCX file.")


def map_quoted_text_to_offsets(
    quoted_texts: list[str], full_text: str
) -> list[tuple[int | None, int | None]]:
    """
    Find substring offsets for quoted_text values.
    Uses multi-stage matching: exact match -> case-insensitive -> normalized whitespace -> fuzzy fallback.
    Never crashes; returns (None, None) if no reliable match is found.
    """
    offsets: list[tuple[int | None, int | None]] = []
    lower_full = full_text.lower()

    for qt in quoted_texts:
        if not qt or not isinstance(qt, str):
            offsets.append((None, None))
            continue

        clean_qt = qt.strip().strip('"\'')
        if not clean_qt:
            offsets.append((None, None))
            continue

        # 1. Exact case-insensitive match (regex preserves original string indices across Unicode case folding)
        m_exact = re.search(re.escape(clean_qt), full_text, re.IGNORECASE)
        if m_exact:
            offsets.append((m_exact.start(), m_exact.end()))
            continue

        # 2. Match with normalized whitespace regex across full_text
        words = clean_qt.split()
        if words:
            pattern = r"\s+".join(re.escape(w) for w in words)
            m = re.search(pattern, full_text, re.IGNORECASE)
            if m:
                offsets.append((m.start(), m.end()))
                continue

        # 3. Substring match on first 30 chars
        if len(clean_qt) > 30:
            sub = clean_qt[:30].lower()
            sub_idx = lower_full.find(sub)
            if sub_idx != -1:
                offsets.append((sub_idx, min(len(full_text), sub_idx + len(clean_qt))))
                continue

        # Fallback: model paraphrased, drop annotation positioning safely
        offsets.append((None, None))

    return offsets

