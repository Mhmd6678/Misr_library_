import io
from datetime import date, timedelta
from functools import wraps
from urllib.parse import urlencode

import barcode
from barcode.writer import SVGWriter
from flask import abort, request
from flask_login import current_user

from . import db

DEFAULT_SETTINGS = {
    "library_name": "مكتبة معهد مصر العالي",
    "loan_days": "14",
    "fine_per_day": "2",
    "max_student": "3",
    "max_faculty": "6",
    "max_staff": "4",
    "max_renewals": "2",
    "reservation_hold_days": "3",
}

SETTING_LABELS = {
    "library_name": "اسم المكتبة",
    "loan_days": "مدة الإعارة (أيام)",
    "fine_per_day": "غرامة التأخير لكل يوم (ج.م)",
    "max_student": "أقصى عدد كتب للطالب",
    "max_faculty": "أقصى عدد كتب لعضو هيئة التدريس",
    "max_staff": "أقصى عدد كتب للموظف",
    "max_renewals": "أقصى عدد مرات تجديد",
    "reservation_hold_days": "مدة الاحتفاظ بالحجز (أيام)",
}

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
             "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def get_setting(key):
    from .models import Setting
    s = db.session.get(Setting, key)
    return s.value if s else DEFAULT_SETTINGS.get(key)


def set_setting(key, value):
    from .models import Setting
    s = db.session.get(Setting, key)
    if s:
        s.value = str(value)
    else:
        db.session.add(Setting(key=key, value=str(value)))


def max_loans_for(member):
    return int(get_setting(f"max_{member.member_type}") or 3)


def due_date_from(start=None):
    return (start or date.today()) + timedelta(days=int(get_setting("loan_days")))


def log(action, details=""):
    from .models import ActivityLog
    uid = current_user.id if current_user and current_user.is_authenticated else None
    db.session.add(ActivityLog(user_id=uid, action=action, details=details[:400]))


def admin_required(view):
    @wraps(view)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return view(*a, **kw)
    return wrapper


# ---------- الباركود ----------
def copy_barcode(copy_id):
    return f"B{copy_id:07d}"


def member_barcode(member_id):
    return f"M{member_id:07d}"


def barcode_svg(value, module_height=12.0, text=True):
    """يولد صورة باركود Code128 بصيغة SVG."""
    buf = io.BytesIO()
    code = barcode.get("code128", value, writer=SVGWriter())
    code.write(buf, options={
        "module_width": 0.28,
        "module_height": module_height,
        "quiet_zone": 2.0,
        "font_size": 8 if text else 0,
        "text_distance": 3.5,
        "write_text": text,
        "background": "white",
        "foreground": "#14213d",
    })
    return buf.getvalue()


# ---------- مساعدات القوالب ----------
def ar_date(d, with_day=False):
    if not d:
        return "—"
    s = f"{d.day} {AR_MONTHS[d.month - 1]} {d.year}"
    if with_day:
        s = f"{AR_DAYS[d.weekday()]}، {s}"
    return s


def money(v):
    v = float(v or 0)
    return f"{v:,.0f} ج.م" if v == int(v) else f"{v:,.2f} ج.م"


def register_template_helpers(app):
    from .models import COPY_STATUS, MEMBER_TYPES, RES_STATUS, ROLES

    app.jinja_env.filters["ar_date"] = ar_date
    app.jinja_env.filters["money"] = money

    @app.context_processor
    def helpers():
        def url_with(**kw):
            args = request.args.to_dict()
            args.update(kw)
            return "?" + urlencode({k: v for k, v in args.items() if v not in (None, "")})
        return dict(
            get_setting=get_setting, today=date.today(), url_with=url_with,
            MEMBER_TYPES=MEMBER_TYPES, COPY_STATUS=COPY_STATUS, RES_STATUS=RES_STATUS, ROLES=ROLES,
        )
