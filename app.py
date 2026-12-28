from flask import Flask, Response, flash, g, redirect, render_template, request, session, url_for
from flask_mail import Mail, Message
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
import csv, io, json, os, secrets, smtplib, sqlite3
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, parseaddr

def load_dotenv(path):
    if not os.path.exists(path):
        return
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, val = line.split('=', 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ[key] = val

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-local-secret')
app.config['DATABASE'] = os.path.join(app.root_path, 'exam_portal.db')
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USE_SSL'] = os.environ.get('MAIL_USE_SSL', 'false').lower() == 'true'
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = (os.environ.get('MAIL_PASSWORD') or '').replace(' ', '')
_raw_mail_from = (os.environ.get('MAIL_FROM') or app.config['MAIL_USERNAME'] or '').strip()
_parsed_name, _parsed_email = parseaddr(_raw_mail_from)
app.config['MAIL_SENDER_NAME'] = (os.environ.get('MAIL_SENDER_NAME') or _parsed_name or 'Sandip Exam Portal').strip()
app.config['MAIL_SENDER_EMAIL'] = _parsed_email or (app.config['MAIL_USERNAME'] or '').strip()
app.config['MAIL_DEFAULT_SENDER'] = (app.config['MAIL_SENDER_NAME'], app.config['MAIL_SENDER_EMAIL']) if app.config['MAIL_SENDER_EMAIL'] else None
app.jinja_env.filters['fromjson'] = json.loads
mail = Mail(app)
otp_serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='exam-portal-login-otp')

def db():
    if 'db' not in g:
        g.db = sqlite3.connect(app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_error=None):
    connection = g.pop('db', None)
    if connection: connection.close()

MAX_CLASSROOM_SEATS = 30
CLASSROOM_LINES = 4

def sort_roll_numbers(students):
    seen = set()
    unique = []
    for s in students:
        val = s.strip()
        if val and val not in seen:
            seen.add(val)
            unique.append(val)
    return sorted(unique, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))

def build_zigzag_lines(room_seats, line_counts, right_seats=None):
    seat_by_bench = {bench: erp for bench, erp in room_seats}
    right_by_bench = {bench: erp for bench, erp in (right_seats or [])}
    lines = []
    bench_cursor = 0
    for idx, count in enumerate(line_counts[:CLASSROOM_LINES]):
        line_num = idx + 1
        direction = 'down' if line_num % 2 == 1 else 'up'
        slots = []
        for _ in range(max(0, int(count))):
            bench_cursor += 1
            slots.append({
                'bench': bench_cursor,
                'erp': seat_by_bench.get(bench_cursor),
                'erp_b': right_by_bench.get(bench_cursor),
            })
        if direction == 'up':
            slots.reverse()
        lines.append({
            'line_num': line_num,
            'direction': direction,
            'count': len(slots),
            'slots': slots,
        })
    return lines

def default_lines(capacity):
    cap = max(1, min(int(capacity), MAX_CLASSROOM_SEATS))
    base, rem = divmod(cap, CLASSROOM_LINES)
    return [base + (1 if i < rem else 0) for i in range(CLASSROOM_LINES)]

def parse_lines(raw, fallback_cap=MAX_CLASSROOM_SEATS):
    if raw:
        try:
            vals = [max(0, int(x)) for x in json.loads(raw)]
            if len(vals) == CLASSROOM_LINES and 1 <= sum(vals) <= MAX_CLASSROOM_SEATS:
                return vals
        except (TypeError, ValueError):
            pass
    return default_lines(fallback_cap)

def infer_floor_no(room_no):
    s = str(room_no).strip()
    if s.upper().startswith('G'):
        return 0
    if len(s) > 2 and s[:-2].isdigit():
        return int(s[:-2])
    return 0

def init_db():
    with app.app_context():
        c = db()
        c.executescript('''
        CREATE TABLE IF NOT EXISTS admins (id INTEGER PRIMARY KEY, name TEXT NOT NULL, erp TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL, phone TEXT, password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY, name TEXT NOT NULL, current_year TEXT, admission_year TEXT, caste TEXT, erp TEXT UNIQUE NOT NULL, enrollment_no TEXT, roll_no TEXT, course TEXT, mobile TEXT, email TEXT, password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS student_updates (id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, data TEXT NOT NULL, submitted_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending');
        CREATE TABLE IF NOT EXISTS classrooms (id INTEGER PRIMARY KEY, floor_no INTEGER NOT NULL, room_no TEXT NOT NULL, capacity INTEGER NOT NULL DEFAULT 30, columns INTEGER NOT NULL DEFAULT 4, line_counts TEXT, in_setup INTEGER NOT NULL DEFAULT 1, allocated INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS exams (id INTEGER PRIMARY KEY, exam_type TEXT NOT NULL, semester TEXT NOT NULL, year TEXT NOT NULL, branch TEXT NOT NULL, classes TEXT NOT NULL, enrollments TEXT NOT NULL, room_configs TEXT, seats_per_bench INTEGER NOT NULL DEFAULT 1, semester_b TEXT, year_b TEXT, branch_b TEXT, enrollments_b TEXT, exam_date TEXT, exam_time TEXT, subject TEXT, subject_b TEXT, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS marks (id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, subject TEXT NOT NULL, test_no TEXT NOT NULL, marks TEXT NOT NULL, max_marks TEXT NOT NULL DEFAULT '30');
        ''')
        stud_cols = {r['name'] for r in c.execute('PRAGMA table_info(students)').fetchall()}
        if 'enrollment_no' not in stud_cols:
            c.execute('ALTER TABLE students ADD COLUMN enrollment_no TEXT')
        if 'roll_no' not in stud_cols:
            c.execute('ALTER TABLE students ADD COLUMN roll_no TEXT')
        room_cols = {r['name'] for r in c.execute('PRAGMA table_info(classrooms)').fetchall()}
        if 'columns' not in room_cols:
            c.execute('ALTER TABLE classrooms ADD COLUMN columns INTEGER NOT NULL DEFAULT 4')
        if 'line_counts' not in room_cols:
            c.execute('ALTER TABLE classrooms ADD COLUMN line_counts TEXT')
        if 'in_setup' not in room_cols:
            c.execute('ALTER TABLE classrooms ADD COLUMN in_setup INTEGER NOT NULL DEFAULT 1')
        if 'allocated' not in room_cols:
            c.execute('ALTER TABLE classrooms ADD COLUMN allocated INTEGER NOT NULL DEFAULT 0')
        exam_cols = {r['name'] for r in c.execute('PRAGMA table_info(exams)').fetchall()}
        if 'room_configs' not in exam_cols:
            c.execute('ALTER TABLE exams ADD COLUMN room_configs TEXT')
        if 'seats_per_bench' not in exam_cols:
            c.execute('ALTER TABLE exams ADD COLUMN seats_per_bench INTEGER NOT NULL DEFAULT 1')
        for col in ('semester_b', 'year_b', 'branch_b', 'enrollments_b', 'exam_date', 'exam_time', 'subject', 'subject_b'):
            if col not in exam_cols:
                c.execute(f'ALTER TABLE exams ADD COLUMN {col} TEXT')
        mark_cols = {r['name'] for r in c.execute('PRAGMA table_info(marks)').fetchall()}
        if 'max_marks' not in mark_cols:
            c.execute("ALTER TABLE marks ADD COLUMN max_marks TEXT NOT NULL DEFAULT '30'")
        c.commit()

