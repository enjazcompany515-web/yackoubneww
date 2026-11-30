import os, json, sqlite3, hashlib, secrets, re, io
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from document_reader import extract_file
from ai_services import review_project, search_material_price

load_dotenv()
APP_DIR = Path(__file__).parent
DATA_DIR = Path(os.getenv('DATA_DIR', APP_DIR / 'data'))
UPLOAD_DIR = DATA_DIR / 'uploads'
DATA_DIR.mkdir(parents=True, exist_ok=True); UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB = Path(os.getenv('DATABASE_PATH', DATA_DIR / 'eng_yacoub.db'))
LANGS = {
'ar': {'dir':'rtl','tag':'العربية','dashboard':'لوحة التحكم','new':'مشروع جديد','history':'المشاريع السابقة','review':'مراجعة وتحليل AI','pricing':'تسعير البنود','settings':'الإعدادات','logout':'تسجيل الخروج','welcome':'نظام إدارة وتحليل وتسعير مشروعات المقاولات','projects':'إجمالي المشروعات','files':'الملفات المرفوعة','items':'البنود المسعّرة','recent':'أحدث المشروعات','create':'إنشاء مشروع','name':'اسم المشروع','location':'الموقع / المحافظة','notes':'ملاحظات','submit':'حفظ المشروع','upload':'رفع ملفات المشروع','savefiles':'حفظ الملفات','select':'اختر المشروع','runreview':'ابدأ المراجعة بالذكاء الاصطناعي','item':'وصف بند المقايسة','material':'الخامة / العنصر','unit':'الوحدة','qty':'الكمية','market':'السوق / المحافظة','profit':'نسبة الربح %','vat':'ضريبة القيمة المضافة %','searchcalc':'ابحث واحسب التكلفة','materialcost':'تكلفة الخامات للوحدة','labor':'العمالة للوحدة','equipment':'المعدات للوحدة','transport':'النقل والمصاريف الأخرى للوحدة','overhead':'مصروفات غير مباشرة للوحدة','base':'التكلفة الأساسية','afterprofit':'بعد الربح','final':'السعر النهائي شامل الضريبة','saved':'تم حفظ التسعير في المشروع','no_projects':'لا توجد مشروعات بعد. أنشئ أول مشروع.','no_docs':'ارفع ملفات المشروع أولاً.','upload_hint':'PDF وDOCX وXLSX وCSV وصور JPG/PNG. حد الملف يعتمد على إعداد الاستضافة.','language':'اللغة','admin':'حساب إداري واحد','secure':'لا ترفع مفاتيح API أو ملف .env إلى GitHub.','export':'تصدير تقرير البنود CSV','analysis_note':'المراجعة مساعدة وليست اعتماداً هندسياً نهائياً. راجع الرسومات والكميات والأسعار بنفسك قبل التعاقد.'},
'en': {'dir':'ltr','tag':'English','dashboard':'Dashboard','new':'New project','history':'Previous projects','review':'AI review & coordination','pricing':'Item pricing','settings':'Settings','logout':'Log out','welcome':'Construction project management, document review and estimating','projects':'Total projects','files':'Uploaded files','items':'Priced items','recent':'Recent projects','create':'Create project','name':'Project name','location':'Location / governorate','notes':'Notes','submit':'Save project','upload':'Upload project documents','savefiles':'Save files','select':'Select project','runreview':'Run AI review','item':'BOQ item description','material':'Material / resource','unit':'Unit','qty':'Quantity','market':'Market / governorate','profit':'Profit %','vat':'VAT %','searchcalc':'Find reference price & calculate','materialcost':'Material cost per unit','labor':'Labor per unit','equipment':'Equipment per unit','transport':'Transport & other cost per unit','overhead':'Overheads per unit','base':'Base cost','afterprofit':'After profit','final':'Final price incl. VAT','saved':'Estimate saved to project','no_projects':'No projects yet. Create your first project.','no_docs':'Upload project documents first.','upload_hint':'PDF, DOCX, XLSX, CSV and JPG/PNG images. Upload limits depend on hosting.','language':'Language','admin':'Public access — no sign-in','secure':'Never commit API keys or your .env file to GitHub.','export':'Export item report CSV','analysis_note':'AI review is advisory, not final engineering approval. Verify drawings, quantities and prices before contracting.'}}

