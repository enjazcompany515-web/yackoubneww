import os, json, io, csv, re
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

APP_NAME = "ENG / Yacoub Lamy"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "15"))
ALLOWED = {"pdf", "docx", "xlsx", "xls", "csv", "txt", "png", "jpg", "jpeg"}

app = FastAPI(title=APP_NAME, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=False,
    allow_methods=["*"], allow_headers=["*"]
)

def now():
    return datetime.now(timezone.utc).isoformat()

def db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured. Add a PostgreSQL connection string in Vercel Environment Variables.")
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, location TEXT,
            notes TEXT, created_at TEXT NOT NULL
        )""")
        con.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id BIGSERIAL PRIMARY KEY, project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            filename TEXT NOT NULL, content_type TEXT, file_data BYTEA NOT NULL,
            extracted_text TEXT, uploaded_at TEXT NOT NULL
        )""")
        con.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id BIGSERIAL PRIMARY KEY, project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            result JSONB NOT NULL, created_at TEXT NOT NULL
        )""")
        con.execute("""
        CREATE TABLE IF NOT EXISTS estimates (
            id BIGSERIAL PRIMARY KEY, project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            item_name TEXT NOT NULL, unit TEXT, quantity DOUBLE PRECISION NOT NULL,
            material TEXT, unit_cost DOUBLE PRECISION NOT NULL, source JSONB,
            checked_at TEXT NOT NULL, profit_pct DOUBLE PRECISION NOT NULL,
            vat_pct DOUBLE PRECISION NOT NULL, final_total DOUBLE PRECISION NOT NULL,
            cost_breakdown JSONB NOT NULL
        )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_documents_project ON documents(project_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_estimates_project ON estimates(project_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_analyses_project ON analyses(project_id)")

@app.on_event("startup")
def startup():
    if DATABASE_URL:
        init_db()

def extract_text(filename: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if ext == "txt":
            return data.decode("utf-8", errors="replace")[:200000]
        if ext == "csv":
            return data.decode("utf-8-sig", errors="replace")[:200000]
        if ext == "pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            return "\n".join((p.extract_text() or "") for p in reader.pages)[:200000]
        if ext == "docx":
            from docx import Document
            doc = Document(io.BytesIO(data))
            return "\n".join(p.text for p in doc.paragraphs)[:200000]
        if ext in ("xlsx", "xls"):
            import pandas as pd
            book = pd.ExcelFile(io.BytesIO(data))
            parts = []
            for sheet in book.sheet_names[:10]:
                frame = pd.read_excel(book, sheet_name=sheet).fillna("")
                parts.append(f"[Sheet: {sheet}]\n" + frame.to_csv(index=False))
            return "\n".join(parts)[:200000]
    except Exception as exc:
        return f"[Extraction error: {exc}]"
    if ext in ("png", "jpg", "jpeg"):
        return "[Image uploaded. OCR/drawing interpretation is not enabled in this deployment.]"
    return ""

def project_or_404(con, pid):
    row = con.execute("SELECT id FROM projects WHERE id=%s", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")

class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    location: str = ""
    notes: str = ""

class EstimateIn(BaseModel):
    item_name: str = Field(min_length=1, max_length=500)
    unit: str = "unit"
    quantity: float = Field(gt=0)
    material: str = ""
    material_cost: float = Field(ge=0)
    labor: float = Field(ge=0)
    equipment: float = Field(ge=0)
    transport: float = Field(ge=0)
    overhead: float = Field(ge=0)
    profit_pct: float = Field(ge=0, le=1000)
    vat_pct: float = Field(ge=0, le=100)

@app.get("/api/health")
def health():
    if not DATABASE_URL:
        return {"ok": False, "database": "missing", "message": "Configure DATABASE_URL"}
    try:
        with db() as con:
            con.execute("SELECT 1")
        return {"ok": True, "database": "connected"}
    except Exception as exc:
        return {"ok": False, "database": "error", "message": str(exc)}

@app.get("/api/projects")
def list_projects():
    try:
        with db() as con:
            rows = con.execute("""
                SELECT p.*,
                (SELECT COUNT(*) FROM documents d WHERE d.project_id=p.id) AS files_count,
                (SELECT COUNT(*) FROM estimates e WHERE e.project_id=p.id) AS items_count
                FROM projects p ORDER BY p.id DESC
            """).fetchall()
            return [dict(r) for r in rows]
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))

@app.post("/api/projects")
def create_project(body: ProjectIn):
    try:
        with db() as con:
            row = con.execute("""
                INSERT INTO projects(name,location,notes,created_at)
                VALUES(%s,%s,%s,%s) RETURNING *
            """, (body.name.strip(), body.location.strip(), body.notes.strip(), now())).fetchone()
            return dict(row)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))

@app.get("/api/projects/{pid}")
def get_project(pid: int):
    with db() as con:
        project_or_404(con, pid)
        p = con.execute("SELECT * FROM projects WHERE id=%s", (pid,)).fetchone()
        docs = con.execute("SELECT id,filename,content_type,uploaded_at FROM documents WHERE project_id=%s ORDER BY id DESC", (pid,)).fetchall()
        estimates = con.execute("SELECT * FROM estimates WHERE project_id=%s ORDER BY id DESC", (pid,)).fetchall()
        analyses = con.execute("SELECT * FROM analyses WHERE project_id=%s ORDER BY id DESC", (pid,)).fetchall()
        return {
            "project": dict(p),
            "documents": [dict(x) for x in docs],
            "estimates": [dict(x) for x in estimates],
            "analyses": [dict(x) for x in analyses]
        }

