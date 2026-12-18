"""Shared validation, storage, and request helpers."""

import os
import re
import uuid
from datetime import date, datetime, timezone
from functools import wraps
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from urllib.parse import urlparse

from flask import current_app, flash, redirect, request, session, url_for
from werkzeug.utils import secure_filename

BUSINESS_TYPES = (
    ("factory", "Factory"),
    ("supplier", "Industrial Supplier"),
    ("dealer", "Spare Parts Dealer"),
    ("repair_shop", "Repair Shop"),
)
ROLE_LABELS = dict(BUSINESS_TYPES)
CONDITIONS = ("New", "Refurbished", "Used")
PRIORITIES = ("CRITICAL", "URGENT", "NORMAL")
REQUEST_STATUSES = ("Open", "Offer Received", "Accepted", "Rejected", "Fulfilled", "Cancelled")
OPEN_REQUEST_STATUSES = ("Open", "Offer Received")
ACTIVE_REQUEST_STATUSES = ("Open", "Offer Received", "Accepted")
CATEGORY_SUGGESTIONS = (
    "Bearings",
    "Electric Motors",
    "Drives & Automation",
    "Switchgear",
    "Sensors",
    "Hydraulics",
    "Pneumatics",
    "Seals & Gaskets",
    "Power Transmission",
    "Pumps",
    "Filters",
    "Fasteners",
    "Lubricants",
    "Gears & Gearboxes",
    "Couplings",
)
AREA_SUGGESTIONS = (
    "Nagpur",
    "Hingna MIDC",
    "Butibori MIDC",
    "MIHAN",
    "Amravati",
    "Wardha",
    "Chandrapur",
    "Akola",
    "Yavatmal",
    "Kamptee",
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth.login", next=requested_path()))
        return view(*args, **kwargs)

    return wrapped


def requested_path():
    if request.query_string:
        path = request.full_path
        return path[:-1] if path.endswith("?") else path
    return request.path


def safe_next(target):
    if not target:
        return None
    parts = urlparse(target.strip())
    if parts.scheme or parts.netloc:
        return None
    path = parts.path or ""
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        return None
    query = f"?{parts.query}" if parts.query else ""
    return path + query


def redirect_back(fallback):
    ref = request.referrer
    if ref:
        parts = urlparse(ref)
        if not parts.netloc or parts.netloc == request.host:
            target = safe_next((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
            if target:
                return redirect(target)
    return redirect(fallback)


def current_user():
    from backend.models import User, db

    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    if user is None:
        session.clear()
    return user


def role_label(business_type):
    return ROLE_LABELS.get(business_type, business_type or "Business")


def clean_text(value, limit):
    text = re.sub(r"\s+", " ", (value or "").strip())
    return text[:limit]


def validate_email(value):
    email = (value or "").strip().lower()
    if not email:
        return None, "Email is required."
    if len(email) > 180 or not _EMAIL.match(email):
        return None, "Enter a valid email address."
    return email, None


def validate_phone(value):
    raw = (value or "").strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 10 or len(digits) > 15:
        return None, "Enter a phone number with 10 to 15 digits."
    return raw[:30], None


def validate_password(value, required=True):
    password = value or ""
    if not password and not required:
        return "", None
    if len(password) < 8:
        return None, "Password must be at least 8 characters."
    if len(password) > 128:
        return None, "Password is too long."
    return password, None


def parse_coordinate(value, kind):
    raw = (value or "").strip()
    if raw == "":
        return None, None
    try:
        number = float(raw)
    except ValueError:
        return None, f"Enter a numeric {kind}."
    if kind == "latitude" and not -90 <= number <= 90:
        return None, "Latitude must be between -90 and 90."
    if kind == "longitude" and not -180 <= number <= 180:
        return None, "Longitude must be between -180 and 180."
    return round(number, 6), None


def parse_coordinate_pair(lat_value, lng_value):
    errors = {}
    latitude, lat_error = parse_coordinate(lat_value, "latitude")
    longitude, lng_error = parse_coordinate(lng_value, "longitude")
    if lat_error:
        errors["latitude"] = lat_error
    if lng_error:
        errors["longitude"] = lng_error
    if not errors and ((latitude is None) ^ (longitude is None)):
        errors["latitude"] = "Enter both latitude and longitude, or leave both blank."
    return latitude, longitude, errors


def parse_quantity(value, label="Quantity"):
    raw = str(value or "").strip()
    if raw == "":
        return None, f"{label} is required."
    try:
        number = int(float(raw)) if re.fullmatch(r"\d+\.0+", raw) else int(raw)
    except ValueError:
        return None, f"{label} must be a whole number."
    if number < 0:
        return None, f"{label} cannot be negative."
    if number > 1_000_000:
        return None, f"{label} is too large."
    return number, None


def parse_price(value):
    raw = (value or "").strip().replace(",", "").replace("₹", "")
    if raw == "":
        return 0.0, None
    try:
        number = round(float(raw), 2)
    except ValueError:
        return None, "Enter a valid price."
    if number < 0:
        return None, "Price cannot be negative."
    if number > 100_000_000:
        return None, "Price is too large."
    return number, None


def parse_date(value):
    raw = (value or "").strip()
    if not raw:
        return None, "Required date is needed."
    try:
        return date.fromisoformat(raw), None
    except ValueError:
        return None, "Enter the required date as YYYY-MM-DD."


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0
    phi1, phi2 = radians(float(lat1)), radians(float(lat2))
    d_phi = radians(float(lat2) - float(lat1))
    d_lambda = radians(float(lon2) - float(lon1))
    a = sin(d_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(d_lambda / 2) ** 2
    return 2 * radius * asin(sqrt(a))


def form_checked(name):
    return "1" in request.form.getlist(name)


def header_matches(extension, header):
    if extension in {".jpg", ".jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    if extension == ".png":
        return header.startswith(b"\x89PNG")
    if extension == ".gif":
        return header.startswith((b"GIF87a", b"GIF89a"))
    if extension == ".webp":
        return len(header) >= 12 and header[0:4] == b"RIFF" and header[8:12] == b"WEBP"
    if extension == ".pdf":
        return header.startswith(b"%PDF")
    if extension == ".xlsx":
        return header.startswith(b"PK\x03\x04")
    if extension == ".csv":
        return b"\x00" not in header
    return False


def save_upload(storage, folder_name, allowed, max_bytes):
    if storage is None or not getattr(storage, "filename", ""):
        return None
    original = secure_filename(storage.filename)
    if not original:
        raise ValueError("The file name is not valid.")
    extension = Path(original).suffix.lower()
    if extension not in allowed:
        allowed_text = ", ".join(sorted(allowed))
        raise ValueError(f"This file type is not allowed. Use one of: {allowed_text}.")
    storage.seek(0, os.SEEK_END)
    size = storage.tell()
    storage.seek(0)
    if size <= 0:
        raise ValueError("The uploaded file is empty.")
    if size > max_bytes:
        raise ValueError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")
    header = storage.read(16)
    storage.seek(0)
    if not header_matches(extension, header):
        raise ValueError("The file contents do not match its extension.")
    filename = f"{uuid.uuid4().hex}{extension}"
    root = Path(current_app.config["UPLOAD_FOLDER"])
    destination = root / folder_name / filename
    destination.parent.mkdir(parents=True, exist_ok=True)
    storage.save(destination)
    return f"{folder_name}/{filename}"


def delete_upload(relative_path):
    if not relative_path:
        return
    root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target = (root / relative_path).resolve()
    if root in target.parents and target.is_file():
        target.unlink()