st.set_page_config(page_title='ENG / Yacoub Lamy', page_icon='🏗️', layout='wide')

def db():
    con=sqlite3.connect(DB, timeout=30); con.row_factory=sqlite3.Row; con.execute('PRAGMA foreign_keys=ON'); return con

def init_db():
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,location TEXT,notes TEXT,created_at TEXT NOT NULL)''')
        c.execute('''CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,filename TEXT NOT NULL,stored_path TEXT NOT NULL,extracted_text TEXT,uploaded_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE)''')
        c.execute('''CREATE TABLE IF NOT EXISTS analyses(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,result TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE)''')
        c.execute('''CREATE TABLE IF NOT EXISTS estimates(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id INTEGER NOT NULL,item_name TEXT NOT NULL,unit TEXT,quantity REAL,material TEXT,unit_cost REAL,source TEXT,checked_at TEXT,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE)''')
        cols={r['name'] for r in c.execute('PRAGMA table_info(estimates)').fetchall()}
        for name, typ in [('profit_pct','REAL DEFAULT 0'),('vat_pct','REAL DEFAULT 0'),('final_total','REAL DEFAULT 0'),('cost_breakdown','TEXT')]:
            if name not in cols: c.execute(f'ALTER TABLE estimates ADD COLUMN {name} {typ}')

init_db()
if 'lang' not in st.session_state: st.session_state.lang='ar'
with st.sidebar:
    st.title('🏗️ ENG / Yacoub Lamy')
    st.session_state.lang=st.radio('Language / اللغة',['ar','en'],index=0 if st.session_state.lang=='ar' else 1,horizontal=True,format_func=lambda x:'العربية' if x=='ar' else 'English')
T=LANGS[st.session_state.lang]
with st.sidebar:
    page=st.radio('Navigation / القائمة',[T['dashboard'],T['new'],T['history'],T['review'],T['pricing'],T['settings']])
    st.caption('Public access / دخول عام بدون تسجيل')

def projects():
    with db() as c: return c.execute('SELECT * FROM projects ORDER BY id DESC').fetchall()

def choose_project():
    ps=projects()
    if not ps: st.info(T['no_projects']); return None
    opts={f"{p['name']} — #{p['id']}":p['id'] for p in ps}
    return opts[st.selectbox(T['select'],list(opts))]

def project_details(pid):
    with db() as c:
        p=c.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
        docs=c.execute('SELECT * FROM documents WHERE project_id=? ORDER BY id DESC',(pid,)).fetchall()
        est=c.execute('SELECT * FROM estimates WHERE project_id=? ORDER BY id DESC',(pid,)).fetchall()
        ana=c.execute('SELECT * FROM analyses WHERE project_id=? ORDER BY id DESC',(pid,)).fetchall()
    if not p:return
    st.subheader(p['name']); st.caption(f"{p['location'] or '—'} | {p['created_at']}"); st.write(p['notes'] or '')
    a,b,d=st.columns(3); a.metric(T['files'],len(docs)); b.metric(T['items'],len(est)); d.metric('AI reviews',len(ana))
    with st.expander('Documents / الملفات',expanded=True):
        for x in docs: st.write(f"📄 {x['filename']} · {x['uploaded_at']}")
        if not docs: st.caption('—')
    with st.expander('Estimates / التسعير'):
        if est:
            df=pd.DataFrame([dict(x) for x in est]); st.dataframe(df[['item_name','unit','quantity','unit_cost','profit_pct','vat_pct','final_total','checked_at']],use_container_width=True)
            csv=df.to_csv(index=False).encode('utf-8-sig')
            st.download_button(T['export'],csv,file_name=f'project_{pid}_estimates.csv',mime='text/csv')
        else: st.caption('—')
    with st.expander('Latest AI review / آخر مراجعة'):
        if ana:
            try: st.json(json.loads(ana[0]['result']))
            except: st.write(ana[0]['result'])
        else: st.caption('—')

if page==T['dashboard']:
    st.title(T['dashboard']); ps=projects()
    with db() as c:
        nd=c.execute('SELECT COUNT(*) FROM documents').fetchone()[0]; ne=c.execute('SELECT COUNT(*) FROM estimates').fetchone()[0]
        total=c.execute('SELECT COALESCE(SUM(final_total),0) FROM estimates').fetchone()[0]
    a,b,d,e=st.columns(4); a.metric(T['projects'],len(ps)); b.metric(T['files'],nd); d.metric(T['items'],ne); e.metric('Saved estimate total',f'{total:,.2f} EGP')
    st.subheader(T['recent'])
    for p in ps[:8]:
        with st.container(border=True): st.write(f"**{p['name']}**"); st.caption(f"{p['location'] or '—'} · {p['created_at']}")
    if not ps: st.info(T['no_projects'])

elif page==T['new']:
    st.title(T['new'])
    with st.form('create_project'):
        name=st.text_input(T['name']); location=st.text_input(T['location']); notes=st.text_area(T['notes'])
        create=st.form_submit_button(T['submit'])
    if create:
        if not name.strip(): st.error('Project name is required / اسم المشروع مطلوب')
        else:
            with db() as c: pid=c.execute('INSERT INTO projects(name,location,notes,created_at) VALUES(?,?,?,?)',(name.strip(),location.strip(),notes.strip(),datetime.now().isoformat(timespec='minutes'))).lastrowid
            st.session_state.current_project=pid; st.success('Created / تم إنشاء المشروع')
    with db() as c: latest=c.execute('SELECT id FROM projects ORDER BY id DESC LIMIT 1').fetchone()
    pid=st.session_state.get('current_project') or (latest['id'] if latest else None)
    if pid:
        st.divider(); st.subheader(T['upload']); st.caption(T['upload_hint'])
        uploads=st.file_uploader(T['upload'],type=['pdf','docx','doc','xlsx','xls','csv','png','jpg','jpeg','tif','tiff'],accept_multiple_files=True)
        if st.button(T['savefiles'],disabled=not uploads):
            folder=UPLOAD_DIR/str(pid); folder.mkdir(parents=True,exist_ok=True); saved=0
            for f in uploads:
                safe=re.sub(r'[^A-Za-z0-9._-]+','_',Path(f.name).name); path=folder/f'{secrets.token_hex(5)}_{safe}'; path.write_bytes(f.getbuffer())
                try: txt=extract_file(path)
                except Exception as ex: txt=f'[Extraction error: {ex}]'
                with db() as c: c.execute('INSERT INTO documents(project_id,filename,stored_path,extracted_text,uploaded_at) VALUES(?,?,?,?,?)',(pid,f.name,str(path),txt,datetime.now().isoformat(timespec='minutes')))
                saved+=1
            st.success(f'{saved} file(s) saved / تم حفظ الملفات')
        project_details(pid)

elif page==T['history']:
    st.title(T['history']); pid=choose_project()
    if pid: project_details(pid)

elif page==T['review']:
    st.title(T['review']); pid=choose_project()
    if pid:
        with db() as c: docs=c.execute('SELECT filename,extracted_text,stored_path FROM documents WHERE project_id=?',(pid,)).fetchall()
        if not docs: st.warning(T['no_docs'])
        else:
            st.info('Checks BOQ descriptions, quantities, units, specifications and cross-file references. Scanned drawing interpretation is limited; use engineer verification.')
            if st.button(T['runreview']):
                with st.spinner('Gemini is reviewing the project...'):
                    result=review_project([dict(x) for x in docs])
                with db() as c: c.execute('INSERT INTO analyses(project_id,result,created_at) VALUES(?,?,?)',(pid,json.dumps(result,ensure_ascii=False),datetime.now().isoformat(timespec='minutes')))
                st.json(result)
            st.warning(T['analysis_note'])

elif page==T['pricing']:
    st.title(T['pricing']); pid=choose_project()
    if pid:
        st.caption('Use live web references where available, then enter verified unit costs. Prices are indicative, not supplier quotations.')
        with st.form('pricing_form'):
            item=st.text_input(T['item']); material=st.text_input(T['material']); unit=st.text_input(T['unit'],value='م³' if st.session_state.lang=='ar' else 'm3')
            qty=st.number_input(T['qty'],min_value=0.0,value=1.0,step=1.0)
            market=st.text_input(T['market'],value='Egypt' if st.session_state.lang=='en' else 'مصر')
            st.markdown('**Unit cost build-up / تحليل تكلفة الوحدة**')
            c1,c2=st.columns(2)
            with c1:
                mat=st.number_input(T['materialcost'],min_value=0.0,value=0.0,step=10.0)
                labor=st.number_input(T['labor'],min_value=0.0,value=0.0,step=10.0)
                equip=st.number_input(T['equipment'],min_value=0.0,value=0.0,step=10.0)
            with c2:
                trans=st.number_input(T['transport'],min_value=0.0,value=0.0,step=10.0)
                overhead=st.number_input(T['overhead'],min_value=0.0,value=0.0,step=10.0)
                profit=st.number_input(T['profit'],min_value=0.0,value=10.0,step=0.5)
                vat=st.number_input(T['vat'],min_value=0.0,value=14.0,step=0.5)
            find_price=st.checkbox('Search web for material price / ابحث عن سعر الخامة عبر الإنترنت',value=False)
            go=st.form_submit_button(T['searchcalc'])
        if go:
            search_result=None
            if find_price and material.strip():
                with st.spinner('Searching Google and analysing results with Gemini...'):
                    search_result=search_material_price(material,market)
                if search_result.get('unit_price') is not None:
                    mat=float(search_result['unit_price']); st.success(f"Reference material price: {mat:,.2f} EGP / {search_result.get('unit','unit')} · confidence: {search_result.get('confidence','—')}")
                    st.json(search_result)
                else: st.warning('No defensible reference price found. Enter a verified material cost manually.'); st.json(search_result)
            unit_base=mat+labor+equip+trans+overhead; base=unit_base*qty; after=base*(1+profit/100); final=after*(1+vat/100)
            st.subheader('Pricing result / نتيجة التسعير')
            a,b,c=st.columns(3); a.metric(T['base'],f'{base:,.2f} EGP'); b.metric(T['afterprofit'],f'{after:,.2f} EGP'); c.metric(T['final'],f'{final:,.2f} EGP')
            breakdown={'material_per_unit':mat,'labor_per_unit':labor,'equipment_per_unit':equip,'transport_per_unit':trans,'overheads_per_unit':overhead,'unit_base':unit_base,'quantity':qty,'base_total':base,'profit_pct':profit,'vat_pct':vat,'final_total':final,'web_reference':search_result}
            with db() as c:
                c.execute('INSERT INTO estimates(project_id,item_name,unit,quantity,material,unit_cost,source,checked_at,profit_pct,vat_pct,final_total,cost_breakdown) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (pid,item or material or 'BOQ item',unit,qty,material,unit_base,json.dumps(search_result or {'type':'manual cost build-up'},ensure_ascii=False),datetime.now().isoformat(timespec='minutes'),profit,vat,final,json.dumps(breakdown,ensure_ascii=False)))
            st.success(T['saved']); st.json(breakdown)

elif page==T['settings']:
    st.title(T['settings']); st.write(T['secure'])
    st.code('GEMINI_API_KEY=...\nGOOGLE_API_KEY=...\nGOOGLE_CSE_ID=...\nDATA_DIR=/var/data')
    st.warning('Public mode: anyone with the website link can view, upload, and change project data. Do not upload confidential company documents or sensitive project prices. For private project data, authentication must be enabled.\n\nOnline deployment requires a persistent disk and DATA_DIR=/var/data.')
    st.markdown('**Disciplines / التخصصات:** Civil · Architectural · Electrical · Mechanical')
