from flask import Flask, render_template, request, session, redirect, url_for, flash, make_response
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import OperationalError
from sqlalchemy import text
from flask_login import UserMixin
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash,check_password_hash
from flask_login import login_user,logout_user,login_manager,LoginManager
from flask_login import login_required,current_user
from functools import wraps
from datetime import timedelta
import json
import csv
import io
import os
from flask import abort

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            flash("You need to be an admin to access this page.", "danger")
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function

# MY db connection
local_server= True

app = Flask(__name__)
# Use environment variable for secret key in production; fall back to local dev key
app.secret_key = os.environ.get('SECRET_KEY', 'umeshkanaktte')  # In production set SECRET_KEY env var
app.permanent_session_lifetime = timedelta(minutes=30)  # Session timeout after 30 minutes
# College name used in PDF reports and headers
# College configuration removed - using logo only
@app.route('/about')
def about():
    return render_template('about.html')


# this is for getting unique user access
login_manager=LoginManager(app)
login_manager.login_view='login'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))



# Database configuration: prefer DATABASE_URL env var (for external DBs).
# For PythonAnywhere free tier we fall back to a local SQLite file inside the project folder.
db_url = os.environ.get('DATABASE_URL')
if db_url:
    app.config['SQLALCHEMY_DATABASE_URI'] = db_url
else:
    sqlite_path = os.path.join(app.root_path, 'student_management.db')
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{sqlite_path}'

# Disable modification tracking to save resources
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

def create_tables():
    with app.app_context():
        # Create any missing tables but DO NOT drop existing ones.
        # Previously this dropped all tables on every start which deleted user data.
        db.create_all()

        # Ensure new columns exist when model is updated (best-effort).
        # This will ALTER the table to add columns used by newer code if they are missing.
        try:
            conn = db.engine.connect()
            # add 'usn' column if missing
            has_usn = conn.execute(text("SHOW COLUMNS FROM student LIKE 'usn'"))
            if not has_usn.fetchone():
                conn.execute(text("ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL"))
            # add 'prev_sem_result' column if missing
            has_prev = conn.execute(text("SHOW COLUMNS FROM student LIKE 'prev_sem_result'"))
            if not has_prev.fetchone():
                conn.execute(text("ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL"))
            # add 'total_classes' column to Attendence table if missing (used to compute accurate percentages)
            try:
                has_total = conn.execute(text("SHOW COLUMNS FROM attendence LIKE 'total_classes'"))
                if not has_total.fetchone():
                    conn.execute(text("ALTER TABLE attendence ADD COLUMN total_classes INT NULL"))
            except Exception:
                # Table may be named differently or not exist yet; ignore here
                pass
        except Exception:
            # If ALTER fails (eg. no permission or not MySQL), continue silently; fields will be optional.
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass


def ensure_student_columns():
    """Attempt to add `usn` and `prev_sem_result` columns to `student` table if they are missing.

    Returns True if the operation seemed successful or columns already exist, False otherwise.
    This is a best-effort helper to reduce manual DB work; if it fails, the caller should show
    a clear message with SQL the DBA can run.
    """
    try:
        conn = db.engine.connect()
        # Try MySQL's ALTER ... ADD COLUMN IF NOT EXISTS (works on MySQL 8+)
        try:
                conn.execute(text("ALTER TABLE student ADD COLUMN IF NOT EXISTS usn VARCHAR(50) NULL"))
                conn.execute(text("ALTER TABLE student ADD COLUMN IF NOT EXISTS prev_sem_result VARCHAR(10) NULL"))
                try:
                    conn.execute(text("ALTER TABLE student ADD COLUMN IF NOT EXISTS backlogs VARCHAR(200) NULL"))
                except Exception:
                    pass
                # Also attempt to add total_classes column on attendence table
                try:
                    conn.execute(text("ALTER TABLE attendence ADD COLUMN IF NOT EXISTS total_classes INT NULL"))
                except Exception:
                    pass
        except Exception:
            # Fallback for older MySQL versions: check and add manually
            try:
                has_usn = conn.execute(text("SHOW COLUMNS FROM student LIKE 'usn'"))
                if not has_usn.fetchone():
                    conn.execute(text("ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL"))
                has_prev = conn.execute(text("SHOW COLUMNS FROM student LIKE 'prev_sem_result'"))
                if not has_prev.fetchone():
                    conn.execute(text("ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL"))
                try:
                    has_backlogs = conn.execute(text("SHOW COLUMNS FROM student LIKE 'backlogs'"))
                    if not has_backlogs.fetchone():
                        conn.execute(text("ALTER TABLE student ADD COLUMN backlogs VARCHAR(200) NULL"))
                except Exception:
                    pass
                # check attendence.total_classes
                try:
                    has_total = conn.execute(text("SHOW COLUMNS FROM attendence LIKE 'total_classes'"))
                    if not has_total.fetchone():
                        conn.execute(text("ALTER TABLE attendence ADD COLUMN total_classes INT NULL"))
                except Exception:
                    pass
            except Exception:
                # If any of these ALTERs fail, return False so caller can surface an actionable error.
                return False
    except Exception:
        return False
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return True
    
