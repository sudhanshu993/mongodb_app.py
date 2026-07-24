import unittest
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash

import app


class FakeUsersCollection:
    def __init__(self, existing_documents=None):
        self.inserted_document = None
        self.matching_username = None
        self.matching_email = None
        self.existing_documents = existing_documents or []

    def find_one(self, query):
        if self.matching_username is not None and query.get("username") == self.matching_username:
            return {"username": self.matching_username, "email": self.matching_email}
        if self.matching_email is not None and query.get("email") == self.matching_email:
            return {"username": self.matching_username, "email": self.matching_email}

        for document in self.existing_documents:
            if query.get("username") and document.get("username") == query.get("username"):
                return document
            if query.get("email") and document.get("email") == query.get("email"):
                return document
        return None

    def insert_one(self, document):
        self.inserted_document = document
        return type("InsertResult", (), {"inserted_id": "fake-id"})()


class AskGroqTests(unittest.TestCase):
    @patch("app.requests.post", side_effect=app.requests.RequestException("network down"))
    def test_ask_groq_handles_request_exception(self, _mock_post):
        result = app.ask_groq("hello", "dummy-key")
        self.assertIn("Groq request failed", result)


class RegistrationFlowTests(unittest.TestCase):
    def setUp(self):
        app.app.config.update(TESTING=True)
        self.client = app.app.test_client()

    @patch.dict("os.environ", {}, clear=False)
    def test_register_normalizes_username_and_email(self):
        fake_collection = FakeUsersCollection()
        fake_collection.matching_username = None
        fake_collection.matching_email = None

        with patch.object(app, "users_collection", fake_collection):
            response = self.client.post(
                "/register",
                data={
                    "username": "  Test User  ",
                    "email": "TEST.USER@Example.com",
                    "password": "secret-password",
                    "groq_api_key": "test-key",
                },
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(fake_collection.inserted_document["username"], "test user")
        self.assertEqual(fake_collection.inserted_document["email"], "test.user@example.com")

    @patch.dict("os.environ", {}, clear=False)
    def test_register_hashes_password_on_success(self):
        fake_collection = FakeUsersCollection()
        fake_collection.matching_username = None
        fake_collection.matching_email = None

        with patch.object(app, "users_collection", fake_collection):
            response = self.client.post(
                "/register",
                data={
                    "username": "newuser",
                    "email": "newuser@example.com",
                    "password": "secret-password",
                    "groq_api_key": "test-key",
                },
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(fake_collection.inserted_document)
        self.assertNotEqual(fake_collection.inserted_document["password"], "secret-password")
        self.assertTrue(check_password_hash(fake_collection.inserted_document["password"], "secret-password"))

    @patch.dict("os.environ", {}, clear=False)
    def test_register_rejects_duplicate_username(self):
        fake_collection = FakeUsersCollection()
        fake_collection.matching_username = "existing-user"
        fake_collection.matching_email = None

        with patch.object(app, "users_collection", fake_collection):
            response = self.client.post(
                "/register",
                data={
                    "username": "existing-user",
                    "email": "new@example.com",
                    "password": "secret-password",
                    "groq_api_key": "test-key",
                },
                follow_redirects=True,
            )

        self.assertIn(b"This username is already registered.", response.data)
        self.assertIsNone(fake_collection.inserted_document)

    @patch.dict("os.environ", {}, clear=False)
    def test_login_verifies_password_and_sets_session(self):
        fake_collection = FakeUsersCollection(existing_documents=[{
            "username": "test user",
            "email": "test.user@example.com",
            "password": generate_password_hash("correct-password"),
            "groq_api_key": "test-key",
        }])

        with patch.object(app, "users_collection", fake_collection):
            response = self.client.post(
                "/login",
                data={
                    "login_identifier": "Test User",
                    "password": "correct-password",
                },
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers.get("Location"), "/chat")


if __name__ == "__main__":
    unittest.main()
