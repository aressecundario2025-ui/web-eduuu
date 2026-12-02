import os, io, csv, sqlite3, secrets, re
from contextlib import contextmanager
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.errors import UniqueViolation
except ImportError:  # SQLite local development
    psycopg = None
    dict_row = None
    UniqueViolation = Exception

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_urlsafe(48)
app.config.update(
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
)
CSRFProtect(app)
DATABASE_URL = os.environ.get("DATABASE_URL", "").replace("postgres://", "postgresql://", 1)
DB_PATH = os.environ.get("DATABASE_PATH", "ares_edu.db")
PRODUCTION = bool(os.environ.get("RENDER") or DATABASE_URL)

class Database:
    """Small DB adapter so the same app runs on SQLite locally and PostgreSQL on Render."""
    def __init__(self):
        if DATABASE_URL:
            if psycopg is None:
                raise RuntimeError("Falta instalar psycopg. Ejecuta pip install -r requirements.txt")
            self.conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
            self.is_pg = True
        else:
            self.conn = sqlite3.connect(DB_PATH)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.is_pg = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        finally:
            self.conn.close()

    def execute(self, sql, params=()):
        if self.is_pg:
            sql = sql.replace("?", "%s")
        return self.conn.execute(sql, params)

    def executescript(self, sql):
        if self.is_pg:
            # PostgreSQL accepts a sequence of simple DDL statements.
            for statement in sql.split(";"):
                if statement.strip():
                    self.conn.execute(statement)
        else:
            self.conn.executescript(sql)

    def integrity_error(self, exc):
        return isinstance(exc, sqlite3.IntegrityError) or (psycopg is not None and isinstance(exc, psycopg.IntegrityError))


def db():
    return Database()


def is_integrity_error(exc):
    return isinstance(exc, sqlite3.IntegrityError) or (psycopg is not None and isinstance(exc, psycopg.IntegrityError))