# here we will create db models that is tables
class Test(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    name=db.Column(db.String(100))
    email=db.Column(db.String(100))

class Department(db.Model):
    cid=db.Column(db.Integer,primary_key=True)
    branch=db.Column(db.String(100))

class Attendence(db.Model):
    aid=db.Column(db.Integer,primary_key=True)
    rollno=db.Column(db.String(100), db.ForeignKey('student.rollno'), nullable=False)
    attendance=db.Column(db.Integer())
    # store total classes for the recorded entry so percentages are computed correctly
    total_classes = db.Column(db.Integer())

class Trig(db.Model):
    tid=db.Column(db.Integer,primary_key=True)
    rollno=db.Column(db.String(100))
    action=db.Column(db.String(100))
    timestamp=db.Column(db.String(100))


class User(UserMixin,db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50))
    email = db.Column(db.String(50), unique=True)
    password = db.Column(db.String(200))
    role = db.Column(db.String(20), server_default='user')
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp())
    is_active = db.Column(db.Boolean, server_default='1')

    def is_admin(self):
        return self.role == 'admin'
        
    def is_active_user(self):
        return self.is_active


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rollno = db.Column(db.String(50), unique=True, nullable=False)
    usn = db.Column(db.String(50))
    sname = db.Column(db.String(50), nullable=False)
    sem = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(50), nullable=False)
    branch = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(50))
    number = db.Column(db.String(12))
    address = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, server_default=db.func.current_timestamp())
    prev_sem_result = db.Column(db.String(10))
    backlogs = db.Column(db.String(200))
    
    # Relationships
    attendance = db.relationship('Attendence', backref='student', lazy=True, cascade='all, delete-orphan')
    

@app.route('/')
def index(): 
    return render_template('index.html')

@app.route('/studentdetails')
def studentdetails():
    # query=db.engine.execute(f"SELECT * FROM `student`") 
    try:
        students = Student.query.all()
    except OperationalError as e:
        # Provide an actionable message instead of crashing the whole app.
        # Common cause: the physical MySQL table is missing columns recently added to the model
        # (for example `usn` or `prev_sem_result`). Provide the exact SQL the DBA can run.
        msg = str(e.orig) if hasattr(e, 'orig') else str(e)
        flash("Database schema mismatch detected: some columns used by the app are missing.", "danger")
        flash("If you're using MySQL, run the following SQL statements as a privileged user:", "warning")
        flash("ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL;", "warning")
        flash("ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL;", "warning")
        # Log or show the DB error for debugging (kept as flash so developer can see it in UI)
        flash(f"DB error: {msg}", "warning")
        students = []

    # compute attendance stats for each student
    attendance_info = {}
    for s in students:
        attends = Attendence.query.filter_by(rollno=s.rollno).all()
        modern = [a for a in attends if getattr(a, 'total_classes', None)]
        legacy = [a for a in attends if not getattr(a, 'total_classes', None)]

        if modern:
            total_classes_sum = sum(int(a.total_classes) for a in modern)
            present = sum(int(a.attendance) for a in modern)
            percent = round((present / total_classes_sum) * 100, 2) if total_classes_sum > 0 else None
            total = total_classes_sum
            legacy_note = len(legacy) > 0
        elif legacy:
            # Legacy entries appear to have stored percentages per entry; treat overall percent as average of those values
            vals = [float(a.attendance) for a in legacy]
            percent = round(sum(vals) / len(vals), 2) if vals else None
            present = None
            total = None
            legacy_note = True
        else:
            percent = None
            present = 0
            total = 0
            legacy_note = False

        # attendance grade mapping (engineering style) — only when percent available
        if percent is None:
            grade = 'N/A'
            eligible = False
        else:
            if percent >= 85:
                grade = 'A'
            elif percent >= 75:
                grade = 'B'
            elif percent >= 65:
                grade = 'C'
            elif percent >= 50:
                grade = 'D'
            else:
                grade = 'F'
            eligible = percent >= 75

        attendance_info[s.id] = {
            'present': present,
            'total': total,
            'percent': percent,
            'grade': grade,
            'eligible': eligible,
            'legacy_note': legacy_note
        }

    return render_template('studentdetails.html', query=students, attendance_info=attendance_info)

@app.route('/triggers')
def triggers():
    # query=db.engine.execute(f"SELECT * FROM `trig`") 
    query=Trig.query.all()
    return render_template('triggers.html',query=query)


@app.route('/export')
@login_required
@admin_required
def export_csv():
    """Export students with engineering-friendly report.

    This export includes:
      - present_count, total_entries, attendance_percent
      - attendance_grade (A/B/C/D/F based on attendance)
      - exam_eligibility (Eligible if attendance_percent >= 75)
      - remarks tailored for engineering students (eligibility, next steps)
    """
    def attendance_grade(percent):
        # Engineering-oriented attendance grade
        if percent >= 85:
            return 'A'
        if percent >= 75:
            return 'B'
        if percent >= 65:
            return 'C'
        if percent >= 50:
            return 'D'
        return 'F'

    def engineering_remarks(percent, grade, branch, sem):
        # Rules often used in engineering colleges: >=75% required for exam eligibility
        eligible = percent >= 75
        if eligible:
            return f'Eligible for university exams. Maintain consistency. Branch: {branch}, Sem: {sem}'
        else:
            return f'Not eligible for exams (attendance {percent}%). Advise counseling and remedial classes. Branch: {branch}, Sem: {sem}'

    output = io.StringIO()
    writer = csv.writer(output)
    header = [
        'id', 'rollno', 'sname', 'sem', 'gender', 'branch', 'email', 'number', 'address',
        'present_count', 'total_entries', 'attendance_percent', 'attendance_grade', 'exam_eligibility', 'remarks'
    ]
    writer.writerow(header)

    students = Student.query.all()
    for s in students:
        attends = Attendence.query.filter_by(rollno=s.rollno).all()
        modern = [a for a in attends if getattr(a, 'total_classes', None)]
        legacy = [a for a in attends if not getattr(a, 'total_classes', None)]
        if modern:
            total_classes_sum = sum(int(a.total_classes) for a in modern)
            present = sum(int(a.attendance) for a in modern)
            percent = round((present / total_classes_sum) * 100, 2) if total_classes_sum > 0 else None
            total = total_classes_sum
        elif legacy:
            vals = [float(a.attendance) for a in legacy]
            percent = round(sum(vals) / len(vals), 2) if vals else None
            present = None
            total = None
        else:
            present = 0
            total = 0
            percent = None
        grade = attendance_grade(percent)
        eligibility = 'Eligible' if percent >= 75 else 'Not Eligible'
        remarks = engineering_remarks(percent, grade, s.branch, s.sem)

        writer.writerow([
            s.id, s.rollno, s.sname, s.sem, s.gender, s.branch, s.email, s.number, s.address,
            (present if present is not None else ''), (total if total is not None else ''), (percent if percent is not None else ''), grade, eligibility, remarks
        ])

    resp = make_response(output.getvalue())
    resp.headers['Content-Disposition'] = 'attachment; filename=engineering_students_export.csv'
    resp.headers['Content-Type'] = 'text/csv'
    return resp


