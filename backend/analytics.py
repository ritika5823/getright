"""Database-backed dashboard figures. Nothing here is a fixed sample number."""

from sqlalchemy import func

from backend.models import Fulfilment, InventoryItem, Offer, PartRequest, User, db
from backend.utils import ACTIVE_REQUEST_STATUSES, utcnow


def month_keys(count=6):
    moment = utcnow()
    year, month = moment.year, moment.month
    keys = []
    for _ in range(count):
        keys.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    keys.reverse()
    return keys


def dashboard_context(user):
    available_listings = InventoryItem.query.filter(InventoryItem.is_available.is_(True), InventoryItem.quantity > 0).count()
    available_units = db.session.query(func.coalesce(func.sum(InventoryItem.quantity), 0)).filter(
        InventoryItem.is_available.is_(True),
        InventoryItem.quantity > 0,
    ).scalar() or 0
    stats = {
        "businesses": User.query.count(),
        "parts": InventoryItem.query.count(),
        "available": available_listings,
        "available_units": int(available_units),
        "active_requests": PartRequest.query.filter(PartRequest.status.in_(ACTIVE_REQUEST_STATUSES)).count(),
        "critical": PartRequest.query.filter(
            PartRequest.priority == "CRITICAL",
            PartRequest.status.in_(("Open", "Offer Received")),
        ).count(),
        "successful_matches": Fulfilment.query.count(),
        "pending_offers": Offer.query.filter_by(status="pending").count(),
        "fulfilled": PartRequest.query.filter_by(status="Fulfilled").count(),
    }
    mine = {
        "parts": InventoryItem.query.filter_by(owner_id=user.id).count(),
        "requests": PartRequest.query.filter(
            PartRequest.requester_id == user.id,
            PartRequest.status.in_(ACTIVE_REQUEST_STATUSES),
        ).count(),
        "incoming_offers": Offer.query.join(PartRequest).filter(
            PartRequest.requester_id == user.id,
            Offer.status == "pending",
        ).count(),
        "sent_offers": Offer.query.filter_by(supplier_id=user.id, status="pending").count(),
    }
    categories = db.session.query(InventoryItem.category, func.count(InventoryItem.id)).group_by(InventoryItem.category).order_by(func.count(InventoryItem.id).desc()).all()
    priorities = db.session.query(PartRequest.priority, func.count(PartRequest.id)).group_by(PartRequest.priority).all()
    statuses = db.session.query(PartRequest.status, func.count(PartRequest.id)).group_by(PartRequest.status).all()
    monthly_rows = db.session.query(
        func.strftime("%Y-%m", PartRequest.created_at),
        func.count(PartRequest.id),
    ).group_by(func.strftime("%Y-%m", PartRequest.created_at)).all()
    monthly_map = {key: value for key, value in monthly_rows}
    labels = []
    values = []
    for year, month in month_keys():
        key = f"{year:04d}-{month:02d}"
        labels.append(key)
        values.append(int(monthly_map.get(key, 0)))
    recent_requests = PartRequest.query.order_by(PartRequest.created_at.desc()).limit(6).all()
    recent_fulfilments = Fulfilment.query.order_by(Fulfilment.created_at.desc()).limit(6).all()
    charts = {
        "categories": {
            "labels": [row[0] or "Uncategorised" for row in categories],
            "values": [int(row[1]) for row in categories],
        },
        "priorities": {
            "labels": [row[0] for row in priorities],
            "values": [int(row[1]) for row in priorities],
        },
        "statuses": {
            "labels": [row[0] for row in statuses],
            "values": [int(row[1]) for row in statuses],
        },
        "monthly": {"labels": labels, "values": values},
    }
    return {
        "stats": stats,
        "mine": mine,
        "charts": charts,
        "recent_requests": recent_requests,
        "recent_fulfilments": recent_fulfilments,
    }


def public_counts():
    return {
        "businesses": User.query.count(),
        "parts": InventoryItem.query.count(),
        "open_requests": PartRequest.query.filter(PartRequest.status.in_(("Open", "Offer Received"))).count(),
    }
