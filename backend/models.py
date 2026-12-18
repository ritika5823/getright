"""SQLite models for users, inventory, requests, offers, and messages."""

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from flask_sqlalchemy import SQLAlchemy

from backend.utils import ROLE_LABELS, utcnow

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(180), nullable=False)
    contact_person = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(30), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    business_type = db.Column(db.String(32), nullable=False, index=True)
    city = db.Column(db.String(80), nullable=False)
    industrial_area = db.Column(db.String(120), nullable=False)
    address = db.Column(db.String(300), nullable=False)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    parts = db.relationship("InventoryItem", back_populates="owner", cascade="all, delete-orphan")
    requests = db.relationship("PartRequest", back_populates="requester", foreign_keys="PartRequest.requester_id")

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.business_type, self.business_type)

    @property
    def place_label(self):
        return f"{self.industrial_area}, {self.city}"


class InventoryItem(db.Model):
    __tablename__ = "inventory_items"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    part_name = db.Column(db.String(200), nullable=False, index=True)
    part_number = db.Column(db.String(80), nullable=False, default="", index=True)
    manufacturer = db.Column(db.String(120), nullable=False, default="")
    category = db.Column(db.String(80), nullable=False, default="")
    description = db.Column(db.Text, nullable=False, default="")
    specifications = db.Column(db.Text, nullable=False, default="")
    quantity = db.Column(db.Integer, nullable=False, default=0)
    condition = db.Column(db.String(20), nullable=False, default="New")
    price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    location = db.Column(db.String(180), nullable=False, default="")
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    image_path = db.Column(db.String(255))
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User", back_populates="parts")
    offers = db.relationship("Offer", back_populates="inventory_item")


class PartRequest(db.Model):
    __tablename__ = "part_requests"

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    part_name = db.Column(db.String(200), nullable=False, index=True)
    part_number = db.Column(db.String(80), nullable=False, default="")
    manufacturer = db.Column(db.String(120), nullable=False, default="")
    category = db.Column(db.String(80), nullable=False, default="")
    description = db.Column(db.Text, nullable=False, default="")
    specifications = db.Column(db.Text, nullable=False, default="")
    quantity_required = db.Column(db.Integer, nullable=False)
    delivery_location = db.Column(db.String(200), nullable=False)
    delivery_latitude = db.Column(db.Float)
    delivery_longitude = db.Column(db.Float)
    priority = db.Column(db.String(20), nullable=False, index=True)
    required_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Open", index=True)
    document_path = db.Column(db.String(255))
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    requester = db.relationship("User", back_populates="requests", foreign_keys=[requester_id])
    offers = db.relationship("Offer", back_populates="request", cascade="all, delete-orphan")
    fulfilment = db.relationship("Fulfilment", back_populates="request", uselist=False)


class Offer(db.Model):
    __tablename__ = "offers"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("part_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    inventory_id = db.Column(db.Integer, db.ForeignKey("inventory_items.id", ondelete="SET NULL"))
    quantity_offered = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    message = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    request = db.relationship("PartRequest", back_populates="offers")
    supplier = db.relationship("User", foreign_keys=[supplier_id])
    inventory_item = db.relationship("InventoryItem", back_populates="offers")


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    request_id = db.Column(db.Integer, db.ForeignKey("part_requests.id"))
    offer_id = db.Column(db.Integer, db.ForeignKey("offers.id"))
    subject = db.Column(db.String(160), nullable=False, default="")
    body = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    message = db.Column(db.String(300), nullable=False)
    link = db.Column(db.String(300), nullable=False, default="")
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")


class Fulfilment(db.Model):
    __tablename__ = "fulfilments"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("part_requests.id"), nullable=False, unique=True)
    offer_id = db.Column(db.Integer, db.ForeignKey("offers.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    inventory_id = db.Column(db.Integer, db.ForeignKey("inventory_items.id", ondelete="SET NULL"))
    quantity = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="confirmed")
    notes = db.Column(db.Text, nullable=False, default="")
    demo_key = db.Column(db.String(40), unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    request = db.relationship("PartRequest", back_populates="fulfilment")
    offer = db.relationship("Offer")
    supplier = db.relationship("User", foreign_keys=[supplier_id])
    buyer = db.relationship("User", foreign_keys=[buyer_id])


_COLUMN_UPGRADES = {
    "users": {
        "is_demo": "BOOLEAN NOT NULL DEFAULT 0",
        "demo_key": "VARCHAR(40)",
    },
    "inventory_items": {
        "demo_key": "VARCHAR(40)",
        "latitude": "FLOAT",
        "longitude": "FLOAT",
        "image_path": "VARCHAR(255)",
    },
    "part_requests": {
        "demo_key": "VARCHAR(40)",
        "category": "VARCHAR(80) NOT NULL DEFAULT ''",
        "document_path": "VARCHAR(255)",
        "delivery_latitude": "FLOAT",
        "delivery_longitude": "FLOAT",
    },
    "offers": {"demo_key": "VARCHAR(40)"},
    "messages": {"demo_key": "VARCHAR(40)", "offer_id": "INTEGER"},
    "notifications": {"demo_key": "VARCHAR(40)"},
    "fulfilments": {"demo_key": "VARCHAR(40)", "notes": "TEXT NOT NULL DEFAULT ''"},
}


def init_database(app):
    from pathlib import Path

    upload_root = Path(app.config["UPLOAD_FOLDER"])
    upload_root.mkdir(parents=True, exist_ok=True)
    for folder in ("inventory", "parts", "documents"):
        (upload_root / folder).mkdir(parents=True, exist_ok=True)
    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if uri.startswith("sqlite:///") and uri != "sqlite:///:memory:":
        db_path = Path(uri[len("sqlite:///") :])
        db_path.parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db.create_all()
        upgrade_schema()


def upgrade_schema():
    """Add columns introduced after a database file was first created."""
    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())
    changed = False
    for table, columns in _COLUMN_UPGRADES.items():
        if table not in existing_tables:
            continue
        present = {column["name"] for column in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name in present:
                continue
            db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
            changed = True
    for table in ("users", "inventory_items", "part_requests", "offers", "messages", "notifications", "fulfilments"):
        if table not in existing_tables:
            continue
        db.session.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{table}_demo_key ON {table} (demo_key)"))
    if changed:
        db.session.commit()
    else:
        db.session.commit()
