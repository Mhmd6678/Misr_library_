"""منطق الإعارة والإرجاع والتجديد والحجز، مستقل عن الصفحات."""
from datetime import date

from flask_login import current_user

from . import db
from .models import Copy, Member, Reservation
from .utils import due_date_from, get_setting, log, max_loans_for


class CirculationError(Exception):
    pass


def find_member(code):
    code = (code or "").strip()
    if not code:
        return None
    return Member.query.filter((Member.barcode == code.upper()) | (Member.code == code)).first()


def find_copy(code):
    code = (code or "").strip().upper()
    return Copy.query.filter_by(barcode=code).first() if code else None


def check_member_can_borrow(member):
    if not member.active:
        raise CirculationError("عضوية هذا العضو موقوفة.")
    if member.is_expired:
        raise CirculationError("انتهت صلاحية عضوية هذا العضو. جدّدها أولًا من صفحة العضو.")
    if member.overdue_loans:
        raise CirculationError("على العضو كتب متأخرة. يجب إرجاعها قبل أي إعارة جديدة.")
    if member.unpaid_fines > 0:
        raise CirculationError(f"على العضو غرامات غير مسددة ({member.unpaid_fines:g} ج.م).")
    limit = max_loans_for(member)
    if len(member.active_loans) >= limit:
        raise CirculationError(f"وصل العضو للحد الأقصى للإعارة ({limit} كتب).")


def checkout(member, copy):
    from .models import Loan
    check_member_can_borrow(member)
    if copy.status != "available":
        raise CirculationError(f"هذه النسخة غير متاحة (الحالة: {copy.status_label}).")
    if any(l.copy.book_id == copy.book_id for l in member.active_loans):
        raise CirculationError("مع العضو نسخة من هذا الكتاب بالفعل.")

    # إن كان على الكتاب حجز لعضو آخر جاهز للاستلام، لا تُعار آخر نسخة لغيره
    ready = [r for r in copy.book.reservations if r.status == "ready" and r.member_id != member.id]
    if ready and copy.book.available_copies <= len(ready):
        raise CirculationError(f"هذه النسخة محجوزة لـ {ready[0].member.name}.")

    loan = Loan(copy=copy, member=member, issued_on=date.today(), due_on=due_date_from(),
                issued_by_id=current_user.id)
    copy.status = "loaned"
    db.session.add(loan)

    mine = next((r for r in copy.book.reservations if r.member_id == member.id and r.status in ("waiting", "ready")), None)
    if mine:
        mine.status = "fulfilled"

    log("إعارة", f"{copy.book.title} [{copy.barcode}] إلى {member.name} [{member.code}]")
    return loan


def return_copy(copy):
    loan = copy.current_loan
    if not loan:
        raise CirculationError("هذه النسخة غير معارة حاليًا.")
    loan.returned_on = date.today()
    loan.fine_amount = loan.days_late * float(get_setting("fine_per_day"))
    loan.fine_paid = loan.fine_amount == 0
    loan.returned_by_id = current_user.id
    copy.status = "available"

    # أول حجز في الانتظار يصبح جاهزًا للاستلام
    waiting = sorted([r for r in copy.book.reservations if r.status == "waiting"], key=lambda r: r.created_at)
    hold = None
    if waiting:
        hold = waiting[0]
        hold.status = "ready"

    log("إرجاع", f"{copy.book.title} [{copy.barcode}] من {loan.member.name}"
        + (f" — غرامة {loan.fine_amount:g} ج.م" if loan.fine_amount else ""))
    return loan, hold


def renew(loan):
    if loan.returned_on:
        raise CirculationError("هذه الإعارة مُرجعة بالفعل.")
    if loan.is_overdue:
        raise CirculationError("لا يمكن تجديد إعارة متأخرة. سجّل الإرجاع أولًا.")
    if loan.renewals >= int(get_setting("max_renewals")):
        raise CirculationError("وصلت الإعارة للحد الأقصى من مرات التجديد.")
    if any(r.status == "waiting" for r in loan.copy.book.reservations):
        raise CirculationError("لا يمكن التجديد لوجود حجز على هذا الكتاب.")
    loan.due_on = due_date_from(loan.due_on)
    loan.renewals += 1
    log("تجديد", f"{loan.copy.book.title} لـ {loan.member.name} حتى {loan.due_on}")


def reserve(member, book):
    if book.available_copies > 0:
        raise CirculationError("يوجد نسخ متاحة من هذا الكتاب، يمكن إعارته مباشرة.")
    if any(r.member_id == member.id and r.status in ("waiting", "ready") for r in book.reservations):
        raise CirculationError("لدى العضو حجز قائم على هذا الكتاب.")
    if any(l.copy.book_id == book.id for l in member.active_loans):
        raise CirculationError("مع العضو نسخة من هذا الكتاب بالفعل.")
    r = Reservation(book=book, member=member)
    db.session.add(r)
    log("حجز", f"{book.title} لـ {member.name}")
    return r
