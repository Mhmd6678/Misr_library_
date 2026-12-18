import os
import re
from datetime import date, timedelta

from . import db
from .models import Book, Category, Copy, Loan, Member, Reservation, User
from .utils import DEFAULT_SETTINGS, copy_barcode, get_setting, member_barcode, set_setting

CATEGORIES = ["المحاسبة", "الإدارة", "القانون", "علوم الحاسب", "الاقتصاد", "الكتب العامة",
              "مشاريع التخرج", "رسائل الدكتوراه والماجستير"]
DEMO_CATEGORY_PARENTS = {
    "نظم المعلومات": "علوم الحاسب",
    "إدارة الأعمال": "الإدارة",
    "التسويق": "الإدارة",
    "الإحصاء": "الاقتصاد",
    "اللغات": "الكتب العامة",
    "مراجع عامة": "الكتب العامة",
}
LEGACY_PARENT_CATEGORIES = {
    "نظم المعلومات": "علوم الحاسب",
    "إدارة الأعمال": "الإدارة",
    "التسويق": "الإدارة",
    "الإحصاء": "الاقتصاد",
    "اللغات": "الكتب العامة",
    "مراجع عامة": "الكتب العامة",
}


def ensure_defaults():
    """يُنشئ الإعدادات والتصنيفات وحساب المدير عند أول تشغيل."""
    from .models import Setting
    for k, v in DEFAULT_SETTINGS.items():
        if not db.session.get(Setting, k):
            set_setting(k, v)
    categories = {c.name: c for c in Category.query.all()}
    for name in CATEGORIES:
        if name not in categories:
            categories[name] = Category(name=name)
            db.session.add(categories[name])
    db.session.flush()
    for old_name, parent_name in LEGACY_PARENT_CATEGORIES.items():
        old_category = categories.get(old_name)
        parent = categories.get(parent_name)
        if old_category and parent and old_category.id != parent.id and old_category.parent_id is None:
            old_category.parent = parent
    if User.query.count() == 0:
        u = User(username="admin", full_name="مدير النظام", role="admin")
        u.set_password(os.environ.get("INITIAL_ADMIN_PASSWORD") or "admin123")
        db.session.add(u)
    db.session.commit()


def _add_copies(book, n):
    for _ in range(n):
        c = Copy(book=book)
        db.session.add(c)
        db.session.flush()
        c.barcode = copy_barcode(c.id)


def clear_data():
    """يحذف الكتب والأعضاء والإعارات والحجوزات، ويُبقي المستخدمين والإعدادات والتصنيفات."""
    from .models import ActivityLog
    for model in (Reservation, Loan, Copy, Book, Member, ActivityLog):
        model.query.delete()
    set_setting("demo_seeded", "1")  # حتى لا تعود البيانات التجريبية مرة أخرى
    db.session.commit()


