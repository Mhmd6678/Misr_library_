from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import login_required

from .. import db
from ..models import Loan, Reservation
from ..services import CirculationError, check_member_can_borrow, checkout, find_copy, find_member, renew, return_copy
from ..utils import log, max_loans_for

bp = Blueprint("circulation", __name__, url_prefix="/circulation")


# ---------- الإعارة: امسح الكارنيه ثم امسح الكتب ----------
@bp.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout_view():
    member = None
    if request.method == "POST" and request.form.get("step") == "member":
        member = find_member(request.form.get("member"))
        if not member:
            flash("لم يتم العثور على عضو بهذا الباركود أو رقم القيد.", "error")
            session.pop("co_member", None)
        else:
            session["co_member"] = member.id
        return redirect(url_for("circulation.checkout_view"))

    if request.method == "POST" and request.form.get("step") == "copy":
        from ..models import Member
        member = db.session.get(Member, session.get("co_member") or 0)
        if not member:
            flash("امسح كارنيه العضو أولًا.", "error")
            return redirect(url_for("circulation.checkout_view"))
        copy = find_copy(request.form.get("copy"))
        if not copy:
            flash("لا توجد نسخة بهذا الباركود.", "error")
        else:
            try:
                loan = checkout(member, copy)
                db.session.commit()
                flash(f"تمت إعارة «{copy.book.title}» حتى {loan.due_on.strftime('%Y/%m/%d')}.", "success")
            except CirculationError as e:
                db.session.rollback()
                flash(str(e), "error")
        return redirect(url_for("circulation.checkout_view"))

    if request.args.get("clear"):
        session.pop("co_member", None)
        return redirect(url_for("circulation.checkout_view"))

    from ..models import Member
    member = db.session.get(Member, session.get("co_member") or 0) if session.get("co_member") else None
    if request.args.get("member"):
        member = find_member(request.args["member"])
        if member:
            session["co_member"] = member.id
    problem = None
    if member:
        try:
            check_member_can_borrow(member)
        except CirculationError as e:
            problem = str(e)
    return render_template("circulation/checkout.html", member=member, problem=problem,
                           limit=max_loans_for(member) if member else 0)


# ---------- الإرجاع: امسح باركود النسخة فقط ----------
@bp.route("/return", methods=["GET", "POST"])
@login_required
def return_view():
    if request.method == "POST":
        copy = find_copy(request.form.get("copy"))
        if not copy:
            flash("لا توجد نسخة بهذا الباركود.", "error")
        else:
            try:
                loan, hold = return_copy(copy)
                db.session.commit()
                session.setdefault("returned_today", [])
                session["returned_today"] = ([loan.id] + session["returned_today"])[:30]
                msg = f"تم إرجاع «{copy.book.title}» من {loan.member.name}."
                if loan.fine_amount:
                    msg += f" غرامة تأخير {loan.fine_amount:g} ج.م عن {loan.days_late} يوم."
                flash(msg, "warning" if loan.fine_amount else "success")
                if hold:
                    flash(f"هذا الكتاب محجوز لـ {hold.member.name} ({hold.member.code}). ضع النسخة على رف الحجوزات.", "info")
            except CirculationError as e:
                db.session.rollback()
                flash(str(e), "error")
        return redirect(url_for("circulation.return_view"))
    ids = session.get("returned_today", [])
    recent = [l for l in (db.session.get(Loan, i) for i in ids) if l]
    return render_template("circulation/return.html", recent=recent)


