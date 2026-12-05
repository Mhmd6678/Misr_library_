from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import or_

from .. import db
from ..models import MEMBER_TYPES, Loan, Member
from ..utils import admin_required, log, member_barcode

bp = Blueprint("members", __name__, url_prefix="/members")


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
        if err:
            flash(err, "error")
        else:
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
        if err:
            flash(err, "error")
            db.session.rollback()
            m = db.session.get(Member, member_id)
        else:
            log("تعديل عضو", m.name)
            db.session.commit()
            flash("تم حفظ التعديلات.", "success")
            return redirect(url_for("members.detail", member_id=m.id))
    return render_template("members/form.html", m=m)


@bp.route("/<int:member_id>")
@login_required
def detail(member_id):
    m = db.get_or_404(Member, member_id)
    return render_template("members/detail.html", m=m)


@bp.route("/<int:member_id>/delete", methods=["POST"])
@admin_required
def delete(member_id):
    m = db.get_or_404(Member, member_id)
    if m.active_loans:
        flash("لا يمكن حذف عضو معه كتب لم تُرجع.", "error")
        return redirect(url_for("members.detail", member_id=m.id))
    Loan.query.filter_by(member_id=m.id).delete()
    log("حذف عضو", f"{m.name} [{m.code}]")
    db.session.delete(m)
    db.session.commit()
    flash("تم حذف العضو.", "success")
    return redirect(url_for("members.index"))


@bp.route("/<int:member_id>/card")
@login_required
def card(member_id):
    return render_template("members/card.html", members=[db.get_or_404(Member, member_id)])


@bp.route("/cards")
@login_required
def cards():
    ids = [int(x) for x in request.args.get("ids", "").split(",") if x.isdigit()]
    query = Member.query.filter(Member.active.is_(True))
    if ids:
        query = query.filter(Member.id.in_(ids))
    return render_template("members/card.html", members=query.order_by(Member.name).all())
