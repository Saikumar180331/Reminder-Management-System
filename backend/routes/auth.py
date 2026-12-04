from functools import wraps

import bcrypt
from flask import Blueprint, current_app, jsonify, request, session
from mysql.connector import Error as MySQLDatabaseError, IntegrityError

from database import get_db_connection
from models.activity_log_model import record_activity


auth = Blueprint("auth", __name__)
ADMIN_REGISTRATION_LOCK = "reminder_management_admin_registration"


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("admin_id") is None:
            return jsonify({"message": "Authentication required."}), 401

        return view(*args, **kwargs)

    return wrapped


@auth.route("/register", methods=["POST"])
def register():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        if connection is None:
            return jsonify({
                "success": False,
                "message": "Registration is temporarily unavailable.",
            }), 503

        cursor = connection.cursor()
        cursor.execute(
            "SELECT GET_LOCK(%s, %s)",
            (ADMIN_REGISTRATION_LOCK, 10),
        )
        lock_status = cursor.fetchone()

        if lock_status is None or lock_status[0] != 1:
            return jsonify({
                "success": False,
                "message": "Registration is temporarily unavailable.",
            }), 503

        cursor.execute("SELECT COUNT(*) FROM admins")
        admin_count = cursor.fetchone()[0]

        if admin_count > 0:
            return jsonify({
                "success": False,
                "message": "Admin registration is closed.",
            }), 403

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = {}

        email = data.get("email")
        password = data.get("password")
        confirm_password = data.get("confirm_password")

        if not all(
            isinstance(value, str)
            for value in (email, password, confirm_password)
        ):
            return jsonify({
                "success": False,
                "message": "All fields are required",
            }), 400

        email = email.strip().lower()

        if not email or not password or not confirm_password:
            return jsonify({
                "success": False,
                "message": "All fields are required",
            }), 400

        if password != confirm_password:
            return jsonify({
                "success": False,
                "message": "Passwords do not match",
            }), 400

        if len(password) < 8:
            return jsonify({
                "success": False,
                "message": "Password must contain at least 8 characters",
            }), 400

        hashed_password = bcrypt.hashpw(
            password.encode("utf-8"),
            bcrypt.gensalt(),
        ).decode("utf-8")

        cursor.execute(
            """
            INSERT INTO admins (email, password_hash)
            VALUES (%s, %s)
            """,
            (email, hashed_password),
        )
        admin_id = cursor.lastrowid
        record_activity(
            cursor,
            admin_id,
            "Authentication",
            "Admin Registered",
            "Registered the initial administrator account.",
            entity_type="admin",
            entity_id=admin_id,
        )
        connection.commit()

        return jsonify({
            "success": True,
            "message": "Admin registered successfully",
        }), 201

    except IntegrityError as error:
        if connection is not None:
            connection.rollback()

        if error.errno == 1062:
            return jsonify({
                "success": False,
                "message": "Email already registered",
            }), 409

        current_app.logger.error(
            "Admin registration database error (code %s).",
            error.errno,
        )
        return jsonify({
            "success": False,
            "message": "Registration could not be completed.",
        }), 500

    except Exception as error:
        if connection is not None:
            connection.rollback()

        current_app.logger.error(
            "Admin registration failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Registration could not be completed.",
        }), 500

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()


@auth.route("/login", methods=["POST"])
def login():
    connection = None
    cursor = None

    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = {}

        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        remember_me = data.get("remember_me", False)

        if not email or not password:
            return jsonify({
                "success": False,
                "message": "Email and password are required",
            }), 400
        if not isinstance(remember_me, bool):
            return jsonify({
                "success": False,
                "message": "Remember Me must be a boolean value.",
            }), 400

        connection = get_db_connection()
        if connection is None:
            return jsonify({
                "success": False,
                "message": "Login is temporarily unavailable.",
            }), 503

        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT id, email, password_hash
            FROM admins
            WHERE email = %s
            """,
            (email,),
        )
        admin = cursor.fetchone()

        if admin is None:
            return jsonify({
                "success": False,
                "message": "Invalid email or password",
            }), 401

        admin_id, admin_email, stored_password = admin
        if isinstance(stored_password, bytes):
            stored_password = stored_password.decode("utf-8")

        password_valid = bcrypt.checkpw(
            password.encode("utf-8"),
            stored_password.encode("utf-8"),
        )

        if not password_valid:
            return jsonify({
                "success": False,
                "message": "Invalid email or password",
            }), 401

        record_activity(
            cursor,
            int(admin_id),
            "Authentication",
            "Admin Login",
            "Administrator signed in.",
            entity_type="admin",
            entity_id=admin_id,
        )
        connection.commit()

        session.clear()
        session.permanent = remember_me
        session["admin_id"] = int(admin_id)
        session["admin_email"] = admin_email

        return jsonify({
            "success": True,
            "message": "Login successful",
            "admin": {
                "id": int(admin_id),
                "email": admin_email,
            },
        }), 200

    except Exception as error:
        current_app.logger.error(
            "Admin login failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Login could not be completed.",
        }), 500

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()


@auth.route("/check-session", methods=["GET"])
def check_session():
    admin_id = session.get("admin_id")
    admin_email = session.get("admin_email")

    if admin_id is None:
        return jsonify({
            "success": False,
            "authenticated": False,
            "message": "No active session",
        }), 401

    return jsonify({
        "success": True,
        "authenticated": True,
        "admin": {
            "id": admin_id,
            "email": admin_email,
        },
    }), 200


@auth.route("/logout", methods=["POST"])
def logout():
    admin_id = session.get("admin_id")
    session.clear()
    activity_recorded = True
    connection = None
    cursor = None

    if admin_id is not None:
        connection = get_db_connection()
        if connection is None:
            activity_recorded = False
            current_app.logger.error(
                "Admin logout completed without an Activity Log entry because "
                "the database is unavailable."
            )
        else:
            try:
                cursor = connection.cursor()
                record_activity(
                    cursor,
                    admin_id,
                    "Authentication",
                    "Admin Logout",
                    "Administrator signed out.",
                    entity_type="admin",
                    entity_id=admin_id,
                )
                connection.commit()
            except MySQLDatabaseError as error:
                connection.rollback()
                activity_recorded = False
                current_app.logger.error(
                    "Admin logout Activity Log entry failed (database code %s).",
                    error.errno,
                )
            finally:
                if cursor is not None:
                    cursor.close()
                connection.close()

    return jsonify({
        "success": True,
        "message": (
            "Logged out successfully."
            if activity_recorded
            else "Logged out successfully; the activity record could not be saved."
        ),
        "activity_recorded": activity_recorded,
    }), 200
