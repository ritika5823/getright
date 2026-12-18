"""Inventory CRUD, spreadsheet import, and part search."""

import csv
import io
import re

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import or_
from sqlalchemy.orm import contains_eager

from backend.matching_engine import distance_km, item_to_dict, rank_matches
from backend.models import InventoryItem, User, db
from backend.utils import (
    AREA_SUGGESTIONS,
    BUSINESS_TYPES,
    CATEGORY_SUGGESTIONS,
    CONDITIONS,
    clean_text,
    current_user,
    delete_upload,
    form_checked,
    login_required,
    parse_coordinate_pair,
    redirect_back,
    parse_price,
    parse_quantity,
    save_upload,
    utcnow,
)

inventory_bp = Blueprint("inventory", __name__)

IMPORT_FIELDS = [
    "part_name",
    "part_number",
    "manufacturer",
    "category",
    "description",
    "specifications",
    "quantity",
    "condition",
    "price",
    "location",
    "available",
]
HEADER_ALIASES = {
    "part name": "part_name",
    "name": "part_name",
    "sku": "part_number",
    "part no": "part_number",
    "part number": "part_number",
    "part no.": "part_number",
    "mfr": "manufacturer",
    "brand": "manufacturer",
    "make": "manufacturer",
    "qty": "quantity",
    "quantity available": "quantity",
    "spec": "specifications",
    "specs": "specifications",
    "specification": "specifications",
    "technical specifications": "specifications",
    "unit price": "price",
    "rate": "price",
    "in stock": "available",
    "is available": "available",
    "availability": "available",
    "desc": "description",
}


def canonical_condition(value):
    text = str(value or "").strip().casefold()
    if not text or text == "nan":
        return "New"
    for condition in CONDITIONS:
        if condition.casefold() == text:
            return condition
    return None


def clean_part_fields(data):
    errors = {}
    part_name = clean_text(data.get("part_name"), 200)
    if len(part_name) < 2:
        errors["part_name"] = "Part name is required."
    quantity, quantity_error = parse_quantity(data.get("quantity"))
    if quantity_error:
        errors["quantity"] = quantity_error
    price, price_error = parse_price("" if data.get("price") is None else str(data.get("price")))
    if price_error:
        errors["price"] = price_error
    condition = canonical_condition(data.get("condition"))
    if condition is None:
        errors["condition"] = "Condition must be New, Refurbished, or Used."
        condition = "New"
    latitude, longitude, coordinate_errors = parse_coordinate_pair(data.get("latitude"), data.get("longitude"))
    errors.update(coordinate_errors)
    cleaned = {
        "part_name": part_name,
        "part_number": clean_text(data.get("part_number"), 80),
        "manufacturer": clean_text(data.get("manufacturer"), 120),
        "category": clean_text(data.get("category"), 80),
        "description": clean_text(data.get("description"), 4000),
        "specifications": clean_text(data.get("specifications"), 4000),
        "quantity": quantity,
        "condition": condition,
        "price": price,
        "location": clean_text(data.get("location"), 180),
        "latitude": latitude,
        "longitude": longitude,
    }
    return cleaned, errors


def apply_part(item, cleaned, user):
    item.part_name = cleaned["part_name"]
    item.part_number = cleaned["part_number"]
    item.manufacturer = cleaned["manufacturer"]
    item.category = cleaned["category"]
    item.description = cleaned["description"]
    item.specifications = cleaned["specifications"]
    item.quantity = cleaned["quantity"]
    item.condition = cleaned["condition"]
    item.price = cleaned["price"]
    item.location = cleaned["location"] or f"{user.industrial_area}, {user.city}"
    item.latitude = user.latitude if cleaned["latitude"] is None else cleaned["latitude"]
    item.longitude = user.longitude if cleaned["longitude"] is None else cleaned["longitude"]
    item.is_available = item.quantity > 0 and cleaned.get("is_available", True)
    item.updated_at = utcnow()


def own_part(part_id, user):
    item = db.session.get(InventoryItem, part_id)
    if item is None:
        abort(404)
    if item.owner_id != user.id:
        abort(403)
    return item


