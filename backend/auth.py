"""Registration, login, logout, and profile editing."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from backend.models import User, db
from backend.utils import (
    BUSINESS_TYPES,
    clean_text,
    current_user,
    login_required,
    parse_coordinate_pair,
    safe_next,
    utcnow,
    validate_email,
    validate_password,
    validate_phone,
)

auth_bp = Blueprint("auth", __name__)


def validate_business(form, creating, existing=None):
    errors = {}
    cleaned = {
        "business_name": clean_text(form.get("business_name"), 180),
        "contact_person": clean_text(form.get("contact_person"), 120),
        "business_type": (form.get("business_type") or "").strip(),
        "city": clean_text(form.get("city"), 80),
        "industrial_area": clean_text(form.get("industrial_area"), 120),
        "address": clean_text(form.get("address"), 300),
    }
    if len(cleaned["business_name"]) < 2:
        errors["business_name"] = "Business name is required."
    if len(cleaned["contact_person"]) < 2:
        errors["contact_person"] = "Contact person is required."
    if cleaned["business_type"] not in dict(BUSINESS_TYPES):
        errors["business_type"] = "Select a business type."
    if len(cleaned["city"]) < 2:
        errors["city"] = "City is required."
    if len(cleaned["industrial_area"]) < 2:
        errors["industrial_area"] = "Industrial area is required."
    if len(cleaned["address"]) < 5:
        errors["address"] = "Enter the business address."

    email, email_error = validate_email(form.get("email"))
    if email_error:
        errors["email"] = email_error
    else:
        cleaned["email"] = email
        duplicate = User.query.filter_by(email=email).first()
        if duplicate and (existing is None or duplicate.id != existing.id):
            errors["email"] = "An account with this email is already registered."

    phone, phone_error = validate_phone(form.get("phone"))
    if phone_error:
        errors["phone"] = phone_error
    else:
        cleaned["phone"] = phone

    password, password_error = validate_password(form.get("password"), required=creating)
    confirm = form.get("confirm_password") or ""
    if password_error:
        errors["password"] = password_error
    elif password and password != confirm:
        errors["confirm_password"] = "Passwords do not match."
    else:
        cleaned["password"] = password

    latitude, longitude, coordinate_errors = parse_coordinate_pair(form.get("latitude"), form.get("longitude"))
    errors.update(coordinate_errors)
    cleaned["latitude"] = latitude
    cleaned["longitude"] = longitude
    return cleaned, errors


def apply_profile(user, cleaned, creating):
    user.business_name = cleaned["business_name"]
    user.contact_person = cleaned["contact_person"]
    user.email = cleaned["email"]
    user.phone = cleaned["phone"]
    user.business_type = cleaned["business_type"]
    user.city = cleaned["city"]
    user.industrial_area = cleaned["industrial_area"]
    user.address = cleaned["address"]
    user.latitude = cleaned["latitude"]
    user.longitude = cleaned["longitude"]
    user.updated_at = utcnow()
    if creating or cleaned.get("password"):
        user.password_hash = generate_password_hash(cleaned["password"])


def sign_in(user):
    session.clear()
    session["user_id"] = user.id
    session.permanent = True


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("main.dashboard"))
    errors = {}
    form = request.form if request.method == "POST" else {}
    if request.method == "POST":
        cleaned, errors = validate_business(form, creating=True)
        if not errors:
            user = User()
            apply_profile(user, cleaned, creating=True)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["email"] = "An account with this email is already registered."
            else:
                sign_in(user)
                flash("Account created. You can add inventory or post a request.", "success")
                return redirect(safe_next(request.form.get("next")) or url_for("main.dashboard"))
    return render_template("register.html", errors=errors, form=form, business_types=BUSINESS_TYPES, next_url=request.args.get("next", ""))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("main.dashboard"))
    errors = {}
    form = request.form if request.method == "POST" else {}
    next_url = request.args.get("next") or request.form.get("next") or ""
    if request.method == "POST":
        email, email_error = validate_email(form.get("email"))
        password = form.get("password") or ""
        if email_error:
            errors["email"] = email_error
        if not password:
            errors["password"] = "Password is required."
        if not errors:
            user = User.query.filter_by(email=email).first()
            if user is None or not check_password_hash(user.password_hash, password):
                errors["password"] = "Invalid email or password."
            else:
                sign_in(user)
                flash(f"Signed in as {user.business_name}.", "success")
                return redirect(safe_next(next_url) or url_for("main.dashboard"))
    return render_template("login.html", errors=errors, form=form, next_url=next_url)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("main.index"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()
    errors = {}
    if request.method == "POST":
        cleaned, errors = validate_business(request.form, creating=False, existing=user)
        if not errors:
            apply_profile(user, cleaned, creating=False)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["email"] = "An account with this email is already registered."
            else:
                flash("Profile updated.", "success")
                return redirect(url_for("auth.profile"))
        form = request.form
    else:
        form = {
            "business_name": user.business_name,
            "contact_person": user.contact_person,
            "email": user.email,
            "phone": user.phone,
            "business_type": user.business_type,
            "city": user.city,
            "industrial_area": user.industrial_area,
            "address": user.address,
            "latitude": "" if user.latitude is None else user.latitude,
            "longitude": "" if user.longitude is None else user.longitude,
        }
    return render_template("profile.html", errors=errors, form=form, business_types=BUSINESS_TYPES, user=user)
