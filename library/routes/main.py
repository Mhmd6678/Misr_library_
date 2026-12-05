from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import func

from .. import db
from ..models import ActivityLog, Book, Category, Copy, Loan, Member, Reservation
from ..services import find_copy, find_member
from ..utils import AR_MONTHS

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def dashboard():
    today = date.today()
    active = Loan.query.filter(Loan.returned_on.is_(None))
    overdue = active.filter(Loan.due_on < today).order_by(Loan.due_on).all()
    due_soon = active.filter(Loan.due_on >= today, Loan.due_on <= today + timedelta(days=2)).order_by(Loan.due_on).all()
    stats = {
        "books": Book.query.count(),
        "copies": Copy.query.filter(Copy.status != "lost").count(),
        "available": Copy.query.filter_by(status="available").count(),
        "members": Member.query.filter_by(active=True).count(),
        "active": active.count(),
        "overdue": len(overdue),
        "fines": sum(l.fine_due for l in overdue),
        "today_out": Loan.query.filter(Loan.issued_on == today).count(),
        "today_in": Loan.query.filter(Loan.returned_on == today).count(),
        "holds": Reservation.query.filter(Reservation.status.in_(["waiting", "ready"])).count(),
    }

    # الإعارات خلال آخر 6 أشهر
    months = []
    y, m = today.year, today.month
    for _ in range(6):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    monthly = []
    for y, m in months:
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1)
        monthly.append({"label": AR_MONTHS[m - 1],
                        "value": Loan.query.filter(Loan.issued_on >= start, Loan.issued_on < end).count()})

    by_cat = (db.session.query(Category.name, func.count(Loan.id))
              .join(Book, Book.category_id == Category.id).join(Copy, Copy.book_id == Book.id)
              .join(Loan, Loan.copy_id == Copy.id).group_by(Category.name)
              .order_by(func.count(Loan.id).desc()).limit(6).all())

    recent = ActivityLog.query.order_by(ActivityLog.id.desc()).limit(8).all()
    return render_template("dashboard.html", stats=stats, overdue=overdue[:6], due_soon=due_soon[:6],
                           monthly=monthly, by_cat=by_cat, recent=recent)


@bp.route("/scan")
@login_required
def scan():
    """بحث شامل بالباركود: يفتح صفحة النسخة أو العضو مباشرة."""
    q = request.args.get("q", "").strip()
    if not q:
        return redirect(url_for("main.dashboard"))
    copy = find_copy(q)
    if copy:
        return redirect(url_for("books.detail", book_id=copy.book_id, hl=copy.barcode))
    member = find_member(q)
    if member:
        return redirect(url_for("members.detail", member_id=member.id))
    book = Book.query.filter_by(isbn=q).first()
    if book:
        return redirect(url_for("books.detail", book_id=book.id))
    return redirect(url_for("books.index", q=q))
