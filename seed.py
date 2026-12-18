"""Seed clearly labelled fictional demonstration data into GetRight."""
from datetime import date, timedelta

from app import create_app
from backend.models import InventoryItem, PartRequest, User, db
from backend.utils import utcnow
from werkzeug.security import generate_password_hash

DEMO_PASSWORD = "GetRight@2027"

BUSINESSES = [
    {"key":"demo-nagpur-factory","name":"Nagpur Precision Works","contact":"Amit Deshmukh","email":"factory@demo.getright","phone":"9822001101","type":"factory","city":"Nagpur","area":"Nagpur","address":"Plot 14, Industrial Estate, Nagpur","lat":21.1458,"lng":79.0882},
    {"key":"demo-hingna-supplier","name":"Hingna Industrial Supplies","contact":"Priya Kulkarni","email":"supplier@demo.getright","phone":"9822001102","type":"supplier","city":"Nagpur","area":"Hingna MIDC","address":"Plot 22, Hingna MIDC, Nagpur","lat":21.1263,"lng":78.9835},
    {"key":"demo-butibori-dealer","name":"Butibori Bearing & Parts","contact":"Rohan Shah","email":"dealer@demo.getright","phone":"9822001103","type":"dealer","city":"Nagpur","area":"Butibori MIDC","address":"Plot 8, Butibori MIDC, Nagpur","lat":20.9384,"lng":78.9656},
    {"key":"demo-mihan-repair","name":"MIHAN Equipment Repair","contact":"Sneha Rao","email":"repair@demo.getright","phone":"9822001104","type":"repair_shop","city":"Nagpur","area":"MIHAN","address":"SEZ Road, MIHAN, Nagpur","lat":21.0922,"lng":79.0278},
    {"key":"demo-amravati-factory","name":"Vidarbha Textile Systems","contact":"Vikram Patil","email":"maintenance@demo.getright","phone":"9822001105","type":"factory","city":"Amravati","area":"Amravati Industrial Area","address":"MIDC Area, Amravati","lat":20.9320,"lng":77.7523},
]