@bp.route("/loans")
@login_required
def loans():
    status = request.args.get("status", "active")
    q = request.args.get("q", "").strip()
    from ..models import Book, Copy, Member
    query = Loan.query.join(Copy).join(Book).join(Member)
    if status == "active":
        query = query.filter(Loan.returned_on.is_(None))
    elif status == "overdue":
        query = query.filter(Loan.returned_on.is_(None), Loan.due_on < date.today())
    elif status == "returned":
        query = query.filter(Loan.returned_on.isnot(None))
    elif status == "fines":
        query = query.filter(Loan.fine_paid.is_(False), Loan.returned_on.isnot(None), Loan.fine_amount > 0)
    if q:
        like = f"%{q}%"
        query = query.filter(Book.title.ilike(like) | Member.name.ilike(like) | Member.code.ilike(like)
                             | (Copy.barcode == q.upper()) | (Member.barcode == q.upper()))
    order = Loan.due_on if status in ("active", "overdue") else Loan.id.desc()
    page = query.order_by(order).paginate(per_page=20, error_out=False)
    return render_template("circulation/loans.html", page=page, status=status, q=q)


@bp.route("/loans/<int:loan_id>/renew", methods=["POST"])
@login_required
def renew_loan(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    try:
        renew(loan)
        db.session.commit()
        flash(f"تم التجديد حتى {loan.due_on.strftime('%Y/%m/%d')}.", "success")
    except CirculationError as e:
        flash(str(e), "error")
    return redirect(request.referrer or url_for("circulation.loans"))


@bp.route("/loans/<int:loan_id>/return", methods=["POST"])
@login_required
def return_loan(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    try:
        _, hold = return_copy(loan.copy)
        db.session.commit()
        flash(f"تم إرجاع «{loan.copy.book.title}»." + (f" غرامة {loan.fine_amount:g} ج.م." if loan.fine_amount else ""),
              "warning" if loan.fine_amount else "success")
        if hold:
            flash(f"الكتاب محجوز لـ {hold.member.name}.", "info")
    except CirculationError as e:
        flash(str(e), "error")
    return redirect(request.referrer or url_for("circulation.loans"))


@bp.route("/loans/<int:loan_id>/pay", methods=["POST"])
@login_required
def pay_fine(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    if loan.returned_on and loan.fine_amount and not loan.fine_paid:
        loan.fine_paid = True
        log("تحصيل غرامة", f"{loan.member.name}: {loan.fine_amount:g} ج.م")
        db.session.commit()
        flash(f"تم تحصيل غرامة {loan.fine_amount:g} ج.م.", "success")
    return redirect(request.referrer or url_for("circulation.loans", status="fines"))


@bp.route("/loans/<int:loan_id>/waive", methods=["POST"])
@login_required
def waive_fine(loan_id):
    loan = db.get_or_404(Loan, loan_id)
    if loan.returned_on and not loan.fine_paid:
        log("إعفاء من غرامة", f"{loan.member.name}: {loan.fine_amount:g} ج.م")
        loan.fine_amount = 0
        loan.fine_paid = True
        db.session.commit()
        flash("تم الإعفاء من الغرامة.", "success")
    return redirect(request.referrer or url_for("circulation.loans", status="fines"))


@bp.route("/reservations")
@login_required
def reservations():
    status = request.args.get("status", "open")
    query = Reservation.query
    if status == "open":
        query = query.filter(Reservation.status.in_(["waiting", "ready"]))
    page = query.order_by(Reservation.status.desc(), Reservation.created_at).paginate(per_page=20, error_out=False)
    return render_template("circulation/reservations.html", page=page, status=status)


@bp.route("/reservations/<int:res_id>/cancel", methods=["POST"])
@login_required
def cancel_reservation(res_id):
    r = db.get_or_404(Reservation, res_id)
    if r.status in ("waiting", "ready"):
        r.status = "cancelled"
        log("إلغاء حجز", f"{r.book.title} لـ {r.member.name}")
        # إن وُجدت نسخة متاحة غير مخصصة، ينتقل الدور للتالي في الانتظار
        nxt = sorted([x for x in r.book.reservations if x.status == "waiting"], key=lambda x: x.created_at)
        if nxt and r.book.available_copies > len([x for x in r.book.reservations if x.status == "ready"]):
            nxt[0].status = "ready"
        db.session.commit()
        flash("تم إلغاء الحجز.", "success")
    return redirect(request.referrer or url_for("circulation.reservations"))
