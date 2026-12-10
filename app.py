import os, re, json, sqlite3, uuid, secrets, hmac
import click
from functools import wraps
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, make_response, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / 'data'

# Keep local development unchanged, but allow Render to store state on a
# persistent disk through environment-configured absolute paths.
DATABASE = Path(os.environ.get('DATABASE_PATH', str(BASE_DIR / 'portal.db'))).expanduser()
UPLOAD_DIR = Path(
    os.environ.get(
        'PROFILE_UPLOAD_DIR',
        str(BASE_DIR / 'static' / 'uploads' / 'profiles')
    )
).expanduser()
DATABASE.parent.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app = Flask(__name__)
_secret_key = os.environ.get('SECRET_KEY', '')
if os.environ.get('RENDER') == 'true' and len(_secret_key) < 32:
    raise RuntimeError('Set a stable SECRET_KEY of at least 32 characters in Render Environment.')
if not _secret_key:
    _secret_key = 'local-development-only-change-before-deployment'
app.secret_key = _secret_key
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE','0') == '1', MAX_CONTENT_LENGTH=4*1024*1024)
ADMIN_LOGIN_PATH = os.environ.get('ADMIN_LOGIN_PATH', '/admin/login').rstrip('/') or '/admin/login'
if not ADMIN_LOGIN_PATH.startswith('/'): ADMIN_LOGIN_PATH = '/' + ADMIN_LOGIN_PATH

with open(DATA_DIR/'branches.json', encoding='utf-8') as f: BRANCHES=json.load(f)
with open(DATA_DIR/'colleges.json', encoding='utf-8') as f: COLLEGES=json.load(f)
with open(DATA_DIR/'courses.json', encoding='utf-8') as f: PROGRAMMES=json.load(f)
ELECTIVE_GROUP_CHOICES=['PEC-I','PEC-II','Open Elective','Department Elective','Program Elective','Professional Elective']
GRADE_BANDS=[(90,'O',10),(80,'A+',9),(70,'A',8),(60,'B+',7),(55,'B',6),(50,'C',5),(0,'F',0)]
USN_PATTERNS={'M.Tech':re.compile(r'^[1-4][A-Z]{2}\d{2}[A-Z]{3}\d{2}$'),'MBA':re.compile(r'^[1-4][A-Z]{2}\d{2}BA\d{3}$'),'MCA':re.compile(r'^[1-4][A-Z]{2}\d{2}MC\d{3}$')}

# Semester III/IV remain governed by the student's selected internship/project scheme.
ONLINE=[('MSCS311','Online Course 1',3),('MSCS312','Online Course 2',3),('MSCS313','Online Course 3',3)]

def parse_usn(usn):
    usn=(usn or '').strip().upper()
    programme=next((n for n,p in USN_PATTERNS.items() if p.fullmatch(usn)),None)
    if not programme: return None
    cc=usn[1:3]
    if cc not in COLLEGES: return None
    if programme=='M.Tech':
        bc=usn[5:8]
        if bc not in BRANCHES: return None
        branch=BRANCHES[bc]; pc='MT'
    elif programme=='MBA': bc='BA'; branch=PROGRAMMES.get('MB','Master of Business Administration'); pc='MB'
    else: bc='MC'; branch=PROGRAMMES.get('MC','Master of Computer Application'); pc='MC'
    return {'usn':usn,'college_code':cc,'college_name':COLLEGES[cc].strip(),'branch_code':bc,'branch_name':branch,'programme_code':pc,'programme_name':PROGRAMMES.get(pc,programme)}

def db():
    con=sqlite3.connect(DATABASE, timeout=30); con.row_factory=sqlite3.Row; con.execute('PRAGMA foreign_keys=ON'); con.execute('PRAGMA busy_timeout=30000'); return con