def part_form_values(item=None):
    if item is None:
        return {"condition": "New", "quantity": 1, "available": "1"}
    return {
        "part_name": item.part_name,
        "part_number": item.part_number,
        "manufacturer": item.manufacturer,
        "category": item.category,
        "description": item.description,
        "specifications": item.specifications,
        "quantity": item.quantity,
        "condition": item.condition,
        "price": item.price,
        "location": item.location,
        "latitude": "" if item.latitude is None else item.latitude,
        "longitude": "" if item.longitude is None else item.longitude,
        "available": "1" if item.is_available else "0",
    }


def suggestions():
    categories = [row[0] for row in db.session.query(InventoryItem.category).distinct().all() if row[0]]
    merged = list(dict.fromkeys([*categories, *CATEGORY_SUGGESTIONS]))
    return merged


@inventory_bp.route("/inventory")
@login_required
def inventory():
    user = current_user()
    term = (request.args.get("q") or "").strip()
    condition = (request.args.get("condition") or "").strip()
    availability = request.args.get("availability") or "all"
    query = InventoryItem.query.filter_by(owner_id=user.id)
    if term:
        like = f"%{term.replace('%', '').replace('_', '')}%"
        query = query.filter(or_(
            InventoryItem.part_name.ilike(like),
            InventoryItem.part_number.ilike(like),
            InventoryItem.manufacturer.ilike(like),
            InventoryItem.category.ilike(like),
            InventoryItem.description.ilike(like),
            InventoryItem.location.ilike(like),
        ))
    if condition in CONDITIONS:
        query = query.filter_by(condition=condition)
    if availability == "available":
        query = query.filter(InventoryItem.is_available.is_(True), InventoryItem.quantity > 0)
    elif availability == "unavailable":
        query = query.filter(or_(InventoryItem.is_available.is_(False), InventoryItem.quantity <= 0))
    parts = query.order_by(InventoryItem.updated_at.desc()).all()
    return render_template(
        "inventory.html",
        parts=parts,
        conditions=CONDITIONS,
        filters={"q": term, "condition": condition, "availability": availability},
    )


@inventory_bp.route("/inventory/add", methods=["GET", "POST"])
@login_required
def add_part():
    user = current_user()
    errors = {}
    form = part_form_values()
    if request.method == "POST":
        form = request.form
        cleaned, errors = clean_part_fields(request.form)
        cleaned["is_available"] = form_checked("available") and (cleaned["quantity"] or 0) > 0
        image_path = None
        if not errors and request.files.get("image") and request.files["image"].filename:
            try:
                image_path = save_upload(
                    request.files["image"],
                    "parts",
                    current_app_extensions("ALLOWED_IMAGE_EXTENSIONS"),
                    4 * 1024 * 1024,
                )
            except ValueError as exc:
                errors["image"] = str(exc)
        if not errors:
            if not cleaned["location"]:
                cleaned["location"] = f"{user.industrial_area}, {user.city}"
            duplicate = None
            if cleaned["part_number"]:
                duplicate = InventoryItem.query.filter_by(owner_id=user.id, part_number=cleaned["part_number"]).first()
            if duplicate:
                errors["part_number"] = "You already have a part with this part number. Edit that record or import to update it."
            else:
                item = InventoryItem(owner_id=user.id, image_path=image_path)
                apply_part(item, cleaned, user)
                item.created_at = utcnow()
                db.session.add(item)
                db.session.commit()
                flash(f"{item.part_name} added to your inventory.", "success")
                return redirect(url_for("inventory.inventory"))
    return render_template("add_part.html", errors=errors, form=form, part=None, conditions=CONDITIONS, categories=suggestions(), areas=AREA_SUGGESTIONS)


