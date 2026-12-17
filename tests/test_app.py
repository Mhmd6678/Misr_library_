import base64
import io
import tempfile
import unittest

from library import create_app, db
from library.models import Member, User


class ApplicationSmokeTests(unittest.TestCase):
    def setUp(self):
        self.photo_directory = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "TESTING_NO_CSRF": True,
            "SECRET_KEY": "test-secret",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "MEMBER_PHOTO_FOLDER": self.photo_directory.name,
        })
        self.client = self.app.test_client()
        self.addCleanup(self.photo_directory.cleanup)
        with self.app.app_context():
            user = User(username="test-admin", full_name="Test Admin", role="admin")
            user.set_password("test-password")
            db.session.add(user)
            db.session.commit()
            self.user_id = user.id

    def _login(self):
        with self.client.session_transaction() as session:
            session["_user_id"] = str(self.user_id)
            session["_fresh"] = True

    def test_login_page_renders_mobile_ready_html(self):
        response = self.client.get("/login")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="ar" dir="rtl">', response.data)
        self.assertIn(b'name="viewport"', response.data)

    def test_member_photo_upload_is_available_on_the_card(self):
        self._login()
        image_data = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/"
            "l1sAAAAASUVORK5CYII="
        )
        response = self.client.post("/members/new", data={
            "name": "طالب تجريبي",
            "code": "TEST-001",
            "member_type": "student",
            "active": "1",
            "photo": (io.BytesIO(image_data), "student.png"),
        }, content_type="multipart/form-data")

        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            member = Member.query.filter_by(code="TEST-001").one()
            member_id = member.id

        card = self.client.get(f"/members/{member_id}/card")
        self.assertEqual(card.status_code, 200)
        self.assertIn(f"/members/{member_id}/photo".encode(), card.data)
        photo = self.client.get(f"/members/{member_id}/photo")
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo.data, image_data)
        photo.close()

    def test_member_photo_upload_rejects_non_image_content(self):
        self._login()
        response = self.client.post("/members/new", data={
            "name": "طالب تجريبي",
            "code": "TEST-002",
            "active": "1",
            "photo": (io.BytesIO(b"not an image"), "student.png"),
        }, content_type="multipart/form-data")

        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertIsNone(Member.query.filter_by(code="TEST-002").first())
