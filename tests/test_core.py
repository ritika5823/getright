import io

import pytest

from app import create_app
from backend.models import InventoryItem, Notification, Offer, PartRequest, User, db
from backend.matching_engine import rank_matches


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "USING_DEFAULT_SECRET": False,
        "UPLOAD_FOLDER": "./test-uploads",
    })
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, email="factory@example.com", business_name="Factory A"):
    return client.post("/register", data={
        "business_name": business_name,
        "contact_person": "Test Owner",
        "email": email,
        "phone": "9822000001",
        "password": "StrongPass123",
        "confirm_password": "StrongPass123",
        "business_type": "factory",
        "city": "Nagpur",
        "industrial_area": "Hingna MIDC",
        "address": "Plot 1, Hingna MIDC",
        "latitude": "21.1263",
        "longitude": "78.9835",
    })


def login(client, email="factory@example.com", password="StrongPass123"):
    return client.post("/login", data={"email": email, "password": password})


def test_registration_login_logout_duplicate(client, app):
    response = register(client)
    assert response.status_code in (302, 200)
    client.post("/logout")
    assert login(client).status_code == 302
    assert client.post("/logout").status_code == 302
    with app.app_context():
        assert User.query.filter_by(email="factory@example.com").count() == 1
    client.post("/logout")
    duplicate = client.post("/register", data={
        "business_name": "Duplicate Factory", "contact_person": "Test Owner", "email": "factory@example.com",
        "phone": "9822000001", "password": "StrongPass123", "confirm_password": "StrongPass123",
        "business_type": "factory", "city": "Nagpur", "industrial_area": "Hingna MIDC",
        "address": "Plot 1, Hingna MIDC", "latitude": "21.1263", "longitude": "78.9835",
    })
    assert duplicate.status_code == 200


def test_request_form_renders(client):
    assert register(client).status_code == 302
    response = client.get("/requests/new")
    assert response.status_code == 200
    assert b"Post request" in response.data


def test_emergency_request_notifies_matching_supplier(client, app):
    assert register(client, "buyer@example.com", "Factory A").status_code == 302
    client.post("/logout")
    client.post("/register", data={
        "business_name": "Supplier B", "contact_person": "Supplier Owner", "email": "supplier@example.com",
        "phone": "9822000002", "password": "StrongPass123", "confirm_password": "StrongPass123",
        "business_type": "supplier", "city": "Nagpur", "industrial_area": "Hingna MIDC",
        "address": "Plot 2, Hingna MIDC", "latitude": "21.1263", "longitude": "78.9835",
    })
    client.post("/inventory/add", data={
        "part_name": "Industrial Bearing 6205", "part_number": "6205", "manufacturer": "SKF",
        "category": "Bearings", "description": "Deep groove bearing", "specifications": "25 x 52 x 15 mm",
        "quantity": "5", "condition": "New", "price": "1200", "location": "Hingna MIDC", "available": "1",
    })
    client.post("/logout")
    login(client, "buyer@example.com")
    response = client.post("/requests/new", data={
        "part_name": "Industrial Bearing 6205", "part_number": "6205", "manufacturer": "SKF",
        "category": "Bearings", "description": "Deep groove bearing", "specifications": "25 x 52 x 15 mm",
        "quantity_required": "2", "delivery_location": "Hingna MIDC", "delivery_latitude": "21.1263",
        "delivery_longitude": "78.9835", "priority": "CRITICAL", "required_date": "2027-02-01",
    })
    assert response.status_code == 302

    with app.app_context():
        supplier = User.query.filter_by(email="supplier@example.com").one()
        alert = Notification.query.filter_by(user_id=supplier.id).one()
        part_request = PartRequest.query.one()
        assert alert.message == "New critical request for Industrial Bearing 6205."
        assert alert.link == f"/requests/{part_request.id}"


def test_inventory_crud_and_csv_import(client, app):
    assert register(client).status_code == 302
    response = client.post("/inventory/add", data={
        "part_name": "Industrial Bearing 6205",
        "part_number": "6205",
        "manufacturer": "SKF",
        "category": "Bearings",
        "description": "Deep groove bearing",
        "specifications": "25 x 52 x 15 mm",
        "quantity": "5",
        "condition": "New",
        "price": "1200",
        "location": "Hingna MIDC",
        "available": "1",
    })
    assert response.status_code == 302
    with app.app_context():
        item = InventoryItem.query.filter_by(part_number="6205").one()
        item_id = item.id
    response = client.post(f"/inventory/{item_id}/edit", data={
        "part_name": "SKF Bearing 6205",
        "part_number": "6205",
        "manufacturer": "SKF",
        "category": "Bearings",
        "description": "Deep groove bearing",
        "specifications": "25 x 52 x 15 mm",
        "quantity": "8",
        "condition": "New",
        "price": "1250",
        "location": "Hingna MIDC",
        "available": "1",
    })
    assert response.status_code == 302
    with app.app_context():
        assert InventoryItem.query.get(item_id).quantity == 8

    csv_data = "part_name,part_number,manufacturer,category,quantity,condition,price,location\nContactor,LC1D09,Schneider,Switchgear,3,New,3000,Hingna MIDC\n"
    response = client.post("/inventory/import", data={"file": (io.BytesIO(csv_data.encode()), "inventory.csv")}, content_type="multipart/form-data")
    assert response.status_code == 302