@inventory_bp.route("/inventory/<int:part_id>/edit", methods=["GET", "POST"])
@login_required
def edit_part(part_id):
    user = current_user()
    item = own_part(part_id, user)
    errors = {}
    form = part_form_values(item)
    if request.method == "POST":
        form = request.form
        cleaned, errors = clean_part_fields(request.form)
        cleaned["is_available"] = form_checked("available") and (cleaned["quantity"] or 0) > 0
        if cleaned["part_number"]:
            duplicate = InventoryItem.query.filter(
                InventoryItem.owner_id == user.id,
                InventoryItem.part_number == cleaned["part_number"],
                InventoryItem.id != item.id,
            ).first()
            if duplicate:
                errors["part_number"] = "Another part in your inventory already uses this part number."
        if not errors and request.files.get("image") and request.files["image"].filename:
            try:
                image_path = save_upload(
                    request.files["image"],
                    "parts",
                    current_app_extensions("ALLOWED_IMAGE_EXTENSIONS"),
                    4 * 1024 * 1024,
                )
            except ValueError as exc:
                errors["image"] = str(exc)
            else:
                delete_upload(item.image_path)
                item.image_path = image_path
        if request.form.get("remove_image") == "1" and not errors:
            delete_upload(item.image_path)
            item.image_path = None
        if not errors:
            if cleaned["latitude"] is None and not (request.form.get("latitude") or "").strip():
                cleaned["latitude"] = item.latitude
                cleaned["longitude"] = item.longitude
            apply_part(item, cleaned, user)
            db.session.commit()
            flash(f"{item.part_name} updated.", "success")
            return redirect(url_for("inventory.inventory"))
    return render_template("add_part.html", errors=errors, form=form, part=item, conditions=CONDITIONS, categories=suggestions(), areas=AREA_SUGGESTIONS)


@inventory_bp.route("/inventory/<int:part_id>/delete", methods=["POST"])
@login_required
def delete_part(part_id):
    user = current_user()
    item = own_part(part_id, user)
    from backend.models import Offer

    Offer.query.filter_by(inventory_id=item.id).update({Offer.inventory_id: None})
    delete_upload(item.image_path)
    name = item.part_name
    db.session.delete(item)
    db.session.commit()
    flash(f"{name} was deleted from your inventory.", "success")
    return redirect(url_for("inventory.inventory"))


@inventory_bp.route("/inventory/<int:part_id>/quantity", methods=["POST"])
@login_required
def update_quantity(part_id):
    user = current_user()
    item = own_part(part_id, user)
    quantity, error = parse_quantity(request.form.get("quantity"))
    if error:
        flash(error, "error")
        return redirect(url_for("inventory.inventory"))
    item.quantity = quantity
    item.is_available = quantity > 0 and item.is_available
    if quantity == 0:
        item.is_available = False
    item.updated_at = utcnow()
    db.session.commit()
    flash(f"Quantity for {item.part_name} is now {quantity}.", "success")
    return redirect_back(url_for("inventory.inventory"))


@inventory_bp.route("/inventory/<int:part_id>/availability", methods=["POST"])
@login_required
def update_availability(part_id):
    user = current_user()
    item = own_part(part_id, user)
    item.is_available = form_checked("available") and item.quantity > 0
    item.updated_at = utcnow()
    db.session.commit()
    state = "available" if item.is_available else "unavailable"
    flash(f"{item.part_name} marked {state}.", "success")
    return redirect_back(url_for("inventory.inventory"))


@inventory_bp.route("/inventory/export.csv")
@login_required
def export_inventory():
    user = current_user()
    parts = InventoryItem.query.filter_by(owner_id=user.id).order_by(InventoryItem.part_name).all()
    return csv_response(parts, "getright-inventory.csv")


@inventory_bp.route("/inventory/template.csv")
@login_required
def inventory_template():
    return csv_response([], "getright-inventory-template.csv")


def csv_response(parts, filename):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(IMPORT_FIELDS)
    for item in parts:
        writer.writerow([
            item.part_name,
            item.part_number,
            item.manufacturer,
            item.category,
            item.description,
            item.specifications,
            item.quantity,
            item.condition,
            float(item.price or 0),
            item.location,
            "yes" if item.is_available else "no",
        ])
    payload = buffer.getvalue().encode("utf-8-sig")
    return Response(payload, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


@inventory_bp.route("/inventory/import", methods=["POST"])
@login_required
def import_inventory():
    user = current_user()
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Choose a CSV or Excel file to import.", "error")
        return redirect(url_for("inventory.inventory"))
    try:
        stored = save_upload(upload, "inventory", current_app_extensions("ALLOWED_SHEET_EXTENSIONS"), 2 * 1024 * 1024)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("inventory.inventory"))
    from pathlib import Path
    from flask import current_app

    path = Path(current_app.config["UPLOAD_FOLDER"]) / stored
    try:
        frame = read_sheet(path)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("inventory.inventory"))
    created, updated, errors = import_frame(user, frame)
    db.session.commit()
    flash(f"Import finished. {created} added, {updated} updated.", "success" if not errors else "warning")
    for message in errors[:12]:
        flash(message, "error")
    if len(errors) > 12:
        flash(f"{len(errors) - 12} more row errors were not listed.", "error")
    return redirect(url_for("inventory.inventory"))