def get_room_configs(exam, rooms):
    configs = {}
    raw = exam['room_configs'] if 'room_configs' in exam.keys() else None
    if raw:
        try:
            configs = json.loads(raw)
        except (TypeError, ValueError):
            configs = {}
    normalized = {}
    for r in rooms:
        cfg = configs.get(r, {})
        cap = max(1, min(int(cfg.get('capacity', MAX_CLASSROOM_SEATS)), MAX_CLASSROOM_SEATS))
        lines = cfg.get('lines')
        if isinstance(lines, list) and len(lines) == CLASSROOM_LINES and 1 <= sum(int(x) for x in lines) <= MAX_CLASSROOM_SEATS:
            lines = [max(0, int(x)) for x in lines]
            cap = sum(lines)
        else:
            lines = default_lines(cap)
        normalized[r] = {'capacity': cap, 'lines': lines}
    return normalized

def allocate_seats(students, rooms, room_configs):
    ordered_students = sort_roll_numbers(students)
    seats = []
    room_layouts = {r: [] for r in rooms}
    if not rooms:
        return seats, room_layouts
    room_idx = 0
    for erp in ordered_students:
        while room_idx < len(rooms) and len(room_layouts[rooms[room_idx]]) >= room_configs[rooms[room_idx]]['capacity']:
            room_idx += 1
        if room_idx >= len(rooms):
            break
        r = rooms[room_idx]
        bench = len(room_layouts[r]) + 1
        room_layouts[r].append((bench, erp))
        seats.append((erp, r, bench))
    return seats, room_layouts

def admin_required(): return bool(session.get('admin_id'))
def student_required(): return bool(session.get('student_id'))

def build_otp_email_html(otp):
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:24px 12px;background-color:#f3f6fc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1f2a44;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #dce4f0;border-radius:16px;overflow:hidden;box-shadow:0 8px 24px rgba(23,42,75,0.08);">
    <tr>
      <td style="background:linear-gradient(135deg,#172a4b,#2d4c82);padding:26px 28px;text-align:center;">
        <div style="font-size:12px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:#cbd5e1;margin-bottom:6px;">Security Verification</div>
        <div style="font-size:22px;font-weight:700;color:#ffffff;">Sandip Exam Portal</div>
      </td>
    </tr>
    <tr>
      <td style="padding:30px 28px 24px;text-align:center;">
        <h2 style="margin:0 0 10px;font-size:20px;color:#20365f;">Your Login Verification Code</h2>
        <p style="margin:0 0 22px;font-size:15px;line-height:1.5;color:#5d6c86;">
          Enter the 6-digit code below to sign in to your account.
        </p>
        <div style="display:inline-block;padding:16px 28px;background:#f4f7fc;border:2px dashed #304a7d;border-radius:12px;font-family:'Courier New',Courier,monospace;font-size:32px;font-weight:800;letter-spacing:8px;color:#20365f;">
          {otp}
        </div>
        <p style="margin:22px 0 0;font-size:13.5px;line-height:1.5;color:#64748b;">
          This code expires in <strong>90 seconds</strong>.<br>
          If you did not request this login, please ignore this email and do not share this code with anyone.
        </p>
      </td>
    </tr>
    <tr>
      <td style="padding:14px 28px;background:#f8fafe;border-top:1px solid #e2e8f0;text-align:center;font-size:12px;color:#8a97ad;">
        Sandip Exam Portal &middot; Automated Verification Email
      </td>
    </tr>
  </table>
