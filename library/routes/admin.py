from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from .. import db
from ..models import ROLES, ActivityLog, Category, User
from ..utils import SETTING_LABELS, admin_required, get_setting, log, set_setting

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/users", methods=["GET", "POST"])
@admin_required
def users():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        pw = request.form.get("password", "")
        role = request.form.get("role") if request.form.get("role") in ROLES else "librarian"
        if not username or len(pw) < 6:
            flash("اسم المستخدم مطلوب وكلمة المرور 6 أحرف على الأقل.", "error")
        elif User.query.filter_by(username=username).first():
            flash("اسم المستخدم مستخدم بالفعل.", "error")
        else:
            u = User(username=username, full_name=request.form.get("full_name", "").strip() or username, role=role)
            u.set_password(pw)
            db.session.add(u)
            log("إضافة مستخدم", f"{username} ({ROLES[role]})")
            db.session.commit()
            flash("تمت إضافة المستخدم.", "success")
        return redirect(url_for("admin.users"))
    return render_template("admin/users.html", users=User.query.order_by(User.id).all())


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@admin_required
def toggle_user(uid):
    u = db.get_or_404(User, uid)
    if u.id == current_user.id:
        flash("لا يمكنك إيقاف حسابك.", "error")
    else:
        u.active = not u.active
        log("تغيير حالة مستخدم", f"{u.username}: {'نشط' if u.active else 'موقوف'}")
        db.session.commit()
        flash("تم تحديث حالة المستخدم.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/reset", methods=["POST"])
@admin_required
def reset_password(uid):
    u = db.get_or_404(User, uid)
    pw = request.form.get("password", "")
    if len(pw) < 6:
        flash("كلمة المرور 6 أحرف على الأقل.", "error")
    else:
        u.set_password(pw)
        log("إعادة تعيين كلمة مرور", u.username)
        db.session.commit()
        flash(f"تم تعيين كلمة مرور جديدة لـ {u.username}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        for key in SETTING_LABELS:
            val = request.form.get(key, "").strip()
            if key != "library_name":
                try:
                    if float(val) < 0:
                        raise ValueError
                except ValueError:
                    flash(f"قيمة غير صحيحة في «{SETTING_LABELS[key]}».", "error")
                    return redirect(url_for("admin.settings"))
            if val:
                set_setting(key, val)
        log("تعديل الإعدادات")
        db.session.commit()
        flash("تم حفظ الإعدادات.", "success")
        return redirect(url_for("admin.settings"))
    values = {k: get_setting(k) for k in SETTING_LABELS}
    categories = Category.query.filter_by(parent_id=None).order_by(Category.name).all()
    return render_template("admin/settings.html", labels=SETTING_LABELS, values=values,
                           categories=categories)


@bp.route("/categories", methods=["POST"])
@admin_required
def add_category():
    name = request.form.get("name", "").strip()
    parent = db.session.get(Category, request.form.get("parent_id", type=int))
    if name and parent and parent.parent_id is None and not Category.query.filter_by(name=name).first():
        db.session.add(Category(name=name, parent=parent))
        log("إضافة قسم فرعي", f"{parent.name} / {name}")
        db.session.commit()
        flash("تمت إضافة القسم الفرعي.", "success")
    else:
        flash("اختر قسمًا رئيسيًا، وأدخل اسمًا فرعيًا غير مستخدم.", "error")
    return redirect(url_for("admin.settings"))


@bp.route("/categories/<int:cid>/delete", methods=["POST"])
@admin_required
def delete_category(cid):
    c = db.get_or_404(Category, cid)
    if c.parent_id is None:
        flash("الأقسام الرئيسية ثابتة ولا يمكن حذفها.", "error")
    elif c.books or c.children:
        flash("لا يمكن حذف قسم فرعي مرتبط بكتب أو أقسام أخرى.", "error")
    else:
        db.session.delete(c)
        db.session.commit()
        flash("تم حذف التصنيف.", "success")
    return redirect(url_for("admin.settings"))


@bp.route("/log")
@admin_required
def activity():
    page = ActivityLog.query.order_by(ActivityLog.id.desc()).paginate(per_page=30, error_out=False)
    return render_template("admin/log.html", page=page)