def init_db():
    with db() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,usn TEXT UNIQUE NOT NULL,full_name TEXT NOT NULL,email TEXT NOT NULL,password_hash TEXT NOT NULL,scheme TEXT NOT NULL CHECK(scheme IN ('A','B')),created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS marks(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,semester INTEGER NOT NULL,course_code TEXT NOT NULL,course_name TEXT NOT NULL,credits INTEGER NOT NULL,internal_marks REAL,external_marks REAL,max_marks INTEGER NOT NULL DEFAULT 100,internal_max_marks INTEGER NOT NULL DEFAULT 50,external_max_marks INTEGER NOT NULL DEFAULT 50,UNIQUE(user_id,semester,course_code),FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY AUTOINCREMENT,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS course_catalog(id INTEGER PRIMARY KEY AUTOINCREMENT,branch_code TEXT NOT NULL,semester INTEGER NOT NULL CHECK(semester IN (1,2)),course_code TEXT NOT NULL,course_title TEXT NOT NULL,credits INTEGER NOT NULL DEFAULT 0,internal_max INTEGER NOT NULL DEFAULT 50,external_max INTEGER NOT NULL DEFAULT 50,elective_group TEXT CHECK(elective_group IN ('PEC-I','PEC-II') OR elective_group IS NULL),is_active INTEGER NOT NULL DEFAULT 1,sort_order INTEGER NOT NULL DEFAULT 0,UNIQUE(branch_code,semester,course_code));
        CREATE TABLE IF NOT EXISTS student_electives(user_id INTEGER NOT NULL,semester INTEGER NOT NULL DEFAULT 2,elective_group TEXT NOT NULL,course_catalog_id INTEGER NOT NULL,PRIMARY KEY(user_id,semester,elective_group),FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,FOREIGN KEY(course_catalog_id) REFERENCES course_catalog(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS app_meta(meta_key TEXT PRIMARY KEY,meta_value TEXT NOT NULL);
        ''')
        if not con.execute("SELECT 1 FROM app_meta WHERE meta_key='explicit_elective_selection_v1'").fetchone():
            con.execute("DELETE FROM marks WHERE semester=2 AND (course_code LIKE 'MSDS214%' OR course_code LIKE 'MSDS215%')")
            con.execute("INSERT INTO app_meta(meta_key,meta_value) VALUES('explicit_elective_selection_v1','done')")
        admin_cols={r['name'] for r in con.execute('PRAGMA table_info(admins)')}
        if 'role' not in admin_cols: con.execute("ALTER TABLE admins ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'")
        if 'is_active' not in admin_cols: con.execute('ALTER TABLE admins ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1')
        con.execute('''CREATE TABLE IF NOT EXISTS admin_notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            academic_scheme TEXT NOT NULL DEFAULT 'ALL' CHECK(academic_scheme IN ('ALL','2024','2026')),
            branch_code TEXT NOT NULL DEFAULT 'ALL',
            semester INTEGER NOT NULL DEFAULT 0 CHECK(semester BETWEEN 0 AND 4),
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published')),
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(created_by) REFERENCES admins(id) ON DELETE SET NULL
        )''')
        con.execute('''CREATE TABLE IF NOT EXISTS academic_resources(
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT DEFAULT '',
            stored_name TEXT NOT NULL UNIQUE, original_name TEXT NOT NULL, file_ext TEXT NOT NULL,
            academic_scheme TEXT NOT NULL DEFAULT 'ALL' CHECK(academic_scheme IN ('ALL','2024','2026')),
            branch_code TEXT NOT NULL DEFAULT 'ALL', semester INTEGER NOT NULL DEFAULT 0 CHECK(semester BETWEEN 0 AND 4),
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published')),
            uploaded_by INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(uploaded_by) REFERENCES admins(id) ON DELETE SET NULL
        )''')
        con.execute('''CREATE TABLE IF NOT EXISTS note_attachments(
            id INTEGER PRIMARY KEY AUTOINCREMENT, note_id INTEGER NOT NULL,
            stored_name TEXT NOT NULL UNIQUE, original_name TEXT NOT NULL, file_ext TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(note_id) REFERENCES admin_notes(id) ON DELETE CASCADE
        )''')
        cols={r['name'] for r in con.execute('PRAGMA table_info(users)')}
        additions={'academic_scheme':"TEXT NOT NULL DEFAULT '2024'",'phone':'TEXT','profile_photo':'TEXT','college_code':'TEXT','college_name':'TEXT','branch_code':'TEXT','branch_name':'TEXT','programme_code':'TEXT','programme_name':'TEXT'}
        for c,d in additions.items():
            if c not in cols: con.execute(f'ALTER TABLE users ADD COLUMN {c} {d}')
        catcols={r['name'] for r in con.execute('PRAGMA table_info(course_catalog)')}
        if 'academic_scheme' not in catcols: con.execute("ALTER TABLE course_catalog ADD COLUMN academic_scheme TEXT NOT NULL DEFAULT '2024'")
        # Rebuild catalogue once: allow the same course code in both curricula and
        # let administrators define meaningful elective group names per programme.
        if not con.execute("SELECT 1 FROM app_meta WHERE meta_key='catalog_scheme_groups_v3'").fetchone():
            con.execute('CREATE TEMP TABLE _elective_backup AS SELECT * FROM student_electives')
            con.execute('DROP TABLE student_electives')
            con.execute("CREATE TABLE course_catalog_v2 (id INTEGER PRIMARY KEY AUTOINCREMENT, branch_code TEXT NOT NULL, academic_scheme TEXT NOT NULL DEFAULT '2024' CHECK(academic_scheme IN ('2024','2026')), semester INTEGER NOT NULL CHECK(semester IN (1,2)), course_code TEXT NOT NULL, course_title TEXT NOT NULL, credits INTEGER NOT NULL DEFAULT 0, internal_max INTEGER NOT NULL DEFAULT 50, external_max INTEGER NOT NULL DEFAULT 50, elective_group TEXT, is_active INTEGER NOT NULL DEFAULT 1, sort_order INTEGER NOT NULL DEFAULT 0, UNIQUE(branch_code,academic_scheme,semester,course_code))")
            con.execute('INSERT INTO course_catalog_v2(id,branch_code,academic_scheme,semester,course_code,course_title,credits,internal_max,external_max,elective_group,is_active,sort_order) SELECT id,branch_code,academic_scheme,semester,course_code,course_title,credits,internal_max,external_max,elective_group,is_active,sort_order FROM course_catalog')
            con.execute('DROP TABLE course_catalog')
            con.execute('ALTER TABLE course_catalog_v2 RENAME TO course_catalog')
            con.execute("CREATE TABLE student_electives(user_id INTEGER NOT NULL,semester INTEGER NOT NULL DEFAULT 2,elective_group TEXT NOT NULL,course_catalog_id INTEGER NOT NULL,PRIMARY KEY(user_id,semester,elective_group),FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,FOREIGN KEY(course_catalog_id) REFERENCES course_catalog(id) ON DELETE CASCADE)")
            con.execute('INSERT INTO student_electives SELECT * FROM _elective_backup')
            con.execute('DROP TABLE _elective_backup')
            con.execute("INSERT INTO app_meta(meta_key,meta_value) VALUES('catalog_scheme_groups_v3','done')")
        mcols={r['name'] for r in con.execute('PRAGMA table_info(marks)')}
        for c,d in {'internal_marks':'REAL','external_marks':'REAL','max_marks':'INTEGER NOT NULL DEFAULT 100','internal_max_marks':'INTEGER NOT NULL DEFAULT 50','external_max_marks':'INTEGER NOT NULL DEFAULT 50'}.items():
            if c not in mcols: con.execute(f'ALTER TABLE marks ADD COLUMN {c} {d}')
        for u in con.execute('SELECT id,usn FROM users WHERE college_code IS NULL').fetchall():
            p=parse_usn(u['usn'])
            if p: con.execute('UPDATE users SET college_code=?,college_name=?,branch_code=?,branch_name=?,programme_code=?,programme_name=? WHERE id=?',(p['college_code'],p['college_name'],p['branch_code'],p['branch_name'],p['programme_code'],p['programme_name'],u['id']))
        # Seed the exact Data Science branch structure from the two supplied VTU PDFs.
        # The student's USN sample uses SDS. Admin can map other branches independently.
        seeded=con.execute("SELECT COUNT(*) n FROM course_catalog WHERE branch_code='SDS'").fetchone()['n']
        if not seeded:
            rows=[]
            sem1=[('MCS101','Artificial Intelligence',3,None),('MCS102','Data Science and Management',3,None),('MCS103','Data Structures & Algorithms for Problem Solving',3,None),('MCS104A','Python for Data Science',4,'PEC-I'),('MCS105F','Data Mining & Business Intelligence',3,'PEC-I'),('MCSL106','Algorithms & AI Lab',2,None),('MRMI107','Research Methodology and IPR (Online · Non-credit · PP)',0,None)]
            sem2=[('MSCS201','Advances in Operating Systems',3,None),('MSDS202','Deep Learning',4,None),('MSDS203','Advanced Database Management and NoSQL',3,None),('MSDS206','Mini Project with Seminar',3,None),('MSDSL207','Database Management and NoSQL Laboratory',2,None),('MSCS258','Skill Enhancement for Research Excellence-1',1,None),('MSDS214A','Data Visualization',3,'PEC-I'),('MSDS214B','Time Series Analysis and Forecasting',3,'PEC-I'),('MSDS214C','Pattern Recognition',3,'PEC-I'),('MSDS214D','Image and Video Analysis',3,'PEC-I'),('MSDS215A','Semantic Web and Social Network',3,'PEC-II'),('MSDS215B','Data Security and Privacy',3,'PEC-II'),('MSDS215C','Block Chain Technology',3,'PEC-II'),('MSDS215D','Applied Social Network Analysis',3,'PEC-II')]
            for sem,items in [(1,sem1),(2,sem2)]:
                for i,(code,title,credits,grp) in enumerate(items,1):
                    imax,emax=(0,0) if credits==0 else (50,50)
                    rows.append(('SDS',sem,code,title,credits,imax,emax,grp,1,i))
            con.executemany('INSERT INTO course_catalog(branch_code,semester,course_code,course_title,credits,internal_max,external_max,elective_group,is_active,sort_order) VALUES(?,?,?,?,?,?,?,?,?,?)',rows)
        # 2024 M.Tech Data Science Semester-I: these two courses are alternatives in one elective pool.
        con.execute("UPDATE course_catalog SET elective_group='PEC-I' WHERE branch_code='SDS' AND academic_scheme='2024' AND semester=1 AND course_code IN ('MCS104A','MCS105F')")
        # Normalize legacy registrations that previously treated these as two separate choices.
        if not con.execute("SELECT 1 FROM app_meta WHERE meta_key='sds_2024_sem1_single_elective_v1'").fetchone():
            con.execute("DELETE FROM student_electives WHERE semester=1 AND elective_group='PEC-II' AND user_id IN (SELECT id FROM users WHERE branch_code='SDS' AND academic_scheme='2024')")
            con.execute("INSERT INTO app_meta(meta_key,meta_value) VALUES('sds_2024_sem1_single_elective_v1','done')")
        # Create the first administrator only from environment credentials; no public admin signup.
        admin_user=os.environ.get('ADMIN_USERNAME','').strip()
        admin_pass=os.environ.get('ADMIN_PASSWORD','')
        if admin_user and admin_pass:
            # Environment credentials are an explicit bootstrap/reset mechanism.
            # Upsert ensures a changed ADMIN_PASSWORD actually takes effect on restart.
            existing_admin=con.execute('SELECT id FROM admins WHERE username=?',(admin_user,)).fetchone()
            if existing_admin:
                con.execute('UPDATE admins SET password_hash=? WHERE id=?',(generate_password_hash(admin_pass),existing_admin['id']))
            else:
                con.execute('INSERT INTO admins(username,password_hash) VALUES(?,?)',(admin_user,generate_password_hash(admin_pass)))
        con.commit()

def login_required(fn):
    @wraps(fn)
    def wrap(*a,**kw):
        if not session.get('user_id'): flash('Please sign in to continue.','warning'); return redirect(url_for('login',next=request.path))
        return fn(*a,**kw)
    return wrap

def admin_required(fn):
    @wraps(fn)
    def wrap(*a,**kw):
        aid=session.get('admin_id')
        if not aid: return redirect(url_for('admin_login',next=request.path))
        with db() as con: row=con.execute('SELECT is_active FROM admins WHERE id=?',(aid,)).fetchone()
        if not row or not row['is_active']:
            session.clear(); flash('Your administrator account is disabled. Contact the SuperAdmin.','danger'); return redirect(url_for('admin_login'))
        return fn(*a,**kw)
    return wrap

def superadmin_required(fn):
    @wraps(fn)
    @admin_required
    def wrap(*a,**kw):
        with db() as con: row=con.execute('SELECT role FROM admins WHERE id=?',(session.get('admin_id'),)).fetchone()
        if not row or row['role']!='superadmin': abort(403)
        return fn(*a,**kw)
    return wrap

def current_user():
    if not session.get('user_id'): return None
    with db() as con: return con.execute('SELECT * FROM users WHERE id=?',(session['user_id'],)).fetchone()

def grade_for(mark,max_marks):
    if mark is None or not max_marks: return ('—',None)
    pct=float(mark)/float(max_marks)*100
    return next(((g,p) for cutoff,g,p in GRADE_BANDS if pct>=cutoff),('F',0))

def ensure_scheme_rows(user_id,scheme):
    sem3=[('MINT384','Teaching / IT / Research Internship' if scheme=='A' else 'Industry Internship',3 if scheme=='A' else 11,100 if scheme=='A' else 200,100,0 if scheme=='A' else 100)] + [(c,n,cr,100,50,50) for c,n,cr in ONLINE]
    sem4=[('MINT481','Teaching / IT / Research Internship',12,200,100,100),('MPRJ482','Project',16,200,100,100)] if scheme=='A' else [('MPRJ481','Project',20,200,100,100)]
    with db() as con:
        for sem,items in [(3,sem3),(4,sem4)]:
            for code,title,credits,total,imax,emax in items:
                con.execute('''INSERT OR IGNORE INTO marks(user_id,semester,course_code,course_name,credits,max_marks,internal_max_marks,external_max_marks) VALUES(?,?,?,?,?,?,?,?)''',(user_id,sem,code,title,credits,total,imax,emax))
                con.execute('UPDATE marks SET course_name=?,credits=?,max_marks=?,internal_max_marks=?,external_max_marks=? WHERE user_id=? AND semester=? AND course_code=?',(title,credits,total,imax,emax,user_id,sem,code))
        # Remove only scheme rows no longer applicable; do not touch Semester I/II.
        valid3={x[0] for x in sem3}; valid4={x[0] for x in sem4}
        for r in con.execute('SELECT id,semester,course_code FROM marks WHERE user_id=? AND semester IN (3,4)',(user_id,)).fetchall():
            if (r['semester']==3 and r['course_code'] not in valid3) or (r['semester']==4 and r['course_code'] not in valid4): con.execute('DELETE FROM marks WHERE id=?',(r['id'],))
        con.commit()

def catalog_semester_data(user,semester):
    with db() as con:
        courses=con.execute('SELECT * FROM course_catalog WHERE branch_code=? AND academic_scheme=? AND semester=? AND is_active=1 ORDER BY elective_group,sort_order,id',(user['branch_code'],user['academic_scheme'],semester)).fetchall()
        selections={r['elective_group']:r['course_catalog_id'] for r in con.execute('SELECT se.elective_group,se.course_catalog_id FROM student_electives se JOIN course_catalog cc ON cc.id=se.course_catalog_id WHERE se.user_id=? AND se.semester=? AND cc.academic_scheme=?',(user['id'],semester,user['academic_scheme'])).fetchall()}
        # Ensure every mapped core course and selected elective has a student mark row.
        for c in courses:
            if not c['elective_group'] or selections.get(c['elective_group']) == c['id']:
                con.execute('INSERT OR IGNORE INTO marks(user_id,semester,course_code,course_name,credits,max_marks,internal_max_marks,external_max_marks) VALUES(?,?,?,?,?,?,?,?)',(user['id'],semester,c['course_code'],c['course_title'],c['credits'],c['internal_max']+c['external_max'],c['internal_max'],c['external_max']))
        con.commit()
        marks={r['course_code']:r for r in con.execute('SELECT * FROM marks WHERE user_id=? AND semester=?',(user['id'],semester)).fetchall()}
    options={}; entries=[]
    for c in courses:
        if c['elective_group']:
            options.setdefault(c['elective_group'],[]).append(c)
            if selections.get(c['elective_group']) != c['id']: continue
        m=marks.get(c['course_code']); internal=m['internal_marks'] if m else None; external=m['external_marks'] if m else None
        complete=(c['internal_max']==0 or internal is not None) and (c['external_max']==0 or external is not None)
        total=(float(internal or 0)+float(external or 0)) if complete and (c['internal_max']>0 or c['external_max']>0) else None
        g,gp=grade_for(total,c['internal_max']+c['external_max'])
        entries.append(dict(id=m['id'] if m else None,code=c['course_code'],name=c['course_title'],credits=c['credits'],internal=internal,external=external,total=total,grade=g,gp=gp,max_marks=c['internal_max']+c['external_max'],internal_max=c['internal_max'],external_max=c['external_max'],catalog_id=c['id']))
    credits=sum(x['credits'] for x in entries if x['total'] is not None); points=sum(x['credits']*(x['gp'] or 0) for x in entries if x['total'] is not None)
    return entries,credits,points,round(points/credits,2) if credits else None,options,selections,len(courses)>0

def scheme_semester_data(user_id,semester):
    with db() as con: rows=con.execute('SELECT * FROM marks WHERE user_id=? AND semester=? ORDER BY id',(user_id,semester)).fetchall()
    entries=[]; credits=points=0
    for r in rows:
        complete=(r['internal_max_marks']==0 or r['internal_marks'] is not None) and (r['external_max_marks']==0 or r['external_marks'] is not None)
        total=(float(r['internal_marks'] or 0)+float(r['external_marks'] or 0)) if complete and r['max_marks']>0 else None
        g,gp=grade_for(total,r['max_marks'])
        if total is not None: credits+=r['credits']; points+=r['credits']*(gp or 0)
        entries.append(dict(id=r['id'],code=r['course_code'],name=r['course_name'],credits=r['credits'],internal=r['internal_marks'],external=r['external_marks'],total=total,grade=g,gp=gp,max_marks=r['max_marks'],internal_max=r['internal_max_marks'],external_max=r['external_max_marks']))
    return entries,credits,points,round(points/credits,2) if credits else None

@app.context_processor
def globals_ctx():
    if '_csrf_token' not in session: session['_csrf_token']=secrets.token_urlsafe(32)
    admin_role=None
    if session.get('admin_id'):
        with db() as con:
            ar=con.execute('SELECT role FROM admins WHERE id=? AND is_active=1',(session['admin_id'],)).fetchone()
            admin_role=ar['role'] if ar else None
    return {'active_user':current_user(),'active_endpoint':request.endpoint,'admin_logged_in':bool(session.get('admin_id')),'admin_role':admin_role,'csrf_token':lambda:session.get('_csrf_token','')}

@app.before_request
def protect_post_requests():
    if request.method == 'POST':
        expected=session.get('_csrf_token','')
        supplied=request.form.get('csrf_token','') or request.headers.get('X-CSRF-Token','')
        if not expected or not supplied or not hmac.compare_digest(expected,supplied): abort(400, description='The form security token is missing or expired. Refresh the page and try again.')

@app.after_request
def no_store(response):
    if request.endpoint not in ('static','manifest','service_worker'):
        response.headers['Cache-Control']='no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma']='no-cache'
    return response

@app.route('/')
def index(): return redirect(url_for('dashboard') if session.get('user_id') else url_for('login'))

@app.route('/signup',methods=['GET','POST'])
def signup():
    if request.method=='POST':
        usn=request.form.get('usn','').strip().upper(); p=parse_usn(usn); name=request.form.get('full_name','').strip(); email=request.form.get('email','').strip().lower(); phone=request.form.get('phone_e164','').strip(); password=request.form.get('password',''); confirm=request.form.get('confirm_password',''); scheme=request.form.get('scheme',''); academic_scheme=request.form.get('academic_scheme','')
        if not p: flash('USN is invalid or its college / branch code is not in the supplied master lists.','danger')
        elif len(name)<3 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): flash('Enter a valid full name and email address.','danger')
        elif not re.fullmatch(r'\+[1-9]\d{7,14}',phone): flash('Enter a valid mobile number with country code.','danger')
        elif len(password)<8: flash('Password must contain at least 8 characters.','danger')
        elif password!=confirm: flash('Passwords do not match.','danger')
        elif scheme not in ('A','B'): flash('Select your internship pathway (Scheme A or Scheme B).','danger')
        elif academic_scheme not in ('2024','2026'): flash('Select the applicable academic scheme.','danger')
        else:
            try:
                with db() as con:
                    cur=con.execute('INSERT INTO users(usn,full_name,email,password_hash,scheme,academic_scheme,phone,college_code,college_name,branch_code,branch_name,programme_code,programme_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(usn,name,email,generate_password_hash(password),scheme,academic_scheme,phone,p['college_code'],p['college_name'],p['branch_code'],p['branch_name'],p['programme_code'],p['programme_name'])); uid=cur.lastrowid; con.commit()
                ensure_scheme_rows(uid,scheme); session.clear(); session['user_id']=uid; flash('Account created successfully. Welcome to your academic portal.','success'); return redirect(url_for('dashboard'))
            except sqlite3.IntegrityError: flash('This USN is already registered. Please sign in.','warning')
    return render_template('signup.html')

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        usn=request.form.get('usn','').strip().upper(); pw=request.form.get('password','')
        with db() as con: u=con.execute('SELECT * FROM users WHERE usn=?',(usn,)).fetchone()
        if u and check_password_hash(u['password_hash'],pw): session.clear(); session['user_id']=u['id']; flash('Login successful. Welcome to your dashboard.','success'); return redirect(url_for('dashboard'))
        flash('USN or password is incorrect.','danger')
    return render_template('login.html')

@app.route('/logout',methods=['POST'])
@login_required
def logout(): session.clear(); flash('Logout successful. You have safely signed out.','success'); return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    u=current_user(); ensure_scheme_rows(u['id'],u['scheme']); summaries=[]
    for sem in range(1,5):
        if sem<=2:
            e,c,p,s,opts,sel,mapped=catalog_semester_data(u,sem); planned=sum(x['credits'] for x in e)
            planned += sum((items[0]['credits'] if items else 0) for group,items in opts.items() if group not in sel)
        else: e,c,p,s=scheme_semester_data(u['id'],sem); planned=sum(x['credits'] for x in e); mapped=True
        summaries.append(dict(number=sem,entries=e,credits=c,points=p,sgpa=s,planned=planned,mapped=mapped))
    total_credits=sum(x['credits'] for x in summaries); total_points=sum(x['points'] for x in summaries)
    return render_template('dashboard.html',summaries=summaries,cgpa=round(total_points/total_credits,2) if total_credits else None,total_credits=total_credits)

@app.route('/semester/<int:semester>',methods=['GET','POST'])
@login_required
def semester(semester):
    if semester not in (1,2,3,4): abort(404)
    u=current_user(); ensure_scheme_rows(u['id'],u['scheme'])
    if semester<=2:
        entries,credits,points,sgpa,options,selections,mapped=catalog_semester_data(u,semester)
        if not mapped:
            return render_template('semester.html',semester=semester,entries=[],credits=0,points=0,sgpa=None,planned=0,options=options,selections=selections,mapped=False),200
        if request.method=='POST':
            with db() as con:
                elective_fields={k[9:]:v for k,v in request.form.items() if k.startswith('elective_')}
                if elective_fields:
                    chosen={}
                    for group,raw_id in elective_fields.items():
                        try: chosen[group]=int(raw_id)
                        except (ValueError,TypeError): flash('Choose one subject for every elective group.','danger'); return redirect(url_for('semester',semester=semester))
                        valid=con.execute('SELECT id,course_code,course_title,credits,internal_max,external_max FROM course_catalog WHERE id=? AND branch_code=? AND academic_scheme=? AND semester=? AND elective_group=? AND is_active=1',(chosen[group],u['branch_code'],u['academic_scheme'],semester,group)).fetchone()
                        if not valid: flash('The selected elective is not available for your branch and academic scheme.','danger'); return redirect(url_for('semester',semester=semester))
                    for group,cid in chosen.items():
                        old=con.execute('SELECT course_catalog_id FROM student_electives WHERE user_id=? AND semester=? AND elective_group=?',(u['id'],semester,group)).fetchone()
                        if old and old['course_catalog_id']!=cid:
                            oldcourse=con.execute('SELECT course_code FROM course_catalog WHERE id=?',(old['course_catalog_id'],)).fetchone()
                            if oldcourse: con.execute('DELETE FROM marks WHERE user_id=? AND semester=? AND course_code=?',(u['id'],semester,oldcourse['course_code']))
                        con.execute('INSERT INTO student_electives(user_id,semester,elective_group,course_catalog_id) VALUES(?,?,?,?) ON CONFLICT(user_id,semester,elective_group) DO UPDATE SET course_catalog_id=excluded.course_catalog_id',(u['id'],semester,group,cid))
                        cdata=con.execute('SELECT * FROM course_catalog WHERE id=?',(cid,)).fetchone()
                        con.execute('INSERT OR IGNORE INTO marks(user_id,semester,course_code,course_name,credits,max_marks,internal_max_marks,external_max_marks) VALUES(?,?,?,?,?,?,?,?)',(u['id'],semester,cdata['course_code'],cdata['course_title'],cdata['credits'],cdata['internal_max']+cdata['external_max'],cdata['internal_max'],cdata['external_max']))
                # Validate all submitted marks before writing any of them.
                updates=[]
                for key,val in request.form.items():
                    if key.startswith(('internal_','external_')):
                        kind,raw=key.split('_',1)
                        if not val.strip(): mark=None
                        else:
                            try: mark=float(val)
                            except ValueError: flash('Marks must be numeric.','danger'); return redirect(url_for('semester',semester=semester))
                        try: rid=int(raw)
                        except ValueError: continue
                        row=con.execute('SELECT internal_max_marks,external_max_marks FROM marks WHERE id=? AND user_id=? AND semester=?',(rid,u['id'],semester)).fetchone()
                        if not row: continue
                        limit=row['internal_max_marks'] if kind=='internal' else row['external_max_marks']
                        if mark is not None and not 0<=mark<=limit: flash(f'{kind.title()} marks must be between 0 and {limit}. No marks were saved.','danger'); return redirect(url_for('semester',semester=semester))
                        updates.append((kind,mark,rid))
                for kind,mark,rid in updates: con.execute(f'UPDATE marks SET {"internal_marks" if kind=="internal" else "external_marks"}=? WHERE id=? AND user_id=?',(mark,rid,u['id']))
                con.commit()
            flash('Semester details saved successfully.','success'); return redirect(url_for('semester',semester=semester))
    else:
        entries,credits,points,sgpa=scheme_semester_data(u['id'],semester); options={'PEC-I':[],'PEC-II':[]}; selections={}; mapped=True
        if request.method=='POST':
            with db() as con:
                updates=[]
                for key,val in request.form.items():
                    if key.startswith(('internal_','external_')):
                        kind,raw=key.split('_',1)
                        try: rid=int(raw); mark=float(val) if val.strip() else None
                        except ValueError: flash('Enter numeric marks.','danger'); return redirect(url_for('semester',semester=semester))
                        row=con.execute('SELECT internal_max_marks,external_max_marks FROM marks WHERE id=? AND user_id=? AND semester=?',(rid,u['id'],semester)).fetchone()
                        if not row: continue
                        limit=row['internal_max_marks'] if kind=='internal' else row['external_max_marks']
                        if mark is not None and not 0<=mark<=limit: flash(f'{kind.title()} marks must be between 0 and {limit}.','danger'); return redirect(url_for('semester',semester=semester))
                        updates.append((kind,mark,rid))
                for kind,mark,rid in updates: con.execute(f'UPDATE marks SET {"internal_marks" if kind=="internal" else "external_marks"}=? WHERE id=? AND user_id=?',(mark,rid,u['id']))
                con.commit()
            flash('Semester details saved successfully.','success'); return redirect(url_for('semester',semester=semester))
    planned=sum(x['credits'] for x in entries) if mapped else 0
    if mapped: planned += sum((items[0]['credits'] if items else 0) for group,items in options.items() if group not in selections)
    return render_template('semester.html',semester=semester,entries=entries,credits=credits,points=points,sgpa=sgpa,planned=planned,options=options,selections=selections,mapped=mapped)

@app.route('/academic-scheme',methods=['GET','POST'])
@login_required
def academic_scheme():
    u=current_user()
    if request.method=='POST':
        selected=request.form.get('academic_scheme','')
        if selected not in ('2024','2026'):
            flash('Choose a valid academic curriculum scheme.','danger')
        elif selected==u['academic_scheme']:
            flash('Your academic curriculum scheme is unchanged.','info')
            return redirect(url_for('dashboard'))
        else:
            # Semester I/II subject mappings differ by curriculum. Clear only these semester marks and elective choices to avoid cross-scheme carry-over.
            with db() as con:
                con.execute('DELETE FROM marks WHERE user_id=? AND semester IN (1,2)',(u['id'],))
                con.execute('DELETE FROM student_electives WHERE user_id=? AND semester IN (1,2)',(u['id'],))
                con.execute('UPDATE users SET academic_scheme=? WHERE id=?',(selected,u['id']))
                con.commit()
            flash(f'Academic curriculum changed to {selected} Scheme. Semester I and II marks and elective selections were cleared so they cannot be mixed across curricula.','warning')
            return redirect(url_for('dashboard'))
    return render_template('scheme.html',selected=u['scheme'],academic_selected=u['academic_scheme'],academic_mode=True)

@app.route('/scheme',methods=['GET','POST'])
@login_required
def scheme():
    u=current_user()
    if request.method=='POST':
        s=request.form.get('scheme')
        if s not in ('A','B'): flash('Choose a valid scheme.','danger')
        else:
            with db() as con: con.execute('UPDATE users SET scheme=? WHERE id=?',(s,u['id'])); con.execute('DELETE FROM marks WHERE user_id=? AND semester IN (3,4)',(u['id'],)); con.commit()
            ensure_scheme_rows(u['id'],s); flash('Scheme updated. Semester III and IV marks were reset to prevent mixing assessment structures.','success'); return redirect(url_for('scheme'))
    return render_template('scheme.html',selected=u['scheme'])

@app.route('/profile-photo/<filename>')
@login_required
def profile_photo(filename):
    """Serve only the signed-in student's own profile image from the configured upload store."""
    safe_name = secure_filename(filename or '')
    user = current_user()
    if not safe_name or safe_name != filename or not user or user['profile_photo'] != safe_name:
        abort(404)
    return send_from_directory(UPLOAD_DIR, safe_name, conditional=True)

@app.route('/profile',methods=['GET','POST'])
@login_required
def profile():
    u=current_user()
    if request.method=='POST':
        name=request.form.get('full_name','').strip(); email=request.form.get('email','').strip().lower(); phone=request.form.get('phone_e164','').strip()
        if len(name)<3 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): flash('Enter a valid name and email.','danger')
        elif not re.fullmatch(r'\+[1-9]\d{7,14}',phone): flash('Enter a valid international mobile number.','danger')
        else:
            photo=request.files.get('profile_photo'); photo_name=u['profile_photo']
            if photo and photo.filename:
                safe_name=secure_filename(photo.filename)
                ext=Path(safe_name).suffix.lower()
                if ext not in {'.jpg','.jpeg','.png','.webp'}:
                    flash('Use JPG, PNG or WEBP for your profile photo.','danger'); return redirect(url_for('profile'))
                photo.stream.seek(0, os.SEEK_END); photo_size=photo.stream.tell(); photo.stream.seek(0)
                if photo_size == 0 or photo_size > 3*1024*1024:
                    flash('Choose a profile photo smaller than 3 MB.','danger'); return redirect(url_for('profile'))
                signature=photo.stream.read(12); photo.stream.seek(0)
                valid_image=(ext in {'.jpg','.jpeg'} and signature.startswith(b'\xff\xd8\xff')) or (ext=='.png' and signature.startswith(b'\x89PNG\r\n\x1a\n')) or (ext=='.webp' and signature[:4]==b'RIFF' and signature[8:12]==b'WEBP')
                if not valid_image:
                    flash('The selected file does not match a valid JPG, PNG or WEBP image.','danger'); return redirect(url_for('profile'))
                photo_name=f"{u['id']}_{uuid.uuid4().hex}{ext}"
                photo.save(UPLOAD_DIR/photo_name)
                old_photo=u['profile_photo']
            with db() as con: con.execute('UPDATE users SET full_name=?,email=?,phone=?,profile_photo=? WHERE id=?',(name,email,phone,photo_name,u['id'])); con.commit()
            if photo and photo.filename and old_photo and old_photo != photo_name: (UPLOAD_DIR/old_photo).unlink(missing_ok=True)
            flash('Profile updated successfully.','success'); return redirect(url_for('profile'))
    return render_template('profile.html',user=u)

@app.route('/export')
@login_required
def export():
    u=current_user(); data=[]
    for sem in range(1,5):
        if sem<=2: e,c,p,s,*_=catalog_semester_data(u,sem)
        else: e,c,p,s=scheme_semester_data(u['id'],sem)
        data.append({'semester':sem,'sgpa':s,'credits_with_marks':c,'credit_points':p,'courses':e})
    response=make_response(jsonify({'usn':u['usn'],'name':u['full_name'],'scheme':u['scheme'],'academic_scheme':u['academic_scheme'],'college':u['college_name'],'branch':u['branch_name'],'programme':u['programme_name'],'phone':u['phone'],'semesters':data})); response.headers['Content-Disposition']=f'attachment; filename="{u["usn"]}-academic-record.json"'; return response

# --------------------------- ADMIN AREA ---------------------------
@app.cli.command('create-admin')
@click.option('--username', prompt='Administrator username')
@click.option('--password', prompt='Administrator password', hide_input=True, confirmation_prompt=True)
def create_admin_command(username, password):
    """Create an administrator or reset the password for an existing username."""
    username=username.strip()
    if len(username)<3 or len(password)<12:
        raise click.ClickException('Use a username of at least 3 characters and a password of at least 12 characters.')
    with db() as con:
        row=con.execute('SELECT id FROM admins WHERE username=?',(username,)).fetchone()
        if row:
            con.execute('UPDATE admins SET password_hash=? WHERE id=?',(generate_password_hash(password),row['id']))
            click.echo(f'Administrator {username!r} password updated.')
        else:
            con.execute('INSERT INTO admins(username,password_hash) VALUES(?,?)',(username,generate_password_hash(password)))
            click.echo(f'Administrator {username!r} created.')
        con.commit()

@app.cli.command('create-superadmin')
@click.option('--username', prompt='SuperAdmin username')
@click.option('--password', prompt='SuperAdmin password', hide_input=True, confirmation_prompt=True)
def create_superadmin_command(username, password):
    """Bootstrap or reset a SuperAdmin account."""
    username=username.strip()
    if len(username)<3 or len(password)<12:
        raise click.ClickException('Use a username of at least 3 characters and a password of at least 12 characters.')
    with db() as con:
        row=con.execute('SELECT id FROM admins WHERE username=?',(username,)).fetchone()
        if row:
            con.execute("UPDATE admins SET password_hash=?,role='superadmin',is_active=1 WHERE id=?",(generate_password_hash(password),row['id']))
            click.echo(f'SuperAdmin {username!r} updated.')
        else:
            con.execute("INSERT INTO admins(username,password_hash,role,is_active) VALUES(?,?,'superadmin',1)",(username,generate_password_hash(password)))
            click.echo(f'SuperAdmin {username!r} created.')
        con.commit()

@app.route(ADMIN_LOGIN_PATH,methods=['GET','POST'],endpoint='admin_login')
def admin_login():
    if request.method=='POST':
        username=request.form.get('username','').strip(); password=request.form.get('password','')
        with db() as con: a=con.execute('SELECT * FROM admins WHERE username=? AND is_active=1',(username,)).fetchone()
        if a and check_password_hash(a['password_hash'],password): session.clear(); session['admin_id']=a['id']; session['admin_username']=a['username']; session['admin_role']=a['role']; flash('Administrator login successful.','success'); return redirect(url_for('admin_dashboard'))
        flash('Administrator credentials are invalid.','danger')
    with db() as con: admin_configured=con.execute('SELECT 1 FROM admins LIMIT 1').fetchone() is not None
    return render_template('admin/login.html',admin_login_path=ADMIN_LOGIN_PATH,admin_configured=admin_configured)

@app.route('/admin/logout',methods=['POST'])
@admin_required
def admin_logout(): session.clear(); flash('Administrator signed out.','success'); return redirect(url_for('admin_login'))

@app.route('/admin')
@admin_required
def admin_dashboard():
    with db() as con:
        users=con.execute('SELECT COUNT(*) n FROM users').fetchone()['n']; mappings=con.execute('SELECT COUNT(*) n FROM course_catalog WHERE is_active=1').fetchone()['n']; branches=con.execute('SELECT COUNT(DISTINCT branch_code) n FROM course_catalog WHERE is_active=1').fetchone()['n']; latest=con.execute('SELECT usn,full_name,branch_code,created_at FROM users ORDER BY id DESC LIMIT 8').fetchall(); admins=con.execute('SELECT COUNT(*) n FROM admins WHERE is_active=1').fetchone()['n']
    return render_template('admin/dashboard.html',users=users,mappings=mappings,branches=branches,latest=latest,admins=admins)

@app.route('/admin/subjects',methods=['GET','POST'])
@admin_required
def admin_subjects():
    if request.method=='POST':
        try:
            branch=request.form.get('branch_code','').strip().upper(); academic_scheme=request.form.get('academic_scheme',''); sem=int(request.form.get('semester','')); code=request.form.get('course_code','').strip().upper(); title=request.form.get('course_title','').strip(); credits=int(request.form.get('credits','')); imax=int(request.form.get('internal_max','50')); emax=int(request.form.get('external_max','50')); group=request.form.get('elective_group') or None; order=int(request.form.get('sort_order','0'))
            if academic_scheme not in ('2024','2026'): raise ValueError('Select a valid academic scheme.')
            if branch not in BRANCHES: raise ValueError('Select a valid branch code from the VTU branch master list.')
            if sem not in (1,2): raise ValueError('Subject mapping currently supports Semester I and II.')
            if not re.fullmatch(r'[A-Z0-9]{4,12}',code) or len(title)<3: raise ValueError('Enter a valid course code and title.')
            if not 0<=credits<=30 or not 0<=imax<=200 or not 0<=emax<=200 or (imax+emax<=0 and credits>0): raise ValueError('Check credits and assessment maximum marks.')
            if group and group not in ELECTIVE_GROUP_CHOICES: raise ValueError('Choose a valid course classification from the dropdown.')
            if group and credits<=0: raise ValueError('Elective subjects must carry at least one credit.')
            with db() as con: con.execute('INSERT INTO course_catalog(branch_code,semester,course_code,course_title,credits,internal_max,external_max,elective_group,sort_order,academic_scheme) VALUES(?,?,?,?,?,?,?,?,?,?)',(branch,sem,code,title,credits,imax,emax,group,order,academic_scheme)); con.commit()
            flash(f'{code} mapped to {branch} · Semester {sem}.','success')
        except sqlite3.IntegrityError: flash('That course code is already mapped for this branch and semester.','warning')
        except (ValueError,TypeError) as e: flash(str(e) or 'Check the subject details.','danger')
        return redirect(url_for('admin_subjects',academic_scheme=request.form.get('academic_scheme','2024'),branch=request.form.get('branch_code','SDS'),semester=request.form.get('semester','1')))
    academic_scheme=request.args.get('academic_scheme','2024')
    if academic_scheme not in ('2024','2026'): academic_scheme='2024'
    branch=request.args.get('branch','SDS').upper(); semester=int(request.args.get('semester','1')) if request.args.get('semester','1').isdigit() else 1
    if branch not in BRANCHES: branch='SDS'
    if semester not in (1,2): semester=1
    with db() as con: courses=con.execute('SELECT * FROM course_catalog WHERE branch_code=? AND academic_scheme=? AND semester=? ORDER BY elective_group,sort_order,id',(branch,academic_scheme,semester)).fetchall()
    return render_template('admin/subjects.html',branches=BRANCHES,branch=branch,semester=semester,academic_scheme=academic_scheme,courses=courses,elective_groups=ELECTIVE_GROUP_CHOICES)

@app.route('/admin/subjects/<int:course_id>/update',methods=['POST'])
@admin_required
def admin_subject_update(course_id):
    existing=None
    try:
        title=request.form.get('course_title','').strip(); credits=int(request.form.get('credits','')); imax=int(request.form.get('internal_max','')); emax=int(request.form.get('external_max','')); group=request.form.get('elective_group') or None; active=1 if request.form.get('is_active')=='1' else 0; order=int(request.form.get('sort_order','0'))
        with db() as con:
            existing=con.execute('SELECT semester,branch_code,academic_scheme FROM course_catalog WHERE id=?',(course_id,)).fetchone()
            if not existing: raise ValueError('Subject mapping not found.')
            if len(title)<3 or not 0<=credits<=30 or not 0<=imax<=200 or not 0<=emax<=200 or (imax+emax<=0 and credits>0) or (group and group not in ELECTIVE_GROUP_CHOICES) or (group and credits<=0): raise ValueError('Invalid course details. Choose Core or a valid elective group; elective subjects must carry at least one credit.')
            course=con.execute('SELECT branch_code,academic_scheme,semester,course_code,internal_max,external_max FROM course_catalog WHERE id=?',(course_id,)).fetchone()
            con.execute('UPDATE course_catalog SET course_title=?,credits=?,internal_max=?,external_max=?,elective_group=?,is_active=?,sort_order=? WHERE id=?',(title,credits,imax,emax,group,active,order,course_id))
            if course:
                con.execute('UPDATE marks SET internal_marks=NULL WHERE semester=? AND course_code=? AND user_id IN (SELECT id FROM users WHERE branch_code=? AND academic_scheme=?) AND internal_marks>?',(course['semester'],course['course_code'],course['branch_code'],course['academic_scheme'],imax))
                con.execute('UPDATE marks SET external_marks=NULL WHERE semester=? AND course_code=? AND user_id IN (SELECT id FROM users WHERE branch_code=? AND academic_scheme=?) AND external_marks>?',(course['semester'],course['course_code'],course['branch_code'],course['academic_scheme'],emax))
            con.commit()
        flash('Subject mapping updated.','success')
    except (ValueError,TypeError): flash('Could not update subject. Check all values.','danger')
    return redirect(url_for('admin_subjects',academic_scheme=existing['academic_scheme'] if existing else '2024',branch=existing['branch_code'] if existing else 'SDS',semester=existing['semester'] if existing else 1))

@app.route('/admin/subjects/<int:course_id>/delete', methods=['POST'])
@admin_required
def admin_subject_delete(course_id):
    # Delete the selected mapping and its dependent elective/mark rows atomically.
    # The modal submits a POST with the normal session CSRF token.
    try:
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            course = con.execute(
                'SELECT id, branch_code, academic_scheme, semester, course_code, course_title '
                'FROM course_catalog WHERE id=?', (course_id,)
            ).fetchone()
            if course is None:
                flash('This subject mapping no longer exists. Refresh the mapping list.', 'warning')
                return redirect(url_for('admin_subjects'))

            # Remove the student's choice first because it references course_catalog.
            con.execute('DELETE FROM student_electives WHERE course_catalog_id=?', (course_id,))
            # Remove marks only for students whose branch/curriculum use this mapping.
            con.execute(
                '''DELETE FROM marks
                   WHERE semester=? AND course_code=?
                     AND user_id IN (
                       SELECT id FROM users WHERE branch_code=? AND academic_scheme=?
                     )''',
                (course['semester'], course['course_code'], course['branch_code'], course['academic_scheme'])
            )
            deleted = con.execute('DELETE FROM course_catalog WHERE id=?', (course_id,)).rowcount
            if deleted != 1:
                raise RuntimeError('The subject mapping could not be removed.')
            con.commit()

        flash(f"{course['course_code']} — {course['course_title']} was deleted successfully.", 'success')
        return redirect(url_for(
            'admin_subjects', academic_scheme=course['academic_scheme'],
            branch=course['branch_code'], semester=course['semester']
        ))
    except sqlite3.IntegrityError:
        flash('This mapping is still referenced by another academic record. Remove or update that reference before deleting it.', 'danger')
    except sqlite3.Error:
        app.logger.exception('Database error while deleting subject mapping %s', course_id)
        flash('The subject mapping could not be deleted because of a database error. No partial deletion was saved.', 'danger')
    except RuntimeError as exc:
        flash(str(exc), 'danger')
    return redirect(request.referrer or url_for('admin_subjects'))

def student_performance(user):
    ensure_scheme_rows(user['id'], user['scheme'])
    semesters=[]
    for sem in range(1,5):
        if sem <= 2:
            entries,credits,points,sgpa,options,selections,mapped=catalog_semester_data(user,sem)
        else:
            entries,credits,points,sgpa=scheme_semester_data(user['id'],sem); mapped=True
        semesters.append({'semester':sem,'credits':credits,'points':points,'sgpa':sgpa,'mapped':mapped,'entries':entries})
    total_credits=sum(x['credits'] for x in semesters)
    total_points=sum(x['points'] for x in semesters)
    return semesters,total_credits,total_points,(round(total_points/total_credits,2) if total_credits else None)

@app.route('/admin/students')
@admin_required
def admin_students():
    with db() as con: students=con.execute('SELECT * FROM users ORDER BY id DESC').fetchall()
    result=[]
    for student in students:
        sems,credits,points,cgpa=student_performance(student)
        result.append({'student':student,'semesters':sems,'credits':credits,'cgpa':cgpa})
    return render_template('admin/students.html',students=result)

@app.route('/admin/students/<int:user_id>/performance')
@admin_required
def admin_student_performance(user_id):
    with db() as con: student=con.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()
    if not student: abort(404)
    semesters,total_credits,total_points,cgpa=student_performance(student)
    return render_template('admin/performance.html',student=student,semesters=semesters,total_credits=total_credits,total_points=total_points,cgpa=cgpa)

@app.route('/admin/performance')
@admin_required
def admin_performance():
    with db() as con: students=con.execute('SELECT * FROM users ORDER BY full_name').fetchall()
    rows=[]
    for student in students:
        semesters,credits,points,cgpa=student_performance(student)
        rows.append({'student':student,'semesters':semesters,'credits':credits,'cgpa':cgpa})
    return render_template('admin/performance_index.html',rows=rows)

@app.route('/admin/accounts', methods=['GET','POST'])
@superadmin_required
def superadmin_accounts():
    if request.method=='POST':
        username=request.form.get('username','').strip()
        password=request.form.get('password','')
        role=request.form.get('role','admin')
        if not re.fullmatch(r'[A-Za-z0-9_.@-]{3,80}',username) or len(password)<12 or role not in ('admin','superadmin'):
            flash('Enter a valid username, role and password of at least 12 characters.','danger')
        else:
            try:
                with db() as con:
                    con.execute('INSERT INTO admins(username,password_hash,role,is_active) VALUES(?,?,?,1)',(username,generate_password_hash(password),role)); con.commit()
                flash(f'{role.title()} account created successfully.','success')
            except sqlite3.IntegrityError: flash('That administrator username already exists.','warning')
        return redirect(url_for('superadmin_accounts'))
    with db() as con: accounts=con.execute('SELECT id,username,role,is_active,created_at FROM admins ORDER BY role DESC,username').fetchall()
    return render_template('admin/accounts.html',accounts=accounts)

@app.route('/admin/accounts/<int:account_id>/manage', methods=['POST'])
@superadmin_required
def superadmin_account_manage(account_id):
    action=request.form.get('action','')
    with db() as con:
        target=con.execute('SELECT * FROM admins WHERE id=?',(account_id,)).fetchone()
        if not target: abort(404)
        if target['id']==session.get('admin_id') and action in ('disable','demote'):
            flash('You cannot disable or demote your own active SuperAdmin account.','danger')
        elif action=='toggle':
            new_state=0 if target['is_active'] else 1
            if target['role']=='superadmin' and new_state==0 and con.execute("SELECT COUNT(*) n FROM admins WHERE role='superadmin' AND is_active=1").fetchone()['n']<=1:
                flash('At least one active SuperAdmin must remain.','danger')
            else:
                con.execute('UPDATE admins SET is_active=? WHERE id=?',(new_state,account_id)); con.commit(); flash('Administrator status updated.','success')
        elif action=='reset':
            pw=request.form.get('new_password','')
            if len(pw)<12: flash('New password must contain at least 12 characters.','danger')
            else: con.execute('UPDATE admins SET password_hash=? WHERE id=?',(generate_password_hash(pw),account_id)); con.commit(); flash('Administrator password reset.','success')
        elif action=='role':
            role=request.form.get('role','admin')
            if role not in ('admin','superadmin'): flash('Invalid role.','danger')
            elif target['role']=='superadmin' and role=='admin' and con.execute("SELECT COUNT(*) n FROM admins WHERE role='superadmin' AND is_active=1").fetchone()['n']<=1: flash('At least one active SuperAdmin must remain.','danger')
            else: con.execute('UPDATE admins SET role=? WHERE id=?',(role,account_id)); con.commit(); flash('Administrator role updated.','success')
        else: flash('Unknown account action.','danger')
    return redirect(url_for('superadmin_accounts'))

# Document uploads and academic-note publishing are intentionally disabled.
# Academic work is managed through semester subject mappings and mark records.

@app.route('/manifest.webmanifest')
def manifest(): return app.send_static_file('manifest.webmanifest')
@app.route('/service-worker.js')
def service_worker():
    response=make_response(app.send_static_file('service-worker.js')); response.headers['Service-Worker-Allowed']='/'; response.headers['Cache-Control']='no-cache'; return response
@app.errorhandler(404)
def not_found(e): return render_template('404.html'),404
@app.errorhandler(413)
def too_large(e):
    if session.get('user_id'):
        flash('Profile photo must be smaller than 3 MB.','danger')
        return redirect(url_for('profile'))
    return 'Request too large.', 413

init_db()
if __name__=='__main__': app.run(debug=os.environ.get('FLASK_DEBUG','0')=='1',host='0.0.0.0',port=int(os.environ.get('PORT',5000)))
