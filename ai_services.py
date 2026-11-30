import os, json, requests
from google import genai
from google.genai import types

def _gemini_client():
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY غير مضبوط في ملف البيئة.")
    return genai.Client(api_key=key)

def _json_from_response(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n",1)[-1].rsplit("```",1)[0].strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end+1]
    return json.loads(text)

def review_project(documents):
    """Review extracted text and a small sample of drawing/image pages with Gemini vision."""
    try:
        from pathlib import Path
        import fitz
        client = _gemini_client()
        content = []
        visual_count = 0
        for d in documents:
            body = (d.get("extracted_text") or "")[:18000]
            content.append(f"اسم الملف: {d['filename']}\nمحتوى مستخرج:\n{body}")
            raw_path = d.get("stored_path")
            if not raw_path:
                continue
            path = Path(raw_path)
            if not path.exists():
                continue
            ext = path.suffix.lower()
            try:
                if ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff"} and visual_count < 8:
                    mime = "image/png" if ext == ".png" else "image/jpeg"
                    content.append(f"صورة/رسمة مرفقة من الملف: {d['filename']}")
                    content.append(types.Part.from_bytes(data=path.read_bytes(), mime_type=mime))
                    visual_count += 1
                elif ext == ".pdf" and visual_count < 8:
                    pdf = fitz.open(path)
                    # Only send pages with little/no selectable text: these are likely scans/drawings.
                    for page_no, page in enumerate(pdf):
                        if visual_count >= 8:
                            break
                        page_text = page.get_text("text").strip()
                        # Include scanned pages and vector-heavy plan sheets (many CAD line drawings).
                        is_visual_sheet = len(page_text) < 250 or len(page.get_drawings()) > 15 or len(page.get_images()) > 0
                        if is_visual_sheet:
                            pix = page.get_pixmap(matrix=fitz.Matrix(1.25, 1.25), alpha=False)
                            content.append(f"صفحة مرئية من PDF: {d['filename']} — الصفحة {page_no + 1}")
                            content.append(types.Part.from_bytes(data=pix.tobytes("png"), mime_type="image/png"))
                            visual_count += 1
            except Exception as image_error:
                content.append(f"تعذر إرفاق الصورة من {d['filename']}: {image_error}")
        prompt = """
أنت مساعد مراجعة مستندات ومقايسات لمشروعات المقاولات في مصر، وتغطي المدني والمعماري والكهرباء والميكانيكا.
راجع النصوص والصور/الرسومات المرفقة، واربط البنود المتشابهة بين الملفات عند وجود دليل واضح.
افحص اختلاف الكميات والوحدات، تكرار البنود، بنود بلا مواصفات، تعارض المواصفات، نواقص محتملة، الأرقام الظاهرة،
والتعارضات الواضحة بين وصف البند والرسومات. في الصور، صف ما يمكن قراءته فقط؛ لا تخمن أبعاداً أو رموزاً غير واضحة.
لا تعتبر اختلافاً بين مستندين خطأ مؤكداً قبل ذكر احتمال اختلاف النطاق أو الإصدار. ميّز بين (خطأ محتمل)، (ملاحظة)، و(يحتاج مراجعة مهندس).
أعد JSON فقط بالمفاتيح:
summary (ملخص عربي), issues (قائمة ولكل عنصر severity, discipline, description, files, evidence, recommendation),
cross_references (روابط بين البنود والملفات), drawing_observations (ملاحظات مرئية على الرسومات), limitations (قيود التحليل).
اذكر أن النتائج مراجعة مساعدة وليست اعتماداً هندسياً نهائياً أو حصر كميات معتمداً.
"""
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=[prompt] + content,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1)
        )
        result = _json_from_response(response.text)
        result["visual_pages_reviewed"] = visual_count
        return result
    except Exception as e:
        return {"error": str(e), "message": "تعذر إكمال المراجعة. تحقق من مفتاح Gemini واتصال الإنترنت."}

def search_material_price(material, location="مصر"):
    """
    Uses Google Programmable Search to collect public price pages, then asks Gemini
    to extract a cautious indicative price. Search results are not supplier quotes.
    """
    try:
        google_key = os.getenv("GOOGLE_API_KEY")
        cse_id = os.getenv("GOOGLE_CSE_ID")
        if not google_key or not cse_id:
            raise RuntimeError("يلزم ضبط GOOGLE_API_KEY و GOOGLE_CSE_ID للبحث.")
        query = f"{material} سعر اليوم {location} جنيه مصر"
        r = requests.get("https://www.googleapis.com/customsearch/v1",
            params={"key": google_key, "cx": cse_id, "q": query, "num": 8}, timeout=25)
        r.raise_for_status()
        items = r.json().get("items", [])
        sources = [{"title": x.get("title"), "snippet": x.get("snippet"), "link": x.get("link")} for x in items]
        if not sources:
            return {"error":"لم تظهر نتائج بحث مناسبة", "sources":[]}
        client = _gemini_client()
        prompt = f"""
حلل نتائج البحث التالية لتقدير سعر سوق استرشادي في مصر للخامة: {material}.
لا تستخدم معلومات خارج النتائج ولا تخترع سعراً. إذا لم يوجد سعر واضح وحديث، اجعل unit_price=null.
أعد JSON فقط بهذه المفاتيح:
material, unit_price (رقم بالجنيه المصري للوحدة المناسبة أو null), currency ("EGP"),
unit (وحدة السعر كما وردت), price_date (تاريخ السعر إن ظهر وإلا "غير محدد"),
location, confidence ("high/medium/low"), notes (تحفظات بالعربية),
sources (قائمة روابط وعناوين المصادر المستخدمة).
فرّق بين سعر الطن وسعر الشيكارة، وبين السعر شامل/غير شامل النقل أو الضريبة إن أمكن.
نتائج البحث:
{json.dumps(sources, ensure_ascii=False)}
"""
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL","gemini-2.5-flash"),
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1)
        )
        data = _json_from_response(response.text)
        data["search_query"] = query
        data["search_results"] = sources
        return data
    except Exception as e:
        return {"error": str(e), "unit_price": None}