PARTS = [
    ("hingna-supplier", "Deep Groove Ball Bearing 6205", "6205-2Z", "SKF", "Bearings", "ID 25 mm, OD 52 mm, width 15 mm", 18, "New", 1180, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "Industrial Bearing 6205", "6205", "FAG", "Bearings", "Deep groove bearing, 25 x 52 x 15 mm", 11, "Refurbished", 890, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "V-Belt A-52", "A52", "Fenner", "Power Transmission", "A section, 52 inch outside length", 36, "New", 450, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "Proximity Sensor", "PRX-18-8mm", "Omron", "Sensors", "Inductive, 8 mm sensing distance, PNP", 14, "New", 2650, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "Motor Contactor 9A", "LC1D09", "Schneider", "Switchgear", "3 pole, 9 A, 24 VDC coil", 9, "New", 3280, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "Hydraulic Seal Kit", "HSEAL-50", "Parker", "Seals & Gaskets", "50 mm piston seal kit", 22, "New", 1750, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("butibori-dealer", "SKF Bearing 6205", "6205", "SKF", "Bearings", "C3 clearance, 25 x 52 x 15 mm", 24, "New", 1240, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("butibori-dealer", "Taper Roller Bearing 30205", "30205", "Timken", "Bearings", "25 x 52 x 16.25 mm", 12, "New", 1620, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("butibori-dealer", "Timing Belt 1272-8M", "1272-8M", "Gates", "Power Transmission", "8 mm pitch, 1272 mm length", 17, "New", 980, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("butibori-dealer", "Pneumatic Cylinder 32x100", "SC32X100", "Janatics", "Pneumatics", "Bore 32 mm, stroke 100 mm", 7, "Used", 3150, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("butibori-dealer", "Rotary Encoder", "E6B2-CWZ1X", "Omron", "Sensors", "1000 PPR, 5-24 VDC", 8, "New", 4250, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("butibori-dealer", "Flexible Coupling 28 mm", "JC-28", "Lovejoy", "Couplings", "Jaw coupling, 28 mm bore", 13, "New", 1380, "Butibori MIDC, Nagpur",20.9384,78.9656),
    ("mihan-repair", "ABB AC Motor 2.2 kW", "M2BAX-225S", "ABB", "Electric Motors", "2.2 kW, 4 pole, 415 V, 50 Hz, B3", 3, "Refurbished", 14500, "MIHAN, Nagpur",21.0922,79.0278),
    ("mihan-repair", "Siemens Variable Drive", "G120C 5.5 kW", "Siemens", "Drives & Automation", "5.5 kW, 380-480 VAC", 4, "Refurbished", 28900, "MIHAN, Nagpur",21.0922,79.0278),
    ("mihan-repair", "Oil Filter Cartridge", "OF-25", "Fleetguard", "Filters", "Hydraulic oil return cartridge", 27, "New", 620, "MIHAN, Nagpur",21.0922,79.0278),
    ("mihan-repair", "Limit Switch", "WLCA2", "Honeywell", "Sensors", "Lever arm limit switch, IP67", 19, "New", 1850, "MIHAN, Nagpur",21.0922,79.0278),
    ("mihan-repair", "Gearbox Lubricant 220", "GL220-20L", "Shell", "Lubricants", "20 litre gear oil ISO VG 220", 10, "New", 4300, "MIHAN, Nagpur",21.0922,79.0278),
    ("mihan-repair", "Shaft Seal 45 x 65 x 10", "SC456510", "NOK", "Seals & Gaskets", "Nitrile oil seal, 45 x 65 x 10 mm", 31, "New", 275, "MIHAN, Nagpur",21.0922,79.0278),
    ("nagpur-factory", "Spare Bearing 6205", "6205", "SKF", "Bearings", "25 x 52 x 15 mm, C3", 2, "Used", 700, "Nagpur Industrial Estate",21.1458,79.0882),
    ("nagpur-factory", "Relay 24 VDC", "MY2N-24D", "Omron", "Switchgear", "DPDT, 24 VDC coil", 15, "New", 590, "Nagpur Industrial Estate",21.1458,79.0882),
    ("nagpur-factory", "Hydraulic Hose 1 inch", "HH100-3M", "Gates", "Hydraulics", "1 inch bore, 3 metre cut length", 6, "New", 1450, "Nagpur Industrial Estate",21.1458,79.0882),
    ("nagpur-factory", "Solenoid Valve 5/2", "SY5120", "SMC", "Pneumatics", "5/2, 24 VDC, 1/4 inch", 5, "New", 3100, "Nagpur Industrial Estate",21.1458,79.0882),
    ("amravati-factory", "Centrifugal Pump Seal", "CSM-35", "Grundfos", "Pumps", "Mechanical seal for 35 mm shaft", 8, "New", 2200, "Amravati Industrial Area",20.9320,77.7523),
    ("amravati-factory", "Hex Bolt M12 x 40", "HBM1240", "Local OEM", "Fasteners", "M12 x 40 mm, 8.8 grade", 200, "New", 18, "Amravati Industrial Area",20.9320,77.7523),
    ("amravati-factory", "Air Filter", "AF-45", "Ingersoll Rand", "Filters", "Compressor intake filter, 45 mm", 16, "New", 780, "Amravati Industrial Area",20.9320,77.7523),
    ("amravati-factory", "Water Pump Impeller", "WI-80", "Kirloskar", "Pumps", "Cast iron impeller for 80 mm pump", 4, "Used", 5600, "Amravati Industrial Area",20.9320,77.7523),
    ("amravati-factory", "Gearbox Oil Seal", "GO-60", "Simrit", "Seals & Gaskets", "60 x 85 x 10 mm", 21, "New", 410, "Amravati Industrial Area",20.9320,77.7523),
    ("hingna-supplier", "PLC Output Module", "CJ1W-OD232", "Omron", "Drives & Automation", "Relay output, 16 channel", 2, "Used", 8200, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("hingna-supplier", "Ball Screw Support Bearing", "BSB-6807", "NSK", "Bearings", "6807, 35 x 47 x 7 mm", 5, "New", 2100, "Hingna MIDC, Nagpur",21.1263,78.9835),
    ("butibori-dealer", "Industrial Relay Socket", "PYF08A", "Omron", "Switchgear", "8 pin relay socket", 25, "New", 320, "Butibori MIDC, Nagpur",20.9384,78.9656),
]

REQUESTS = [
    ("nagpur-factory","6205 bearing urgently needed","6205","SKF","Bearings","Deep groove bearing, 25 x 52 x 15 mm","CRITICAL",4,1,"Nagpur Industrial Estate"),
    ("amravati-factory","VFD for 5.5 kW motor","G120C","Siemens","Drives & Automation","380-480 VAC, 5.5 kW","URGENT",7,1,"Amravati Industrial Area"),
    ("nagpur-factory","Proximity sensor 8 mm","PRX-18","Omron","Sensors","Inductive PNP sensor","URGENT",3,1,"Hingna MIDC"),
    ("butibori-dealer","Hydraulic seal for cylinder","HSEAL-50","Parker","Seals & Gaskets","50 mm piston seal","NORMAL",12,2,"Butibori MIDC"),
    ("nagpur-factory","ABB 2.2 kW motor","M2BAX-225S","ABB","Electric Motors","2.2 kW, 4 pole, 415 V, 50 Hz","CRITICAL",1,2,"Nagpur Industrial Estate"),
    ("amravati-factory","M12 x 40 hex bolts","HBM1240","Local OEM","Fasteners","M12 x 40 mm, 8.8 grade","NORMAL",100,4,"Amravati Industrial Area"),
    ("mihan-repair","Taper roller bearing 30205","30205","Timken","Bearings","25 x 52 x 16.25 mm","URGENT",6,2,"MIHAN"),
    ("nagpur-factory","SMC 5/2 solenoid valve","SY5120","SMC","Pneumatics","24 VDC, 1/4 inch","URGENT",4,3,"Nagpur Industrial Estate"),
    ("amravati-factory","Hydraulic oil filter cartridge","OF-25","Fleetguard","Filters","Hydraulic oil return cartridge","NORMAL",8,5,"Amravati Industrial Area"),
    ("butibori-dealer","PLC output module 16 channel","CJ1W-OD232","Omron","Drives & Automation","Relay output, 16 channel","URGENT",2,3,"Butibori MIDC"),
]

def seed():
    app=create_app()
    with app.app_context():
        users={}
        for row in BUSINESSES:
            user=User.query.filter_by(demo_key=row["key"]).first()
            if not user:
                user=User(demo_key=row["key"], is_demo=True, password_hash=generate_password_hash(DEMO_PASSWORD), business_name=row["name"],contact_person=row["contact"],email=row["email"],phone=row["phone"],business_type=row["type"],city=row["city"],industrial_area=row["area"],address=row["address"],latitude=row["lat"],longitude=row["lng"])
                db.session.add(user); db.session.flush()
            users[row["key"].replace("demo-","")]=user
        owner_keys={"hingna-supplier":"demo-hingna-supplier","butibori-dealer":"demo-butibori-dealer","mihan-repair":"demo-mihan-repair","nagpur-factory":"demo-nagpur-factory","amravati-factory":"demo-amravati-factory"}
        for index,row in enumerate(PARTS,1):
            key=f"demo-part-{index:02d}"; owner=users[owner_keys[row[0]].replace("demo-","")]
            item=InventoryItem.query.filter_by(demo_key=key).first()
            if not item:
                item=InventoryItem(demo_key=key,owner_id=owner.id,part_name=row[1],part_number=row[2],manufacturer=row[3],category=row[4],description=row[5],specifications=row[5],quantity=row[6],condition=row[7],price=row[8],location=row[9],latitude=row[10],longitude=row[11],is_available=row[6]>0)
                db.session.add(item)
        for index,row in enumerate(REQUESTS,1):
            key=f"demo-request-{index:02d}"; owner_key="demo-"+row[0]; requester=users[owner_key.replace("demo-","")]
            request=PartRequest.query.filter_by(demo_key=key).first()
            if not request:
                request=PartRequest(demo_key=key,requester_id=requester.id,part_name=row[1],part_number=row[2],manufacturer=row[3],category=row[4],description=row[5],specifications=row[5],quantity_required=row[7],delivery_location=row[9],delivery_latitude=requester.latitude,delivery_longitude=requester.longitude,priority=row[6],required_date=date.today()+timedelta(days=row[8]),status="Open")
                db.session.add(request)
        db.session.commit()
        print("DEMO DATA seed complete.")
        print("Login password for all demo accounts:",DEMO_PASSWORD)

if __name__=="__main__": seed()