@app.route('/report/<int:id>')
@login_required
def student_report(id):
    """Generate a professional PDF report for a single student.

    This function lazily imports ReportLab so the app can still start if the
    package isn't installed; it returns a helpful message in that case.
    """
    student = Student.query.filter_by(id=id).first()
    if not student:
        abort(404)

    attends = Attendence.query.filter_by(rollno=student.rollno).all()
    modern = [a for a in attends if getattr(a, 'total_classes', None)]
    legacy = [a for a in attends if not getattr(a, 'total_classes', None)]
    if modern:
        total_classes_sum = sum(int(a.total_classes) for a in modern)
        present = sum(int(a.attendance) for a in modern)
        percent = round((present / total_classes_sum) * 100, 2) if total_classes_sum > 0 else None
        total = total_classes_sum
    elif legacy:
        vals = [float(a.attendance) for a in legacy]
        percent = round(sum(vals) / len(vals), 2) if vals else None
        present = None
        total = None
    else:
        total = 0
        percent = None
        present = 0
    if percent >= 85:
        grade = 'A'
    elif percent >= 75:
        grade = 'B'
    elif percent >= 65:
        grade = 'C'
    elif percent >= 50:
        grade = 'D'
    else:
        grade = 'F'

    if percent is None:
        remarks = 'No attendance data available.'
    else:
        remarks = ('Eligible for university exams. Maintain consistency.' if percent >= 75
                   else 'Not eligible for exams. Recommend counseling and remedial classes.')

    # Lazy import ReportLab to avoid failing app import when package missing
    try:
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.pagesizes import A4, letter
        from reportlab.lib import colors
        from reportlab.lib.units import mm, inch
    except Exception:
        # If ReportLab not installed, show a helpful message
        msg = (
            "Report generation requires the 'reportlab' package.\n"
            "Install it with: pip install reportlab"
        )
        return (msg, 500)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                          rightMargin=20*mm, leftMargin=20*mm, 
                          topMargin=50*mm, bottomMargin=20*mm)  # Increased top margin for header

    # Find paths for both logos
    header_logo_path = os.path.join(app.root_path, 'static', 'images', 'logo 1.png')
    watermark_logo_path = os.path.join(app.root_path, 'static', 'images', 'logo.png')
    
    def header_and_watermark(canvas, doc):
        page_width = doc.pagesize[0]
        page_height = doc.pagesize[1]
            
        # Add watermark logo in background first with higher visibility
        if os.path.exists(watermark_logo_path):
            canvas.saveState()
            canvas.setFillAlpha(0.3)  # Increased visibility
            canvas.translate(page_width/2, page_height/2)
            canvas.drawImage(watermark_logo_path, 
                           -100*mm, -100*mm,  # Larger watermark
                           width=200*mm, height=200*mm,
                           preserveAspectRatio=True,
                           mask='auto')  # Auto mask for better visibility
            canvas.restoreState()
            
        # Add centered header logo
        if os.path.exists(header_logo_path):
            logo_width = 50*mm  # Increased size
            logo_height = 50*mm
            logo_x = (page_width - logo_width) / 2  # Center horizontally
            canvas.drawImage(header_logo_path, 
                           logo_x,
                           page_height - 60*mm,  # Position from top
                           width=logo_width, height=logo_height,
                           preserveAspectRatio=True)
            
            # Add centered report title text below logo
            canvas.setFont('Helvetica-Bold', 16)
            text = 'Student Report'
            text_width = canvas.stringWidth(text, 'Helvetica-Bold', 16)
            canvas.drawString((page_width - text_width) / 2,  # Center text
                           page_height - 65*mm,  # Position below logo
                           text)

    story = []  # Clear any existing story content
    styles = getSampleStyleSheet()
    
    # Enhanced styles for better print layout
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=20,
        spaceAfter=10,
        spaceBefore=10,
        alignment=1,
        textColor=colors.black
    )
    
    heading2_style = ParagraphStyle(
        'CustomHeading2',
        parent=styles['Heading2'],
        fontSize=14,
        spaceAfter=6,
        textColor=colors.black,
        leading=16
    )
    
    heading3_style = ParagraphStyle(
        'CustomHeading3',
        parent=styles['Heading3'],
        fontSize=12,
        spaceAfter=6,
        textColor=colors.black,
        leading=14
    )
    
    normal_style = ParagraphStyle(
        'CustomNormal',
        parent=styles['Normal'],
        fontSize=10,
        leading=12,
        spaceBefore=1*mm,
        spaceAfter=1*mm
    )
    
    small_style = ParagraphStyle(
        'CustomSmall',
        parent=styles['Normal'],
        fontSize=9,
        leading=11,
        textColor=colors.HexColor('#666666')  # Gray for less emphasis
    )
    
    table_header_style = ParagraphStyle(
        'TableHeader',
        parent=styles['Normal'],
        fontSize=10,
        leading=12,
        textColor=colors.white,
        alignment=1
    )
    
    table_cell_style = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontSize=10,
        leading=12,
        alignment=1
    )

    story = []
    from reportlab.pdfbase import pdfform
    from reportlab.pdfgen import canvas
    
    # Find logo path
    logo_candidates = [
        os.path.join(app.root_path, 'static', 'images', 'logo.png'),
        os.path.join(app.root_path, 'static', 'assets', 'images', 'logo.png'),
        os.path.join(app.root_path, 'static', 'logo.png'),
    ]
    logo_path = None
    for p in logo_candidates:
        if os.path.exists(p):
            logo_path = p
            break

    # Create header with logo
    def header(canvas, doc):
        canvas.saveState()
        if logo_path:
            # Add logo in header
            canvas.drawImage(logo_path, doc.leftMargin, doc.pagesize[1] - 60*mm, width=40*mm, height=40*mm)
            
            # Add watermark logo in background
            canvas.saveState()
            canvas.setFillColorRGB(0.95, 0.95, 0.95)  # Very light gray
            canvas.drawImage(logo_path, 
                           doc.pagesize[0]/2 - 75*mm,  # Center horizontally
                           doc.pagesize[1]/2 - 75*mm,  # Center vertically 
                           width=150*mm, 
                           height=150*mm)
            canvas.restoreState()
            
        # Draw college name in center
        canvas.setFont('Helvetica-Bold', 16)
        college_name = "Basavakalyan Engineering College"
        text_width = canvas.stringWidth(college_name, 'Helvetica-Bold', 16)
        x = (doc.pagesize[0] - text_width) / 2  # Center horizontally
        canvas.drawString(x, doc.pagesize[1] - 35*mm, college_name)
        
        # Draw Student Report below
        canvas.setFont('Helvetica-Bold', 14)
        text = 'Student Report'
        text_width = canvas.stringWidth(text, 'Helvetica-Bold', 14)
        x = (doc.pagesize[0] - text_width) / 2  # Center horizontally
        canvas.drawString(x, doc.pagesize[1] - 45*mm, text)
        
        # Draw thick line below the text
        canvas.setLineWidth(2)  # Set line thickness
        canvas.line(doc.leftMargin,  # Left margin
                   doc.pagesize[1] - 50*mm,  # Below text
                   doc.pagesize[0] - doc.rightMargin,  # Right margin
                   doc.pagesize[1] - 50*mm)  # Keep horizontal
        
        canvas.restoreState()

    # Add space for header
    story.append(Spacer(1, 45*mm))  # Space for header
    
    # Student Details Table with fixed column widths and word wrapping
    # Show USN (fallback to rollno) and split Year / Semester into separate labeled cells
    year_val = f"{(int(student.sem)+1)//2} Year" if student.sem else '-'
    sem_val = f"{student.sem}th Sem" if student.sem else '-'
    label_style = ParagraphStyle(
        'LabelStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        textColor=colors.black
    )

    student_data = [
        ['USN:', student.usn or student.rollno or '-', 'Name:', Paragraph(student.sname or '-', normal_style)],
        ['Roll No:', student.rollno or '-', 'Year:', Paragraph(year_val, normal_style)],
        ['Semester:', Paragraph(sem_val, normal_style), 'Department:', Paragraph(student.branch or '-', normal_style)],
        ['Prev Sem Result:', student.prev_sem_result or 'N/A', 'Contact:', student.number or '-'],
        ['Backlogs:', Paragraph(student.backlogs or '-', normal_style), 'Email:', Paragraph(student.email or '-', normal_style)],
        ['Address:', Paragraph(student.address or '-', normal_style), '', '']
    ]
    
    # Adjust column widths to prevent overflow
    student_table = Table(student_data, colWidths=[1.0*inch, 1.7*inch, 1.0*inch, 2.8*inch])
    student_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
        ('TEXTCOLOR', (0,0), (0,-1), colors.black),  # First column headers in black
        ('TEXTCOLOR', (2,0), (2,-1), colors.black),  # Third column headers in black
        ('FONTNAME', (0,0), (0,-1), 'Helvetica-Bold'),  # First column headers in bold
        ('FONTNAME', (2,0), (2,-1), 'Helvetica-Bold'),  # Third column headers in bold
        ('LEFTPADDING', (0,0), (-1,-1), 4),  # Add some padding
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE')
    ]))
    story.append(student_table)
    story.append(Spacer(1, 15))
    story.append(Spacer(1, 12))

    # Academic Details heading with graduation cap emoji
    story.append(Paragraph('🎓 Academic Details', heading2_style))
    story.append(Spacer(1, 10))
    
    # Sample subject data (you'll need to modify this to pull from your database)
    subjects_data = [
        ['Subject', 'Marks', 'Max Marks', 'Grade'],
        ['Data Structures', '85', '100', 'A'],
        ['DBMS', '78', '100', 'B+'],
        ['Python Programming', '90', '100', 'A+'],
        ['Operating Systems', '82', '100', 'A'],
        ['Computer Networks', '75', '100', 'B+']
    ]
    
    # Academic table with total marks
    subjects_table = Table(subjects_data, colWidths=[2.5*inch, 1.5*inch, 1.5*inch, 1*inch])
    subjects_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.grey),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,0), 10),
        ('BOTTOMPADDING', (0,0), (-1,0), 12),
        ('BACKGROUND', (0,1), (-1,-1), colors.white),
        ('TEXTCOLOR', (0,1), (-1,-1), colors.black),
        ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,1), (-1,-1), 10),
        ('GRID', (0,0), (-1,-1), 1, colors.black),
        ('BOX', (0,0), (-1,-1), 2, colors.black),
    ]))
    story.append(subjects_table)
    story.append(Spacer(1, 10))
    
    # Total marks and percentage
    total_marks = 410
    max_marks = 500
    percentage = (total_marks / max_marks) * 100
    
    summary_data = [
        [Paragraph(f'<b>Total Marks:</b> {total_marks} / {max_marks}', normal_style)],
        [Paragraph(f'<b>Percentage:</b> {percentage:.1f}%', normal_style)],
        [Paragraph(f'<b>Result:</b> {"Pass" if percentage >= 40 else "Fail"}', normal_style)]
    ]
    
    summary_table = Table(summary_data, colWidths=[6.5*inch])
    summary_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'RIGHT'),
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('TOPPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 12))

    # Small attendance log (up to latest 50 entries)
    if total > 0:
        story.append(Paragraph('<b>Attendance Log (latest entries)</b>', styles['Heading4']))
        log_data = [['#', 'Rollno', 'Attendance']]
        # show last 50 entries
        for i, a in enumerate(attends[-50:], start=1):
            # show attendance and total_classes if present
            at_text = f"{a.attendance}"
            if getattr(a, 'total_classes', None):
                at_text += f" / {a.total_classes}"
            log_data.append([str(i), a.rollno, at_text])
        log_tbl = Table(log_data, hAlign='LEFT', colWidths=[20*mm, 60*mm, 40*mm])
        log_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
            ('BOX', (0,0), (-1,-1), 0.25, colors.grey),
            ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
        ]))
        story.append(log_tbl)

    doc.build(story, onFirstPage=header_and_watermark, onLaterPages=header_and_watermark)
    buffer.seek(0)

    resp = make_response(buffer.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename=report_{student.rollno}.pdf'
    return resp

@app.route('/department',methods=['POST','GET'])
@login_required
@admin_required
def department():
    if request.method=="POST":
        dept=request.form.get('dept')
        query=Department.query.filter_by(branch=dept).first()
        if query:
            flash("Department Already Exist","warning")
            return redirect('/department')
        dep=Department(branch=dept)
        db.session.add(dep)
        db.session.commit()
        flash("Department Addes","success")
    return render_template('department.html')

@app.route('/addattendance',methods=['POST','GET'])
@login_required
@admin_required
def addattendance():
    try:
        students = Student.query.all()
        # Compute attendance info for all students (use total_classes when available)
        for student in students:
            attends = Attendence.query.filter_by(rollno=student.rollno).all()
            total_classes_sum = sum([int(a.total_classes) for a in attends if a.total_classes]) if attends else 0
            present = sum([int(a.attendance) for a in attends]) if attends else 0
            if total_classes_sum > 0:
                percent = round((present / total_classes_sum) * 100, 2)
                total = total_classes_sum
            else:
                total = len(attends)
                percent = round((present / total) * 100, 2) if total > 0 else 0.0
            student.attendance_info = {
                'present': present,
                'total': total,
                'percent': percent,
                'eligible': percent >= 75
            }
    except OperationalError:
        flash("Database schema mismatch detected. Attendance management is disabled until the DB columns are added.", "danger")
        flash("Run: ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL; ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL;", "warning")
        students = []

    if request.method == "POST":
        rollno = request.form.get('rollno')
        total_classes = int(request.form.get('total_classes'))
        attended_classes = int(request.form.get('attended_classes'))
        
        if attended_classes > total_classes:
            flash("Attended classes cannot be more than total classes", "danger")
            return redirect(url_for('addattendance'))
        
        # Calculate percentage
        percentage = (attended_classes / total_classes) * 100
        
        # Add attendance record (store both attended and total classes for accuracy)
        atte = Attendence(rollno=rollno, attendance=attended_classes, total_classes=total_classes)
        db.session.add(atte)
        try:
            db.session.commit()
            flash(f"Attendance added successfully. Attendance: {percentage:.2f}%", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Error adding attendance: {str(e)}", "danger")
        
    return render_template('attendance.html', students=students)


@app.route('/attendance/manage/<string:rollno>')
@login_required
@admin_required
def manage_attendance(rollno):
    """Show all attendance entries for a student with edit/delete links."""
    student = Student.query.filter_by(rollno=rollno).first()
    if not student:
        flash('Student not found', 'danger')
        return redirect(url_for('studentdetails'))
    entries = Attendence.query.filter_by(rollno=rollno).order_by(Attendence.aid.desc()).all()
    return render_template('attendance_manage.html', student=student, entries=entries)


@app.route('/attendance/edit/<int:aid>', methods=['GET','POST'])
@login_required
@admin_required
def edit_attendance(aid):
    entry = Attendence.query.filter_by(aid=aid).first()
    if not entry:
        flash('Attendance entry not found', 'danger')
        return redirect(url_for('studentdetails'))
    if request.method == 'POST':
        try:
            total_classes = int(request.form.get('total_classes'))
            attendance = int(request.form.get('attendance'))
        except Exception:
            flash('Invalid input values', 'danger')
            return redirect(url_for('edit_attendance', aid=aid))
        if attendance > total_classes:
            flash('Attended classes cannot be more than total classes', 'danger')
            return redirect(url_for('edit_attendance', aid=aid))
        entry.total_classes = total_classes
        entry.attendance = attendance
        try:
            db.session.commit()
            flash('Attendance entry updated', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating entry: {e}', 'danger')
        return redirect(url_for('manage_attendance', rollno=entry.rollno))
    return render_template('attendance_edit.html', entry=entry)


@app.route('/attendance/delete/<int:aid>', methods=['POST','GET'])
@login_required
@admin_required
def delete_attendance(aid):
    entry = Attendence.query.filter_by(aid=aid).first()
    if not entry:
        flash('Attendance entry not found', 'danger')
        return redirect(url_for('studentdetails'))
    rollno = entry.rollno
    try:
        db.session.delete(entry)
        db.session.commit()
        flash('Attendance entry deleted', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting entry: {e}', 'danger')
    return redirect(url_for('manage_attendance', rollno=rollno))

@app.route('/search',methods=['POST','GET'])
def search():
    if request.method=="POST":
        rollno=request.form.get('roll')
        try:
            bio=Student.query.filter_by(rollno=rollno).first()
        except OperationalError as e:
            flash("Database schema mismatch detected. Cannot run search until the DB columns are added.", "danger")
            flash("Run: ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL; ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL;", "warning")
            return render_template('search.html')

        attend=Attendence.query.filter_by(rollno=rollno).first()
        return render_template('search.html',bio=bio,attend=attend)
        
    return render_template('search.html')

@app.route('/search/pdf/<rollno>')
def generate_search_pdf(rollno):
    try:
        student = Student.query.filter_by(rollno=rollno).first()
    except OperationalError:
        flash("Database schema mismatch detected. PDF generation is disabled until the DB schema is updated.", "danger")
        flash("Run these SQL statements in MySQL as a privileged user:", "warning")
        flash("ALTER TABLE student ADD COLUMN usn VARCHAR(50) NULL;", "warning")
        flash("ALTER TABLE student ADD COLUMN prev_sem_result VARCHAR(10) NULL;", "warning")
        return redirect(url_for('search'))

    if not student:
        flash("Student not found", "danger")
        return redirect(url_for('search'))
        
    # Get attendance records (aggregate all entries for the student)
    attends = Attendence.query.filter_by(rollno=rollno).all()
    modern = [a for a in attends if getattr(a, 'total_classes', None)]
    legacy = [a for a in attends if not getattr(a, 'total_classes', None)]
    if modern:
        total_classes_sum = sum(int(a.total_classes) for a in modern)
        present = sum(int(a.attendance) for a in modern)
        percent = round((present / total_classes_sum) * 100, 2) if total_classes_sum > 0 else None
        total = total_classes_sum
    elif legacy:
        vals = [float(a.attendance) for a in legacy]
        percent = round(sum(vals) / len(vals), 2) if vals else None
        present = None
        total = None
    else:
        total = 0
        percent = None
        present = 0

    # attendance grade mapping (engineering style) — only when percent available
    if percent is None:
        grade = 'N/A'
        exam_eligible = 'N/A'
    else:
        if percent >= 90:
            grade = 'A+'
        elif percent >= 80:
            grade = 'A'
        elif percent >= 70:
            grade = 'B+'
        elif percent >= 60:
            grade = 'B'
        else:
            grade = 'C'
        exam_eligible = 'Yes' if percent >= 75 else 'No'
        
    if percent is None:
        remarks = 'No attendance data available.'
    else:
        remarks = ('Eligible for university exams. Maintain consistency.' if percent >= 75
                   else 'Not eligible for exams. Recommend counseling and remedial classes.')
               
    # Lazy import ReportLab to avoid failing app import when package missing
    try:
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.pagesizes import A4, letter
        from reportlab.lib import colors
        from reportlab.lib.units import mm, inch
    except Exception as e:
        flash(f"PDF generation failed: {str(e)}", "danger")
        return redirect(url_for('search'))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=20*mm, leftMargin=20*mm, topMargin=20*mm, bottomMargin=20*mm)
    story = []
    styles = getSampleStyleSheet()
    normal_style = ParagraphStyle(
        'CustomNormal',
        parent=styles['Normal'],
        fontSize=10,
        leading=12,
    )
    college_style = ParagraphStyle(
        'CollegeStyle',
        parent=styles['Heading2'],
        alignment=1,
        fontSize=16,
        leading=18,
    )

    # Centered header: logo (if present) centered + college name
    logo_candidates = [
        os.path.join(app.root_path, 'static', 'images', 'logo.png'),
        os.path.join(app.root_path, 'static', 'assets', 'images', 'logo.png'),
        os.path.join(app.root_path, 'static', 'logo.png'),
    ]
    logo_path = None
    for p in logo_candidates:
        if os.path.exists(p):
            logo_path = p
            break
    if logo_path:
        try:
            img = RLImage(logo_path, width=40*mm, height=40*mm)
            img.hAlign = 'CENTER'
            story.append(img)
        except Exception:
            pass
    # Remove college name - header will be handled by header_and_watermark function
    story.append(Spacer(1, 6))
    story.append(Paragraph('Student Report', styles['Heading3']))
    story.append(Spacer(1, 12))
    
    # Student Details (use Paragraphs to ensure wrapping)
    year_val = f"{(int(student.sem)+1)//2} Year" if student.sem else '-'
    sem_val = f"{student.sem}th Sem" if student.sem else '-'
    student_data = [
        ['USN:', student.usn or student.rollno or '-', 'Name:', Paragraph(student.sname or '-', normal_style)],
        ['Roll No:', student.rollno or '-', 'Year:', Paragraph(year_val, normal_style)],
        ['Semester:', Paragraph(sem_val, normal_style), 'Department:', Paragraph(student.branch or '-', normal_style)],
        ['Contact:', Paragraph(student.number or '-', normal_style), 'Email:', Paragraph(student.email or '-', normal_style)],
        ['Prev Sem Result:', student.prev_sem_result or 'N/A', 'Backlogs:', Paragraph(student.backlogs or '-', normal_style)],
        ['Address:', Paragraph(student.address or '-', normal_style), '', '']
    ]

    t = Table(student_data, colWidths=[1.1*inch, 1.6*inch, 1.1*inch, 2.4*inch])
    t.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
        ('BACKGROUND', (0,0), (0,-1), colors.lightgrey),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ]))
    story.append(t)
    story.append(Spacer(1, 12))
    
    # Attendance Details
    story.append(Paragraph('Attendance Summary', styles['Heading2']))
    story.append(Spacer(1, 6))
    
    # Prepare safe display strings
    present_str = str(present) if present is not None else '-'
    total_str = str(total) if total is not None else '-'
    percent_str = f'{percent:.1f}%' if percent is not None else 'N/A'
    attend_data = [
        ['Present', 'Total Classes', 'Attendance %', 'Grade', 'Exam Eligible'],
        [present_str, total_str, percent_str, grade, exam_eligible]
    ]
    
    t = Table(attend_data, colWidths=[1.5*inch]*5)
    t.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    story.append(t)
    story.append(Spacer(1, 12))
    
    # Remarks
    story.append(Paragraph('Remarks:', styles['Heading3']))
    story.append(Paragraph(remarks, styles['Normal']))
    
    try:
        doc.build(story)
        buffer.seek(0)
        response = make_response(buffer.getvalue())
        response.mimetype = 'application/pdf'
        response.headers['Content-Disposition'] = f'attachment; filename=student_{rollno}_report.pdf'
        return response
    except Exception as e:
        flash(f"Failed to generate PDF: {str(e)}", "danger")
        return redirect(url_for('search'))
