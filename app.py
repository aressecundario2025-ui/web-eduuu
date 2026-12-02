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