def init_db():
    with db() as c:
        if c.is_pg:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users(
              id BIGSERIAL PRIMARY KEY, username TEXT UNIQUE NOT NULL,
              password TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL,
              course TEXT DEFAULT '', active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS grades(
              id BIGSERIAL PRIMARY KEY, student_id BIGINT NOT NULL,
              subject TEXT NOT NULL, term TEXT NOT NULL, category TEXT NOT NULL,
              grade DOUBLE PRECISION NOT NULL CHECK(grade>=0 AND grade<=10),
              weight DOUBLE PRECISION NOT NULL DEFAULT 1, note TEXT DEFAULT '',
              FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS attendance(
              id BIGSERIAL PRIMARY KEY, student_id BIGINT NOT NULL,
              day TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
              FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_grades_student ON grades(student_id);
            CREATE INDEX IF NOT EXISTS idx_users_role_course ON users(role, course);
            """)
        else:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users(
              id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
              password TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL,
              course TEXT DEFAULT '', active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS grades(
              id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
              subject TEXT NOT NULL, term TEXT NOT NULL, category TEXT NOT NULL,
              grade REAL NOT NULL CHECK(grade>=0 AND grade<=10),
              weight REAL NOT NULL DEFAULT 1, note TEXT DEFAULT '',
              FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS attendance(
              id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
              day TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
              FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_grades_student ON grades(student_id);
            CREATE INDEX IF NOT EXISTS idx_users_role_course ON users(role, course);
            """)
        # Production: create only the administrator whose credentials are supplied in Render.
        # Local: seed clearly-labelled demo accounts for testing.
        if PRODUCTION:
            # En Render se crean las cuentas iniciales mediante variables de entorno.
            # Las cuentas existentes no se sobrescriben al reiniciar el servicio.
            admin_user = os.environ.get("ARES_ADMIN_USER", "").strip().lower()
            admin_password = os.environ.get("ARES_ADMIN_PASSWORD", "")
            if admin_user and admin_password and not c.execute(
                "SELECT id FROM users WHERE username=?", (admin_user,)
            ).fetchone():
                c.execute(
                    "INSERT INTO users(username,password,full_name,role) VALUES(?,?,?,?)",
                    (admin_user, generate_password_hash(admin_password), "Dirección ARES EDU", "admin")
                )

            teacher_user = os.environ.get("ARES_TEACHER_USER", "").strip().lower()
            teacher_password = os.environ.get("ARES_TEACHER_PASSWORD", "")
            if teacher_user and teacher_password and teacher_user != admin_user and not c.execute(
                "SELECT id FROM users WHERE username=?", (teacher_user,)
            ).fetchone():
                c.execute(
                    "INSERT INTO users(username,password,full_name,role) VALUES(?,?,?,?)",
                    (teacher_user, generate_password_hash(teacher_password), "Profesor ARES EDU", "teacher")
                )
        else:
            if not c.execute("SELECT id FROM users WHERE username='admin'").fetchone():
                c.execute("INSERT INTO users(username,password,full_name,role) VALUES(?,?,?,?)",
                          ("admin", generate_password_hash("admin123"), "Dirección ARES EDU (demo)", "admin"))
            if not c.execute("SELECT id FROM users WHERE username='profe'").fetchone():
                c.execute("INSERT INTO users(username,password,full_name,role) VALUES(?,?,?,?)",
                          ("profe", generate_password_hash("profe123"), "Profesor de demostración", "teacher"))
            if not c.execute("SELECT id FROM users WHERE username='alumno'").fetchone():
                sid = c.execute("INSERT INTO users(username,password,full_name,role,course) VALUES(?,?,?,?,?)",
                                ("alumno", generate_password_hash("alumno123"), "Alumno de demostración", "student", "1º ESO A")).lastrowid
                c.execute("INSERT INTO grades(student_id,subject,term,category,grade,weight) VALUES(?,?,?,?,?,?)",
                          (sid, "Matemáticas", "1ª evaluación", "Examen", 8, 1))
                c.execute("INSERT INTO grades(student_id,subject,term,category,grade,weight) VALUES(?,?,?,?,?,?)",
                          (sid, "Matemáticas", "1ª evaluación", "Trabajo", 9, 1))

init_db()


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("uid"):
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapper


def roles(*allowed):
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapper(*a, **kw):
            if session.get("role") not in allowed:
                flash("No tienes permiso para acceder a esa sección.", "error")
                return redirect(url_for("dashboard"))
            return fn(*a, **kw)
        return wrapper
    return deco


def current_user():
    with db() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (session.get("uid"),)).fetchone()


@app.context_processor
def inject():
    return {"me": current_user() if session.get("uid") else None, "demo_mode": not PRODUCTION}


@app.route("/health")
def health():
    return {"status": "ok", "app": "ARES EDU"}, 200


@app.route("/")
def index():
    return redirect(url_for("dashboard") if session.get("uid") else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        with db() as c:
            user = c.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["uid"] = user["id"]
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))
        flash("Usuario o contraseña incorrectos.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    with db() as c:
        if u["role"] in ("admin", "teacher"):
            students = c.execute("SELECT * FROM users WHERE role='student' AND active=1 ORDER BY course,full_name").fetchall()
            grades_count = c.execute("SELECT COUNT(*) n FROM grades").fetchone()["n"]
            return render_template("dashboard.html", students=students, grades_count=grades_count)
        grades = c.execute("SELECT * FROM grades WHERE student_id=? ORDER BY subject,term,id", (u["id"],)).fetchall()
        averages = calculate_averages(grades)
        return render_template("student.html", grades=grades, averages=averages)


def calculate_averages(grades):
    groups = {}
    for g in grades:
        key = (g["subject"], g["term"])
        groups.setdefault(key, []).append(g)
    out = []
    for (subject, term), items in sorted(groups.items()):
        total = sum(x["weight"] for x in items)
        avg = sum(x["grade"] * x["weight"] for x in items) / total if total else 0
        out.append({"subject": subject, "term": term, "average": round(avg, 2)})
    return out


@app.route("/students/add", methods=["POST"])
@roles("admin")
def add_student():
    name = request.form.get("full_name", "").strip()
    course = request.form.get("course", "").strip()
    username = request.form.get("username", "").strip().lower()
    password = request.form.get("password", "").strip() or secrets.token_urlsafe(10)
    if not name or not course or not username:
        flash("Completa nombre, usuario y curso.", "error")
    else:
        try:
            with db() as c:
                c.execute("INSERT INTO users(username,password,full_name,role,course) VALUES(?,?,?,?,?)",
                          (username, generate_password_hash(password), name, "student", course))
            flash(f"Alumno creado: {name}. Usuario: {username} · Contraseña inicial: {password}", "success")
        except Exception as e:
            if is_integrity_error(e):
                flash("Ese nombre de usuario ya existe.", "error")
            else:
                raise
    return redirect(url_for("dashboard"))


@app.route("/students/import", methods=["POST"])
@roles("admin")
def import_students():
    f = request.files.get("file")
    default_course = request.form.get("course", "").strip()
    if not f or not f.filename:
        flash("Selecciona un archivo CSV o Excel.", "error")
        return redirect(url_for("dashboard"))
    try:
        data = f.read()
        if f.filename.lower().endswith(".csv"):
            decoded = data.decode("utf-8-sig")
            try:
                dialect = csv.Sniffer().sniff(decoded[:2048], delimiters=",;")
            except csv.Error:
                dialect = csv.excel
            rows = list(csv.DictReader(io.StringIO(decoded), dialect=dialect))
        elif f.filename.lower().endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            vals = list(wb.active.iter_rows(values_only=True))
            headers = [str(x or "").strip().lower() for x in vals[0]] if vals else []
            rows = [dict(zip(headers, row)) for row in vals[1:]] if vals else []
        else:
            raise ValueError("Formato no válido. Usa CSV o XLSX.")
        added = 0
        skipped = 0
        credentials = []
        with db() as c:
            for row in rows:
                norm = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k is not None}
                name = norm.get("nombre") or norm.get("alumno") or norm.get("nombre completo") or ""
                surname = norm.get("apellidos", "")
                course = norm.get("curso") or default_course
                username = (norm.get("usuario") or norm.get("username") or "").lower()
                if not username:
                    base = "".join(ch.lower() for ch in (name + "." + surname) if ch.isalnum() or ch == ".").strip(".")
                    username = base or f"alumno{secrets.randbelow(9000)+1000}"
                    candidate = username
                    n = 2
                    while c.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
                        username = f"{candidate}{n}"
                        n += 1
                password = norm.get("contraseña") or norm.get("contrasena") or secrets.token_urlsafe(10)
                if not name or not course:
                    skipped += 1
                    continue
                full = (name + " " + surname).strip()
                try:
                    c.execute("INSERT INTO users(username,password,full_name,role,course) VALUES(?,?,?,?,?)",
                              (username, generate_password_hash(password), full, "student", course))
                    added += 1
                    credentials.append((full, username, password, course))
                except Exception as e:
                    if is_integrity_error(e):
                        skipped += 1
                    else:
                        raise
        if not credentials:
            flash(f"No se añadieron alumnos. Filas omitidas: {skipped}. Revisa nombre y curso.", "error")
            return redirect(url_for("dashboard"))
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Nombre", "Usuario", "Contraseña inicial", "Curso"])
        writer.writerows(credentials)
        response = send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                             as_attachment=True, download_name="credenciales_ares_edu.csv")
        response.headers["X-Import-Result"] = f"{added} añadidos; {skipped} omitidos"
        return response
    except Exception as e:
        flash(f"No se pudo importar el archivo: {e}", "error")
        return redirect(url_for("dashboard"))


