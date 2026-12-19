from datetime import date, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, login_manager
from .dewey import dewey_class_code, dewey_class_label

ROLES = {"admin": "مدير النظام", "librarian": "أمين مكتبة"}
MEMBER_TYPES = {"student": "طالب", "faculty": "عضو هيئة تدريس", "staff": "موظف"}
COPY_STATUS = {"available": "متاحة", "loaned": "معارة", "lost": "مفقودة", "damaged": "تالفة"}
RES_STATUS = {"waiting": "في الانتظار", "ready": "جاهز للاستلام", "fulfilled": "تم التسليم", "cancelled": "ملغي"}


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="librarian")
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

    @property
    def is_active(self):
        return self.active

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def role_label(self):
        return ROLES.get(self.role, self.role)


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("category.id"), index=True)
    parent = db.relationship("Category", remote_side=[id], back_populates="children")
    children = db.relationship("Category", back_populates="parent", order_by="Category.name")
    books = db.relationship("Book", back_populates="category")

    @property
    def full_name(self):
        return f"{self.parent.name} / {self.name}" if self.parent else self.name


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250), nullable=False, index=True)
    author = db.Column(db.String(200), nullable=False, index=True)
    publisher = db.Column(db.String(150))
    isbn = db.Column(db.String(20), index=True)
    year = db.Column(db.Integer)
    edition = db.Column(db.String(40))
    language = db.Column(db.String(30), default="العربية")
    pages = db.Column(db.Integer)
    dewey_number = db.Column(db.String(20), index=True)
    call_number = db.Column(db.String(40))  # رمز المؤلف/الرف
    description = db.Column(db.Text)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)

    category = db.relationship("Category", back_populates="books")
    copies = db.relationship("Copy", back_populates="book", cascade="all, delete-orphan", order_by="Copy.id")
    reservations = db.relationship("Reservation", back_populates="book", cascade="all, delete-orphan")

    @property
    def dewey_class_code(self):
        return dewey_class_code(self.dewey_number)

    @property
    def dewey_class_label(self):
        return dewey_class_label(self.dewey_number)

    @property
    def shelf_mark(self):
        number = (self.dewey_number or "").strip()
        local_mark = (self.call_number or "").strip()
        if number and local_mark.startswith(number):
            return local_mark
        return " ".join(part for part in (number, local_mark) if part) or None

    @property
    def total_copies(self):
        return len([c for c in self.copies if c.status not in ("lost",)])

    @property
    def available_copies(self):
        return len([c for c in self.copies if c.status == "available"])

    @property
    def waiting_reservations(self):
        return [r for r in self.reservations if r.status in ("waiting", "ready")]


class Copy(db.Model):
    """نسخة فعلية من الكتاب، لكل نسخة باركود خاص بها."""
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("book.id"), nullable=False)
    barcode = db.Column(db.String(32), unique=True, index=True)
    status = db.Column(db.String(20), default="available", nullable=False)
    note = db.Column(db.String(200))
    acquired_on = db.Column(db.Date, default=date.today)

    book = db.relationship("Book", back_populates="copies")
    loans = db.relationship("Loan", back_populates="copy", order_by="Loan.id.desc()")

    @property
    def status_label(self):
        return COPY_STATUS.get(self.status, self.status)

    @property
    def current_loan(self):
        return next((l for l in self.loans if l.returned_on is None), None)


class Member(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    code = db.Column(db.String(40), unique=True, nullable=False)  # رقم القيد أو الرقم الوظيفي
    barcode = db.Column(db.String(32), unique=True, index=True)
    member_type = db.Column(db.String(20), default="student", nullable=False)
    department = db.Column(db.String(100))
    level = db.Column(db.String(30))  # الفرقة الدراسية
    photo_filename = db.Column(db.String(255))
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    expires_on = db.Column(db.Date)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

    loans = db.relationship("Loan", back_populates="member", order_by="Loan.id.desc()")
    reservations = db.relationship("Reservation", back_populates="member", cascade="all, delete-orphan")
    attendance_visits = db.relationship("AttendanceVisit", back_populates="member", cascade="all, delete-orphan",
                                       order_by="AttendanceVisit.entered_at.desc()")

    @property
    def type_label(self):
        return MEMBER_TYPES.get(self.member_type, self.member_type)

    @property
    def active_loans(self):
        return [l for l in self.loans if l.returned_on is None]

    @property
    def overdue_loans(self):
        return [l for l in self.active_loans if l.is_overdue]

    @property
    def unpaid_fines(self):
        return sum(l.fine_due for l in self.loans if not l.fine_paid)

    @property
    def is_expired(self):
        return self.expires_on is not None and self.expires_on < date.today()


class Loan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    copy_id = db.Column(db.Integer, db.ForeignKey("copy.id"), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    issued_on = db.Column(db.Date, default=date.today, nullable=False)
    due_on = db.Column(db.Date, nullable=False)
    returned_on = db.Column(db.Date)
    renewals = db.Column(db.Integer, default=0, nullable=False)
    fine_amount = db.Column(db.Float, default=0)  # تُثبَّت عند الإرجاع
    fine_paid = db.Column(db.Boolean, default=False, nullable=False)
    issued_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    returned_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))

    copy = db.relationship("Copy", back_populates="loans")
    member = db.relationship("Member", back_populates="loans")
    issued_by = db.relationship("User", foreign_keys=[issued_by_id])
    returned_by = db.relationship("User", foreign_keys=[returned_by_id])

    @property
    def is_overdue(self):
        return self.returned_on is None and self.due_on < date.today()

    @property
    def days_late(self):
        end = self.returned_on or date.today()
        return max(0, (end - self.due_on).days)

    @property
    def fine_due(self):
        """الغرامة: المثبتة عند الإرجاع، أو المحسوبة حتى اليوم لإعارة قائمة."""
        if self.returned_on is not None:
            return self.fine_amount or 0
        from .utils import get_setting
        return self.days_late * float(get_setting("fine_per_day"))


class AttendanceVisit(db.Model):
    """A student's visit to the library, with local entry and exit times."""
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False, index=True)
    entered_at = db.Column(db.DateTime, nullable=False, index=True)
    exited_at = db.Column(db.DateTime, index=True)
    entered_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    exited_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))

    member = db.relationship("Member", back_populates="attendance_visits")
    entered_by = db.relationship("User", foreign_keys=[entered_by_id])
    exited_by = db.relationship("User", foreign_keys=[exited_by_id])

    @property
    def visit_date(self):
        return self.entered_at.date()


class Reservation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("book.id"), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    status = db.Column(db.String(20), default="waiting", nullable=False)

    book = db.relationship("Book", back_populates="reservations")
    member = db.relationship("Member", back_populates="reservations")

    @property
    def status_label(self):
        return RES_STATUS.get(self.status, self.status)


class Setting(db.Model):
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.String(200), nullable=False)


class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String(60), nullable=False)
    details = db.Column(db.String(400))
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)

    user = db.relationship("User")
