from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import Float, cast, func, or_

from .. import db
from ..models import COPY_STATUS, Book, Category, Copy, Loan
from ..dewey import DEWEY_CLASSES, dewey_class_code
from ..services import CirculationError, find_member, reserve
from ..utils import admin_required, copy_barcode, log

bp = Blueprint("books", __name__, url_prefix="/books")


def _int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


@bp.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    cat = _int(request.args.get("cat"))
    dewey = request.args.get("dewey", "").strip()
    avail = request.args.get("avail", "")
    query = Book.query
    if q:
        like = f"%{q}%"
        query = query.outerjoin(Copy).filter(or_(Book.title.ilike(like), Book.author.ilike(like), Book.isbn.ilike(like),
                                                 Book.call_number.ilike(like), Book.publisher.ilike(like),
                                                 Book.dewey_number.ilike(like),
                                                 Copy.barcode == q.upper())).distinct()
    if cat:
        category = db.session.get(Category, cat)
        category_ids = [cat] + [child.id for child in category.children] if category else [cat]
        query = query.filter(Book.category_id.in_(category_ids))
    valid_dewey = {code for code, _ in DEWEY_CLASSES}
    if dewey in valid_dewey:
        query = query.filter(func.substr(Book.dewey_number, 1, 1) == dewey[0])
    if avail == "yes":
        query = query.filter(Book.copies.any(Copy.status == "available"))
    elif avail == "no":
        query = query.filter(~Book.copies.any(Copy.status == "available"))
    page = query.order_by(Book.dewey_number.is_(None), cast(Book.dewey_number, Float), Book.title).paginate(per_page=15, error_out=False)
    return render_template("books/index.html", page=page, q=q, cat=cat, dewey=dewey, avail=avail,
                           dewey_classes=DEWEY_CLASSES,
                           categories=Category.query.filter_by(parent_id=None).order_by(Category.name).all())


def _fill(book, f):
    book.title = f.get("title", "").strip()
    book.author = f.get("author", "").strip()
    book.publisher = f.get("publisher", "").strip() or None
    book.isbn = f.get("isbn", "").strip().replace("-", "") or None
    book.year = _int(f.get("year"))
    book.edition = f.get("edition", "").strip() or None
    book.language = f.get("language", "").strip() or None
    book.pages = _int(f.get("pages"))
    book.dewey_number = f.get("dewey_number", "").strip() or None
    book.call_number = f.get("call_number", "").strip() or None
    book.description = f.get("description", "").strip() or None
    book.category_id = _int(f.get("category_id"))


def _add_copies(book, n):
    for _ in range(n):
        c = Copy(book=book)
        db.session.add(c)
        db.session.flush()
        c.barcode = copy_barcode(c.id)


def _dewey_error(book, form, required=False):
    number = book.dewey_number
    if not number:
        return "رقم ديوي مطلوب للكتاب الجديد." if required else None
    parts = number.split(".")
    if (len(parts) > 2 or not parts[0].isdigit() or len(parts[0]) > 3
            or (len(parts) == 2 and (not parts[1] or not parts[1].isdigit()))):
        return "رقم ديوي يجب أن يكون أرقامًا من 000 إلى 999، ويمكن إضافة فاصلة عشرية مثل 657.42."
    selected_class = form.get("dewey_class", "")
    if selected_class and selected_class != dewey_class_code(number):
        return "الفئة الرئيسية لا تطابق بداية رقم ديوي."
    return None


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    book = Book()
    if request.method == "POST":
        _fill(book, request.form)
        error = _dewey_error(book, request.form, required=True) or ("العنوان واسم المؤلف مطلوبان." if not book.title or not book.author else None)
        if error:
            flash(error, "error")
        else:
            n = max(1, min(200, _int(request.form.get("copies"), 1)))
            db.session.add(book)
            db.session.flush()
            _add_copies(book, n)
            log("إضافة كتاب", f"{book.title} ({n} نسخة)")
            db.session.commit()
            flash(f"تمت إضافة «{book.title}» مع {n} نسخة. يمكنك طباعة ملصقات الباركود الآن.", "success")
            return redirect(url_for("books.detail", book_id=book.id))
    return render_template("books/form.html", book=book, dewey_classes=DEWEY_CLASSES, categories=Category.query.filter_by(parent_id=None).order_by(Category.name).all())