def seed_demo():
    ensure_defaults()
    if Book.query.count() or get_setting("demo_seeded"):
        return
    set_setting("demo_seeded", "1")
    cat = {c.name: c for c in Category.query.all()}
    books = [
        ("نظم المعلومات الإدارية", "د. سعد غالب ياسين", "دار المناهج", "9789957112345", 2019, "658.4038 س ع", "نظم المعلومات", 5),
        ("تحليل وتصميم النظم", "د. محمد السعيد خشبة", "مكتبة عين شمس", "9789771100231", 2020, "004.21 م ت", "نظم المعلومات", 4),
        ("مبادئ المحاسبة المالية", "د. أحمد حلمي جمعة", "دار صفاء", "9789957160011", 2020, "657 أ م", "المحاسبة", 6),
        ("المحاسبة الإدارية", "د. محمد تيسير الرجبي", "دار وائل", "9789957160233", 2018, "658.1511 م م", "المحاسبة", 3),
        ("محاسبة التكاليف", "د. عبد الحي مرعي", "الدار الجامعية", "9789773290001", 2017, "657.42 ع م", "المحاسبة", 3),
        ("أساسيات الإدارة", "د. علي محمد منصور", "مجموعة النيل", "9789775123406", 2021, "658 ع أ", "إدارة الأعمال", 4),
        ("إدارة الموارد البشرية", "د. أحمد ماهر", "الدار الجامعية", "9789773291234", 2019, "658.3 أ إ", "إدارة الأعمال", 3),
        ("التسويق: المفاهيم والاستراتيجيات", "د. محمد فريد الصحن", "الدار الجامعية", "9789771234560", 2017, "658.8 م ت", "التسويق", 3),
        ("مبادئ الاقتصاد الجزئي", "د. كامل بكري", "الدار الجامعية", "9789770987654", 2016, "338.5 ك م", "الاقتصاد", 4),
        ("الإحصاء التطبيقي", "د. عبد الحميد البلداوي", "دار الشروق", "9789957110022", 2019, "519.5 ع إ", "الإحصاء", 3),
        ("قواعد البيانات وتصميمها", "د. خالد السيد", "دار الكتب العلمية", "9789776543210", 2022, "005.74 خ ق", "علوم الحاسب", 2),
        ("البرمجة بلغة بايثون", "م. أحمد عبد الرحمن", "دار الفاروق", "9789776540011", 2023, "005.133 أ ب", "علوم الحاسب", 3),
        ("القانون التجاري", "د. سميحة القليوبي", "دار النهضة العربية", "9789770123456", 2018, "346.07 س ق", "القانون", 2),
        ("Business English", "Ian MacKenzie", "Cengage", "9781111821234", 2015, "428.2 M B", "اللغات", 4),
        ("المعجم الوسيط", "مجمع اللغة العربية", "مكتبة الشروق الدولية", "9789770000017", 2011, "493.3 م م", "مراجع عامة", 1),
    ]
    objs = []
    for t, a, p, isbn, y, cn, c, n in books:
        category = cat.get(c) or cat[DEMO_CATEGORY_PARENTS.get(c, c)]
        dewey_match = re.match(r"\s*(\d{1,3}(?:\.\d+)?)", cn or "")
        b = Book(title=t, author=a, publisher=p, isbn=isbn, year=y,
                 dewey_number=dewey_match.group(1) if dewey_match else None,
                 call_number=cn, category=category,
                 language="الإنجليزية" if t.isascii() else "العربية")
        db.session.add(b)
        _add_copies(b, n)
        objs.append(b)

    members = [
        ("محمد أحمد عبد العزيز", "2023-1045", "student", "نظم المعلومات الإدارية", "الفرقة الثالثة", "01012345678"),
        ("سارة محمود حسن", "2022-0871", "student", "المحاسبة", "الفرقة الرابعة", "01123456789"),
        ("يوسف إبراهيم علي", "2024-0312", "student", "إدارة الأعمال", "الفرقة الثانية", "01234567890"),
        ("منة الله خالد سعيد", "2023-0598", "student", "التسويق", "الفرقة الثالثة", "01556789012"),
        ("د. هالة فؤاد مصطفى", "FAC-118", "faculty", "قسم نظم المعلومات", "", "01098765432"),
        ("عمر طارق الشريف", "2022-1190", "student", "نظم المعلومات الإدارية", "الفرقة الرابعة", "01187654321"),
        ("أ. كريم عادل منصور", "STF-042", "staff", "شؤون الطلاب", "", "01011122233"),
        ("نورهان سامح فتحي", "2025-0021", "student", "المحاسبة", "الفرقة الأولى", "01222333444"),
    ]
    mobjs = []
    for name, code, t, dept, lvl, phone in members:
        m = Member(name=name, code=code, member_type=t, department=dept, level=lvl, phone=phone,
                   expires_on=date(date.today().year + 1, 6, 30))
        db.session.add(m)
        db.session.flush()
        m.barcode = member_barcode(m.id)
        mobjs.append(m)

    admin = User.query.filter_by(role="admin").first()
    loan_days = int(get_setting("loan_days"))
    fine = float(get_setting("fine_per_day"))
    t0 = date.today()
    # (كتاب, عضو, منذ كم يوم, أُرجع منذ كم يوم أو None)
    plan = [(0, 0, 8, None), (2, 1, 22, None), (10, 5, 13, None), (7, 3, 20, None), (9, 4, 5, None),
            (5, 2, 29, 12), (11, 0, 4, None), (1, 4, 40, 25), (3, 7, 35, 18), (6, 6, 15, None),
            (13, 2, 60, 50), (0, 7, 70, 55), (8, 1, 90, 74), (12, 5, 100, 88), (4, 3, 120, 110)]
    for bi, mi, ago, ret in plan:
        b, m = objs[bi], mobjs[mi]
        copy = next(c for c in b.copies if c.status == "available")
        issued = t0 - timedelta(days=ago)
        due = issued + timedelta(days=loan_days)
        loan = Loan(copy=copy, member=m, issued_on=issued, due_on=due, issued_by=admin)
        if ret is not None:
            loan.returned_on = t0 - timedelta(days=ret)
            loan.returned_by = admin
            late = max(0, (loan.returned_on - due).days)
            loan.fine_amount = late * fine
            loan.fine_paid = True
        else:
            copy.status = "loaned"
        db.session.add(loan)

    # كتاب نفدت نسخه عليه حجز
    only = objs[14]
    c = only.copies[0]
    c.status = "loaned"
    db.session.add(Loan(copy=c, member=mobjs[4], issued_on=t0 - timedelta(days=3),
                        due_on=t0 - timedelta(days=3) + timedelta(days=loan_days), issued_by=admin))
    db.session.add(Reservation(book=only, member=mobjs[2]))

    lib = User(username="librarian", full_name="أمينة المكتبة", role="librarian")
    lib.set_password("lib12345")
    db.session.add(lib)
    db.session.commit()