@app.route("/delete/<string:id>",methods=['POST','GET'])
@login_required
@admin_required
def delete(id):
    post=Student.query.filter_by(id=id).first()
    db.session.delete(post)
    db.session.commit()
    # db.engine.execute(f"DELETE FROM `student` WHERE `student`.`id`={id}")
    flash("Slot Deleted Successful","danger")
    return redirect('/studentdetails')


@app.route("/edit/<string:id>",methods=['POST','GET'])
@login_required
def edit(id):
    # dept=db.engine.execute("SELECT * FROM `department`")    
    if request.method=="POST":
        rollno=request.form.get('rollno')
        usn=request.form.get('usn')
        sname=request.form.get('sname')
        sem=request.form.get('sem')
        gender=request.form.get('gender')
        branch=request.form.get('branch')
        email=request.form.get('email')
        num=request.form.get('num')
        address=request.form.get('address')
        prev_result=request.form.get('prev_result')
        backlogs = request.form.get('backlogs')
        # If previous semester result is Fail, backlogs must be provided
        if prev_result == 'Fail' and (not backlogs or backlogs.strip() == ''):
            flash('Please provide backlog details when previous semester result is Fail.', 'danger')
            return redirect(url_for('edit', id=id))
        # query=db.engine.execute(f"UPDATE `student` SET `rollno`='{rollno}',`sname`='{sname}',`sem`='{sem}',`gender`='{gender}',`branch`='{branch}',`email`='{email}',`number`='{num}',`address`='{address}'")
        post=Student.query.filter_by(id=id).first()
        post.rollno=rollno
        post.usn=usn
        post.sname=sname
        post.sem=sem
        post.gender=gender
        post.branch=branch
        post.email=email
        post.number=num
        post.address=address
        post.prev_sem_result = prev_result
        post.backlogs = backlogs
        db.session.commit()
        flash("Slot is Updates","success")
        return redirect('/studentdetails')
    dept=Department.query.all()
    posts=Student.query.filter_by(id=id).first()

    # compute attendance stats for this student
    attends = Attendence.query.filter_by(rollno=posts.rollno).all()
    total_classes_sum = sum([int(a.total_classes) for a in attends if a.total_classes]) if attends else 0
    present = sum([int(a.attendance) for a in attends]) if attends else 0
    if total_classes_sum > 0:
        percent = round((present / total_classes_sum) * 100, 2)
        total = total_classes_sum
    else:
        total = len(attends)
        percent = round((present / total) * 100, 2) if total > 0 else 0.0
    if percent >= 85:
        grade = 'A'
    elif percent >= 75:
        grade = 'B'
    elif percent >= 65:
        grade = 'C'
    elif percent >= 50:
        grade = 'D'
    else:
        grade = 'F'

    attendance_stats = {
        'present': present,
        'total': total,
        'percent': percent,
        'grade': grade,
        'eligible': percent >= 75
    }

    return render_template('edit.html',posts=posts,dept=dept, attendance=attendance_stats)


