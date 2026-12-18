"""Emergency requests, supplier offers, and fulfilment."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy.orm import joinedload

from backend.matching_engine import item_to_dict, rank_matches
from backend.messaging import add_message, notify
from backend.models import Fulfilment, InventoryItem, Offer, PartRequest, db
from backend.utils import (
    AREA_SUGGESTIONS,
    CATEGORY_SUGGESTIONS,
    CONDITIONS,
    PRIORITIES,
    clean_text,
    current_user,
    login_required,
    parse_coordinate_pair,
    parse_date,
    parse_price,
    parse_quantity,
    save_upload,
    utcnow,
)

requests_bp = Blueprint("requests", __name__)


def load_request(request_id):
    part_request = db.session.get(PartRequest, request_id)
    if part_request is None:
        abort(404)
    return part_request


def request_payload(part_request):
    return {
        "part_name": part_request.part_name,
        "part_number": part_request.part_number,
        "manufacturer": part_request.manufacturer,
        "category": part_request.category,
        "description": part_request.description,
        "specifications": part_request.specifications,
        "quantity": part_request.quantity_required,
    }


def request_origin(part_request):
    latitude = part_request.delivery_latitude
    longitude = part_request.delivery_longitude
    if latitude is None or longitude is None:
        latitude = part_request.requester.latitude
        longitude = part_request.requester.longitude
    if latitude is None or longitude is None:
        return None
    return latitude, longitude


def match_request(part_request, only_owner_id=None, exclude_owner=True):
    query = InventoryItem.query.options(joinedload(InventoryItem.owner))
    if only_owner_id:
        query = query.filter_by(owner_id=only_owner_id)
    rows = [item_to_dict(item) for item in query.all()]
    return rank_matches(
        request_payload(part_request),
        rows,
        origin=request_origin(part_request),
        exclude_owner_id=part_request.requester_id if exclude_owner else None,
        quantity_required=part_request.quantity_required,
    )


def group_tiers(results):
    grouped = {"exact": [], "probable": [], "possible": []}
    for row in results:
        grouped[row["tier"]].append(row)
    return grouped


def visible_offers(part_request, user):
    offers = Offer.query.filter_by(request_id=part_request.id).order_by(Offer.created_at.desc()).all()
    if part_request.requester_id == user.id:
        return offers
    return [offer for offer in offers if offer.supplier_id == user.id]


def refresh_request_status(part_request):
    if part_request.status in {"Accepted", "Fulfilled", "Cancelled", "Rejected"}:
        return
    pending = Offer.query.filter_by(request_id=part_request.id, status="pending").count()
    part_request.status = "Offer Received" if pending else "Open"
    part_request.updated_at = utcnow()


def validate_request(form, user):
    errors = {}
    part_name = clean_text(form.get("part_name"), 200)
    if len(part_name) < 2:
        errors["part_name"] = "Part name is required."
    quantity, quantity_error = parse_quantity(form.get("quantity_required"), "Quantity required")
    if quantity_error:
        errors["quantity_required"] = quantity_error
    elif quantity == 0:
        errors["quantity_required"] = "Quantity required must be at least 1."
    priority = (form.get("priority") or "").strip()
    if priority not in PRIORITIES:
        errors["priority"] = "Select a priority."
    required_date, date_error = parse_date(form.get("required_date"))
    if date_error:
        errors["required_date"] = date_error
    delivery = clean_text(form.get("delivery_location"), 200)
    if len(delivery) < 3:
        errors["delivery_location"] = "Delivery location is required."
    latitude, longitude, coordinate_errors = parse_coordinate_pair(form.get("delivery_latitude"), form.get("delivery_longitude"))
    errors.update({f"delivery_{key}" if key in coordinate_errors else key: value for key, value in coordinate_errors.items()})
    # parse_coordinate_pair uses latitude/longitude keys. Map them for the form.
    if "latitude" in coordinate_errors:
        errors["delivery_latitude"] = coordinate_errors["latitude"]
    if "longitude" in coordinate_errors:
        errors["delivery_longitude"] = coordinate_errors["longitude"]
    cleaned = {
        "part_name": part_name,
        "part_number": clean_text(form.get("part_number"), 80),
        "manufacturer": clean_text(form.get("manufacturer"), 120),
        "category": clean_text(form.get("category"), 80),
        "description": clean_text(form.get("description"), 4000),
        "specifications": clean_text(form.get("specifications"), 4000),
        "quantity_required": quantity,
        "delivery_location": delivery,
        "delivery_latitude": latitude if latitude is not None else user.latitude,
        "delivery_longitude": longitude if longitude is not None else user.longitude,
        "priority": priority,
        "required_date": required_date,
    }
    return cleaned, errors


def blank_request_form(user):
    return {
        "part_name": request.args.get("part_name", ""),
        "part_number": request.args.get("part_number", ""),
        "manufacturer": request.args.get("manufacturer", ""),
        "category": request.args.get("category", ""),
        "description": request.args.get("description", ""),
        "specifications": "",
        "quantity_required": request.args.get("quantity_required", 1),
        "delivery_location": f"{user.industrial_area}, {user.city}",
        "delivery_latitude": "" if user.latitude is None else user.latitude,
        "delivery_longitude": "" if user.longitude is None else user.longitude,
        "priority": "URGENT",
        "required_date": "",
    }


@requests_bp.route("/requests")
@login_required
def requests_home():
    user = current_user()
    tab = request.args.get("tab") or "mine"
    mine = PartRequest.query.filter_by(requester_id=user.id).order_by(PartRequest.created_at.desc()).all()
    market = PartRequest.query.filter(PartRequest.requester_id != user.id, PartRequest.status.in_(("Open", "Offer Received"))).order_by(PartRequest.created_at.desc()).all()
    sent = Offer.query.filter_by(supplier_id=user.id).order_by(Offer.created_at.desc()).all()
    received = Offer.query.join(PartRequest).filter(PartRequest.requester_id == user.id).order_by(Offer.created_at.desc()).all()
    return render_template(
        "requests.html",
        tab=tab,
        mine=mine,
        market=market,
        sent=sent,
        received=received,
        priorities=PRIORITIES,
    )


@requests_bp.route("/requests/new", methods=["GET", "POST"])
@login_required
def new_request():
    user = current_user()
    errors = {}
    form = blank_request_form(user) if request.method == "GET" else request.form
    if request.method == "POST":
        cleaned, errors = validate_request(request.form, user)
        document_path = None
        if not errors and request.files.get("document") and request.files["document"].filename:
            from flask import current_app

            try:
                document_path = save_upload(
                    request.files["document"],
                    "documents",
                    current_app.config["ALLOWED_DOCUMENT_EXTENSIONS"],
                    4 * 1024 * 1024,
                )
            except ValueError as exc:
                errors["document"] = str(exc)
        if not errors:
            part_request = PartRequest(requester_id=user.id, status="Open", document_path=document_path, **cleaned)
            db.session.add(part_request)
            db.session.flush()
            notified_suppliers = set()
            for match in match_request(part_request):
                supplier_id = match["owner_id"]
                if supplier_id not in notified_suppliers:
                    notify(
                        supplier_id,
                        f"New {part_request.priority.lower()} request for {part_request.part_name}.",
                        url_for("requests.request_detail", request_id=part_request.id),
                    )
                    notified_suppliers.add(supplier_id)
            db.session.commit()
            flash("Emergency request posted. Matching inventory is below.", "success")
            return redirect(url_for("requests.matches", request_id=part_request.id))
    categories = list(dict.fromkeys([
        *[row[0] for row in db.session.query(InventoryItem.category).distinct().all() if row[0]],
        *CATEGORY_SUGGESTIONS,
    ]))
    return render_template("requests.html", tab="new", form=form, errors=errors, priorities=PRIORITIES, categories=categories, areas=AREA_SUGGESTIONS, show_form=True)


@requests_bp.route("/requests/<int:request_id>")
@login_required
def request_detail(request_id):
    user = current_user()
    part_request = load_request(request_id)
    own_matches = []
    if part_request.requester_id != user.id and part_request.status in {"Open", "Offer Received"}:
        own_matches = match_request(part_request, only_owner_id=user.id, exclude_owner=False)
    my_stock = []
    if part_request.requester_id != user.id:
        my_stock = InventoryItem.query.filter_by(owner_id=user.id).order_by(InventoryItem.part_name).all()
    return render_template(
        "request_detail.html",
        part_request=part_request,
        offers=visible_offers(part_request, user),
        own_matches=own_matches,
        my_stock=my_stock,
        is_owner=part_request.requester_id == user.id,
        conditions=CONDITIONS,
    )


@requests_bp.route("/matches/<int:request_id>")
@login_required
def matches(request_id):
    user = current_user()
    part_request = load_request(request_id)
    results = match_request(part_request)
    return render_template(
        "matches.html",
        part_request=part_request,
        grouped=group_tiers(results),
        result_count=len(results),
        is_owner=part_request.requester_id == user.id,
    )


@requests_bp.route("/requests/<int:request_id>/cancel", methods=["POST"])
@login_required
def cancel_request(request_id):
    user = current_user()
    part_request = load_request(request_id)
    if part_request.requester_id != user.id:
        abort(403)
    if part_request.status in {"Accepted", "Fulfilled"}:
        flash("Accepted or fulfilled requests stay on record and cannot be cancelled.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    part_request.status = "Cancelled"
    part_request.updated_at = utcnow()
    for offer in Offer.query.filter_by(request_id=part_request.id, status="pending"):
        offer.status = "rejected"
        offer.updated_at = utcnow()
        notify(offer.supplier_id, f"Request for {part_request.part_name} was cancelled.", url_for("requests.request_detail", request_id=part_request.id))
    db.session.commit()
    flash("Request cancelled.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))


@requests_bp.route("/requests/<int:request_id>/reject", methods=["POST"])
@login_required
def reject_request(request_id):
    user = current_user()
    part_request = load_request(request_id)
    if part_request.requester_id != user.id:
        abort(403)
    if part_request.status in {"Accepted", "Fulfilled", "Cancelled"}:
        flash("This request can no longer be rejected.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    part_request.status = "Rejected"
    part_request.updated_at = utcnow()
    for offer in Offer.query.filter_by(request_id=part_request.id, status="pending"):
        offer.status = "rejected"
        offer.updated_at = utcnow()
        notify(offer.supplier_id, f"Your offer for {part_request.part_name} was rejected.", url_for("requests.request_detail", request_id=part_request.id))
    db.session.commit()
    flash("Request closed as rejected.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))


@requests_bp.route("/requests/<int:request_id>/fulfil", methods=["POST"])
@login_required
def fulfil_request(request_id):
    user = current_user()
    part_request = load_request(request_id)
    fulfilment = part_request.fulfilment
    if fulfilment is None or user.id not in {part_request.requester_id, fulfilment.supplier_id}:
        abort(403)
    if part_request.status != "Accepted":
        flash("Accept an offer before marking the request fulfilled.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    part_request.status = "Fulfilled"
    part_request.updated_at = utcnow()
    fulfilment.status = "completed"
    fulfilment.updated_at = utcnow()
    other_id = fulfilment.supplier_id if user.id == part_request.requester_id else part_request.requester_id
    notify(other_id, f"{part_request.part_name} was marked fulfilled.", url_for("requests.request_detail", request_id=part_request.id))
    add_message(user.id, other_id, f"The exchange for {part_request.part_name} is marked fulfilled.", subject="Request fulfilled", request_id=part_request.id, offer_id=fulfilment.offer_id)
    db.session.commit()
    flash("Fulfilment completed. Both businesses can see the updated status.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))


@requests_bp.route("/requests/<int:request_id>/offers", methods=["POST"])
@login_required
def create_offer(request_id):
    user = current_user()
    part_request = load_request(request_id)
    if part_request.requester_id == user.id:
        flash("You cannot offer against your own request.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    if part_request.status not in {"Open", "Offer Received"}:
        flash("This request is not accepting offers.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    quantity, quantity_error = parse_quantity(request.form.get("quantity_offered"), "Quantity offered")
    price, price_error = parse_price(request.form.get("price"))
    errors = [message for message in (quantity_error, price_error) if message]
    if quantity is not None and quantity < 1:
        errors.append("Offer at least one unit.")
    inventory = None
    inventory_id = request.form.get("inventory_id", type=int)
    if inventory_id:
        inventory = db.session.get(InventoryItem, inventory_id)
        if inventory is None or inventory.owner_id != user.id:
            abort(403)
        if quantity and inventory.quantity < quantity:
            errors.append(f"Your stock for {inventory.part_name} is {inventory.quantity}.")
        existing = Offer.query.filter_by(request_id=part_request.id, supplier_id=user.id, inventory_id=inventory.id, status="pending").first()
        if existing:
            errors.append("You already have a pending offer linked to that stock record.")
    if errors:
        for message in errors:
            flash(message, "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    note = clean_text(request.form.get("message"), 2000)
    offer = Offer(
        request_id=part_request.id,
        supplier_id=user.id,
        inventory_id=inventory.id if inventory else None,
        quantity_offered=quantity,
        price=price,
        message=note,
        status="pending",
    )
    db.session.add(offer)
    db.session.flush()
    if part_request.status == "Open":
        part_request.status = "Offer Received"
    part_request.updated_at = utcnow()
    body = note or f"Offer for {quantity} unit(s) of {part_request.part_name} at ₹{price:.2f} each."
    add_message(user.id, part_request.requester_id, body, subject=f"Offer: {part_request.part_name}", request_id=part_request.id, offer_id=offer.id)
    notify(part_request.requester_id, f"{user.business_name} offered {part_request.part_name}.", url_for("requests.request_detail", request_id=part_request.id))
    db.session.commit()
    flash("Offer submitted to the requester.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))


@requests_bp.route("/offers/<int:offer_id>/accept", methods=["POST"])
@login_required
def accept_offer(offer_id):
    user = current_user()
    offer = db.session.get(Offer, offer_id)
    if offer is None:
        abort(404)
    part_request = offer.request
    if part_request.requester_id != user.id:
        abort(403)
    if offer.status != "pending":
        flash("This offer is no longer pending.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    if part_request.status not in {"Open", "Offer Received"}:
        flash("This request is not open for acceptance.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    item = offer.inventory_item
    if item is not None and item.quantity < offer.quantity_offered:
        flash("The supplier no longer has enough stock reserved for this offer.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    if item is not None:
        item.quantity -= offer.quantity_offered
        item.is_available = item.quantity > 0
        item.updated_at = utcnow()
    offer.status = "accepted"
    offer.updated_at = utcnow()
    for other in Offer.query.filter_by(request_id=part_request.id, status="pending"):
        if other.id == offer.id:
            continue
        other.status = "rejected"
        other.updated_at = utcnow()
        notify(other.supplier_id, f"Another offer was accepted for {part_request.part_name}.", url_for("requests.request_detail", request_id=part_request.id))
    part_request.status = "Accepted"
    part_request.updated_at = utcnow()
    fulfilment = Fulfilment(
        request_id=part_request.id,
        offer_id=offer.id,
        supplier_id=offer.supplier_id,
        buyer_id=user.id,
        inventory_id=offer.inventory_id,
        quantity=offer.quantity_offered,
        price=offer.price,
        status="confirmed",
        notes="Stock was reserved when the offer was accepted." if item is not None else "Accepted without a linked inventory row.",
    )
    db.session.add(fulfilment)
    add_message(
        user.id,
        offer.supplier_id,
        f"We accept your offer of {offer.quantity_offered} x {part_request.part_name} at ₹{float(offer.price):.2f}.",
        subject="Offer accepted",
        request_id=part_request.id,
        offer_id=offer.id,
    )
    notify(offer.supplier_id, f"{user.business_name} accepted your offer for {part_request.part_name}.", url_for("requests.request_detail", request_id=part_request.id))
    db.session.commit()
    flash("Offer accepted. A fulfilment record is now visible to both businesses.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))


@requests_bp.route("/offers/<int:offer_id>/reject", methods=["POST"])
@login_required
def reject_offer(offer_id):
    user = current_user()
    offer = db.session.get(Offer, offer_id)
    if offer is None:
        abort(404)
    part_request = offer.request
    if user.id not in {part_request.requester_id, offer.supplier_id}:
        abort(403)
    if offer.status != "pending":
        flash("This offer is no longer pending.", "error")
        return redirect(url_for("requests.request_detail", request_id=part_request.id))
    if user.id == offer.supplier_id:
        offer.status = "withdrawn"
        note = f"{user.business_name} withdrew the offer for {part_request.part_name}."
        target = part_request.requester_id
    else:
        offer.status = "rejected"
        note = f"Your offer for {part_request.part_name} was rejected."
        target = offer.supplier_id
    offer.updated_at = utcnow()
    refresh_request_status(part_request)
    notify(target, note, url_for("requests.request_detail", request_id=part_request.id))
    add_message(user.id, target, note, subject="Offer updated", request_id=part_request.id, offer_id=offer.id)
    db.session.commit()
    flash("Offer updated.", "success")
    return redirect(url_for("requests.request_detail", request_id=part_request.id))