def current_app_extensions(name):
    from flask import current_app

    return current_app.config[name]


def read_sheet(path):
    import pandas as pd

    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        elif suffix == ".xlsx":
            frame = pd.read_excel(path, dtype=str, keep_default_na=False, engine="openpyxl")
        else:
            raise ValueError("Upload a .csv or .xlsx file.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The spreadsheet could not be read. Save it as UTF-8 CSV or .xlsx.") from exc
    if frame.empty and len(frame.columns) == 0:
        raise ValueError("The spreadsheet has no header row.")
    renamed = {}
    for column in frame.columns:
        key = re.sub(r"\s+", " ", str(column).strip().lower().replace("_", " "))
        renamed[column] = HEADER_ALIASES.get(key, key.replace(" ", "_"))
    frame = frame.rename(columns=renamed)
    if "part_name" not in frame.columns:
        raise ValueError("The file needs a part_name column.")
    if len(frame) > 2000:
        raise ValueError("Import a maximum of 2000 rows at a time.")
    return frame


def parse_available_cell(value):
    text = str(value or "").strip().lower()
    if text in {"", "nan", "none"}:
        return True, None
    if text in {"1", "y", "yes", "true", "available", "in stock"}:
        return True, None
    if text in {"0", "n", "no", "false", "unavailable", "out of stock"}:
        return False, None
    return None, "availability must be yes or no."


def import_frame(user, frame):
    created = 0
    updated = 0
    errors = []
    for index, row in frame.iterrows():
        payload = {field: row.get(field, "") for field in IMPORT_FIELDS}
        available, available_error = parse_available_cell(payload.get("available"))
        cleaned, field_errors = clean_part_fields(payload)
        if available_error:
            field_errors["available"] = available_error
        if field_errors:
            joined = "; ".join(field_errors.values())
            errors.append(f"Row {index + 2}: {joined}")
            continue
        cleaned["is_available"] = bool(available) and cleaned["quantity"] > 0
        if not cleaned["location"]:
            cleaned["location"] = f"{user.industrial_area}, {user.city}"
        existing = None
        if cleaned["part_number"]:
            existing = InventoryItem.query.filter_by(owner_id=user.id, part_number=cleaned["part_number"]).first()
        if existing:
            apply_part(existing, cleaned, user)
            updated += 1
        else:
            item = InventoryItem(owner_id=user.id)
            apply_part(item, cleaned, user)
            item.created_at = utcnow()
            db.session.add(item)
            created += 1
    return created, updated, errors


def clean_filter(value):
    return (value or "").replace("%", "").replace("_", "").strip()


def parsed_price_filter(value, label):
    raw = (value or "").strip()
    if not raw:
        return None, None
    number, error = parse_price(raw)
    if error:
        return None, f"{label}: {error}"
    return number, None