def test_exact_and_fuzzy_matching(app):
    query = {"part_name": "Industrial Bearing 6205", "part_number": "6205", "manufacturer": "SKF", "category": "Bearings", "description": "deep groove", "specifications": "25 x 52 x 15 mm", "quantity": 2}
    exact = {"owner_id": 2, "inventory_id": 1, "supplier_name": "Supplier", "supplier_type": "supplier", "supplier_city": "Nagpur", "supplier_area": "Hingna", "supplier_phone": "", "is_demo": False, "part_name": "Deep Groove Bearing 6205", "part_number": "6205", "manufacturer": "SKF", "category": "Bearings", "description": "bearing", "specifications": "25 x 52 x 15 mm", "quantity": 5, "condition": "New", "price": 1200, "location": "Hingna", "latitude": 21.1263, "longitude": 78.9835, "is_available": True, "image_path": ""}
    fuzzy = dict(exact, inventory_id=2, part_name="Bearing 6205 ZZ", part_number="", manufacturer="FAG")
    results = rank_matches(query, [exact, fuzzy], origin=(21.1458, 79.0882), quantity_required=2)
    assert results
    assert results[0]["tier"] == "exact"


def test_request_offer_acceptance_and_permissions(client, app):
    register(client, "buyer@example.com", "Factory A")
    with app.app_context():
        buyer = User.query.filter_by(email="buyer@example.com").one()
        buyer_id = buyer.id
    response = client.post("/requests/new", data={
        "part_name": "Industrial Bearing 6205", "part_number": "6205", "manufacturer": "SKF", "category": "Bearings",
        "description": "Deep groove bearing", "specifications": "25 x 52 x 15 mm", "quantity_required": "2",
        "delivery_location": "Hingna MIDC", "delivery_latitude": "21.1263", "delivery_longitude": "78.9835",
        "priority": "URGENT", "required_date": "2027-02-01",
    })
    assert response.status_code == 302

    client.post("/logout")
    client.post("/register", data={
        "business_name": "Factory B", "contact_person": "Supplier Owner", "email": "supplier@example.com", "phone": "9822000002",
        "password": "StrongPass123", "confirm_password": "StrongPass123", "business_type": "supplier", "city": "Nagpur",
        "industrial_area": "Butibori MIDC", "address": "Plot 2, Butibori", "latitude": "20.9384", "longitude": "78.9656",
    })
    client.post("/inventory/add", data={
        "part_name": "Bearing 6205", "part_number": "6205", "manufacturer": "SKF", "category": "Bearings",
        "description": "Deep groove", "specifications": "25 x 52 x 15 mm", "quantity": "10", "condition": "New",
        "price": "1200", "location": "Butibori MIDC", "available": "1",
    })
    with app.app_context():
        supplier = User.query.filter_by(email="supplier@example.com").one()
        item = InventoryItem.query.filter_by(owner_id=supplier.id).one()
        part_request = PartRequest.query.filter_by(requester_id=buyer_id).one()
        item_id, request_id = item.id, part_request.id

    response = client.post(f"/requests/{request_id}/offers", data={"inventory_id": str(item_id), "quantity_offered": "2", "price": "1200", "message": "Available now"})
    assert response.status_code == 302
    with app.app_context():
        offer = Offer.query.one()
        offer_id = offer.id

    client.post("/logout")
    login(client, "buyer@example.com")
    response = client.post(f"/offers/{offer_id}/accept")
    assert response.status_code == 302
    with app.app_context():
        assert Offer.query.get(offer_id).status == "accepted"
        assert PartRequest.query.get(request_id).status == "Accepted"


def test_cross_user_inventory_forbidden(client, app):
    register(client, "owner@example.com", "Owner")
    client.post("/inventory/add", data={"part_name":"Relay","part_number":"R1","manufacturer":"Omron","category":"Switchgear","description":"Relay","specifications":"24 VDC","quantity":"2","condition":"New","price":"500","location":"Nagpur","available":"1"})
    with app.app_context():
        item = InventoryItem.query.filter_by(part_number="R1").one()
        item_id = item.id
    client.post("/logout")
    register(client, "other@example.com", "Other")
    assert client.post(f"/inventory/{item_id}/delete").status_code == 403