@bp.route("/<int:book_id>/edit", methods=["GET", "POST"])
@login_required
def edit(book_id):
    book = db.get_or_404(Book, book_id)
    if request.method == "POST":
        _fill(book, request.form)
        error = _dewey_error(book, request.form) or ("العنوان واسم المؤلف مطلوبان." if not book.title or not book.author else None)
        if error:
            flash(error, "error")
        else:
            log("تعديل كتاب", book.title)
            db.session.commit()
            flash("تم حفظ التعديلات.", "success")
            return redirect(url_for("books.detail", book_id=book.id))
    return render_template("books/form.html", book=book, dewey_classes=DEWEY_CLASSES, categories=Category.query.filter_by(parent_id=None).order_by(Category.name).all())


@bp.route("/<int:book_id>/delete", methods=["POST"])
@admin_required
def delete(book_id):
    book = db.get_or_404(Book, book_id)
    if any(c.status == "loaned" for c in book.copies):
        flash("لا يمكن حذف كتاب له نسخ معارة حاليًا.", "error")
        return redirect(url_for("books.detail", book_id=book.id))
    Loan.query.filter(Loan.copy_id.in_([c.id for c in book.copies])).delete(synchronize_session=False)
    log("حذف كتاب", book.title)
    db.session.delete(book)
    db.session.commit()
    flash("تم حذف الكتاب وكل نسخه.", "success")
    return redirect(url_for("books.index"))


@bp.route("/<int:book_id>")
@login_required
def detail(book_id):
    book = db.get_or_404(Book, book_id)
    history = (Loan.query.join(Copy).filter(Copy.book_id == book.id)
               .order_by(Loan.id.desc()).limit(25).all())
    return render_template("books/detail.html", book=book, history=history, hl=request.args.get("hl"))


@bp.route("/<int:book_id>/copies", methods=["POST"])
@login_required
def add_copies(book_id):
    book = db.get_or_404(Book, book_id)
    n = max(1, min(200, _int(request.form.get("count"), 1)))
    _add_copies(book, n)
    log("إضافة نسخ", f"{book.title}: {n}")
    db.session.commit()
    flash(f"تمت إضافة {n} نسخة جديدة.", "success")
    return redirect(url_for("books.detail", book_id=book.id))


@bp.route("/copies/<int:copy_id>/status", methods=["POST"])
@login_required
def copy_status(copy_id):
    copy = db.get_or_404(Copy, copy_id)
    status = request.form.get("status")
    if status not in COPY_STATUS or status == "loaned":
        abort(400)
    if copy.status == "loaned":
        flash("النسخة معارة. سجّل إرجاعها أولًا.", "error")
    else:
        copy.status = status
        copy.note = request.form.get("note", "").strip() or copy.note
        log("تغيير حالة نسخة", f"{copy.barcode} ← {COPY_STATUS[status]}")
        db.session.commit()
        flash(f"حالة النسخة {copy.barcode} الآن: {copy.status_label}.", "success")
    return redirect(url_for("books.detail", book_id=copy.book_id))


@bp.route("/copies/<int:copy_id>/delete", methods=["POST"])
@admin_required
def delete_copy(copy_id):
    copy = db.get_or_404(Copy, copy_id)
    if copy.status == "loaned":
        flash("لا يمكن حذف نسخة معارة.", "error")
    else:
        Loan.query.filter_by(copy_id=copy.id).delete()
        log("حذف نسخة", copy.barcode)
        db.session.delete(copy)
        db.session.commit()
        flash("تم حذف النسخة.", "success")
    return redirect(url_for("books.detail", book_id=copy.book_id))


@bp.route("/<int:book_id>/reserve", methods=["POST"])
@login_required
def make_reservation(book_id):
    book = db.get_or_404(Book, book_id)
    member = find_member(request.form.get("member"))
    if not member:
        flash("لم يتم العثور على العضو. امسح الكارنيه أو اكتب رقم القيد.", "error")
    else:
        try:
            reserve(member, book)
            db.session.commit()
            flash(f"تم حجز الكتاب لـ {member.name}. سيظهر جاهزًا للاستلام عند إرجاع أول نسخة.", "success")
        except CirculationError as e:
            flash(str(e), "error")
    return redirect(url_for("books.detail", book_id=book.id))


@bp.route("/labels")
@login_required
def labels():
    """صفحة طباعة ملصقات الباركود للنسخ."""
    book_id = _int(request.args.get("book_id"))
    ids = [i for i in (_int(x) for x in request.args.get("ids", "").split(",")) if i]
    query = Copy.query.join(Book)
    if book_id:
        query = query.filter(Copy.book_id == book_id)
    elif ids:
        query = query.filter(Copy.book_id.in_(ids))
    else:
        query = query.filter(Copy.status != "lost")
    copies = query.order_by(Book.title, Copy.id).all()
    return render_template("books/labels.html", copies=copies)
