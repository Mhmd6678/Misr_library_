"""Dewey Decimal Classification's ten top-level classes."""

DEWEY_CLASSES = (
    ("000", "الحاسوب والمعلومات والأعمال العامة"),
    ("100", "الفلسفة وعلم النفس"),
    ("200", "الأديان"),
    ("300", "العلوم الاجتماعية"),
    ("400", "اللغات"),
    ("500", "العلوم والرياضيات"),
    ("600", "التكنولوجيا"),
    ("700", "الفنون والترفيه"),
    ("800", "الأدب"),
    ("900", "التاريخ والجغرافيا"),
)


def dewey_class_code(number):
    """Return a number's main DDC class, or None if it is not a DDC number."""
    if not number:
        return None
    whole = str(number).split(".", 1)[0]
    if not whole.isdigit() or len(whole) > 3:
        return None
    return f"{(int(whole) // 100) * 100:03d}"


def dewey_class_label(number):
    code = dewey_class_code(number)
    return next((label for class_code, label in DEWEY_CLASSES if class_code == code), None)
