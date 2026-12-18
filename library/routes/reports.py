import csv
import io
from datetime import date, timedelta

from flask import Blueprint, Response, render_template, request
from flask_login import login_required
from sqlalchemy import func

from .. import db
from ..models import Book, Category, Copy, Loan, Member

bp = Blueprint("reports", __name__, url_prefix="/reports")


def _range():
    today = date.today()
    try:
        start = date.fromisoformat(request.args.get("from", ""))
    except ValueError:
        start = today - timedelta(days=90)
    try:
        end = date.fromisoformat(request.args.get("to", ""))
    except ValueError:
        end = today
    return start, end


@bp.route("/")
@login_required
def index():
    start, end = _range()
    in_range = (Loan.issued_on >= start) & (Loan.issued_on <= end)

    top_books = (db.session.query(Book, func.count(Loan.id).label("n"))
                 .join(Copy, Copy.book_id == Book.id).join(Loan, Loan.copy_id == Copy.id)
                 .filter(in_range).group_by(Book.id).order_by(func.count(Loan.id).desc()).limit(10).all())
    top_members = (db.session.query(Member, func.count(Loan.id).label("n"))
                   .join(Loan, Loan.member_id == Member.id).filter(in_range)
                   .group_by(Member.id).order_by(func.count(Loan.id).desc()).limit(10).all())
    by_cat = (db.session.query(Category.name, func.count(Loan.id))
              .join(Book, Book.category_id == Category.id).join(Copy, Copy.book_id == Book.id)
              .join(Loan, Loan.copy_id == Copy.id).filter(in_range)
              .group_by(Category.name).order_by(func.count(Loan.id).desc()).all())
    by_type = (db.session.query(Member.member_type, func.count(Loan.id))
               .join(Loan, Loan.member_id == Member.id).filter(in_range).group_by(Member.member_type).all())

    total_loans = Loan.query.filter(in_range).count()
    returned = Loan.query.filter(Loan.returned_on >= start, Loan.returned_on <= end)
    collected = sum(l.fine_amount or 0 for l in returned.filter(Loan.fine_paid.is_(True)).all())
    unpaid = sum(l.fine_amount or 0 for l in Loan.query.filter(Loan.fine_paid.is_(False), Loan.returned_on.isnot(None)).all())
    late_returns = sum(1 for l in returned.all() if l.days_late > 0)
    returned_n = returned.count()
    never = (Book.query.filter(~Book.copies.any(Copy.loans.any())).order_by(Book.title).limit(10).all())
    lost = Copy.query.filter(Copy.status.in_(["lost", "damaged"])).all()

    return render_template("reports/index.html", start=start, end=end, top_books=top_books,
                           top_members=top_members, by_cat=by_cat, by_type=by_type, total_loans=total_loans,
                           collected=collected, unpaid=unpaid, late_rate=(late_returns / returned_n * 100) if returned_n else 0,
                           returned_n=returned_n, never=never, lost=lost)


def _csv(name, header, rows):
    buf = io.StringIO()
    buf.write("﻿")  # ليفتح بالعربية في Excel
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={name}-{date.today()}.csv"})


@bp.route("/export/<kind>")
@login_required
def export(kind):
    if kind == "books":
        rows = [(b.id, b.title, b.author, b.publisher or "", b.isbn or "", b.year or "", b.dewey_number or "", b.shelf_mark or "",
                 b.category.name if b.category else "", b.total_copies, b.available_copies)
                for b in Book.query.order_by(Book.title)]
        return _csv("books", ["#", "العنوان", "المؤلف", "الناشر", "ISBN", "السنة", "رقم ديوي", "رمز الرف", "التخصص",
                              "عدد النسخ", "المتاح"], rows)
    if kind == "copies":
        rows = [(c.barcode, c.book.title, c.book.shelf_mark or "", c.status_label, c.acquired_on or "")
                for c in Copy.query.join(Book).order_by(Book.title, Copy.id)]
        return _csv("copies", ["الباركود", "العنوان", "رقم ديوي / الرف", "الحالة", "تاريخ الإضافة"], rows)
    if kind == "members":
        rows = [(m.code, m.barcode, m.name, m.type_label, m.department or "", m.level or "", m.phone or "",
                 m.email or "", m.expires_on or "", "نشط" if m.active else "موقوف", len(m.active_loans))
                for m in Member.query.order_by(Member.name)]
        return _csv("members", ["رقم القيد", "الباركود", "الاسم", "الصفة", "القسم", "الفرقة", "الهاتف",
                                "البريد", "انتهاء العضوية", "الحالة", "كتب معه"], rows)
    if kind in ("loans", "overdue"):
        q = Loan.query.order_by(Loan.id.desc())
        if kind == "overdue":
            q = Loan.query.filter(Loan.returned_on.is_(None), Loan.due_on < date.today()).order_by(Loan.due_on)
        rows = [(l.copy.barcode, l.copy.book.title, l.member.name, l.member.code, l.issued_on, l.due_on,
                 l.returned_on or "", l.days_late, l.fine_due, "نعم" if l.fine_paid else "لا") for l in q]
        return _csv(kind, ["باركود النسخة", "العنوان", "العضو", "رقم القيد", "تاريخ الإعارة", "الاستحقاق",
                           "تاريخ الإرجاع", "أيام التأخير", "الغرامة", "مسددة"], rows)
    return Response("نوع غير معروف", status=404)
