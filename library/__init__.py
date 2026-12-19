"""نظام إدارة مكتبة معهد مصر العالي."""
import os
import re
import secrets

import click
from flask import Flask, abort, request, session
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "سجّل الدخول أولًا للوصول إلى هذه الصفحة."
login_manager.login_message_category = "warning"


def create_app(test_config=None):
    configured_instance_path = os.environ.get("LIBRARY_INSTANCE_PATH")
    app_kwargs = {"instance_relative_config": True}
    if configured_instance_path:
        app_kwargs["instance_path"] = os.path.abspath(configured_instance_path)
    app = Flask(__name__, **app_kwargs)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or _load_or_create_secret(app.instance_path),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL")
        or "sqlite:///" + os.path.join(app.instance_path, "library.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        PER_PAGE=15,
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    login_manager.init_app(app)

    from . import models  # noqa: F401  (يسجل الجداول)
    from .routes import admin, api, attendance, auth, books, circulation, main, members, reports

    for bp in (auth.bp, main.bp, books.bp, members.bp, circulation.bp, attendance.bp, reports.bp, admin.bp, api.bp):
        app.register_blueprint(bp)

    from .utils import register_template_helpers
    register_template_helpers(app)

    # ---- حماية النماذج من CSRF ----
    @app.before_request
    def csrf_protect():
        if request.method == "POST" and not app.config.get("TESTING_NO_CSRF"):
            token = session.get("_csrf")
            sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
            if not token or not sent or not secrets.compare_digest(token, sent):
                abort(400, "انتهت صلاحية النموذج. أعد تحميل الصفحة وحاول مرة أخرى.")

    @app.context_processor
    def inject_csrf():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_urlsafe(32)
        return {"csrf_token": session["_csrf"]}

    from flask import render_template

    errors = {400: ("طلب غير صالح", None), 403: ("غير مسموح", "هذه الصفحة متاحة لمدير النظام فقط."),
              404: ("الصفحة غير موجودة", "ربما حُذف هذا العنصر أو أن الرابط غير صحيح.")}

    def _err(e):
        title, msg = errors.get(e.code, ("خطأ", None))
        return render_template("error.html", code=e.code, title=title,
                               message=msg or getattr(e, "description", "")), e.code

    for code in errors:
        app.register_error_handler(code, _err)

    with app.app_context():
        db.create_all()
        category_columns = {column["name"] for column in inspect(db.engine).get_columns("category")}
        if "parent_id" not in category_columns:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE category ADD COLUMN parent_id INTEGER REFERENCES category(id)"))
        book_columns = {column["name"] for column in inspect(db.engine).get_columns("book")}
        if "dewey_number" not in book_columns:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE book ADD COLUMN dewey_number VARCHAR(20)"))
            from .models import Book
            for book in Book.query.all():
                match = re.match(r"^\s*(\d{1,3}(?:\.\d+)?)", book.call_number or "")
                if match:
                    book.dewey_number = match.group(1)
            db.session.commit()
        member_columns = {column["name"] for column in inspect(db.engine).get_columns("member")}
        if "photo_filename" not in member_columns:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE member ADD COLUMN photo_filename VARCHAR(255)"))
        from .seed import ensure_defaults
        ensure_defaults()

    @app.cli.command("seed")
    def seed_command():
        """إضافة بيانات تجريبية (كتب وأعضاء وإعارات)."""
        from .seed import seed_demo
        seed_demo()
        click.echo("تمت إضافة البيانات التجريبية.")

    @app.cli.command("clear-demo")
    def clear_demo_command():
        """حذف كل الكتب والأعضاء والإعارات لبدء الاستخدام الفعلي (يبقى المستخدمون والإعدادات)."""
        if not click.confirm("سيتم حذف كل الكتب والأعضاء والإعارات نهائيًا. متابعة؟"):
            return
        from .seed import clear_data
        clear_data()
        click.echo("تم الحذف. النظام جاهز لإدخال بيانات المكتبة الفعلية.")

    @app.cli.command("create-admin")
    @click.argument("username")
    @click.argument("password")
    def create_admin(username, password):
        """إنشاء مدير جديد: flask create-admin اسم_المستخدم كلمة_المرور"""
        from .models import User
        if User.query.filter_by(username=username).first():
            click.echo("اسم المستخدم موجود بالفعل.")
            return
        u = User(username=username, full_name=username, role="admin")
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo("تم إنشاء المدير.")

    return app


def _load_or_create_secret(instance_path):
    path = os.path.join(instance_path, "secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    return key
