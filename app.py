```python
import os
import re
import json
import sqlite3
import secrets
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from document_reader import extract_file
from ai_services import review_project, search_material_price


# =====================================================
# 1. CONFIGURATION
# =====================================================

load_dotenv()

APP_DIR = Path(__file__).parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(APP_DIR / "data")))
UPLOAD_DIR = DATA_DIR / "uploads"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DB = Path(os.getenv(
    "DATABASE_PATH",
    str(DATA_DIR / "eng_yacoub.db")
))

MAX_FILE_SIZE = int(
    os.getenv("MAX_FILE_SIZE_MB", "20")
) * 1024 * 1024

ALLOWED_EXTENSIONS = {
    "pdf", "docx", "doc", "xlsx", "xls",
    "csv", "png", "jpg", "jpeg", "tif", "tiff"
}

st.set_page_config(
    page_title="ENG / Yacoub Lamy",
    page_icon="🏗️",
    layout="wide"
)


# =====================================================
# 2. LANGUAGES
# =====================================================

LANGS = {
    "ar": {
        "dashboard": "لوحة التحكم",
        "new": "مشروع جديد",
        "history": "المشاريع السابقة",
        "review": "مراجعة وتحليل AI",
        "pricing": "تسعير البنود",
        "settings": "الإعدادات",
        "projects": "إجمالي المشروعات",
        "files": "الملفات المرفوعة",
        "items": "البنود المسعّرة",
        "recent": "أحدث المشروعات",
        "name": "اسم المشروع",
        "location": "الموقع / المحافظة",
        "notes": "ملاحظات",
        "create": "إنشاء المشروع",
        "upload": "رفع ملفات المشروع",
        "savefiles": "حفظ الملفات",
        "select": "اختر المشروع",
        "item": "وصف بند المقايسة",
        "material": "الخامة / العنصر",
        "unit": "الوحدة",
        "qty": "الكمية",
        "market": "السوق / المحافظة",
        "profit": "نسبة الربح %",
"vat": "ضريبة القيمة المضافة %",
