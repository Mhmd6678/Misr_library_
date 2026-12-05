from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .. import db
from ..models import User
from ..utils import log

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.check_password(request.form.get("password", "")):
            if not user.active:
                flash("هذا الحساب موقوف. تواصل مع مدير النظام.", "error")
            else:
                login_user(user, remember=bool(request.form.get("remember")))
                log("تسجيل دخول", user.username)
                db.session.commit()
                nxt = request.args.get("next")
                if not nxt or urlparse(nxt).netloc or not nxt.startswith("/"):
                    nxt = url_for("main.dashboard")
                return redirect(nxt)
        else:
            flash("اسم المستخدم أو كلمة المرور غير صحيحة.", "error")
    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("تم تسجيل الخروج.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        if not current_user.check_password(request.form.get("current", "")):
            flash("كلمة المرور الحالية غير صحيحة.", "error")
        elif len(request.form.get("new", "")) < 6:
            flash("كلمة المرور الجديدة يجب ألا تقل عن 6 أحرف.", "error")
        elif request.form.get("new") != request.form.get("confirm"):
            flash("تأكيد كلمة المرور غير مطابق.", "error")
        else:
            current_user.set_password(request.form["new"])
            log("تغيير كلمة المرور", current_user.username)
            db.session.commit()
            flash("تم تغيير كلمة المرور.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
