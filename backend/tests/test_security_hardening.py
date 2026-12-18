import os
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


TEST_ENV = {
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "BACKGROUND_SCHEDULER_ENABLED": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173,http://127.0.0.1:5174",
}
os.environ.update(TEST_ENV)

import bcrypt
import mysql.connector

import app as backend_app
import database
import routes.auth as auth_routes
import routes.employee_routes as employee_routes


class FakeDatabase:
    def __init__(self):
        self.admins = []
        self.activity_logs = []
        self.lock = threading.Lock()

    def connect(self):
        return FakeConnection(self)


class FakeConnection:
    def __init__(self, database):
        self.database = database
        self.lock_acquired = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        if self.lock_acquired:
            self.database.lock.release()
            self.lock_acquired = False


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.lastrowid = None

    def execute(self, query, params=()):
        normalized_query = " ".join(query.lower().split())
        database = self.connection.database

        if "get_lock" in normalized_query:
            acquired = database.lock.acquire(timeout=params[1])
            self.connection.lock_acquired = acquired
            self.result = (1 if acquired else 0,)
        elif normalized_query.startswith("select count(*) from admins"):
            self.result = (len(database.admins),)
        elif normalized_query.startswith("insert into admins"):
            email, password_hash = params
            self.lastrowid = len(database.admins) + 1
            database.admins.append({
                "id": self.lastrowid,
                "email": email,
                "password_hash": password_hash,
            })
        elif normalized_query.startswith("insert into activity_logs"):
            database.activity_logs.append(params)
        elif normalized_query.startswith("select id, email, password_hash"):
            email = params[0]
            admin = next(
                (admin for admin in database.admins if admin["email"] == email),
                None,
            )
            self.result = (
                (
                    admin["id"],
                    admin["email"],
                    admin["password_hash"],
                )
                if admin else None
            )
        else:
            raise AssertionError(f"Unexpected SQL in test double: {normalized_query}")

    def fetchone(self):
        return self.result

    def close(self):
        pass


class SecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        environment_patch = patch.dict(os.environ, TEST_ENV)
        environment_patch.start()
        self.addCleanup(environment_patch.stop)
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def csrf_token(self, client=None, origin=None):
        headers = {"Origin": origin} if origin else None
        response = (client or self.client).get(
            "/api/csrf-token",
            headers=headers,
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_secret_and_database_environment_validation(self):
        with patch.dict(os.environ, {"SECRET_KEY": "short"}):
            with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
                backend_app.create_app()

        with patch.dict(os.environ, {"MYSQL_PASSWORD": ""}):
            with self.assertRaisesRegex(RuntimeError, "MYSQL_PASSWORD"):
                database.get_mysql_config()

        self.assertEqual(
            database.get_mysql_config(),
            {
                "host": TEST_ENV["MYSQL_HOST"],
                "port": 3306,
                "database": TEST_ENV["MYSQL_DATABASE"],
                "user": TEST_ENV["MYSQL_USER"],
                "password": TEST_ENV["MYSQL_PASSWORD"],
                "ssl_ca": str(
                    Path(__file__).resolve().parents[1] / "isrgrootx1.pem"
                ),
                "ssl_verify_cert": True,
                "ssl_verify_identity": True,
            },
        )

        with patch.object(database.mysql.connector, "connect", return_value="connection") as connect:
            self.assertEqual(database.get_db_connection(), "connection")
        connect.assert_called_once_with(**database.get_mysql_config())

    def test_registration_requires_csrf_and_allows_only_one_admin(self):
        db = FakeDatabase()
        payload = {
            "email": "admin@example.test",
            "password": "a-strong-test-password",
            "confirm_password": "a-strong-test-password",
        }

        with patch.object(auth_routes, "get_db_connection", side_effect=db.connect):
            missing_token = self.client.post("/api/auth/register", json=payload)
            self.assertEqual(missing_token.status_code, 400)
            self.assertEqual(missing_token.get_json()["code"], "csrf_failed")

            token = self.csrf_token()
            invalid_token = self.client.post(
                "/api/auth/register",
                json=payload,
                headers={"X-CSRFToken": "invalid-token"},
            )
            self.assertEqual(invalid_token.status_code, 400)

            created = self.client.post(
                "/api/auth/register",
                json=payload,
                headers={"X-CSRFToken": token},
            )
            self.assertEqual(created.status_code, 201)
            self.assertEqual(len(db.admins), 1)
            self.assertNotEqual(
                db.admins[0]["password_hash"],
                payload["password"],
            )
            self.assertTrue(db.admins[0]["password_hash"].startswith("$2"))

            second_client = self.application.test_client()
            second_token = self.csrf_token(second_client)
            payload["email"] = "second@example.test"
            refused = second_client.post(
                "/api/auth/register",
                json=payload,
                headers={"X-CSRFToken": second_token},
            )
            self.assertEqual(refused.status_code, 403)
            invalid_payload_refused = second_client.post(
                "/api/auth/register",
                json={},
                headers={"X-CSRFToken": second_token},
            )
            self.assertEqual(invalid_payload_refused.status_code, 403)
            self.assertEqual(len(db.admins), 1)

    def test_concurrent_registration_is_serialized(self):
        db = FakeDatabase()
        clients = [
            self.application.test_client(),
            self.application.test_client(),
        ]
        tokens = [self.csrf_token(client) for client in clients]
        results = []

        def register(index):
            response = clients[index].post(
                "/api/auth/register",
                json={
                    "email": f"admin{index}@example.test",
                    "password": "a-strong-test-password",
                    "confirm_password": "a-strong-test-password",
                },
                headers={"X-CSRFToken": tokens[index]},
            )
            results.append(response.status_code)

        with patch.object(auth_routes, "get_db_connection", side_effect=db.connect):
            threads = [
                threading.Thread(target=register, args=(index,))
                for index in range(2)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=15)

        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertCountEqual(results, [201, 403])
        self.assertEqual(len(db.admins), 1)

    def test_login_session_and_csrf_protected_logout(self):
        db = FakeDatabase()
        password_hash = bcrypt.hashpw(
            b"a-strong-test-password",
            bcrypt.gensalt(),
        ).decode("utf-8")
        db.admins.append({
            "id": 7,
            "email": "admin@example.test",
            "password_hash": password_hash,
        })

        with patch.object(auth_routes, "get_db_connection", side_effect=db.connect):
            origin = "http://127.0.0.1:5174"
            login_token = self.csrf_token(origin=origin)
            login = self.client.post(
                "/api/auth/login",
                json={
                    "email": "admin@example.test",
                    "password": "a-strong-test-password",
                    "remember_me": True,
                },
                headers={"X-CSRFToken": login_token, "Origin": origin},
            )
            self.assertEqual(login.status_code, 200)
            self.assertEqual(
                login.headers["Access-Control-Allow-Origin"],
                origin,
            )
            self.assertEqual(
                login.headers["Access-Control-Allow-Credentials"],
                "true",
            )
            login_cookie = login.headers.get("Set-Cookie", "")
            self.assertIn("HttpOnly", login_cookie)
            self.assertIn("SameSite=Lax", login_cookie)
            self.assertIn("Expires=", login_cookie)
            self.assertEqual(
                self.client.get("/api/auth/check-session").status_code,
                200,
            )

            logout_token = self.csrf_token()
            logout = self.client.post(
                "/api/auth/logout",
                headers={"X-CSRFToken": logout_token},
            )
            self.assertEqual(logout.status_code, 200)
            self.assertEqual(
                self.client.get("/api/auth/check-session").status_code,
                401,
            )

    def test_login_without_remember_me_uses_browser_session_cookie(self):
        db = FakeDatabase()
        password_hash = bcrypt.hashpw(
            b"a-strong-test-password",
            bcrypt.gensalt(),
        ).decode("utf-8")
        db.admins.append({
            "id": 7,
            "email": "admin@example.test",
            "password_hash": password_hash,
        })
        client = self.application.test_client()

        with patch.object(auth_routes, "get_db_connection", side_effect=db.connect):
            login = client.post(
                "/api/auth/login",
                json={
                    "email": "admin@example.test",
                    "password": "a-strong-test-password",
                    "remember_me": False,
                },
                headers={"X-CSRFToken": self.csrf_token(client)},
            )

        self.assertEqual(login.status_code, 200)
        login_cookie = login.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", login_cookie)
        self.assertIn("SameSite=Lax", login_cookie)
        self.assertNotIn("Expires=", login_cookie)
        self.assertNotIn("Max-Age=", login_cookie)
        self.assertEqual(client.get("/api/auth/check-session").status_code, 200)

    def test_login_rejects_non_boolean_remember_me(self):
        response = self.client.post(
            "/api/auth/login",
            json={
                "email": "admin@example.test",
                "password": "some-password",
                "remember_me": "true",
            },
            headers={"X-CSRFToken": self.csrf_token()},
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_login_returns_401_without_session(self):
        db = FakeDatabase()
        token = self.csrf_token()

        with patch.object(auth_routes, "get_db_connection", side_effect=db.connect):
            response = self.client.post(
                "/api/auth/login",
                json={
                    "email": "missing@example.test",
                    "password": "invalid-test-password",
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.get_json()["message"],
            "Invalid email or password",
        )
        self.assertEqual(
            self.client.get("/api/auth/check-session").status_code,
            401,
        )

    def test_employee_routes_require_admin_and_csrf_for_writes(self):
        self.assertEqual(self.client.get("/api/employees").status_code, 401)
        self.assertEqual(self.client.get("/api/employees/3").status_code, 401)
        self.assertEqual(
            self.client.post("/api/employees", json={}).status_code,
            401,
        )
        self.assertEqual(
            self.client.put("/api/employees/3", json={}).status_code,
            401,
        )
        self.assertEqual(self.client.delete("/api/employees/3").status_code, 401)

        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 7
            flask_session["admin_email"] = "admin@example.test"

        with (
            patch.object(employee_routes, "get_all_employees", return_value=[]),
            patch.object(
                employee_routes,
                "get_employee_by_id",
                return_value={"id": 3, "name": "Test", "email": "test@example.test", "phone": "123"},
            ),
            patch.object(employee_routes, "check_duplicate_email", return_value=False),
            patch.object(employee_routes, "check_duplicate_phone", return_value=False),
            patch.object(employee_routes, "add_employee", return_value=3),
            patch.object(employee_routes, "update_employee"),
            patch.object(employee_routes, "delete_employee", return_value=True),
        ):
            self.assertEqual(self.client.get("/api/employees").status_code, 200)
            self.assertEqual(
                self.client.get("/api/employees/3").status_code,
                200,
            )
            self.assertEqual(
                self.client.post(
                    "/api/employees",
                    json={"name": "Test", "email": "test@example.test", "phone": "123"},
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.put(
                    "/api/employees/3",
                    json={"name": "Test", "email": "test@example.test", "phone": "123"},
                ).status_code,
                400,
            )
            self.assertEqual(self.client.delete("/api/employees/3").status_code, 400)

            token = self.csrf_token()
            created = self.client.post(
                "/api/employees",
                json={"name": "Test", "email": "test@example.test", "phone": "123"},
                headers={"X-CSRFToken": token},
            )
            self.assertEqual(created.status_code, 201)

            updated = self.client.put(
                "/api/employees/3",
                json={"name": "Test", "email": "test@example.test", "phone": "123"},
                headers={"X-CSRFToken": token},
            )
            self.assertEqual(updated.status_code, 200)

            deleted = self.client.delete(
                "/api/employees/3",
                headers={"X-CSRFToken": token},
            )
            self.assertEqual(deleted.status_code, 200)

        with self.client.session_transaction() as flask_session:
            flask_session.clear()
        self.assertEqual(self.client.get("/api/employees").status_code, 401)

    def test_production_configuration_disables_debug_and_test_db(self):
        production_environment = {
            **TEST_ENV,
            "APP_ENV": "production",
            "FLASK_DEBUG": "true",
            "BACKGROUND_SCHEDULER_ENABLED": "false",
            "CORS_ORIGINS": "https://reminder.example.test",
            "SESSION_COOKIE_SAMESITE": "Lax",
        }
        with patch.dict(os.environ, production_environment):
            production_app = backend_app.create_app()

        self.assertFalse(production_app.debug)
        self.assertFalse(production_app.config["DEBUG"])
        self.assertTrue(production_app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(
            production_app.config["SESSION_COOKIE_SAMESITE"],
            "None",
        )
        self.assertEqual(
            production_app.test_client().get("/test-db").status_code,
            404,
        )

    def test_development_database_probe_returns_only_connection_status(self):
        self.assertFalse(self.application.config["DEBUG"])
        connection = Mock()
        with patch.object(backend_app, "get_db_connection", return_value=connection):
            response = self.client.get("/test-db")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "connected"})
        connection.close.assert_called_once_with()

    def test_cors_allows_configured_origin_and_csrf_header(self):
        origin = "http://127.0.0.1:5174"
        response = self.client.get(
            "/api/csrf-token",
            headers={"Origin": origin},
        )
        self.assertEqual(
            response.headers["Access-Control-Allow-Origin"],
            origin,
        )
        self.assertEqual(
            response.headers["Access-Control-Allow-Credentials"],
            "true",
        )

        unauthenticated = self.client.get(
            "/api/auth/check-session",
            headers={"Origin": origin},
        )
        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(
            unauthenticated.headers["Access-Control-Allow-Origin"],
            origin,
        )
        self.assertEqual(
            unauthenticated.headers["Access-Control-Allow-Credentials"],
            "true",
        )

        localhost_response = self.client.get(
            "/api/csrf-token",
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertNotIn(
            "Access-Control-Allow-Origin",
            localhost_response.headers,
        )

        preflight = self.client.options(
            "/api/auth/login",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-csrftoken",
            },
        )
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(
            preflight.headers["Access-Control-Allow-Origin"],
            origin,
        )
        self.assertEqual(
            preflight.headers["Access-Control-Allow-Credentials"],
            "true",
        )
        self.assertIn(
            "x-csrftoken",
            preflight.headers["Access-Control-Allow-Headers"].lower(),
        )


if __name__ == "__main__":
    unittest.main()