@inventory_bp.route("/find")
@login_required
def find_parts():
    user = current_user()
    args = request.args
    errors = []
    filters = {
        "q": clean_filter(args.get("q")),
        "part_name": clean_filter(args.get("part_name")),
        "part_number": clean_filter(args.get("part_number")),
        "manufacturer": clean_filter(args.get("manufacturer")),
        "category": clean_filter(args.get("category")),
        "description": clean_filter(args.get("description")),
        "location": clean_filter(args.get("location")),
        "availability": args.get("availability") or "available",
        "condition": args.get("condition") or "",
        "supplier_type": args.get("supplier_type") or "",
        "min_price": (args.get("min_price") or "").strip(),
        "max_price": (args.get("max_price") or "").strip(),
        "max_distance": (args.get("max_distance") or "").strip(),
    }
    min_price, min_error = parsed_price_filter(filters["min_price"], "Minimum price")
    max_price, max_error = parsed_price_filter(filters["max_price"], "Maximum price")
    if min_error:
        errors.append(min_error)
    if max_error:
        errors.append(max_error)
    max_distance = None
    if filters["max_distance"]:
        try:
            max_distance = float(filters["max_distance"])
            if max_distance < 0:
                raise ValueError
        except ValueError:
            errors.append("Maximum distance must be a positive number of kilometres.")
            max_distance = None
    origin = (user.latitude, user.longitude) if user.latitude is not None and user.longitude is not None else None
    distance_note = ""
    if max_distance is not None and origin is None:
        distance_note = "Distance is hidden until both your profile and the supplier have coordinates."
        max_distance = None

    query = InventoryItem.query.join(User, InventoryItem.owner_id == User.id).options(contains_eager(InventoryItem.owner))
    if filters["availability"] == "available":
        query = query.filter(InventoryItem.is_available.is_(True), InventoryItem.quantity > 0)
    elif filters["availability"] == "unavailable":
        query = query.filter(or_(InventoryItem.is_available.is_(False), InventoryItem.quantity <= 0))
    if filters["condition"] in CONDITIONS:
        query = query.filter(InventoryItem.condition == filters["condition"])
    if filters["supplier_type"] in dict(BUSINESS_TYPES):
        query = query.filter(User.business_type == filters["supplier_type"])
    if filters["category"]:
        query = query.filter(InventoryItem.category.ilike(f"%{filters['category']}%"))
    if filters["location"]:
        like = f"%{filters['location']}%"
        query = query.filter(or_(InventoryItem.location.ilike(like), User.city.ilike(like), User.industrial_area.ilike(like)))
    if filters["manufacturer"]:
        query = query.filter(InventoryItem.manufacturer.ilike(f"%{filters['manufacturer']}%"))
    if min_price is not None:
        query = query.filter(InventoryItem.price >= min_price)
    if max_price is not None:
        query = query.filter(InventoryItem.price <= max_price)

    rows = [item_to_dict(item) for item in query.all()]
    for row in rows:
        distance = distance_km(origin, row)
        row["distance_km"] = round(distance, 1) if distance is not None else None
    if max_distance is not None:
        rows = [row for row in rows if row["distance_km"] is not None and row["distance_km"] <= max_distance]
        if origin and not rows:
            distance_note = distance_note or "No listings inside that distance had coordinates."

    part_name = filters["part_name"] or filters["q"]
    part_number = filters["part_number"]
    if not part_number and re.search(r"\d{3,}", filters["q"]):
        part_number = filters["q"]
    search_query = {
        "part_name": part_name,
        "part_number": part_number,
        "manufacturer": filters["manufacturer"],
        "category": filters["category"],
        "description": filters["description"] or filters["q"],
        "specifications": "",
        "quantity": 1,
    }
    text_search = any(filters[key] for key in ("q", "part_name", "part_number", "description"))
    grouped = {"exact": [], "probable": [], "possible": []}
    browse = []
    truncated = False
    if text_search and not errors:
        ranked = rank_matches(
            search_query,
            rows,
            origin=origin,
            require_available=filters["availability"] == "available",
        )
        truncated = len(ranked) > 200
        ranked = ranked[:200]
        for row in ranked:
            grouped[row["tier"]].append(row)
    else:
        browse = sorted(rows, key=lambda row: (row["distance_km"] is None, row["distance_km"] or 0, row["part_name"]))
        truncated = len(browse) > 200
        browse = browse[:200]

    return render_template(
        "find_parts.html",
        filters=filters,
        errors=errors,
        grouped=grouped,
        browse=browse,
        text_search=text_search,
        truncated=truncated,
        distance_note=distance_note,
        conditions=CONDITIONS,
        business_types=BUSINESS_TYPES,
        categories=suggestions(),
        result_count=sum(len(grouped[key]) for key in grouped) if text_search else len(browse),
    )