@app.route('/signup',methods=['POST','GET'])
def signup():
    if request.method == "POST":
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        
        # Basic validation
        if not username or not email or not password:
            flash("All fields are required", "danger")
            return render_template('signup.html')
            
        if len(password) < 6:
            flash("Password must be at least 6 characters long", "danger")
            return render_template('signup.html')
            
        user = User.query.filter_by(email=email).first()
        if user:
            flash("Email Already Exists", "warning")
            return render_template('signup.html')
            
        # Check if this is the first user (make them admin)
        is_first_user = not User.query.first()
        
        try:
            # Create new user with hashed password
            hashed_pw = generate_password_hash(password)
            newuser = User(
                username=username,
                email=email,
                password=hashed_pw,
                role='admin' if is_first_user else 'user'
            )
            db.session.add(newuser)
            db.session.commit()
            
            flash(f"Signup Success! You are registered as {'an admin' if is_first_user else 'a user'}. Please Login", "success")
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash("Error occurred during signup. Please try again.", "danger")
            return render_template('signup.html')
    
    return render_template('signup.html')

@app.route('/login',methods=['POST','GET'])
def login():
    if request.method == "POST":
        email=request.form.get('email')
        password=request.form.get('password')
        user=User.query.filter_by(email=email).first()

        # Verify password hash
        if user and check_password_hash(user.password, password):
            if not user.is_active:
                flash("Your account has been deactivated. Please contact an administrator.", "danger")
                return render_template('login.html')
                
            session.permanent = True  # Use permanent session
            login_user(user)
            flash(f"Welcome back, {'Admin' if user.is_admin() else 'User'} {user.username}!", "success")
            return redirect(url_for('index'))
        else:
            flash("Invalid email or password", "danger")
            return render_template('login.html')    

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("Logout SuccessFul","warning")
    return redirect(url_for('login'))



