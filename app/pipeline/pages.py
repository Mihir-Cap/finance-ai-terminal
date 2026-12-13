import pymupdf as fitz
import hashlib
import json
import os

def pdf_to_pages(path: str, cache_dir: str = "cache") -> tuple[str, list]:
    # 1. Hash the PDF file to create a unique, tamper-proof fingerprint
    with open(path, "rb") as f:
        pdf_hash = hashlib.sha256(f.read()).hexdigest()[:16]
    
    out_dir = os.path.join(cache_dir, pdf_hash)
    out_file = os.path.join(out_dir, "pages.json")
    
    # 2. Return cached version if we already processed this exact PDF
    if os.path.exists(out_file):
        with open(out_file, "r", encoding="utf-8") as f:
            return pdf_hash, json.load(f)
    
    # 3. Otherwise, shred the PDF page by page
    doc = fitz.open(path)
    pages = [{"page": i + 1, "text": p.get_text()} for i, p in enumerate(doc)]
    
    # 4. Save to cache directory
    os.makedirs(out_dir, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(pages, f, indent=2)
        
    return pdf_hash, pages