@app.route("/grades", methods=["GET", "POST"])
@roles("admin", "teacher")
def grades():
    with db() as c:
        students = c.execute("SELECT * FROM users WHERE role='student' AND active=1 ORDER BY course,full_name").fetchall()
        if request.method == "POST":
            try:
                student_id = int(request.form["student_id"])
                grade = float(request.form["grade"])
                weight = float(request.form.get("weight", 1))
                subject = request.form["subject"].strip()
                if not 0 <= grade <= 10 or weight <= 0 or not subject:
                    raise ValueError()
                student = c.execute("SELECT id FROM users WHERE id=? AND role='student'", (student_id,)).fetchone()
                if not student:
                    raise ValueError()
                c.execute("INSERT INTO grades(student_id,subject,term,category,grade,weight,note) VALUES(?,?,?,?,?,?,?)",
                          (student_id, subject, request.form["term"], request.form["category"], grade, weight, request.form.get("note", "").strip()))
                flash("Calificación guardada. La media se ha actualizado.", "success")
            except Exception:
                flash("Revisa los datos: la nota debe estar entre 0 y 10 y el peso debe ser mayor que 0.", "error")
            return redirect(url_for("grades"))
        recent = c.execute("""SELECT g.*,u.full_name,u.course FROM grades g JOIN users u ON u.id=g.student_id
                              ORDER BY g.id DESC LIMIT 40""").fetchall()
    return render_template("grades.html", students=students, recent=recent)


@app.route("/students")
@roles("admin", "teacher")
def students():
    with db() as c:
        data = c.execute("SELECT * FROM users WHERE role='student' ORDER BY course,full_name").fetchall()
    return render_template("students.html", students=data)


@app.route("/student/<int:sid>/report")
@roles("admin", "teacher")
def report(sid):
    with db() as c:
        student = c.execute("SELECT * FROM users WHERE id=? AND role='student'", (sid,)).fetchone()
        if not student:
            return redirect(url_for("students"))
        gs = c.execute("SELECT * FROM grades WHERE student_id=? ORDER BY subject,term,id", (sid,)).fetchall()
    return render_template("report.html", student=student, grades=gs, averages=calculate_averages(gs))


@app.route("/template.csv")
@roles("admin")
def template_csv():
    content = "nombre,apellidos,curso,usuario,contraseña\nAlumno,Ejemplo,1º ESO A,alumno.ejemplo,\n"
    return send_file(io.BytesIO(content.encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name="plantilla_alumnos.csv")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)