@app.route('/addstudent',methods=['POST','GET'])
@login_required
def addstudent():
    # dept=db.engine.execute("SELECT * FROM `department`")
    dept=Department.query.all()
    if request.method=="POST":
        rollno=request.form.get('rollno')
        usn=request.form.get('usn')
        sname=request.form.get('sname')
        sem=request.form.get('sem')
        gender=request.form.get('gender')
        branch=request.form.get('branch')
        email=request.form.get('email')
        num=request.form.get('num')
        address=request.form.get('address')
        prev_result=request.form.get('prev_result')
        backlogs = request.form.get('backlogs')
        # If previous semester result is Fail, backlogs must be provided
        if prev_result == 'Fail' and (not backlogs or backlogs.strip() == ''):
            flash('Please provide backlog details when previous semester result is Fail.', 'danger')
            return redirect(url_for('addstudent'))
        # query=db.engine.execute(f"INSERT INTO `student` (`rollno`,`sname`,`sem`,`gender`,`branch`,`email`,`number`,`address`) VALUES ('{rollno}','{sname}','{sem}','{gender}','{branch}','{email}','{num}','{address}')")
        # Check if roll number already exists
        existing_student = Student.query.filter_by(rollno=rollno).first()
        if existing_student:
            flash(f"Roll number {rollno} already exists. Please use a different roll number.", "danger")
            return redirect(url_for('addstudent'))

        # Check if USN already exists
        if usn:
            existing_usn = Student.query.filter_by(usn=usn).first()
            if existing_usn:
                flash(f"USN {usn} already exists. Please check the USN and try again.", "danger")
                return redirect(url_for('addstudent'))

        # Validate required fields
        if gender == 'Select Gender':
            flash("Please select a valid gender", "danger")
            return redirect(url_for('addstudent'))
            
        if branch == 'Select Branch':
            flash("Please select a valid branch", "danger")
            return redirect(url_for('addstudent'))

        query = Student(rollno=rollno,usn=usn,sname=sname,sem=sem,
                     gender=gender,branch=branch,email=email,
                     number=num,address=address, 
                     prev_sem_result=prev_result, backlogs=backlogs)
        db.session.add(query)
        try:
            db.session.commit()
            flash("Student added successfully", "success")
        except OperationalError as oe:
            db.session.rollback()
            flash("Database schema mismatch: missing column 'backlogs'. The record was not saved.", 'danger')
            flash("Run the following SQL as a privileged MySQL user to add the missing column:", 'warning')
            flash("ALTER TABLE student ADD COLUMN backlogs VARCHAR(200) NULL;", 'warning')
        except IntegrityError as ie:
            db.session.rollback()
            flash("Database error: Student could not be added. Please check if roll number or USN already exists.", "danger")


    return render_template('student.html',dept=dept)
