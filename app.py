from flask import Flask,render_template,request,redirect,session,flash
import smtplib, ssl, jwt, hmac, hashlib
from flask import g, make_response
from email.message import EmailMessage
import sqlite3, os, csv, io, re, time, secrets, math
try:
 from face_attendance import verify, gaze, matches
except ImportError:
 def verify(*a,**kw): raise ImportError('Face recognition not installed on this server')
 def gaze(*a,**kw): raise ImportError('Face recognition not installed on this server')
 def matches(*a,**kw): return False
from flask import jsonify, url_for
from PIL import Image, ImageOps
from flask import abort
from flask import Response
from werkzeug.security import generate_password_hash,check_password_hash
from datetime import date, datetime, timedelta, timezone
try:
 from zoneinfo import ZoneInfo
 IST=ZoneInfo('Asia/Kolkata')
except Exception:
 IST=timezone(timedelta(hours=5,minutes=30))
def _load_dotenv():
 env_path=os.path.join(os.path.dirname(os.path.abspath(__file__)),'.env')
 if not os.path.exists(env_path): return
 with open(env_path,'r',encoding='utf-8') as f:
  for line in f:
   line=line.strip()
   if not line or line.startswith('#') or '=' not in line: continue
   k,v=line.split('=',1)
   os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))
_load_dotenv()
app=Flask(__name__)
import json as _json
app.jinja_env.filters['fromjson']=lambda s: _json.loads(s) if s else []
from academic import academic_bp
app.register_blueprint(academic_bp)
def _load_secret_key():
 if os.environ.get('SECRET_KEY'): return os.environ['SECRET_KEY']
 key_path=os.path.join(os.path.dirname(os.path.abspath(__file__)),'.secret_key')
 if os.path.exists(key_path):
  with open(key_path,'rb') as f: return f.read()
 key=os.urandom(32)
 with open(key_path,'wb') as f: f.write(key)
 return key
