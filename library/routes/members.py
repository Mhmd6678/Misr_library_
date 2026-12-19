import os
import uuid
from datetime import date

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import login_required
from sqlalchemy import or_

from .. import db
from ..models import MEMBER_TYPES, AttendanceVisit, Loan, Member
from ..utils import admin_required, log, member_barcode

bp = Blueprint("members", __name__, url_prefix="/members")
MAX_PHOTO_SIZE = 5 * 1024 * 1024
PHOTO_FORMATS = {
    ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    ".webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
}


def _read_photo(upload):
    if not upload or not upload.filename:
        return None, None
    extension = os.path.splitext(upload.filename)[1].lower()
    photo_format = PHOTO_FORMATS.get(extension)
    if not photo_format:
        return None, "صيغة الصورة غير مدعومة. استخدم JPG أو PNG أو WebP."
    data = upload.stream.read(MAX_PHOTO_SIZE + 1)
    if len(data) > MAX_PHOTO_SIZE:
        return None, "حجم الصورة يتجاوز الحد المسموح (5 ميجابايت)."
    if not photo_format(data):
        return None, "محتوى الملف لا يطابق صيغة الصورة المحددة."
    return (extension, data), None


def _photo_directory():
    return current_app.config.get(
        "MEMBER_PHOTO_FOLDER",
        os.path.join(current_app.instance_path, "member_photos"),
    )


@bp.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    mtype = request.args.get("type", "")
    flt = request.args.get("f", "")
    query = Member.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Member.name.ilike(like), Member.code.ilike(like), Member.department.ilike(like),
                                 Member.phone.ilike(like), Member.barcode == q.upper()))
    if mtype in MEMBER_TYPES:
        query = query.filter(Member.member_type == mtype)
    if flt == "overdue":
        query = query.filter(Member.loans.any((Loan.returned_on.is_(None)) & (Loan.due_on < date.today())))
    elif flt == "inactive":
        query = query.filter(Member.active.is_(False))
    page = query.order_by(Member.name).paginate(per_page=15, error_out=False)
    return render_template("members/index.html", page=page, q=q, mtype=mtype, f=flt)


def _fill(m, f):
    m.name = f.get("name", "").strip()
    m.code = f.get("code", "").strip()
    m.member_type = f.get("member_type") if f.get("member_type") in MEMBER_TYPES else "student"
    m.department = f.get("department", "").strip() or None
    m.level = f.get("level", "").strip() or None
    m.phone = f.get("phone", "").strip() or None
    m.email = f.get("email", "").strip() or None
    exp = f.get("expires_on", "").strip()
    m.expires_on = date.fromisoformat(exp) if exp else None
    m.active = f.get("active") == "1"


def _validate(m):
    if not m.name or not m.code:
        return "الاسم ورقم القيد مطلوبان."
    other = Member.query.filter(Member.code == m.code, Member.id != (m.id or 0)).first()
    if other:
        return f"رقم القيد مسجّل بالفعل للعضو {other.name}."
    return None


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    m = Member(active=True, member_type="student", expires_on=date(date.today().year + 1, 6, 30))
    if request.method == "POST":
        _fill(m, request.form)
        err = _validate(m)
        photo, photo_err = _read_photo(request.files.get("photo"))
        err = err or photo_err
        if err:
            flash(err, "error")
        else:
            if photo:
                extension, data = photo
                m.photo_filename = f"{uuid.uuid4().hex}{extension}"
                os.makedirs(_photo_directory(), exist_ok=True)
                with open(os.path.join(_photo_directory(), m.photo_filename), "wb") as image_file:
                    image_file.write(data)
            db.session.add(m)
            db.session.flush()
            m.barcode = member_barcode(m.id)
            log("تسجيل عضو", f"{m.name} [{m.code}]")
            db.session.commit()
            flash(f"تم تسجيل {m.name}. يمكنك طباعة الكارنيه الآن.", "success")
            return redirect(url_for("members.detail", member_id=m.id))
    return render_template("members/form.html", m=m)


@bp.route("/<int:member_id>/edit", methods=["GET", "POST"])
@login_required
def edit(member_id):
    m = db.get_or_404(Member, member_id)
    if request.method == "POST":
        _fill(m, request.form)
        err = _validate(m)
        photo, photo_err = _read_photo(request.files.get("photo"))
        err = err or photo_err
        if err:
            flash(err, "error")
            db.session.rollback()
            m = db.session.get(Member, member_id)
        else:
            old_photo = m.photo_filename
            if photo:
                extension, data = photo
                m.photo_filename = f"{uuid.uuid4().hex}{extension}"
                os.makedirs(_photo_directory(), exist_ok=True)
                with open(os.path.join(_photo_directory(), m.photo_filename), "wb") as image_file:
                    image_file.write(data)
            elif request.form.get("remove_photo") == "1":
                m.photo_filename = None
            log("تعديل عضو", m.name)
            db.session.commit()
            if old_photo and old_photo != m.photo_filename:
                old_path = os.path.join(_photo_directory(), old_photo)
                if os.path.isfile(old_path):
                    os.remove(old_path)
            flash("تم حفظ التعديلات.", "success")
            return redirect(url_for("members.detail", member_id=m.id))
    return render_template("members/form.html", m=m)


@bp.route("/<int:member_id>")
@login_required
def detail(member_id):
    m = db.get_or_404(Member, member_id)
    attendance_days = len({visit.entered_at.date() for visit in m.attendance_visits})
    return render_template("members/detail.html", m=m, attendance_days=attendance_days,
                           attendance_visits=m.attendance_visits[:30])


@bp.route("/<int:member_id>/delete", methods=["POST"])
@admin_required
def delete(member_id):
    m = db.get_or_404(Member, member_id)
    if m.active_loans:
        flash("لا يمكن حذف عضو معه كتب لم تُرجع.", "error")
        return redirect(url_for("members.detail", member_id=m.id))
    Loan.query.filter_by(member_id=m.id).delete()
    AttendanceVisit.query.filter_by(member_id=m.id).delete()
    photo_filename = m.photo_filename
    log("حذف عضو", f"{m.name} [{m.code}]")
    db.session.delete(m)
    db.session.commit()
    if photo_filename:
        photo_path = os.path.join(_photo_directory(), photo_filename)
        if os.path.isfile(photo_path):
            os.remove(photo_path)
    flash("تم حذف العضو.", "success")
    return redirect(url_for("members.index"))


@bp.route("/<int:member_id>/card")
@login_required
def card(member_id):
    return render_template("members/card.html", members=[db.get_or_404(Member, member_id)])


@bp.route("/<int:member_id>/photo")
@login_required
def photo(member_id):
    m = db.get_or_404(Member, member_id)
    if not m.photo_filename:
        abort(404)
    return send_from_directory(_photo_directory(), m.photo_filename)


@bp.route("/cards")
@login_required
def cards():
    ids = [int(x) for x in request.args.get("ids", "").split(",") if x.isdigit()]
    query = Member.query.filter(Member.active.is_(True))
    if ids:
        query = query.filter(Member.id.in_(ids))
    return render_template("members/card.html", members=query.order_by(Member.name).all())