@app.post("/api/projects/{pid}/documents")
async def upload_documents(pid: int, files: list[UploadFile] = File(...)):
    saved = []
    with db() as con:
        project_or_404(con, pid)
        for f in files:
            name = (f.filename or "upload").replace("\\", "/").split("/")[-1]
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext not in ALLOWED:
                raise HTTPException(400, f"Unsupported file type: {name}")
            data = await f.read()
            if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
                raise HTTPException(413, f"{name} exceeds {MAX_UPLOAD_MB} MB")
            text = extract_text(name, data)
            row = con.execute("""
                INSERT INTO documents(project_id,filename,content_type,file_data,extracted_text,uploaded_at)
                VALUES(%s,%s,%s,%s,%s,%s) RETURNING id,filename,uploaded_at
            """, (pid, name, f.content_type, data, text, now())).fetchone()
            saved.append(dict(row))
    return {"saved": saved}

@app.get("/api/projects/{pid}/documents/{doc_id}")
def get_document_text(pid: int, doc_id: int):
    with db() as con:
        row = con.execute("""
            SELECT filename, extracted_text FROM documents
            WHERE id=%s AND project_id=%s
        """, (doc_id, pid)).fetchone()
        if not row:
            raise HTTPException(404, "Document not found")
        return dict(row)

@app.post("/api/projects/{pid}/estimates")
def create_estimate(pid: int, body: EstimateIn):
    unit_base = body.material_cost + body.labor + body.equipment + body.transport + body.overhead
    base_total = unit_base * body.quantity
    after_profit = base_total * (1 + body.profit_pct / 100)
    final_total = after_profit * (1 + body.vat_pct / 100)
    breakdown = {
        "material_per_unit": body.material_cost, "labor_per_unit": body.labor,
        "equipment_per_unit": body.equipment, "transport_per_unit": body.transport,
        "overheads_per_unit": body.overhead, "unit_base": unit_base,
        "quantity": body.quantity, "base_total": base_total,
        "profit_pct": body.profit_pct, "after_profit": after_profit,
        "vat_pct": body.vat_pct, "final_total": final_total
    }
    with db() as con:
        project_or_404(con, pid)
        row = con.execute("""
            INSERT INTO estimates(project_id,item_name,unit,quantity,material,unit_cost,source,
                checked_at,profit_pct,vat_pct,final_total,cost_breakdown)
            VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb)
            RETURNING *
        """, (pid, body.item_name.strip(), body.unit, body.quantity, body.material,
              unit_base, json.dumps({"type":"manual cost build-up"}), now(),
              body.profit_pct, body.vat_pct, final_total, json.dumps(breakdown))).fetchone()
        return {"estimate": dict(row), "breakdown": breakdown}

@app.delete("/api/projects/{pid}")
def delete_project(pid: int):
    with db() as con:
        project_or_404(con, pid)
        con.execute("DELETE FROM projects WHERE id=%s", (pid,))
    return {"deleted": True}

@app.post("/api/projects/{pid}/review")
def review_project(pid: int):
    if not GEMINI_API_KEY:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    with db() as con:
        project_or_404(con, pid)
        docs = con.execute("""
            SELECT filename, extracted_text FROM documents WHERE project_id=%s
        """, (pid,)).fetchall()
    if not docs:
        raise HTTPException(400, "Upload project documents first")
    content = "\n\n".join(
        f"DOCUMENT: {d['filename']}\n{d['extracted_text'] or '[No text extracted]'}"
        for d in docs
    )[:80000]
    prompt = (
        "You are a senior construction quantity surveyor and multidisciplinary "
        "engineering reviewer. Review the following project documents. Identify "
        "BOQ inconsistencies, missing information, quantity/unit conflicts, "
        "specification gaps, coordination risks and items requiring engineer "
        "verification. Do not invent quantities or prices. Return structured "
        "JSON with keys summary, findings (array), missing_information (array), "
        "risks (array), and recommendations (array). Respond in Arabic.\n\n" + content
    )
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-2.0-flash"))
        response = model.generate_content(prompt)
        raw = response.text or "{}"
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
        try:
            result = json.loads(cleaned)
        except Exception:
            result = {"summary": raw, "findings": [], "risks": [], "recommendations": []}
    except Exception as exc:
        raise HTTPException(502, f"Gemini review failed: {exc}")
    with db() as con:
        con.execute("INSERT INTO analyses(project_id,result,created_at) VALUES(%s,%s::jsonb,%s)",
                    (pid, json.dumps(result, ensure_ascii=False), now()))
    return result

@app.post("/api/material-price")
def material_price(payload: dict):
    if not GEMINI_API_KEY:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    material = str(payload.get("material", "")).strip()
    market = str(payload.get("market", "Egypt")).strip()
    if not material:
        raise HTTPException(400, "Material is required")
    prompt = (
        f"Give an indicative current reference price for construction material "
        f"'{material}' in '{market}'. Do not guess. If you cannot verify a "
        "credible price, return null. Return JSON only with unit_price (number or null), "
        "currency, unit, source_name, source_url, date_checked, confidence, notes. "
        "Clearly state that it is indicative and not a supplier quotation."
    )
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(os.getenv("GEMINI_MODEL", "gemini-2.0-flash"))
        response = model.generate_content(prompt)
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (response.text or "{}").strip(), flags=re.I)
        return json.loads(raw)
    except Exception as exc:
        raise HTTPException(502, f"Price lookup failed: {exc}")
