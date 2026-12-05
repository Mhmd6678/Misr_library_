import unittest

from library import create_app


class ApplicationSmokeTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
        })
        self.client = self.app.test_client()

    def test_login_page_renders_mobile_ready_html(self):
        response = self.client.get("/login")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<html lang="ar" dir="rtl">', response.data)
        self.assertIn(b'name="viewport"', response.data)
