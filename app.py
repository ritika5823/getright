"""GetRight application entry point."""

import os
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Blueprint, Flask, abort, flash, jsonify, redirect, render_template, send_from_directory, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import RequestEntityTooLarge

from backend.models import InventoryItem, Message, Notification, User, db, init_database
from backend.utils import current_user, login_required
from config import default_settings

csrf = CSRFProtect()
main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    from backend.analytics import public_counts

    return render_template("index.html", counts=public_counts())


@main_bp.route("/dashboard")
@login_required
def dashboard():
    from backend.analytics import dashboard_context

    user = current_user()
    return render_template("dashboard.html", **dashboard_context(user))


@main_bp.route("/health")
def health():
    return jsonify({"status": "ok"})


@main_bp.route("/media/<path:filename>")
@login_required
def media(filename):
    root = Path(current_app_upload()).resolve()
    target = (root / filename).resolve()
    if root not in target.parents or not target.is_file():
        abort(404)
    return send_from_directory(root, filename)


def current_app_upload():
    from flask import current_app

    return current_app.config["UPLOAD_FOLDER"]


def format_inr(value):
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return "—"
    return f"₹{number:,.2f}"


def format_ist(value):
    if isinstance(value, datetime):
        return (value + timedelta(hours=5, minutes=30)).strftime("%d %b %Y, %H:%M IST")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return "—"


def create_app(test_config=None):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.update(default_settings())
    if test_config:
        app.config.update(test_config)
    engine_options = dict(app.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {})
    connect_args = dict(engine_options.get("connect_args") or {})
    connect_args.setdefault("check_same_thread", False)
    connect_args.setdefault("timeout", 30)
    engine_options["connect_args"] = connect_args
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options

    db.init_app(app)
    csrf.init_app(app)
    app.jinja_env.filters["inr"] = format_inr
    app.jinja_env.filters["ist"] = format_ist

    from backend.auth import auth_bp
    from backend.inventory import inventory_bp
    from backend.messaging import messaging_bp
    from backend.requests import requests_bp
    from backend.supplier import supplier_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(requests_bp)
    app.register_blueprint(supplier_bp)
    app.register_blueprint(messaging_bp)

    @app.context_processor
    def inject_account():
        user = current_user()
        unread_messages = 0
        unread_notifications = 0
        recent_notifications = []
        if user is not None:
            unread_messages = Message.query.filter_by(recipient_id=user.id, is_read=False).count()
            unread_notifications = Notification.query.filter_by(user_id=user.id, is_read=False).count()
            recent_notifications = Notification.query.filter_by(user_id=user.id).order_by(Notification.created_at.desc()).limit(6).all()
        return {
            "current_user": user,
            "unread_messages": unread_messages,
            "unread_notifications": unread_notifications,
            "recent_notifications": recent_notifications,
        }

    @app.errorhandler(CSRFError)
    def handle_csrf(_error):
        flash("The form expired. Please submit it again.", "error")
        return redirect(url_for("main.index"))

    @app.errorhandler(RequestEntityTooLarge)
    def handle_large(_error):
        return render_template("error.html", code=413, message="That file is larger than the 8 MB upload limit."), 413

    @app.errorhandler(403)
    def handle_forbidden(_error):
        return render_template("error.html", code=403, message="You do not have permission to view or change that record."), 403

    @app.errorhandler(404)
    def handle_missing(_error):
        return render_template("error.html", code=404, message="That page does not exist."), 404

    @app.errorhandler(SQLAlchemyError)
    def handle_database(error):
        db.session.rollback()
        app.logger.exception("Database error: %s", error)
        return render_template("error.html", code=500, message="The database could not complete that operation. Nothing partial was saved."), 500

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    init_database(app)
    if not app.config.get("TESTING"):
        with app.app_context():
            if User.query.first() is None:
                from seed import seed_data

                seed_data()
    if app.config.get("USING_DEFAULT_SECRET") and not app.config.get("TESTING"):
        app.logger.warning("SECRET_KEY is using the local development default. Set SECRET_KEY in .env before a shared deployment.")
    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    print(f"GetRight running at http://127.0.0.1:{port}")
    application.run(host="127.0.0.1", port=port, debug=debug, use_reloader=False)