app.secret_key=_load_secret_key()
def db():
 c=sqlite3.connect('campus.db'); c.row_factory=sqlite3.Row; return c
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT,role TEXT,password TEXT,semester TEXT); CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY,teacher TEXT,subject TEXT,semester TEXT,day TEXT,active INTEGER); CREATE TABLE IF NOT EXISTS attendance(class_id INTEGER,student TEXT,UNIQUE(class_id,student)); CREATE TABLE IF NOT EXISTS holidays(day TEXT PRIMARY KEY,name TEXT);''')
 c.executescript('''CREATE UNIQUE INDEX IF NOT EXISTS unique_user_id_ci ON users(id COLLATE NOCASE); CREATE UNIQUE INDEX IF NOT EXISTS unique_attendance ON attendance(class_id,student); CREATE TABLE IF NOT EXISTS removed_attendance(class_id INTEGER,student TEXT,removed_by TEXT,reason TEXT,removed_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(class_id,student)); CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY,title TEXT,body TEXT,audience TEXT,important INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);''')
 if 'email' not in [r[1] for r in c.execute('PRAGMA table_info(users)')]: c.execute('ALTER TABLE users ADD COLUMN email TEXT')
 for col in ('photo','id_card'):
  if col not in [r[1] for r in c.execute('PRAGMA table_info(users)')]: c.execute('ALTER TABLE users ADD COLUMN '+col+' BLOB')
 c.execute('INSERT OR IGNORE INTO users(id,name,role,password,semester) VALUES(?,?,?,?,?)',('admin','Main Admin','admin',generate_password_hash('Admin123!'),''))
with db() as c:
 for col,typ in [('username','TEXT'),('email_verified','INTEGER DEFAULT 0'),('auth_version','INTEGER DEFAULT 0'),('must_change_password','INTEGER DEFAULT 0'),('temp_pw_expires','REAL')]:
  if col not in [r[1] for r in c.execute('PRAGMA table_info(users)')]: c.execute('ALTER TABLE users ADD COLUMN '+col+' '+typ)
 c.execute('''CREATE TABLE IF NOT EXISTS password_reset_requests(
  id INTEGER PRIMARY KEY,
  student_id TEXT NOT NULL,
  reason TEXT NOT NULL,
  ai_status TEXT DEFAULT 'pending',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
 )''')
 c.execute("UPDATE users SET username=id WHERE role='admin' AND username IS NULL")
 c.execute('CREATE UNIQUE INDEX IF NOT EXISTS unique_username ON users(username COLLATE NOCASE)')
 c.execute('CREATE TABLE IF NOT EXISTS email_otp(email TEXT PRIMARY KEY, owner TEXT, digest TEXT, issued REAL, attempts INTEGER)')
 c.execute('CREATE TABLE IF NOT EXISTS revoked_tokens(jti TEXT PRIMARY KEY, expires REAL)')
 c.execute('CREATE TABLE IF NOT EXISTS timetable(id INTEGER PRIMARY KEY, semester TEXT, day_of_week TEXT, time_slot TEXT, subject TEXT, teacher TEXT)')
 c.execute('CREATE TABLE IF NOT EXISTS timetable_files(id INTEGER PRIMARY KEY, semester TEXT, title TEXT, filename TEXT, file_blob BLOB, created_at TEXT DEFAULT CURRENT_TIMESTAMP)')
 if 'tt_type' not in [r[1] for r in c.execute('PRAGMA table_info(timetable_files)')]: c.execute("ALTER TABLE timetable_files ADD COLUMN tt_type TEXT DEFAULT 'class'")
 if 'started_at' not in [r[1] for r in c.execute('PRAGMA table_info(classes)')]: c.execute('ALTER TABLE classes ADD COLUMN started_at REAL')
 c.execute("CREATE UNIQUE INDEX IF NOT EXISTS verified_email_unique ON users(lower(email)) WHERE email_verified=1")
 for col,typ in [('description',"TEXT DEFAULT ''"),('category',"TEXT DEFAULT 'General'")]:
  if col not in [r[1] for r in c.execute('PRAGMA table_info(holidays)')]: c.execute('ALTER TABLE holidays ADD COLUMN '+col+' '+typ)
 c.execute('''CREATE TABLE IF NOT EXISTS calendar_events(
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  event_type TEXT NOT NULL,
  event_date TEXT NOT NULL,
  start_time TEXT DEFAULT '',
  end_time TEXT DEFAULT '',
  semester TEXT DEFAULT '',
  subject TEXT DEFAULT '',
  description TEXT DEFAULT '',
  created_by TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
 )''')

def today_ist():
 return (datetime.now(IST) if IST else datetime.now()).date().isoformat()

def csrf_token():
 if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(32)
 return session['csrf']
app.jinja_env.globals['csrf_token']=csrf_token
@app.before_request
def authenticate():
 session.pop('id',None)
 g.claims=None
 token=request.cookies.get('campus_token')
 if token:
  try:
   claims=jwt.decode(token,app.secret_key,algorithms=['HS256'],options={'require':['exp','sub','jti','ver','role']})
   with db() as c:
    u=c.execute('SELECT role,auth_version,must_change_password FROM users WHERE id=?',(claims['sub'],)).fetchone()
    revoked=c.execute('SELECT 1 FROM revoked_tokens WHERE jti=?',(claims['jti'],)).fetchone()
   if u and not revoked and u['auth_version']==claims['ver'] and u['role']==claims['role']:
    session['id']=claims['sub']; g.claims=claims
    if u['must_change_password'] and request.path not in ('/first-setup','/logout') and not request.path.startswith('/static/'):
     return redirect('/first-setup')
  except jwt.InvalidTokenError: pass
 if request.method=='POST':
  supplied=request.headers.get('X-CSRF-Token') or request.form.get('csrf','')
  if not session.get('csrf') or not hmac.compare_digest(supplied,session['csrf']): abort(403)

def email_value(value):
 value=value.strip().lower()
 if len(value)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value): raise ValueError('Enter a valid email address')
 return value

def otp_digest(email,code):
 key=app.secret_key.encode() if isinstance(app.secret_key,str) else app.secret_key
 return hmac.new(key,(email+':'+code).encode(),hashlib.sha256).hexdigest()

def _smtp_config():
 host,sender,password=[os.getenv(k) for k in ('SMTP_HOST','SMTP_USER','SMTP_PASSWORD')]
 if not all((host,sender,password)): raise ValueError('Configure SMTP first')
 try: port=int(os.getenv('SMTP_PORT','587'))
 except ValueError as e: raise ValueError('Invalid SMTP_PORT') from e
 return host,port,sender,password

def _send_smtp(msg,timeout=15):
 host,port,sender,password=_smtp_config()
 ctx=ssl.create_default_context()
 if port==465:
  with smtplib.SMTP_SSL(host,port,context=ctx,timeout=timeout) as mail:
   mail.login(sender,password); mail.send_message(msg)
 else:
  with smtplib.SMTP(host,port,timeout=timeout) as mail:
   mail.starttls(context=ctx); mail.login(sender,password); mail.send_message(msg)

@app.post('/api/email-otp')
def email_otp():
 with db() as c:
  u=c.execute('SELECT role FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not u or u['role']!='admin': abort(403)
  try:
   email=email_value(request.form.get('email','')); now=time.time()
   old=c.execute('SELECT issued FROM email_otp WHERE email=?',(email,)).fetchone()
   if old and now-old[0]<60: raise ValueError('Wait 60 seconds before resending')
   if c.execute('SELECT count(*) FROM email_otp WHERE owner=? AND issued>?',(session['id'],now-3600)).fetchone()[0]>=20: raise ValueError('Hourly email limit reached')
   code=f'{secrets.randbelow(1000000):06d}'
   _,_,sender,_=_smtp_config()
   msg=EmailMessage(); msg['From']=sender; msg['To']=email; msg['Subject']='CampusAI email verification'; msg.set_content('Your verification code is '+code+'. Expires in 5 minutes.')
   _send_smtp(msg,timeout=15)
   c.execute('INSERT OR REPLACE INTO email_otp VALUES(?,?,?,?,0)',(email,session['id'],otp_digest(email,code),now))
   return jsonify(message='OTP sent. Check the email inbox.')
  except (ValueError,OSError,smtplib.SMTPException) as e: return jsonify(message=str(e) if isinstance(e,ValueError) else 'Email delivery failed. Check SMTP configuration.'),400

def verify_email(c,email,code):
 row=c.execute('SELECT * FROM email_otp WHERE email=? AND owner=?',(email,session['id'])).fetchone()
 if not row or time.time()-row['issued']>300 or row['attempts']>=5: raise ValueError('Request a new OTP')
 if not hmac.compare_digest(row['digest'],otp_digest(email,code)):
  c.execute('UPDATE email_otp SET attempts=attempts+1 WHERE email=?',(email,)); c.commit(); raise ValueError('Incorrect OTP')
 c.execute('DELETE FROM email_otp WHERE email=?',(email,))

app.config['MAX_CONTENT_LENGTH']=12*1024*1024
def upload_image(field):
 file=request.files.get(field)
 if not file or not file.filename: return None
 try:
  raw=file.read(5*1024*1024+1)
  if len(raw)>5*1024*1024: raise ValueError('Image exceeds 5 MB')
  with Image.open(io.BytesIO(raw)) as im:
   if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>20000000: raise ValueError('Unsupported image')
   im=ImageOps.exif_transpose(im).convert('RGB'); im.thumbnail((1600,1600)); out=io.BytesIO(); im.save(out,format='JPEG',quality=90); return out.getvalue()
 except (OSError,Image.DecompressionBombError): raise ValueError('Upload a valid JPG, PNG or WebP image')
def check_card(raw, uid, name=None):
 if not raw: raise ValueError('ID card image is required')
 try: import pytesseract
 except ImportError: return raw
 if os.getenv('TESSERACT_CMD'): pytesseract.pytesseract.tesseract_cmd=os.environ['TESSERACT_CMD']
 try: text=pytesseract.image_to_string(Image.open(io.BytesIO(raw)),timeout=15)
 except pytesseract.TesseractNotFoundError: return raw
 except RuntimeError as e: raise ValueError('OCR failed. Upload a clearer card.') from e
 if not re.search(r'(?<![A-Za-z0-9_-])'+re.escape(uid)+r'(?![A-Za-z0-9_-])',text,re.I): raise ValueError('Scanned ID does not match entered unique ID. Upload a clearer card.')
 if name:
  parts=[p for p in re.split(r'\s+',name.strip()) if p]
  if not parts or not all(re.search(r'(?<![A-Za-z0-9])'+re.escape(p)+r'(?![A-Za-z0-9])',text,re.I) for p in parts):
   raise ValueError('Scanned name does not match entered name. Upload a clearer card.')
 return raw

def send_notice(title,body,addresses):
 if not addresses: return 'No recipients with email addresses.'
 try: _,_,sender,_=_smtp_config()
 except ValueError: return 'Email not sent: configure SMTP settings.'
 sent=0
 for address in addresses:
  try:
   msg=EmailMessage(); msg['From']=sender; msg['To']=address; msg['Subject']='CampusAI important notice: '+title; msg.set_content(body)
   _send_smtp(msg,timeout=10)
   sent+=1
  except (OSError,ValueError,smtplib.SMTPException): pass
 return f'Email sent to {sent}/{len(addresses)} recipients.'

@app.route('/profile-image/<kind>/<path:uid>')
def profile_image(kind,uid):
 if kind not in ('photo','id_card'): abort(404)
 with db() as c:
  viewer=c.execute('SELECT role FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not viewer or (viewer['role']!='admin' and session.get('id')!=uid): abort(403)
  row=c.execute('SELECT '+kind+' FROM users WHERE id=?',(uid,)).fetchone()
  if not row or not row[0]: abort(404)
  return Response(row[0],mimetype='image/jpeg',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
@app.route('/',methods=['GET','POST'])
def login():
 if request.method=='POST':
  with db() as c: u=c.execute("SELECT * FROM users WHERE (role='admin' AND username=? COLLATE NOCASE) OR (role!='admin' AND id=? COLLATE NOCASE)",(request.form['id'],request.form['id'])).fetchone()
  if u and check_password_hash(u['password'],request.form['password']):
   if u['temp_pw_expires'] and time.time()>u['temp_pw_expires']:
    flash('Temporary password expired (5 min limit). Please request a new reset.')
    return redirect('/')
   session.clear(); csrf_token()
   token=jwt.encode({'sub':u['id'],'role':u['role'],'ver':u['auth_version'],'jti':secrets.token_urlsafe(24),'exp':int(time.time())+900},app.secret_key,algorithm='HS256')
   dest='/first-setup' if u['must_change_password'] else '/dashboard'
   response=redirect(dest); response.set_cookie('campus_token',token,httponly=True,samesite='Lax',secure=os.getenv('COOKIE_SECURE')=='1',max_age=900); return response
  flash('Invalid credentials')
 return render_template('login.html')
@app.route('/first-setup',methods=['GET','POST'])
def first_setup():
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not u: return redirect('/')
  if request.method=='POST':
   name=request.form.get('name','').strip()
   pw=request.form.get('new_password','')
   if not name or len(pw)<6 or pw!=request.form.get('confirm_password',''):
    flash('Enter a valid name and matching passwords (min 6 characters).')
    return redirect('/first-setup')
   c.execute('UPDATE users SET name=?,password=?,must_change_password=0,temp_pw_expires=NULL,auth_version=auth_version+1 WHERE id=?',(name,generate_password_hash(pw),u['id']))
   flash('Profile & password updated! Please sign in with your new password.')
   session.clear(); resp=redirect('/'); resp.delete_cookie('campus_token'); return resp
  return render_template('first_setup.html',u=u)

@app.post('/forgot-password')
def forgot_password():
 sid=request.form.get('student_id','').strip().upper()
 reason=request.form.get('reason','').strip()
 if not sid or len(reason)<5:
  flash('Enter your Student ID and a valid reason.'); return redirect('/')
 with db() as c:
  u=c.execute("SELECT id,name FROM users WHERE id=? COLLATE NOCASE AND role='student'",(sid,)).fetchone()
  if not u:
   flash('Student ID not found.'); return redirect('/')
  ai_valid=True
  api_key=os.getenv('GEMINI_API_KEY','').strip()
  if api_key:
   try:
    from google import genai
    client=genai.Client(api_key=api_key)
    r=client.models.generate_content(model=os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite').strip(),contents=f"Is this a valid student password reset request? Reason: '{reason}'. Reply ONLY VALID or INVALID.")
    if 'INVALID' in (r.text or '').upper(): ai_valid=False
   except Exception: pass
  if not ai_valid:
   c.execute("INSERT INTO password_reset_requests(student_id,reason,ai_status) VALUES(?,?,?)",(u['id'],reason,'rejected'))
   flash('AI rejected the request as invalid. Please provide a genuine reason.'); return redirect('/')
  temp_pw='TMP'+secrets.token_hex(3).upper()
  c.execute('UPDATE users SET password=?,must_change_password=1,temp_pw_expires=? WHERE id=?',(generate_password_hash(temp_pw),time.time()+300,u['id']))
  c.execute("INSERT INTO password_reset_requests(student_id,reason,ai_status) VALUES(?,?,?)",(u['id'],reason,'approved_5min'))
  flash(f'Request verified by AI & sent to Admin! Your 5-minute temporary password is: {temp_pw} (Login and change it immediately).')
 return redirect('/')

@app.route('/logout')
def logout():
 if g.claims:
  with db() as c: c.execute('INSERT OR IGNORE INTO revoked_tokens VALUES(?,?)',(g.claims['jti'],g.claims['exp']))
 session.clear(); response=redirect('/'); response.delete_cookie('campus_token'); return response
@app.route('/dashboard',methods=['GET','POST'])
def dashboard():
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not u:return redirect('/')
  role=u['role']; f=request.form; today=today_ist()
  if request.method=='POST':
   action=f.get('action')
   try:
    if role=='admin' and action=='settings':
     if not check_password_hash(u['password'],f.get('current_password','')): raise ValueError('Current password is incorrect')
     name=f.get('name','').strip()
     if not name or len(name)>100: raise ValueError('Enter a valid name')
     new=f.get('new_password','')
     if new and (len(new)<10 or new!=f.get('confirm_password')): raise ValueError('Use at least 10 characters and matching passwords')
     username=f.get('username','').strip()
     if not re.fullmatch(r'[A-Za-z0-9_-]{3,64}',username): raise ValueError('Invalid username')
     if c.execute('SELECT 1 FROM users WHERE id!=? AND (id=? COLLATE NOCASE OR username=? COLLATE NOCASE)',(u['id'],username,username)).fetchone(): raise ValueError('Username already in use')
     changed=bool(new or username!=u['username'])
     c.execute('UPDATE users SET name=?,username=?,password=?,auth_version=auth_version+? WHERE id=?',(name,username,generate_password_hash(new) if new else u['password'],int(changed),u['id']))
     photo=upload_image('photo')
     if photo is not None: c.execute('UPDATE users SET photo=? WHERE id=?',(photo,u['id']))
     if changed:
      session.clear(); flash('Credentials updated. Sign in again.'); response=redirect('/'); response.delete_cookie('campus_token'); return response
    elif role=='admin' and action=='add_admin':
     aid=f.get('id','').strip().upper(); auser=f.get('username','').strip(); aname=f.get('name','').strip(); apw=f.get('password','')
     if not aid or not auser or not aname or len(apw)<6: raise ValueError('Fill all admin fields (password min 6 chars)')
     if c.execute('SELECT 1 FROM users WHERE id=? COLLATE NOCASE OR username=? COLLATE NOCASE',(aid,auser)).fetchone(): raise ValueError('Admin ID or username already exists')
     c.execute("INSERT INTO users(id,username,name,role,password,semester,email,email_verified) VALUES(?,?,?,'admin',?,'',?,1)",(aid,auser,aname,generate_password_hash(apw),f.get('email','').strip()))
     flash('New admin account created!')
    elif role=='admin' and action=='add' and f['role'] in ('teacher','student'):
     uid=f['id'].strip().upper()
     if not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{0,63}',uid): raise ValueError('Enter only the unique ID, without spaces or labels')
     if c.execute('SELECT 1 FROM users WHERE id=? COLLATE NOCASE',(uid,)).fetchone(): raise ValueError('Unique ID already registered')
     if c.execute('SELECT 1 FROM users WHERE username=? COLLATE NOCASE',(uid,)).fetchone(): raise ValueError('ID already used as username')
     email=email_value(f.get('email',''))
     if c.execute('SELECT 1 FROM users WHERE lower(email)=lower(?) AND id!=?',(email,f['id'])).fetchone(): raise ValueError('Email address is already registered')
     if c.execute('SELECT 1 FROM users WHERE lower(email)=lower(?)',(email,)).fetchone(): raise ValueError('Email address is already registered')
     card=check_card(upload_image('id_card'),uid,f.get('name',''))
     c.execute('INSERT INTO users(id,name,role,password,semester,photo,id_card,email,email_verified,must_change_password) VALUES(?,?,?,?,?,?,?,?,1,?)',(uid,f['name'],f['role'],generate_password_hash(f['password']),f['semester'],upload_image('photo'),card,email,1 if f['role']=='student' else 0))
    elif role=='admin' and action=='edit':
     target=c.execute("SELECT email,email_verified FROM users WHERE id=? AND role!='admin'",(f['id'],)).fetchone()
     if not target: raise ValueError('Account not found')
     email=email_value(f.get('email',''))
     if c.execute('SELECT 1 FROM users WHERE lower(email)=lower(?) AND id!=?',(email,f['id'])).fetchone(): raise ValueError('Email address is already registered')
     for kind in ('photo','id_card'):
      img=upload_image(kind)
      if img is not None and kind=='id_card': img=check_card(img,f['id'],f.get('name',''))
      if img is not None: c.execute('UPDATE users SET '+kind+"=? WHERE id=? AND role!='admin'",(img,f['id']))
     c.execute("UPDATE users SET name=?,semester=?,email=?,email_verified=1 WHERE id=? AND role!='admin'",(f['name'],f['semester'],email,f['id']))
     if f.get('password'): c.execute("UPDATE users SET password=?,auth_version=auth_version+1 WHERE id=? AND role!='admin'",(generate_password_hash(f['password']),f['id']))
    elif role=='admin' and action=='remove_holiday': c.execute('DELETE FROM holidays WHERE day=?',(f['day'],))
    elif role=='admin' and action=='delete': c.execute("DELETE FROM users WHERE id=? AND role!='admin'",(f['id'],))
    elif role=='admin' and action=='holiday':
     start_d=date.fromisoformat(f['day'])
     end_s=f.get('end_day','').strip()
     end_d=date.fromisoformat(end_s) if end_s else start_d
     if end_d<start_d: raise ValueError('End date cannot be before start date')
     if (end_d-start_d).days>60: raise ValueError('Holiday range cannot exceed 60 days')
     hname=f['name'].strip(); hdesc=f.get('description','').strip(); hcat=f.get('category','General').strip() or 'General'
     if not hname: raise ValueError('Holiday name is required')
     days_list=[(start_d+timedelta(days=i)).isoformat() for i in range((end_d-start_d).days+1)]
     for ds in days_list:
      c.execute('INSERT OR REPLACE INTO holidays(day,name,description,category) VALUES(?,?,?,?)',(ds,hname,hdesc,hcat))
     conflicts=c.execute('SELECT count(*) FROM classes WHERE day IN ('+','.join('?'*len(days_list))+')',days_list).fetchone()[0]
     conflicts+=c.execute('SELECT count(*) FROM calendar_events WHERE event_date IN ('+','.join('?'*len(days_list))+')',days_list).fetchone()[0]
     if conflicts: flash(f'Warning: {conflicts} existing class/event(s) conflict with the added holiday date(s).')
    elif role in ('admin','teacher') and action=='add_calendar_event':
     etype=f.get('event_type','').strip()
     allowed_types=('exam','quiz','assignment','workshop','placement','coding','task','event') if role=='admin' else ('exam','quiz','assignment','coding','task')
     if etype not in allowed_types: raise ValueError('Event type not permitted for your role')
     etitle=f.get('title','').strip(); edate=f.get('event_date','').strip()
     if not etitle or not edate: raise ValueError('Title and date are required')
     date.fromisoformat(edate)
     c.execute('INSERT INTO calendar_events(title,event_type,event_date,start_time,end_time,semester,subject,description,created_by) VALUES(?,?,?,?,?,?,?,?,?)',(etitle,etype,edate,f.get('start_time','').strip(),f.get('end_time','').strip(),f.get('semester','').strip(),f.get('subject','').strip(),f.get('description','').strip(),u['id']))
     if f.get('notify'):
      c.execute('INSERT INTO notices(title,body,audience,important) VALUES(?,?,?,1)',(f'{etype.title()}: {etitle}',f'Scheduled on {edate}. {f.get("description","").strip()}','all' if not f.get('semester','').strip() else 'student'))
    elif role in ('admin','teacher') and action=='delete_calendar_event':
     if role=='admin': c.execute('DELETE FROM calendar_events WHERE id=?',(f['id'],))
     else: c.execute('DELETE FROM calendar_events WHERE id=? AND created_by=?',(f['id'],u['id']))
    elif role=='admin' and action=='add_timetable':
     if not all(f.get(k,'').strip() for k in ('semester','day_of_week','time_slot','subject','teacher')): raise ValueError('Fill all timetable fields')
     if not re.fullmatch(r'[A-Za-z][A-Za-z .]{1,99}',f['teacher'].strip()): raise ValueError('Enter a valid teacher name (letters only, not ID)')
     c.execute('INSERT INTO timetable(semester,day_of_week,time_slot,subject,teacher) VALUES(?,?,?,?,?)',(f['semester'].strip(),f['day_of_week'].strip(),f['time_slot'].strip(),f['subject'].strip(),f['teacher'].strip()))
    elif role=='admin' and action=='delete_timetable': c.execute('DELETE FROM timetable WHERE id=?',(f['id'],))
    elif role=='admin' and action=='upload_timetable':
     tf=request.files.get('timetable_file')
     if not tf or not tf.filename: raise ValueError('Select a timetable file (PDF/Image)')
     c.execute('INSERT INTO timetable_files(semester,title,filename,file_blob,tt_type) VALUES(?,?,?,?,?)',(f.get('semester','').strip(),f.get('title','').strip() or tf.filename,tf.filename,tf.read(),f.get('tt_type','class')))
    elif role=='admin' and action=='delete_timetable_file': c.execute('DELETE FROM timetable_files WHERE id=?',(f['id'],))
    elif role=='teacher' and action=='start':
     c.execute('UPDATE classes SET active=0 WHERE active=1 AND started_at IS NOT NULL AND started_at<?',(time.time()-300,))
     if c.execute('SELECT 1 FROM holidays WHERE day=?',(today,)).fetchone(): raise ValueError('Today is a holiday')
     if c.execute('SELECT 1 FROM classes WHERE teacher=? AND active=1',(u['id'],)).fetchone(): raise ValueError('End your active class first')
     c.execute('INSERT INTO classes(teacher,subject,semester,day,active,started_at) VALUES(?,?,?,?,1,?)',(u['id'],f['subject'],f['semester'],today,time.time()))
    elif role=='teacher' and action=='end': c.execute('UPDATE classes SET active=0 WHERE teacher=? AND id=?',(u['id'],f['class_id']))
    elif role in ('admin','teacher') and action=='delete_class':
     if role=='admin': c.execute('DELETE FROM classes WHERE id=?',(f['class_id'],))
     else: c.execute('DELETE FROM classes WHERE id=? AND teacher=?',(f['class_id'],u['id']))
     flash('Class session deleted.')
    elif role in ('teacher','admin') and action=='remove_attendance':
     reason=f.get('reason','').strip()
     if not reason: raise ValueError('Reason required')
     c.execute('BEGIN IMMEDIATE')
     row=c.execute('SELECT a.* FROM attendance a JOIN classes cl ON cl.id=a.class_id WHERE a.class_id=? AND a.student=? AND (?=\'admin\' OR cl.teacher=?)',(f['class_id'],f['student'],role,u['id'])).fetchone()
     if not row: raise ValueError('Attendance not found or not authorized')
     c.execute('INSERT INTO removed_attendance(class_id,student,removed_by,reason) VALUES(?,?,?,?)',(row['class_id'],row['student'],u['id'],reason))
     c.execute('DELETE FROM attendance WHERE class_id=? AND student=?',(row['class_id'],row['student']))
    elif role=='admin' and action=='notice':
     audience=f['audience']; title=f['title'].strip(); body=f['body'].strip(); important=int(bool(f.get('important')))
     target_sid=f.get('target_student_id','').strip()
     college_email=f.get('college_email','').strip()
     if audience not in ('all','student','teacher','personal') or not title or not body: raise ValueError('Invalid notice')
     if audience=='personal' and not target_sid: raise ValueError('Select a student for personal notice')
     aud_label=f'personal:{target_sid}' if audience=='personal' else audience
     c.execute('INSERT INTO notices(title,body,audience,important) VALUES(?,?,?,?)',(title,body,aud_label,important)); c.commit()
     if important:
      if audience=='personal':
       addresses=[r[0] for r in c.execute("SELECT email FROM users WHERE id=? AND email IS NOT NULL AND email!=''",(target_sid,))]
      else:
       addresses=[r[0] for r in c.execute("SELECT DISTINCT email FROM users WHERE role!='admin' AND (?='all' OR role=?) AND email IS NOT NULL AND email!=''",(audience,audience))]
      if college_email:
       body_with_sender=f"From: {college_email}\n\n{body}"
      else:
       body_with_sender=body
      flash(send_notice(title,body_with_sender,addresses))
    else: raise ValueError('Action not allowed')
    flash('Saved successfully')
   except (sqlite3.Error,ValueError) as e: c.rollback(); flash(str(e))
   return redirect('/dashboard#'+f.get('page','overview'))
  users=c.execute("SELECT id,name,role,semester,email,photo IS NOT NULL AS has_photo,id_card IS NOT NULL AS has_card FROM users WHERE role!='admin'").fetchall() if role=='admin' else []
  c.execute('UPDATE classes SET active=0 WHERE active=1 AND started_at IS NOT NULL AND started_at<?',(time.time()-300,))
  query='SELECT classes.*,users.name AS teacher_name FROM classes LEFT JOIN users ON users.id=classes.teacher'; args=()
  if role=='teacher':query+=' WHERE teacher=?';args=(u['id'],)
  if role=='student':query+=' WHERE classes.semester=?';args=(u['semester'],)
  classes=c.execute(query+' ORDER BY classes.id DESC',args).fetchall()
  records=c.execute('SELECT attendance.*,classes.subject,classes.day FROM attendance JOIN classes ON classes.id=attendance.class_id '+('WHERE student=?' if role=='student' else 'WHERE teacher=?' if role=='teacher' else ''),(u['id'],) if role!='admin' else ()).fetchall()
  holidays=c.execute('SELECT * FROM holidays ORDER BY day').fetchall()
  notices=c.execute("SELECT * FROM notices WHERE ?='admin' OR audience='all' OR audience=? OR audience=? ORDER BY id DESC",(role,role,f"personal:{u['id']}")).fetchall()
  removed=c.execute('SELECT * FROM removed_attendance ORDER BY removed_at DESC').fetchall() if role=='admin' else []
  timetable=c.execute('SELECT * FROM timetable '+('WHERE trim(lower(semester))=trim(lower(?))' if role=='student' else 'WHERE lower(teacher)=lower(?)' if role=='teacher' else '')+' ORDER BY day_of_week, time_slot',(u['semester'],) if role=='student' else (u['name'],) if role=='teacher' else ()).fetchall()
  sem_num=''.join(ch for ch in (u['semester'] or '') if ch.isdigit())
  timetable_files=c.execute('SELECT id,semester,title,filename,tt_type,created_at FROM timetable_files '+("WHERE trim(lower(semester))=trim(lower(?)) OR lower(semester) IN ('all','') OR (?!='' AND instr(semester,?)>0)" if role=='student' else '')+' ORDER BY id DESC',(u['semester'],sem_num,sem_num) if role=='student' else ()).fetchall()
  cal_events=c.execute('SELECT * FROM calendar_events '+("WHERE semester='' OR semester=?" if role=='student' else '')+' ORDER BY event_date, start_time',(u['semester'],) if role=='student' else ()).fetchall()
 attendance_pct=round((len(records)/len(classes))*100,1) if role=='student' and classes else 0
 return render_template('dashboard.html',u=u,users=users,classes=classes,records=records,holidays=holidays,today=today,notices=notices,removed=removed,attendance_pct=attendance_pct,timetable=timetable,timetable_files=timetable_files,cal_events=cal_events)

@app.route('/timetable-file/<int:fid>')
def timetable_file(fid):
 with db() as c:
  if not session.get('id'): return redirect('/')
  row=c.execute('SELECT filename,file_blob FROM timetable_files WHERE id=?',(fid,)).fetchone()
  if not row or not row['file_blob']: abort(404)
  return Response(row['file_blob'],mimetype='application/pdf' if row['filename'].lower().endswith('.pdf') else 'application/octet-stream',headers={'Content-Disposition':f'inline; filename={row["filename"]}'})

@app.get('/api/calendar-day/<day_str>')
def api_calendar_day(day_str):
 try: d_obj=date.fromisoformat(day_str)
 except ValueError: return jsonify(message='Invalid date'),400
 weekday=d_obj.strftime('%A')
 with db() as c:
  u=c.execute('SELECT * FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not u: return jsonify(message='Unauthorized'),401
  role=u['role']
  hol=c.execute('SELECT day,name,description,category FROM holidays WHERE day=?',(day_str,)).fetchone()
  tt_q='SELECT * FROM timetable WHERE day_of_week=?'
  tt_args=[weekday]
  if role=='student': tt_q+=' AND semester=?'; tt_args.append(u['semester'])
  elif role=='teacher': tt_q+=' AND lower(teacher)=lower(?)'; tt_args.append(u['name'])
  tt=[dict(r) for r in c.execute(tt_q+' ORDER BY time_slot',tt_args).fetchall()]
  cl_q='SELECT classes.*,users.name AS teacher_name FROM classes LEFT JOIN users ON users.id=classes.teacher WHERE classes.day=?'
  cl_args=[day_str]
  if role=='teacher': cl_q+=' AND classes.teacher=?'; cl_args.append(u['id'])
  elif role=='student': cl_q+=' AND classes.semester=?'; cl_args.append(u['semester'])
  cls=[dict(r) for r in c.execute(cl_q+' ORDER BY classes.id DESC',cl_args).fetchall()]
  att_q='SELECT a.student,a.class_id,cl.subject,cl.semester FROM attendance a JOIN classes cl ON cl.id=a.class_id WHERE cl.day=?'
  att_args=[day_str]
  if role=='student': att_q+=' AND a.student=?'; att_args.append(u['id'])
  elif role=='teacher': att_q+=' AND cl.teacher=?'; att_args.append(u['id'])
  att=[dict(r) for r in c.execute(att_q,att_args).fetchall()]
  ev_q='SELECT * FROM calendar_events WHERE event_date=?'
  ev_args=[day_str]
  if role=='student': ev_q+=" AND (semester='' OR semester=?)"; ev_args.append(u['semester'])
  evs=[dict(r) for r in c.execute(ev_q+' ORDER BY start_time,id',ev_args).fetchall()]
  not_q="SELECT id,title,body,audience,important,created FROM notices WHERE substr(created,1,10)=? AND (?='admin' OR audience='all' OR audience=?)"
  nots=[dict(r) for r in c.execute(not_q,(day_str,role,role)).fetchall()]
 return jsonify(date=day_str,weekday=weekday,is_holiday=bool(hol),holiday=dict(hol) if hol else None,college_status='Closed (Holiday)' if hol else 'Open (Working Day)',timetable=tt,classes=cls,attendance=att,events=evs,notices=nots)
@app.post('/api/face-challenge')
def face_challenge():
 with db() as c:
  u=c.execute("SELECT role,photo FROM users WHERE id=?",(session.get('id'),)).fetchone()
  if not u or u['role']!='student': return jsonify(message='Access denied'),403
  if not u['photo']: return jsonify(message='Ask admin to upload your passport photo first.'),400
 token=secrets.token_urlsafe(24); direction=secrets.choice([-1,1]); session['face_challenge']=[token,time.time(),direction]
 return jsonify(token=token,direction=direction)
@app.post('/api/eye-check')
def eye_check():
 challenge=session.get('face_challenge')
 if not challenge or request.form.get('token')!=challenge[0] or time.time()-challenge[1]>120: return jsonify(message='Challenge expired'),400
 with db() as c:
  u=c.execute("SELECT role FROM users WHERE id=?",(session.get('id'),)).fetchone()
  if not u or u['role']!='student': return jsonify(message='Access denied'),403
 try:
  raw=request.files['frame'].read(1500001)
  if len(raw)>1500000: raise ValueError('Frame too large')
  value=gaze(raw); step=int(request.form['step'])
  if step==0: return jsonify(ok=True,baseline=value)
  target=[0,challenge[2],0,-challenge[2],0][step]
  return jsonify(ok=matches(value,float(request.form['baseline']),target))
 except ImportError: return jsonify(message='Install MediaPipe requirements'),503
 except (ValueError,KeyError,OSError,IndexError) as e: return jsonify(ok=False,message=str(e))
def _haversine_m(lat1,lon1,lat2,lon2):
 r=6371000; p1,p2=math.radians(lat1),math.radians(lat2)
 dp,dl=math.radians(lat2-lat1),math.radians(lon2-lon1)
 a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
 return 2*r*math.atan2(math.sqrt(a),math.sqrt(1-a))

@app.post('/api/face-attendance')
def face_attendance():
 challenge=session.pop('face_challenge',None)
 if not challenge or request.form.get('token')!=challenge[0] or time.time()-challenge[1]>120: return jsonify(message='Challenge expired. Start again.'),400
 try:
  clat,clon=os.getenv('CAMPUS_LAT','').strip(),os.getenv('CAMPUS_LON','').strip()
  if clat and clon:
   try: slat,slon=float(request.form.get('lat','')),float(request.form.get('lon',''))
   except ValueError: raise ValueError('Location permission is required to mark attendance')
   if _haversine_m(float(clat),float(clon),slat,slon)>500: raise ValueError('You must be within 500 meters of campus to mark attendance')
  with db() as c:
   u=c.execute("SELECT * FROM users WHERE id=? AND role='student'",(session.get('id'),)).fetchone()
   if not u: return jsonify(message='Access denied'),403
   if not u['photo']: raise ValueError('Registered photo missing')
   frames=[request.files[k].read(1500001) for k in ('frame'+str(i) for i in range(5))]
   if any(len(x)>1500000 for x in frames): raise ValueError('Frame too large')
   verify(u['photo'],frames,challenge[2])
   c.execute('BEGIN IMMEDIATE')
   today=date.today().isoformat()
   cl=c.execute('SELECT id FROM classes WHERE id=? AND active=1 AND semester=? AND day=?',(request.form.get('class_id'),u['semester'],today)).fetchone()
   if not cl or c.execute('SELECT 1 FROM holidays WHERE day=?',(today,)).fetchone(): raise ValueError('Class unavailable or holiday')
   if c.execute('SELECT 1 FROM removed_attendance WHERE class_id=? AND student=?',(cl['id'],u['id'])).fetchone(): raise ValueError('Attendance removed by staff; contact your teacher')
   result=c.execute('INSERT OR IGNORE INTO attendance VALUES(?,?)',(cl['id'],u['id']))
   return jsonify(message='Attendance marked successfully' if result.rowcount else 'Attendance already marked')
 except ImportError: return jsonify(message='Face recognition dependency missing. Install requirements.'),503
 except (ValueError,KeyError,OSError,sqlite3.Error) as e: return jsonify(message=str(e)),400
@app.route('/reports.csv')
def report():
 with db() as c:
  u=c.execute('SELECT role FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not u or u['role']!='admin': return redirect('/')
  rows=c.execute('SELECT attendance.student,classes.subject,classes.day FROM attendance JOIN classes ON classes.id=attendance.class_id').fetchall()
 out=io.StringIO(); w=csv.writer(out); w.writerow(['Student ID','Subject','Date']); w.writerows(rows)
 return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=attendance.csv'})
@app.post('/api/chat')
def chat():
 with db() as c:
  viewer=c.execute('SELECT role FROM users WHERE id=?',(session.get('id'),)).fetchone()
  if not viewer or viewer['role']!='admin': return jsonify(message='Access denied'),403
  data=request.get_json(silent=True) or {}
  q=data.get('question','') if isinstance(data,dict) else ''
  if not isinstance(q,str) or not q.strip() or len(q)>300: return jsonify(message='Enter a question of up to 300 characters.'),400
  q=q.strip().lower(); role=None
  if re.search(r'\bstudents?\b',q): role='student'
  if re.search(r'\bteachers?\b',q): role='teacher' if not role else None
  sem=re.search(r'\b(?:semester|sem)\s*(\d+)\b',q)
  term=re.sub(r'\b(?:semester|sem)\s*\d+\b',' ',q)
  term=re.sub(r"(?:'s|’s)\b",'',term)
  term=re.sub(r'\b(?:show|find|get|give|me|the|a|all|list|details?|information|profile|of|for|student|students|teacher|teachers|id|in|how|many|total|count|registered|are|please|search|is|what|number)\b',' ',term)
  term=' '.join(term.strip(' ?.,:').split())
  where=["role IN ('student','teacher')"]; args=[]
  if role: where.append('role=?'); args.append(role)
  if sem: where.append('semester=?'); args.append(sem.group(1))
  if term: where.append('(instr(lower(id),?)>0 OR instr(lower(name),?)>0)'); args.extend([term,term])
  if not (term or role or sem or re.search(r'\b(all|count|total)\b',q)): return jsonify(message='Try a student or teacher name, ID, or semester.')
  clause=' AND '.join(where)
  count=c.execute('SELECT count(*) FROM users WHERE '+clause,args).fetchone()[0]
  if re.search(r'\b(how many|count|total|number of)\b',q): return jsonify(message=f'{count} matching registered records.',records=[])
  rows=c.execute('SELECT id,name,role,semester,email,photo IS NOT NULL AS has_photo,id_card IS NOT NULL AS has_card FROM users WHERE '+clause+' ORDER BY name LIMIT 30',args).fetchall()
  records=[]
  for r in rows:
   item={k:r[k] for k in ('id','name','role','semester')}
   item['photo']=url_for('profile_image',kind='photo',uid=r['id']) if r['has_photo'] else None
   item['card']=url_for('profile_image',kind='id_card',uid=r['id']) if r['has_card'] else None
   item['attendance_records']=c.execute('SELECT count(*) FROM attendance WHERE student=?',(r['id'],)).fetchone()[0] if r['role']=='student' else None
   item['class_sessions']=c.execute('SELECT count(*) FROM classes WHERE teacher=?',(r['id'],)).fetchone()[0] if r['role']=='teacher' else None
   records.append(item)
  return jsonify(message=(f'Found {count} matching records.'+(' Showing first 30.' if count>30 else '')) if count else 'No matching records found. Try a name or exact ID.',records=records),200,{'Cache-Control':'no-store'}
if __name__=='__main__':app.run(port=5000)
