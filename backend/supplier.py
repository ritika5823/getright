"""Public supplier directory and business profiles."""

from flask import Blueprint, abort, render_template, request
from sqlalchemy import func

from backend.models import InventoryItem, User, db
from backend.utils import BUSINESS_TYPES, clean_text, current_user, login_required

supplier_bp = Blueprint("supplier", __name__)


def listing_counts():
    rows = db.session.query(InventoryItem.owner_id, func.count(InventoryItem.id)).filter(
        InventoryItem.is_available.is_(True),
        InventoryItem.quantity > 0,
    ).group_by(InventoryItem.owner_id).all()
    return {owner_id: count for owner_id, count in rows}


@supplier_bp.route("/supplier")
@login_required
def suppliers():
    term = clean_text(request.args.get("q"), 80)
    business_type = (request.args.get("business_type") or "").strip()
    city = clean_text(request.args.get("city"), 80)
    query = User.query
    if term:
        like = f"%{term.replace('%', '').replace('_', '')}%"
        query = query.filter(User.business_name.ilike(like) | User.industrial_area.ilike(like) | User.contact_person.ilike(like))
    if business_type in dict(BUSINESS_TYPES):
        query = query.filter_by(business_type=business_type)
    if city:
        query = query.filter(User.city.ilike(f"%{city.replace('%', '').replace('_', '')}%"))
    businesses = query.order_by(User.business_name.asc()).all()
    return render_template(
        "supplier.html",
        businesses=businesses,
        counts=listing_counts(),
        filters={"q": term, "business_type": business_type, "city": city},
        business_types=BUSINESS_TYPES,
        profile=None,
        parts=[],
    )


@supplier_bp.route("/supplier/<int:user_id>")
@login_required
def supplier_detail(user_id):
    profile = db.session.get(User, user_id)
    if profile is None:
        abort(404)
    parts = InventoryItem.query.filter_by(owner_id=profile.id, is_available=True).filter(InventoryItem.quantity > 0).order_by(InventoryItem.part_name).all()
    return render_template(
        "supplier.html",
        businesses=[],
        counts=listing_counts(),
        filters={"q": "", "business_type": "", "city": ""},
        business_types=BUSINESS_TYPES,
        profile=profile,
        parts=parts,
        viewer=current_user(),
    )