@app.route('/manage_users', methods=['GET', 'POST'])
@login_required
@admin_required
def manage_users():
    if request.method == "POST":
        user_id = request.form.get('user_id')
        action = request.form.get('action')
        user = User.query.get(user_id)
        
        if user:
            if action == "make_admin":
                user.role = 'admin'
                flash(f"{user.username} is now an admin", "success")
            elif action == "remove_admin":
                if User.query.filter_by(role='admin').count() > 1:  # Ensure at least one admin remains
                    user.role = 'user'
                    flash(f"Admin privileges removed from {user.username}", "success")
                else:
                    flash("Cannot remove the last admin", "danger")
            elif action == "activate":
                user.is_active = True
                flash(f"User {user.username} activated", "success")
            elif action == "deactivate":
                if User.query.filter_by(role='admin', is_active=True).count() > 1 or user.role != 'admin':
                    user.is_active = False
                    flash(f"User {user.username} deactivated", "success")
                else:
                    flash("Cannot deactivate the last active admin", "danger")
            
            db.session.commit()
        
    users = User.query.all()
    return render_template('manage_users.html', users=users)

@app.route('/test')
def test():
    try:
        Test.query.all()
        return 'My database is Connected'
    except:
        return 'My db is not Connected'


if __name__ == "__main__":
    create_tables()  # Create tables and default admin account
    app.run(debug=True)