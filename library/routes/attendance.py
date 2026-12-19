import csv
import io
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import db
from ..models import AttendanceVisit, Member
from ..utils import log

bp = Blueprint("attendance", __name__, url_prefix="/attendance")
CAIRO = ZoneInfo("Africa/Cairo")


def _today():
    return datetime.now(CAIRO).date()


def _selected_day():
    try:
        return date.fromisoformat(request.args.get("day", ""))
    except ValueError:
        return _today()


def _day_query(day):
    start = datetime.combine(day, time.min)
    end = start + timedelta(days=1)
    return AttendanceVisit.query.filter(AttendanceVisit.entered_at >= start,
                                        AttendanceVisit.entered_at < end)


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        code = request.form.get("student", "").strip()
        member = Member.query.filter(Member.member_type == "student",
                                     (Member.code == code) | (Member.barcode == code.upper())).first()
        if not member:
            flash("لم نعثر على طالب بهذا الرقم أو الباركود. تحقق من بيانات الطالب.", "error")
        elif not member.active:
            flash(f"عضوية الطالب {member.name} موقوفة؛ لم يُسجل الحضور.", "error")
        else:
            action = request.form.get("action", "")
            open_visit = (AttendanceVisit.query.filter_by(member_id=member.id, exited_at=None)
                          .order_by(AttendanceVisit.entered_at.desc()).first())
            now = datetime.now(CAIRO).replace(tzinfo=None)
            if action == "exit" and not open_visit:
                flash(f"لا يوجد دخول مفتوح للطالب {member.name} لتسجيل خروجه.", "warning")
            elif action == "enter" and open_visit:
                flash(f"الطالب {member.name} مسجل داخل المكتبة منذ {open_visit.entered_at.strftime('%Y-%m-%d %H:%M')}. سجّل خروجه أولًا.", "warning")
            elif action == "exit":
                open_visit.exited_at = now
                open_visit.exited_by = current_user
                action = "خروج"
                message = f"تم تسجيل خروج {member.name} الساعة {now.strftime('%H:%M')}."
                log(f"تسجيل {action} طالب للمكتبة", f"{member.name} [{member.code}]")
                db.session.commit()
                flash(message, "success")
            elif action == "enter":
                visit = AttendanceVisit(member=member, entered_at=now, entered_by=current_user)
                db.session.add(visit)
                action = "دخول"
                message = f"تم تسجيل دخول {member.name} الساعة {now.strftime('%H:%M')}."
                log(f"تسجيل {action} طالب للمكتبة", f"{member.name} [{member.code}]")
                db.session.commit()
                flash(message, "success")
            else:
                flash("اختر تسجيل الدخول أو تسجيل الخروج.", "error")
        return redirect(url_for("attendance.index", day=_today().isoformat()))

    day = _selected_day()
    q = request.args.get("q", "").strip()
    query = _day_query(day).join(Member)
    if q:
        like = f"%{q}%"
        query = query.filter((Member.name.ilike(like)) | (Member.code.ilike(like)))
    visits = query.order_by(AttendanceVisit.entered_at.desc()).all()
    currently_inside = AttendanceVisit.query.filter(AttendanceVisit.exited_at.is_(None)).count()
    unique_students = len({visit.member_id for visit in visits})
    return render_template("attendance/index.html", day=day, q=q, visits=visits,
                           currently_inside=currently_inside, unique_students=unique_students,
                           visit_count=len(visits), today=_today())


@bp.route("/export")
@login_required
def export():
    day = _selected_day()
    visits = _day_query(day).join(Member).order_by(AttendanceVisit.entered_at).all()
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["التاريخ", "رقم القيد", "اسم الطالب", "القسم", "وقت الدخول", "وقت الخروج", "الحالة"])
    for visit in visits:
        writer.writerow([visit.entered_at.date().isoformat(), visit.member.code, visit.member.name,
                         visit.member.department or "", visit.entered_at.strftime("%H:%M:%S"),
                         visit.exited_at.strftime("%H:%M:%S") if visit.exited_at else "",
                         "غادر" if visit.exited_at else "داخل المكتبة"])
    return Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=attendance-{day.isoformat()}.csv"})