</body>
</html>"""

def send_otp_email(recipient, otp):
    """Send a styled HTML login OTP through Flask-Mail, with SMTP_SSL port 465 fallback."""
    if not all((app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'], app.config['MAIL_DEFAULT_SENDER'])):
        return False, 'Email is not configured. Set MAIL_SERVER, MAIL_USERNAME, MAIL_PASSWORD, and MAIL_FROM.'
    subject = 'Your Sandip Exam Portal login code'
    plain_body = f'Your Sandip Exam Portal verification code is: {otp}\n\nThis code expires in 90 seconds. Do not share it with anyone.'
    html_body = build_otp_email_html(otp)
    sender_email = app.config['MAIL_SENDER_EMAIL']
    sender_header = formataddr((app.config['MAIL_SENDER_NAME'], sender_email))
    try:
        message = Message(subject, sender=(app.config['MAIL_SENDER_NAME'], sender_email), recipients=[recipient], body=plain_body, html=html_body)
        mail.send(message)
        return True, None
    except Exception as primary_error:
        try:
            mime_msg = MIMEMultipart('alternative')
            mime_msg['Subject'] = subject
            mime_msg['From'] = sender_header
            mime_msg['To'] = recipient
            mime_msg.attach(MIMEText(plain_body, 'plain', 'utf-8'))
            mime_msg.attach(MIMEText(html_body, 'html', 'utf-8'))
            with smtplib.SMTP_SSL(app.config['MAIL_SERVER'], 465, timeout=15) as server:
                server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
                server.sendmail(sender_email, [recipient], mime_msg.as_string())
            return True, None
        except Exception as ssl_error:
            return False, f'Unable to send the OTP email: {primary_error} (SSL 465 fallback: {ssl_error})'

def start_otp_login(user, role):
    otp = f'{secrets.randbelow(1_000_000):06d}'
    sent, error = send_otp_email(user['email'], otp)
    if not sent:
        flash(error, 'error')
        return False
    session.clear()
    session['otp_token'] = otp_serializer.dumps({'otp': otp, 'user_id': user['id'], 'role': role, 'name': user['name'], 'email': user['email']})
    session['otp_email'] = user['email']
    return True

@app.route('/')
def index(): return render_template('index.html')

@app.route('/admin/login', methods=['GET','POST'])
def adminlogin():
    if request.method == 'POST':
        row = db().execute('SELECT * FROM admins WHERE erp=? AND password=?', (request.form['erp'], request.form['password'])).fetchone()
        if row:
            if start_otp_login(row, 'admin'):
                return redirect(url_for('verifyotp'))
            return render_template('adminlogin.html')
        flash('Invalid ERP number or password.', 'error')
    return render_template('adminlogin.html')

@app.route('/admin/signup', methods=['GET','POST'])
def adminsignup():
    if request.method == 'POST':
        try:
            db().execute('INSERT INTO admins(name,erp,email,phone,password) VALUES(?,?,?,?,?)', (request.form['name'],request.form['erp'],request.form['email'],request.form['phone'],request.form['password']))
            db().commit(); flash('Account created. Please log in.', 'success'); return redirect(url_for('adminlogin'))
        except sqlite3.IntegrityError: flash('That ERP number or email is already registered.', 'error')
    return render_template('adminsignup.html')

@app.route('/admin/forgot', methods=['GET','POST'])
def forgotpassword():
    if request.method == 'POST':
        found = db().execute('SELECT id FROM admins WHERE email=?', (request.form['email'],)).fetchone()
        if found: session['reset_admin_id'] = found['id']; flash('Reset link verified. Create your new password below.', 'success'); return redirect(url_for('adminreset'))
        flash('No admin account uses that email address.', 'error')
    return render_template('forgotpassword.html')

@app.route('/admin/reset', methods=['GET','POST'])
def adminreset():
    if not session.get('reset_admin_id'): return redirect(url_for('forgotpassword'))
    if request.method == 'POST':
        if request.form['password'] != request.form['confirm']: flash('Passwords do not match.', 'error')
        else:
            db().execute('UPDATE admins SET password=? WHERE id=?', (request.form['password'], session.pop('reset_admin_id'))); db().commit()
            flash('Password reset successfully. Please log in.', 'success'); return redirect(url_for('adminlogin'))
    return render_template('adminreset.html')

@app.route('/admin/dashboard', methods=['GET','POST'])
def adashboard():
    if not admin_required(): return redirect(url_for('adminlogin'))
    raw_rooms = db().execute('SELECT * FROM classrooms WHERE allocated=0 ORDER BY floor_no, room_no').fetchall()
    rooms = [{**dict(r), 'lines': parse_lines(r['line_counts'] if 'line_counts' in r.keys() else None, r['capacity'])} for r in raw_rooms]
    if request.method == 'POST':
        seats_per_bench = 2 if request.form.get('seats_per_bench') == '2' else 1
        student_list = sort_roll_numbers(request.form['enrollments'].replace('\n', ',').split(','))
        enrollments = ','.join(student_list)
        student_list_b = []
        enrollments_b = ''
        semester_b = request.form.get('semester_b', '').strip()
        year_b = request.form.get('year_b', '').strip()
        branch_b = request.form.get('branch_b', '').strip()
        if seats_per_bench == 2:
            student_list_b = sort_roll_numbers(request.form.get('enrollments_b', '').replace('\n', ',').split(','))
            enrollments_b = ','.join(student_list_b)
            if not all((semester_b, year_b, branch_b)) or not student_list_b:
                flash('Enter Semester, Year, Branch, and Enrollment Numbers for Class B (Right Seat).', 'error')
                return render_template('adashboard.html', rooms=rooms)
        selected_classes = request.form.getlist('classes')
        classes = ', '.join(selected_classes)
        if not classes:
            flash('Select at least one classroom for this exam.', 'error')
            return render_template('adashboard.html', rooms=rooms)
        c = db()
        placeholders = ','.join('?' for _ in selected_classes)
        selected_rows = c.execute(f'SELECT * FROM classrooms WHERE room_no IN ({placeholders}) AND allocated=0', selected_classes).fetchall()
        room_configs = {}
        total_capacity = 0
        for r in selected_rows:
            lines = parse_lines(r['line_counts'] if 'line_counts' in r.keys() else None, r['capacity'])
            cap = sum(lines)
            room_configs[r['room_no']] = {'floor_no': r['floor_no'], 'capacity': cap, 'lines': lines}
            total_capacity += cap
        if len(student_list) > total_capacity:
            flash(f'Too many Class A students ({len(student_list)}) for the selected benches (max {total_capacity} benches; max {MAX_CLASSROOM_SEATS} per classroom).', 'error')
            return render_template('adashboard.html', rooms=rooms)
        if seats_per_bench == 2 and len(student_list_b) > total_capacity:
            flash(f'Too many Class B students ({len(student_list_b)}) for the selected benches (max {total_capacity} benches; max {MAX_CLASSROOM_SEATS} per classroom).', 'error')
            return render_template('adashboard.html', rooms=rooms)
        exam_date = request.form.get('exam_date', '').strip()
        exam_time = request.form.get('exam_time', '').strip()
        if exam_date and exam_time:
            same_slot = c.execute(
                'SELECT exam_type, classes FROM exams WHERE exam_date=? AND LOWER(TRIM(exam_time))=LOWER(TRIM(?))',
                (exam_date, exam_time)
            ).fetchall()
            for existing in same_slot:
                used = {x.strip() for x in existing['classes'].split(',') if x.strip()}
                overlap = sorted(used.intersection(selected_classes))
                if overlap:
                    flash(f"Schedule conflict: Classroom {', '.join(overlap)} is already booked for {existing['exam_type']} on {exam_date} ({exam_time}).", 'error')
                    return render_template('adashboard.html', rooms=rooms)
        c.execute(
            'INSERT INTO exams(exam_type,semester,year,branch,classes,enrollments,room_configs,seats_per_bench,semester_b,year_b,branch_b,enrollments_b,exam_date,exam_time,subject,subject_b,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (request.form['exam_type'],request.form['semester'],request.form['year'],request.form['branch'],classes,enrollments,json.dumps(room_configs),seats_per_bench,semester_b,year_b,branch_b,enrollments_b,exam_date,exam_time,request.form.get('subject','').strip(),request.form.get('subject_b','').strip(),datetime.now().isoformat())
        )
        c.execute(f'UPDATE classrooms SET allocated=1, in_setup=0 WHERE room_no IN ({placeholders})', selected_classes)
        c.commit(); flash('Exam created. The selected classrooms have been removed from Classroom Setup.', 'success'); return redirect(url_for('allocation'))
    return render_template('adashboard.html', rooms=rooms)

@app.route('/admin/allocation')
def allocation():
    if not admin_required(): return redirect(url_for('adminlogin'))
    return render_template('aAllocation.html', exams=db().execute('SELECT * FROM exams ORDER BY id DESC').fetchall())

@app.route('/admin/schedule')
def admin_schedule():
    if not admin_required(): return redirect(url_for('adminlogin'))
    query = request.args.get('q', '').strip()
    sql = 'SELECT * FROM exams'
    params = []
    if query:
        sql += ' WHERE exam_type LIKE ? OR branch LIKE ? OR branch_b LIKE ? OR subject LIKE ? OR subject_b LIKE ? OR exam_date LIKE ?'
        params = [f'%{query}%'] * 6
    sql += " ORDER BY CASE WHEN exam_date IS NULL OR exam_date='' THEN 1 ELSE 0 END, exam_date ASC, exam_time ASC, id DESC"
    exams = db().execute(sql, params).fetchall()
    return render_template('admin_schedule.html', exams=exams, query=query)

@app.route('/admin/schedule/export')
def export_schedule_csv():
    if not admin_required(): return redirect(url_for('adminlogin'))
    exams = db().execute("SELECT * FROM exams ORDER BY CASE WHEN exam_date IS NULL OR exam_date='' THEN 1 ELSE 0 END, exam_date ASC, exam_time ASC, id DESC").fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Date', 'Time', 'Exam Type', 'Class / Branch', 'Semester', 'Subject', 'Classrooms', 'Mode'])
    for e in exams:
        is_two = 'seats_per_bench' in e.keys() and e['seats_per_bench'] == 2
        branch_str = f"{e['branch']} + {e['branch_b']}" if is_two and e['branch_b'] else e['branch']
        sem_str = f"{e['semester']} / {e['semester_b']}" if is_two and e['semester_b'] else e['semester']
        subj_str = f"{e['subject'] or '—'} / {e['subject_b'] or '—'}" if is_two else (e['subject'] or '—')
        writer.writerow([e['exam_date'] or 'TBA', e['exam_time'] or 'TBA', e['exam_type'], branch_str, sem_str, subj_str, e['classes'], '2 / bench' if is_two else '1 / bench'])
    return Response(out.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=exam_schedule.csv'})

@app.route('/admin/allocation/<int:exam_id>/delete', methods=['POST'])
def delete_exam(exam_id):
    if admin_required():
        c = db()
        exam = c.execute('SELECT * FROM exams WHERE id=?', (exam_id,)).fetchone()
        if exam:
            rooms = [room.strip() for room in exam['classes'].split(',') if room.strip()]
            room_configs = get_room_configs(exam, rooms)
            raw_configs = {}
            if 'room_configs' in exam.keys() and exam['room_configs']:
                try:
                    raw_configs = json.loads(exam['room_configs'])
                except (TypeError, ValueError):
                    raw_configs = {}
            for room_no in rooms:
                cfg = room_configs.get(room_no, {'capacity': MAX_CLASSROOM_SEATS, 'lines': default_lines(MAX_CLASSROOM_SEATS)})
                existing = c.execute('SELECT id FROM classrooms WHERE room_no=?', (room_no,)).fetchone()
                if existing:
                    c.execute('UPDATE classrooms SET allocated=0, in_setup=1 WHERE id=?', (existing['id'],))
                else:
                    floor_no = raw_configs.get(room_no, {}).get('floor_no', infer_floor_no(room_no))
                    c.execute(
                        'INSERT INTO classrooms(floor_no,room_no,capacity,columns,line_counts,in_setup,allocated) VALUES(?,?,?,?,?,?,?)',
                        (floor_no, room_no, cfg['capacity'], CLASSROOM_LINES, json.dumps(cfg['lines']), 1, 0)
                    )
            c.execute('DELETE FROM exams WHERE id=?', (exam_id,))
            c.commit()
            flash('Allocation deleted. Classrooms have been restored to Classroom Setup and Choose Classrooms for This Exam.', 'success')
    return redirect(url_for('allocation'))

@app.route('/admin/allocation/<int:exam_id>/edit', methods=['GET','POST'])
def edit_exam(exam_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db(); exam = c.execute('SELECT * FROM exams WHERE id=?', (exam_id,)).fetchone()
    if not exam: return redirect(url_for('allocation'))
    seats_per_bench = exam['seats_per_bench'] if 'seats_per_bench' in exam.keys() and exam['seats_per_bench'] == 2 else 1
    if request.method == 'POST':
        student_list = sort_roll_numbers(request.form['enrollments'].replace('\n', ',').split(','))
        rooms = [room.strip() for room in exam['classes'].split(',') if room.strip()]
        room_configs = get_room_configs(exam, rooms)
        total_capacity = sum(cfg['capacity'] for cfg in room_configs.values())
        if len(student_list) > total_capacity:
            flash(f'Too many Class A students ({len(student_list)}) for the assigned benches (max {total_capacity} benches).', 'error')
            return render_template('editexam.html', exam=exam)
        enrollments = ','.join(student_list)
        if seats_per_bench == 2:
            student_list_b = sort_roll_numbers(request.form.get('enrollments_b', '').replace('\n', ',').split(','))
            if len(student_list_b) > total_capacity:
                flash(f'Too many Class B students ({len(student_list_b)}) for the assigned benches (max {total_capacity} benches).', 'error')
                return render_template('editexam.html', exam=exam)
            enrollments_b = ','.join(student_list_b)
            c.execute(
                'UPDATE exams SET exam_type=?,semester=?,year=?,branch=?,enrollments=?,semester_b=?,year_b=?,branch_b=?,enrollments_b=?,exam_date=?,exam_time=?,subject=?,subject_b=? WHERE id=?',
                (request.form['exam_type'],request.form['semester'],request.form['year'],request.form['branch'],enrollments,request.form.get('semester_b','').strip(),request.form.get('year_b','').strip(),request.form.get('branch_b','').strip(),enrollments_b,request.form.get('exam_date','').strip(),request.form.get('exam_time','').strip(),request.form.get('subject','').strip(),request.form.get('subject_b','').strip(),exam_id)
            )
        else:
            c.execute(
                'UPDATE exams SET exam_type=?,semester=?,year=?,branch=?,enrollments=?,exam_date=?,exam_time=?,subject=? WHERE id=?',
                (request.form['exam_type'],request.form['semester'],request.form['year'],request.form['branch'],enrollments,request.form.get('exam_date','').strip(),request.form.get('exam_time','').strip(),request.form.get('subject','').strip(),exam_id)
            )
        c.commit(); flash('Allocation updated.', 'success'); return redirect(url_for('allocation'))
    return render_template('editexam.html', exam=exam)

def get_student_name_map(conn):
    mapping = {}
    for row in conn.execute('SELECT erp, enrollment_no, roll_no, name FROM students').fetchall():
        for key in (row['erp'], row['enrollment_no'], row['roll_no']):
            if key and key.strip():
                mapping[key.strip()] = row['name']
    return mapping

def get_student_exam_ids(student):
    ids = []
    for col in ('enrollment_no', 'roll_no', 'erp'):
        val = student[col] if col in student.keys() else ''
        if val and val.strip() and val.strip() not in ids:
            ids.append(val.strip())
    return ids

@app.route('/admin/allocation/<int:exam_id>/view')
def view_exam(exam_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    exam = c.execute('SELECT * FROM exams WHERE id=?', (exam_id,)).fetchone()
    if not exam: return redirect(url_for('allocation'))
    seats_per_bench = exam['seats_per_bench'] if 'seats_per_bench' in exam.keys() and exam['seats_per_bench'] == 2 else 1
    students = [s.strip() for s in exam['enrollments'].split(',') if s.strip()]; rooms = [room.strip() for room in exam['classes'].split(',') if room.strip()]
    room_configs = get_room_configs(exam, rooms)
    name_map = get_student_name_map(c)
    raw_seats_a, layouts_a = allocate_seats(students, rooms, room_configs)
    seats_a = [(erp, name_map.get(erp, '—'), room, bench) for erp, room, bench in raw_seats_a]
    seats_b = []
    layouts_b = {r: [] for r in rooms}
    if seats_per_bench == 2:
        students_b = [s.strip() for s in (exam['enrollments_b'] or '').split(',') if s.strip()]
        raw_seats_b, layouts_b = allocate_seats(students_b, rooms, room_configs)
        seats_b = [(erp, name_map.get(erp, '—'), room, bench) for erp, room, bench in raw_seats_b]
    zigzag_layouts = {
        r: build_zigzag_lines(layouts_a[r], room_configs[r]['lines'], layouts_b[r] if seats_per_bench == 2 else None)
        for r in rooms
    }
    return render_template('examview.html', exam=exam, seats_a=seats_a, seats_b=seats_b, room_layouts=layouts_a, layouts_b=layouts_b, room_configs=room_configs, zigzag_layouts=zigzag_layouts, seats_per_bench=seats_per_bench)

@app.route('/admin/allocation/<int:exam_id>/export')
def export_exam_csv(exam_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    exam = c.execute('SELECT * FROM exams WHERE id=?', (exam_id,)).fetchone()
    if not exam: return redirect(url_for('allocation'))
    seats_per_bench = exam['seats_per_bench'] if 'seats_per_bench' in exam.keys() and exam['seats_per_bench'] == 2 else 1
    students = [s.strip() for s in exam['enrollments'].split(',') if s.strip()]
    rooms = [room.strip() for room in exam['classes'].split(',') if room.strip()]
    room_configs = get_room_configs(exam, rooms)
    name_map = get_student_name_map(c)
    seats_a, _ = allocate_seats(students, rooms, room_configs)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Class', 'Branch', 'Subject', 'Enrollment No', 'Student Name', 'Seat Side', 'Classroom', 'Bench No'])
    for erp, room, bench in seats_a:
        writer.writerow(['Class A', exam['branch'], exam['subject'] or '', erp, name_map.get(erp, ''), 'Left' if seats_per_bench == 2 else 'Single', room, bench])
    if seats_per_bench == 2:
        students_b = [s.strip() for s in (exam['enrollments_b'] or '').split(',') if s.strip()]
        seats_b, _ = allocate_seats(students_b, rooms, room_configs)
        for erp, room, bench in seats_b:
            writer.writerow(['Class B', exam['branch_b'] or '', exam['subject_b'] or '', erp, name_map.get(erp, ''), 'Right', room, bench])
    return Response(out.getvalue(), mimetype='text/csv', headers={'Content-Disposition': f'attachment; filename=exam_{exam_id}_seating.csv'})

@app.route('/admin/classroom', methods=['GET','POST'])
def classroom():
    if not admin_required(): return redirect(url_for('adminlogin'))
    if request.method == 'POST':
        floor=int(request.form['floor']); count=int(request.form['count']); capacity=int(request.form['capacity'])
        if capacity < 1 or capacity > MAX_CLASSROOM_SEATS:
            flash(f'Seats per classroom must be between 1 and {MAX_CLASSROOM_SEATS}.', 'error')
            return redirect(url_for('classroom'))
        lines = default_lines(capacity)
        c=db(); c.execute('DELETE FROM classrooms WHERE floor_no=? AND in_setup=1',(floor,))
        for room in range(1, count + 1):
            room_number = f'{floor}{room:02d}' if floor > 0 else f'G{room:02d}'
            c.execute('INSERT INTO classrooms(floor_no,room_no,capacity,columns,line_counts,in_setup,allocated) VALUES(?,?,?,?,?,?,?)', (floor, room_number, capacity, CLASSROOM_LINES, json.dumps(lines), 1, 0))
        c.commit(); flash('Classrooms saved.', 'success'); return redirect(url_for('classroom'))
    raw_rooms = db().execute('SELECT * FROM classrooms WHERE in_setup=1 ORDER BY floor_no,room_no').fetchall()
    rooms = [{**dict(r), 'lines': parse_lines(r['line_counts'] if 'line_counts' in r.keys() else None, r['capacity'])} for r in raw_rooms]
    return render_template('aclassroom.html', rooms=rooms, max_seats=MAX_CLASSROOM_SEATS)

@app.route('/admin/classroom/<int:classroom_id>/layout', methods=['GET','POST'])
def classroom_layout(classroom_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    room_row = c.execute('SELECT * FROM classrooms WHERE id=?', (classroom_id,)).fetchone()
    if not room_row: return redirect(url_for('classroom'))
    lines = parse_lines(room_row['line_counts'] if 'line_counts' in room_row.keys() else None, room_row['capacity'])
    room = {**dict(room_row), 'lines': lines}
    if request.method == 'POST':
        new_lines = [max(0, int(request.form.get(f'line_{i}', 0))) for i in range(1, CLASSROOM_LINES + 1)]
        total = sum(new_lines)
        if total < 1 or total > MAX_CLASSROOM_SEATS:
            flash(f'Total students across the 4 lines must be between 1 and {MAX_CLASSROOM_SEATS} (currently {total}).', 'error')
            room['lines'] = new_lines
            return render_template('classroom_layout.html', room=room, max_seats=MAX_CLASSROOM_SEATS)
        c.execute('UPDATE classrooms SET capacity=?, columns=?, line_counts=? WHERE id=?', (total, CLASSROOM_LINES, json.dumps(new_lines), classroom_id))
        c.commit()
        flash(f"Layout updated for Classroom {room['room_no']} ({total} seats across 4 lines).", 'success')
        return redirect(url_for('classroom'))
    return render_template('classroom_layout.html', room=room, max_seats=MAX_CLASSROOM_SEATS)

@app.route('/admin/classroom/<int:classroom_id>/delete', methods=['POST'])
def delete_classroom(classroom_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    room = c.execute('SELECT room_no FROM classrooms WHERE id=?', (classroom_id,)).fetchone()
    if room:
        c.execute('DELETE FROM classrooms WHERE id=?', (classroom_id,))
        c.commit()
        flash(f"Classroom {room['room_no']} deleted.", 'success')
    return redirect(url_for('classroom'))

@app.route('/admin/classroom/delete-all', methods=['POST'])
def delete_all_classrooms():
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    c.execute('DELETE FROM classrooms')
    c.commit()
    flash('All classrooms deleted.', 'success')
    return redirect(url_for('classroom'))

@app.route('/admin/students', methods=['GET','POST'])
def studentinfo():
    if not admin_required(): return redirect(url_for('adminlogin'))
    if request.method == 'POST':
        try:
            db().execute(
                'INSERT INTO students(name,current_year,admission_year,caste,erp,enrollment_no,roll_no,course,mobile,email,password) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                tuple(request.form.get(k, '').strip() for k in ['name','current_year','admission_year','caste','erp','enrollment_no','roll_no','course','mobile','email','password'])
            )
            db().commit(); flash('Student added.', 'success')
        except sqlite3.IntegrityError: flash('That ERP number already exists.', 'error')
    query = request.args.get('q', '').strip()
    sql = 'SELECT * FROM students'
    params = []
    if query:
        sql += ' WHERE name LIKE ? OR erp LIKE ? OR enrollment_no LIKE ? OR roll_no LIKE ? OR course LIKE ? OR email LIKE ?'
        params = [f'%{query}%'] * 6
    students = db().execute(sql + ' ORDER BY name', params).fetchall()
    updates = db().execute('SELECT student_updates.*, students.name, students.erp FROM student_updates JOIN students ON students.id=student_updates.student_id WHERE student_updates.status="Pending" ORDER BY submitted_at DESC').fetchall()
    return render_template('studentinfo.html', students=students, updates=updates, query=query)

@app.route('/admin/students/<int:student_id>/edit', methods=['GET', 'POST'])
def edit_student(student_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db(); student = c.execute('SELECT * FROM students WHERE id=?', (student_id,)).fetchone()
    if not student: return redirect(url_for('studentinfo'))
    if request.method == 'POST':
        fields = ['name','current_year','admission_year','caste','erp','enrollment_no','roll_no','course','mobile','email']
        try:
            c.execute('UPDATE students SET name=?,current_year=?,admission_year=?,caste=?,erp=?,enrollment_no=?,roll_no=?,course=?,mobile=?,email=? WHERE id=?', tuple(request.form.get(k, '').strip() for k in fields) + (student_id,))
            c.commit(); flash('Student information updated.', 'success'); return redirect(url_for('studentinfo'))
        except sqlite3.IntegrityError: flash('That ERP number is already in use.', 'error')
    return render_template('editstudent.html', student=student)

@app.route('/admin/students/<int:student_id>/delete', methods=['POST'])
def delete_student(student_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db(); c.execute('DELETE FROM marks WHERE student_id=?', (student_id,)); c.execute('DELETE FROM student_updates WHERE student_id=?', (student_id,)); c.execute('DELETE FROM students WHERE id=?', (student_id,)); c.commit()
    flash('Student record deleted.', 'success'); return redirect(url_for('studentinfo'))

@app.route('/admin/student-updates/<int:update_id>/<action>', methods=['POST'])
def handle_student_update(update_id, action):
    if not admin_required() or action not in ('approve', 'reject'): return redirect(url_for('studentinfo'))
    c = db(); update = c.execute('SELECT * FROM student_updates WHERE id=? AND status="Pending"', (update_id,)).fetchone()
    if update:
        if action == 'approve':
            values = json.loads(update['data']); fields = ['name','current_year','admission_year','caste','enrollment_no','roll_no','course','mobile','email']
            c.execute('UPDATE students SET name=?,current_year=?,admission_year=?,caste=?,enrollment_no=?,roll_no=?,course=?,mobile=?,email=? WHERE id=?', tuple(values.get(k, '') for k in fields) + (update['student_id'],))
        c.execute('UPDATE student_updates SET status=? WHERE id=?', ('Approved' if action == 'approve' else 'Rejected', update_id)); c.commit()
        flash(f'Student update {"approved" if action == "approve" else "rejected"}.', 'success')
    return redirect(url_for('studentinfo'))

@app.route('/admin/students/import', methods=['POST'])
def import_students():
    if not admin_required(): return redirect(url_for('adminlogin'))
    file = request.files.get('csv_file')
    if not file or not file.filename:
        flash('Please choose a CSV file to import.', 'error')
        return redirect(url_for('studentinfo'))
    try:
        text = file.read().decode('utf-8-sig')
    except UnicodeDecodeError:
        flash('CSV file must be UTF-8 encoded.', 'error')
        return redirect(url_for('studentinfo'))
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        flash('The uploaded CSV file is empty.', 'error')
        return redirect(url_for('studentinfo'))
    c = db()
    added = 0
    skipped = 0
    for row in reader:
        norm = {k.strip().lower(): (v or '').strip() for k, v in row.items() if k}
        erp = norm.get('erp') or norm.get('enrollment') or norm.get('roll_no')
        name = norm.get('name') or norm.get('full_name')
        if not erp or not name:
            skipped += 1
            continue
        try:
            c.execute(
                'INSERT INTO students(name,current_year,admission_year,caste,erp,enrollment_no,roll_no,course,mobile,email,password) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (
                    name,
                    norm.get('current_year', ''),
                    norm.get('admission_year', ''),
                    norm.get('caste', ''),
                    erp,
                    norm.get('enrollment_no') or norm.get('enrollment_number', ''),
                    norm.get('roll_no') or norm.get('roll_number', ''),
                    norm.get('course', ''),
                    norm.get('mobile', ''),
                    norm.get('email', ''),
                    norm.get('password') or erp,
                )
            )
            added += 1
        except sqlite3.IntegrityError:
            skipped += 1
    c.commit()
    flash(f'CSV import complete: {added} student(s) added, {skipped} skipped.', 'success' if added else 'error')
    return redirect(url_for('studentinfo'))

def format_mark_row(row):
    d = dict(row)
    try:
        obtained = float(d.get('marks', 0))
    except (TypeError, ValueError):
        obtained = 0.0
    try:
        maximum = float(d.get('max_marks') or 30)
    except (TypeError, ValueError):
        maximum = 30.0
    if maximum <= 0:
        maximum = 30.0
    d['max_marks_val'] = int(maximum) if maximum.is_integer() else maximum
    d['passed'] = (obtained / maximum) >= 0.4
    return d

@app.route('/admin/marks')
def adminmarks():
    if not admin_required(): return redirect(url_for('adminlogin'))
    return render_template('adminmarks.html', students=db().execute('SELECT * FROM students ORDER BY name').fetchall())

@app.route('/admin/admins')
def admin_list():
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    total_admins = c.execute('SELECT COUNT(*) FROM admins').fetchone()[0]
    query = request.args.get('q', '').strip()
    sql = 'SELECT id, name, erp, email, phone FROM admins'
    params = []
    if query:
        sql += ' WHERE name LIKE ? OR erp LIKE ? OR email LIKE ?'
        params = [f'%{query}%'] * 3
    admins = c.execute(sql + ' ORDER BY name', params).fetchall()
    return render_template('admins.html', admins=admins, total_admins=total_admins, query=query)

@app.route('/admin/marks/export')
def export_marks_csv():
    if not admin_required(): return redirect(url_for('adminlogin'))
    rows = db().execute('SELECT students.name, students.erp, students.course, marks.subject, marks.test_no, marks.marks, marks.max_marks FROM marks JOIN students ON students.id=marks.student_id ORDER BY students.name, marks.subject, marks.test_no').fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Student Name', 'ERP No', 'Course', 'Subject', 'Class Test No', 'Marks Obtained', 'Max Marks', 'Status'])
    for r in rows:
        m = format_mark_row(r)
        writer.writerow([r['name'], r['erp'], r['course'], r['subject'], r['test_no'], r['marks'], m['max_marks_val'], 'Pass' if m['passed'] else 'Fail'])
    return Response(out.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=student_marks.csv'})

@app.route('/admin/marks/<int:student_id>', methods=['GET','POST'])
def addmarks(student_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    if request.method == 'POST':
        max_m = request.form.get('max_marks', '30').strip() or '30'
        db().execute('INSERT INTO marks(student_id,subject,test_no,marks,max_marks) VALUES(?,?,?,?,?)',(student_id,request.form['subject'],request.form['test_no'],request.form['marks'],max_m)); db().commit(); flash('Marks saved.', 'success'); return redirect(url_for('adminmarks'))
    return render_template('addmarks.html', student=db().execute('SELECT * FROM students WHERE id=?',(student_id,)).fetchone())

@app.route('/admin/marks/<int:student_id>/view')
def view_student_marks(student_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db()
    student = c.execute('SELECT * FROM students WHERE id=?', (student_id,)).fetchone()
    if not student: return redirect(url_for('adminmarks'))
    raw_marks = c.execute('SELECT * FROM marks WHERE student_id=? ORDER BY id DESC', (student_id,)).fetchall()
    marks = [format_mark_row(r) for r in raw_marks]
    return render_template('studentmarks_admin.html', student=student, marks=marks)

@app.route('/admin/marks/edit/<int:mark_id>', methods=['GET', 'POST'])
def editmarks(mark_id):
    if not admin_required(): return redirect(url_for('adminlogin'))
    c = db(); mark = c.execute('SELECT * FROM marks WHERE id=?', (mark_id,)).fetchone()
    if not mark: return redirect(url_for('adminmarks'))
    if request.method == 'POST':
        max_m = request.form.get('max_marks', '30').strip() or '30'
        c.execute('UPDATE marks SET subject=?, test_no=?, marks=?, max_marks=? WHERE id=?', (request.form['subject'], request.form['test_no'], request.form['marks'], max_m, mark_id))
        c.commit(); flash('Marks updated.', 'success'); return redirect(url_for('view_student_marks', student_id=mark['student_id']))
    return render_template('editmarks.html', mark=mark)

@app.route('/student/login', methods=['GET','POST'])
def studlogin():
    if request.method == 'POST':
        row=db().execute('SELECT * FROM students WHERE erp=? AND password=?',(request.form['erp'],request.form['password'])).fetchone()
        if row:
            if start_otp_login(row, 'student'): return redirect(url_for('verifyotp'))
            return render_template('studlogin.html')
        flash('Invalid ERP number or password. Ask your admin to add your student record.', 'error')
    return render_template('studlogin.html')

@app.route('/verify-otp', methods=['GET', 'POST'])
def verifyotp():
    if not session.get('otp_token'):
        flash('Please log in to receive a verification code.', 'error')
        return redirect(url_for('index'))
    expired = False
    if request.method == 'POST':
        try:
            otp_data = otp_serializer.loads(session['otp_token'], max_age=90)
        except SignatureExpired:
            expired = True
            flash('Your verification code has expired. Click Resend OTP to receive a new code.', 'error')
            return render_template('verifyotp.html', email=session.get('otp_email', ''), expired=expired)
        except BadSignature:
            session.clear(); flash('Your verification session is invalid. Please log in again.', 'error'); return redirect(url_for('index'))
        if secrets.compare_digest(request.form.get('otp', ''), otp_data['otp']):
            role = otp_data['role']; user_id = otp_data['user_id']; name = otp_data['name']
            session.clear()
            session[f'{role}_id'] = user_id
            if role == 'admin': session['admin_name'] = name
            return redirect(url_for('adashboard' if role == 'admin' else 'studdashboard'))
        flash('Incorrect verification code.', 'error')
    else:
        try:
            otp_serializer.loads(session['otp_token'], max_age=90)
        except SignatureExpired:
            expired = True
        except BadSignature:
            session.clear(); flash('Your verification session is invalid. Please log in again.', 'error'); return redirect(url_for('index'))
    return render_template('verifyotp.html', email=session.get('otp_email', ''), expired=expired)

@app.route('/resend-otp', methods=['POST'])
def resendotp():
    if not session.get('otp_token'):
        flash('Please log in to receive a verification code.', 'error')
        return redirect(url_for('index'))
    try:
        otp_data = otp_serializer.loads(session['otp_token'])
    except BadSignature:
        session.clear()
        flash('Your verification session is invalid. Please log in again.', 'error')
        return redirect(url_for('index'))
    user = {
        'id': otp_data['user_id'],
        'name': otp_data['name'],
        'email': otp_data.get('email') or session.get('otp_email', ''),
    }
    if start_otp_login(user, otp_data['role']):
        flash('A new verification code has been sent to your email.', 'success')
    return redirect(url_for('verifyotp'))

@app.route('/student/dashboard')
def studdashboard():
    if not student_required(): return redirect(url_for('studlogin'))
    c = db()
    student = c.execute('SELECT * FROM students WHERE id=?', (session['student_id'],)).fetchone()
    pending_update = c.execute('SELECT id FROM student_updates WHERE student_id=? AND status="Pending"', (session['student_id'],)).fetchone()
    return render_template('studdashboard.html', student=student, has_pending_update=bool(pending_update))

@app.route('/student/request-update', methods=['POST'])
def request_student_update():
    if not student_required(): return redirect(url_for('studlogin'))
    c = db()
    student = c.execute('SELECT * FROM students WHERE id=?', (session['student_id'],)).fetchone()
    if not student:
        return redirect(url_for('studlogin'))
    payload = {
        'name': request.form.get('name', student['name']).strip() or student['name'],
        'current_year': request.form.get('current_year', student['current_year'] or '').strip(),
        'admission_year': student['admission_year'] or '',
        'caste': request.form.get('caste', student['caste'] or '').strip(),
        'enrollment_no': request.form.get('enrollment_no', (student['enrollment_no'] if 'enrollment_no' in student.keys() else '') or '').strip(),
        'roll_no': request.form.get('roll_no', (student['roll_no'] if 'roll_no' in student.keys() else '') or '').strip(),
        'course': request.form.get('course', student['course'] or '').strip(),
        'mobile': request.form.get('mobile', student['mobile'] or '').strip(),
        'email': request.form.get('email', student['email'] or '').strip(),
    }
    c.execute(
        'INSERT INTO student_updates(student_id, data, submitted_at, status) VALUES(?,?,?,?)',
        (session['student_id'], json.dumps(payload), datetime.now().isoformat(), 'Pending')
    )
    c.commit()
    flash('Profile update request submitted for admin approval.', 'success')
    return redirect(url_for('studdashboard'))

def compute_student_exam_entry(exam_row, erp_q, seat_side):
    seats_per_bench = exam_row['seats_per_bench'] if 'seats_per_bench' in exam_row.keys() and exam_row['seats_per_bench'] == 2 else 1
    rooms = [room.strip() for room in exam_row['classes'].split(',') if room.strip()]
    room_configs = get_room_configs(exam_row, rooms)
    enrolled_a = [e.strip() for e in exam_row['enrollments'].split(',') if e.strip()]
    seats_a, layouts_a = allocate_seats(enrolled_a, rooms, room_configs)
    layouts_b = {r: [] for r in rooms}
    seats_b = []
    if seats_per_bench == 2:
        enrolled_b = [e.strip() for e in (exam_row['enrollments_b'] or '').split(',') if e.strip()]
        seats_b, layouts_b = allocate_seats(enrolled_b, rooms, room_configs)
    target_seats = seats_b if seat_side == 'Right' else seats_a
    match = next(((r, b) for erp, r, b in target_seats if erp == erp_q), None)
    if not match:
        return None
    room, bench = match
    cfg = room_configs.get(room, {'capacity': MAX_CLASSROOM_SEATS, 'lines': default_lines(MAX_CLASSROOM_SEATS)})
    room_seats_a = layouts_a.get(room, [])
    room_seats_b = layouts_b.get(room, []) if seats_per_bench == 2 else None
    zigzag_lines = build_zigzag_lines(room_seats_a, cfg['lines'], room_seats_b)
    is_right = (seat_side == 'Right')
    return {
        'found': True,
        'exam': exam_row,
        'erp': erp_q,
        'bench': bench,
        'room': room,
        'seat_side': seat_side,
        'seats_per_bench': seats_per_bench,
        'branch': (exam_row['branch_b'] if is_right else exam_row['branch']) or exam_row['branch'],
        'semester': (exam_row['semester_b'] if is_right else exam_row['semester']) or exam_row['semester'],
        'year': (exam_row['year_b'] if is_right else exam_row['year']) or exam_row['year'],
        'subject': (exam_row['subject_b'] if is_right else exam_row['subject']) if 'subject' in exam_row.keys() else '',
        'exam_date': exam_row['exam_date'] if 'exam_date' in exam_row.keys() else '',
        'exam_time': exam_row['exam_time'] if 'exam_time' in exam_row.keys() else '',
        'zigzag_lines': zigzag_lines,
    }

@app.route('/student/exam', methods=['GET','POST'])
def studexam():
    if not student_required(): return redirect(url_for('studlogin'))
    c = db()
    student = c.execute('SELECT * FROM students WHERE id=?', (session['student_id'],)).fetchone()
    auto_allocations = []
    if student:
        student_ids = get_student_exam_ids(student)
        all_exams = c.execute('SELECT * FROM exams ORDER BY id DESC').fetchall()
        for row in all_exams:
            enrolled_a = [e.strip() for e in row['enrollments'].split(',') if e.strip()]
            enrolled_b = [e.strip() for e in (row['enrollments_b'] or '').split(',') if e.strip()]
            seats_per_bench = row['seats_per_bench'] if 'seats_per_bench' in row.keys() and row['seats_per_bench'] == 2 else 1
            match_a = next((sid for sid in student_ids if sid in enrolled_a), None)
            match_b = next((sid for sid in student_ids if sid in enrolled_b), None)
            if match_a:
                entry = compute_student_exam_entry(row, match_a, 'Left' if seats_per_bench == 2 else 'Single')
                if entry:
                    auto_allocations.append(entry)
            elif seats_per_bench == 2 and match_b:
                entry = compute_student_exam_entry(row, match_b, 'Right')
                if entry:
                    auto_allocations.append(entry)

    result=None
    if request.method == 'POST':
        exam_type = request.form['exam_type'].strip()
        semester = request.form['semester'].strip()
        year = request.form['year'].strip()
        branch = request.form['branch'].strip()
        erp_q = request.form['erp'].strip()
        exam = c.execute(
            'SELECT * FROM exams WHERE exam_type=? AND semester=? AND year=? AND branch=? ORDER BY id DESC',
            (exam_type, semester, year, branch)
        ).fetchall()
        matched_exam = None
        seat_side = 'Single'
        for row in exam:
            enrolled_a = [e.strip() for e in row['enrollments'].split(',') if e.strip()]
            if erp_q in enrolled_a:
                matched_exam = row
                seat_side = 'Left' if ('seats_per_bench' in row.keys() and row['seats_per_bench'] == 2) else 'Single'
                break
        if not matched_exam:
            exams_b = c.execute(
                'SELECT * FROM exams WHERE seats_per_bench=2 AND exam_type=? AND semester_b=? AND year_b=? AND branch_b=? ORDER BY id DESC',
                (exam_type, semester, year, branch)
            ).fetchall()
            for row in exams_b:
                enrolled_b = [e.strip() for e in (row['enrollments_b'] or '').split(',') if e.strip()]
                if erp_q in enrolled_b:
                    matched_exam = row
                    seat_side = 'Right'
                    break
        if matched_exam:
            result = compute_student_exam_entry(matched_exam, erp_q, seat_side) or {'found': False}
        else:
            result={'found':False}
    return render_template('studexam.html', result=result, auto_allocations=auto_allocations, student=student)

@app.route('/student/marks')
def studmarks():
    if not student_required(): return redirect(url_for('studlogin'))
    raw_marks = db().execute('SELECT * FROM marks WHERE student_id=? ORDER BY id DESC', (session['student_id'],)).fetchall()
    marks = [format_mark_row(r) for r in raw_marks]
    return render_template('studmarks.html', marks=marks)

@app.route('/student/schedule')
def student_schedule():
    if not student_required(): return redirect(url_for('studlogin'))
    c = db()
    student = c.execute('SELECT * FROM students WHERE id=?', (session['student_id'],)).fetchone()
    schedule_items = []
    if student:
        student_ids = get_student_exam_ids(student)
        all_exams = c.execute("SELECT * FROM exams ORDER BY CASE WHEN exam_date IS NULL OR exam_date='' THEN 1 ELSE 0 END, exam_date ASC, exam_time ASC, id DESC").fetchall()
        for row in all_exams:
            enrolled_a = [e.strip() for e in row['enrollments'].split(',') if e.strip()]
            enrolled_b = [e.strip() for e in (row['enrollments_b'] or '').split(',') if e.strip()]
            seats_per_bench = row['seats_per_bench'] if 'seats_per_bench' in row.keys() and row['seats_per_bench'] == 2 else 1
            match_a = next((sid for sid in student_ids if sid in enrolled_a), None)
            match_b = next((sid for sid in student_ids if sid in enrolled_b), None)
            if match_a:
                entry = compute_student_exam_entry(row, match_a, 'Left' if seats_per_bench == 2 else 'Single')
                if entry:
                    schedule_items.append(entry)
            elif seats_per_bench == 2 and match_b:
                entry = compute_student_exam_entry(row, match_b, 'Right')
                if entry:
                    schedule_items.append(entry)
    return render_template('stud_schedule.html', student=student, schedule_items=schedule_items)

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('index'))

if __name__ == '__main__':
    init_db(); app.run(debug=True)
