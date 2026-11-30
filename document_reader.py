from pathlib import Path

def extract_file(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        import fitz
        doc = fitz.open(path)
        pages = []
        for i, page in enumerate(doc):
            txt = page.get_text("text")
            if txt.strip():
                pages.append(f"\n[صفحة {i+1}]\n{txt}")
            else:
                pages.append(f"\n[صفحة {i+1}: لا يوجد نص قابل للاستخراج؛ قد تكون صورة/رسم ممسوح]")
        return "\n".join(pages)
    if ext == ".docx":
        from docx import Document
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.replace("\n"," ") for cell in row.cells))
        return "\n".join(parts)
    if ext == ".doc":
        return "ملف DOC قديم: يُرجى حفظه بصيغة DOCX ثم إعادة رفعه."
    if ext in [".xlsx", ".xls"]:
        import pandas as pd
        book = pd.ExcelFile(path)
        chunks = []
        for sheet in book.sheet_names:
            df = pd.read_excel(path, sheet_name=sheet, header=None).fillna("")
            chunks.append(f"\n[ورقة: {sheet}]\n" + df.astype(str).to_csv(index=False, header=False))
        return "\n".join(chunks)
    if ext == ".csv":
        return path.read_text(encoding="utf-8-sig", errors="ignore")
    if ext in [".png", ".jpg", ".jpeg", ".tif", ".tiff"]:
        return "ملف صورة/رسم؛ يحتاج تحليل بصري/OCR عبر نموذج يدعم الصور."
    return "نوع ملف غير مدعوم."
