import os,jwt
from math import radians, cos, sin, sqrt, atan2
from datetime import datetime, timedelta
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from twilio.rest import Client
from dotenv import load_dotenv
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager,
    create_access_token,
    jwt_required,
    get_jwt_identity,
    verify_jwt_in_request
)
# ---------------------------------------------------------------------
# 1️⃣ Load environment variables
# ---------------------------------------------------------------------
load_dotenv()

# ---------------------------------------------------------------------
# 2️⃣ Flask app setup
# ---------------------------------------------------------------------
app = Flask(__name__)

CORS(
    app,
    supports_credentials=True,
    resources={r"/*": {"origins": ["http://localhost:3000"]}}
)
jwt_manager = JWTManager(app)
secret_value = os.getenv("FLASK_SECRET", "minorproject")
app.secret_key = str(secret_value)
print(f"🔑 Flask SECRET_KEY in use: {app.secret_key}")
from datetime import timedelta
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(days=7)

# ---------------------------------------------------------------------
# 3️⃣ Database setup
# ---------------------------------------------------------------------
basedir = os.path.abspath(os.path.dirname(__file__))
instance_path = os.path.join(basedir, 'instance')
if not os.path.exists(instance_path):
    os.makedirs(instance_path)

db_path = os.path.join(instance_path, 'database.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# ---------------------------------------------------------------------
# 4️⃣ Twilio setup
# ---------------------------------------------------------------------
TWILIO_SID = os.getenv("TWILIO_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
client = Client(TWILIO_SID, TWILIO_AUTH_TOKEN)

# ---------------------------------------------------------------------
# 5️⃣ Models
# ---------------------------------------------------------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    full_name = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    address = db.Column(db.String(200))
    location_access = db.Column(db.Boolean, default=False)
    trusted_contacts = db.Column(db.Text)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)

class Volunteer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(255))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    service_radius = db.Column(db.Float, default=5.0)
    is_active = db.Column(db.Boolean, default=True)
    report_count = db.Column(db.Integer, default=0)


class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    volunteer_phone = db.Column(db.String(20))
    reason = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('volunteer.id'), nullable=True)

with app.app_context():
    db.create_all()

# ---------------------------------------------------------------------
# 6️⃣ Utility Functions
# ---------------------------------------------------------------------
def haversine(lat1, lon1, lat2, lon2):
    if None in [lat1, lon1, lat2, lon2]:
        return float("inf")
    R = 6371
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))

def get_current_user_from_token():
    try:
        verify_jwt_in_request()
        identity = get_jwt_identity()

        if not identity:
            return None

        if identity.get("role") == "admin":
            return {"role": "admin", "email": identity.get("email")}
        elif identity.get("user_type") == "user":
            return User.query.get(identity.get("user_id"))
        elif identity.get("user_type") == "volunteer":
            return Volunteer.query.get(identity.get("user_id"))
        else:
            print("⚠️ Unknown identity type:", identity)
            return None
    except Exception as e:
        print("❌ Token verification failed in helper:", e)
        return None



DANGER_ZONES = [
    {"lat": 12.9716, "lon": 77.5946, "radius": 1.5, "name": "Central Business District"},
    {"lat": 12.9293, "lon": 77.6245, "radius": 1.0, "name": "Koramangala High-Risk Zone"},
    {"lat": 13.0356, "lon": 77.5970, "radius": 0.8, "name": "RT Nagar Area"},
    {"lat": 12.33, "lon": 76.59, "radius": 1.2, "name": "Koorgalli Industrial Area, Mysuru"},
]

def is_area_safe(lat, lon):
    for zone in DANGER_ZONES:
        distance = haversine(lat, lon, zone["lat"], zone["lon"])
        if distance <= zone["radius"]:
            return False, f"⚠️ Warning: You are entering '{zone['name']}', a known high-risk area."
    return True, "✅ Area appears safe."
# ---------------------------------------------------------------------
# 7️⃣ Authentication Routes
# ---------------------------------------------------------------------
@app.route("/signup/user", methods=["POST"])
def signup_user_api():
    data = request.get_json()
    username = data.get("username")
    if User.query.filter_by(username=username).first():
        return jsonify({"error": "Username already exists"}), 400

    password = generate_password_hash(data.get("password"))
    user = User(
        username=username,
        password=password,
        full_name=data.get("full_name"),
        phone=data.get("phone"),
        address=data.get("address"),
        location_access=data.get("location_access", False),
        trusted_contacts=",".join([c.strip() for c in data.get("trusted_contacts", []) if c.strip()])
    )
    db.session.add(user)
    db.session.commit()

    token = create_access_token(identity={"user_id": user.id, "user_type": "user"})


    return jsonify({
        "success": True,
        "message": "User registered successfully!",
        "token": token,
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "phone": user.phone,
            "address": user.address
        }
    })
@app.route("/volunteer/signup", methods=["POST"])
def volunteer_signup_api():
    data = request.get_json()
    username = data.get("username")
    email = data.get("email")

    # Check if username or email already exists
    if username and Volunteer.query.filter_by(username=username).first():
        return jsonify({"error": "Username already exists"}), 400
    if email and Volunteer.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists"}), 400

    # Hash password
    password = generate_password_hash(data.get("password"))

    # Create volunteer
    volunteer = Volunteer(
        username=username,
        email=email,
        password=password,
        full_name=data.get("full_name"),
        phone=data.get("phone"),
        address=data.get("address"),
        service_radius=float(data.get("service_radius", 5.0)),
    )

    db.session.add(volunteer)
    db.session.commit()

    token = create_access_token(identity={"user_id": volunteer.id, "user_type": "volunteer"})


    return jsonify({
        "success": True,
        "message": "Volunteer registered successfully!",
        "token": token,
        "volunteer": {
            "id": volunteer.id,
            "username": volunteer.username,
            "full_name": volunteer.full_name,
            "phone": volunteer.phone,
            "address": volunteer.address,
            "service_radius": volunteer.service_radius
        }
    })
@app.route('/api/login_admin', methods=['POST'])
def login_admin():
    data = request.get_json() or {}
    email = data.get("email")
    password = data.get("password")

    ADMIN_EMAIL = "admin@safeher.com"
    ADMIN_PASSWORD = "admin123"

    if email == ADMIN_EMAIL and password == ADMIN_PASSWORD:
        token = create_access_token(identity={"role": "admin", "email": email})
        return jsonify({
            "success": True,
            "token": token,
            "message": "Admin login successful"
        }), 200

    return jsonify({"error": "Invalid admin credentials"}), 401

@app.route("/login_api", methods=["POST"])
def login_api():
    data = request.get_json() or {}
    username = data.get("username")
    password = data.get("password")

    # ✅ 1. Check normal user
    user = User.query.filter_by(username=username).first()
    if user and check_password_hash(user.password, password):
        token = create_access_token(identity={"user_id": user.id, "user_type": "user"})
        print(f"✅ Token generated for user {username}")
        return jsonify({
            "success": True,
            "user_type": "user",
            "user_id": user.id,
            "token": token
        }), 200

    # ✅ 2. Check volunteer
    volunteer = Volunteer.query.filter_by(username=username).first()
    if volunteer and check_password_hash(volunteer.password, password):
        token = create_access_token(identity={"user_id": volunteer.id, "user_type": "volunteer"})
        print(f"✅ Token generated for volunteer {username}")
        return jsonify({
            "success": True,
            "user_type": "volunteer",
            "user_id": volunteer.id,
            "token": token
        }), 200

    # ❌ 3. If neither found
    print(f"❌ Login failed for username: {username}")
    return jsonify({"success": False, "message": "Invalid credentials"}), 401

from flask_jwt_extended import jwt_required, get_jwt_identity

@app.route('/edit_profile/user', methods=['POST'])
@jwt_required()
def edit_user_profile():
    try:
        identity = get_jwt_identity()
        user_id = identity.get("user_id")

        user = User.query.get(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        data = request.get_json() or {}

        user.full_name = data.get("full_name", user.full_name)
        user.phone = data.get("phone", user.phone)
        user.address = data.get("address", user.address)
        user.trusted_contacts = data.get("trusted_contacts", user.trusted_contacts)

        db.session.commit()

        print(f"✅ Updated profile for {user.username}")
        return jsonify({"success": True, "message": "Profile updated successfully!"}), 200

    except Exception as e:
        print("❌ Error updating user profile:", e)
        db.session.rollback()
        return jsonify({"error": "Internal server error"}), 500


from flask_jwt_extended import jwt_required, get_jwt_identity

@app.route('/edit_profile/volunteer', methods=['POST'])
@jwt_required()
def edit_volunteer_profile():
    try:
        # ✅ Extract identity from JWT
        identity = get_jwt_identity()
        if not identity:
            return jsonify({"error": "Invalid token"}), 401

        volunteer_id = identity.get("user_id")
        volunteer = Volunteer.query.get(volunteer_id)

        if not volunteer:
            return jsonify({"error": "Volunteer not found"}), 404

        # ✅ Get data from request
        data = request.get_json() or {}

        volunteer.full_name = data.get("full_name", volunteer.full_name)
        volunteer.phone = data.get("phone", volunteer.phone)
        volunteer.address = data.get("address", volunteer.address)

        try:
            volunteer.service_radius = float(data.get("service_radius", volunteer.service_radius or 5.0))
        except Exception:
            volunteer.service_radius = volunteer.service_radius or 5.0

        db.session.commit()
        print(f"✅ Volunteer {volunteer.username} updated profile successfully.")
        return jsonify({"success": True, "message": "Profile updated successfully!"}), 200

    except Exception as e:
        print("❌ Error updating volunteer profile:", e)
        db.session.rollback()
        return jsonify({"error": "Internal server error"}), 500

# ---------------------------------------------------------------------
# 8️⃣ User Info & Volunteer APIs
# ---------------------------------------------------------------------
@app.route("/check_safety", methods=["POST"])
def check_safety():
    data = request.get_json() or {}
    try:
        lat, lon = float(data["latitude"]), float(data["longitude"])
        is_safe, message = is_area_safe(lat, lon)
        return jsonify({"is_safe": is_safe, "message": message})
    except Exception:
        return jsonify({"error": "Invalid coordinates"}), 400

from flask_jwt_extended import jwt_required, get_jwt_identity, verify_jwt_in_request

@app.route("/api/current_user", methods=["GET"])
@jwt_required()
def current_user():
    try:
        identity = get_jwt_identity()

        if not identity:
            return jsonify({"error": "Invalid token"}), 401

        user_type = identity.get("user_type")
        user_id = identity.get("user_id")

        if user_type == "user":
            user = User.query.get(user_id)
            if not user:
                return jsonify({"error": "User not found"}), 404
            return jsonify({
                "id": user.id,
                "username": user.username,
                "full_name": user.full_name,
                "phone": user.phone,
                "address": user.address,
                "trusted_contacts": user.trusted_contacts
            }), 200

        elif user_type == "volunteer":
            vol = Volunteer.query.get(user_id)
            if not vol:
                return jsonify({"error": "Volunteer not found"}), 404
            return jsonify({
                "id": vol.id,
                "username": vol.username,
                "full_name": vol.full_name,
                "phone": vol.phone,
                "address": vol.address,
                "service_radius": vol.service_radius
            }), 200

        return jsonify({"error": "Unknown user type"}), 400

    except Exception as e:
        print("❌ Error loading user info:", e)
        return jsonify({"error": "Token validation failed"}), 401

from flask_jwt_extended import jwt_required, get_jwt_identity

@app.route('/get_nearby_vols', methods=['GET'])
@jwt_required()
def get_nearby_vols():
    try:
        identity = get_jwt_identity()

        if not identity or identity.get("user_type") != "user":
            print("❌ Unauthorized access to /get_nearby_vols")
            return jsonify({"error": "Unauthorized"}), 401

        user = User.query.get(identity.get("user_id"))
        if not user or not user.latitude or not user.longitude:
            print("⚠️ User location not found in DB")
            return jsonify({"error": "User location not available"}), 400

        volunteers = Volunteer.query.filter_by(is_active=True).all()
        nearby = []

        for vol in volunteers:
            if vol.latitude and vol.longitude:
                dist = haversine(user.latitude, user.longitude, vol.latitude, vol.longitude)
                if dist <= (vol.service_radius or 5.0):  # within radius
                    nearby.append({
                        "name": vol.full_name,
                        "phone": vol.phone,
                        "lat": vol.latitude,
                        "lon": vol.longitude,
                        "distance_km": round(dist, 2)
                    })

        print(f"✅ Found {len(nearby)} nearby volunteers for {user.username}")
        return jsonify(nearby), 200

    except Exception as e:
        print("❌ Error fetching nearby volunteers:", e)
        return jsonify({"error": "Server error"}), 500
 
# ---------------------------------------------------------------------
# 9️⃣ SOS Route
# ---------------------------------------------------------------------
@app.route("/sos", methods=["POST"])
@jwt_required()
def sos_alert():
    print("🚨 SOS endpoint hit")

    # ✅ Step 1: Verify token and get user
    try:
        identity = get_jwt_identity()
        if not identity or identity.get("user_type") != "user":
            print("❌ Unauthorized SOS attempt – invalid or missing user token")
            return jsonify({"error": "Unauthorized"}), 401

        user = User.query.get(identity.get("user_id"))
        if not user:
            print("❌ User not found in DB")
            return jsonify({"error": "User not found"}), 404
    except Exception as e:
        print("❌ Token validation error:", e)
        return jsonify({"error": "Invalid or missing token"}), 401

    # ✅ Step 2: Parse coordinates safely
    data = request.get_json() or {}
    print("📍 Incoming SOS data:", data)

    try:
        lat = float(data.get("latitude"))
        lon = float(data.get("longitude"))
    except (TypeError, ValueError):
        print("⚠️ Invalid or missing coordinates in SOS payload")
        return jsonify({"error": "Invalid coordinates"}), 400

    # ✅ Step 3: Save user’s location
    try:
        user.latitude = lat
        user.longitude = lon
        db.session.commit()
        print(f"✅ Location saved for {user.username}: {lat}, {lon}")
    except Exception as e:
        print("❌ Database update error:", e)
        db.session.rollback()
        return jsonify({"error": "Database error"}), 500

    # ✅ Step 4: Prepare and send Twilio alerts
    google_maps_url = f"https://maps.google.com/?q={lat},{lon}"
    alert_message = (
        f"🚨 SOS Alert! {user.full_name or user.username} may be in danger.\n"
        f"📍 Location: {google_maps_url}"
    )

    contacts_notified = []
    if user.trusted_contacts:
        contacts = [c.strip() for c in user.trusted_contacts.split(",") if c.strip()]
        print("📞 Notifying contacts:", contacts)

        for contact in contacts:
            try:
                message = client.messages.create(
                    body=alert_message,
                    from_=TWILIO_PHONE_NUMBER,
                    to=contact
                )
                print(f"✅ SMS sent to {contact} (SID: {message.sid})")
                contacts_notified.append(contact)
            except Exception as e:
                print(f"⚠️ Failed to send SMS to {contact}: {e}")

    # ✅ Step 5: Return response
    return jsonify({
        "success": True,
        "message": "SOS sent successfully!",
        "contacts_notified": contacts_notified
    }), 200

  
   


@app.route("/get_active_sos", methods=["GET"])
@jwt_required()
def get_active_sos():
    # Only volunteers should access this endpoint
    current = get_current_user_from_token()
    if not current or not isinstance(current, Volunteer):
        return jsonify({"error": "Unauthorized"}), 401

    # Find all users who currently have a latitude & longitude set
    sos_users = User.query.filter(User.latitude.isnot(None), User.longitude.isnot(None)).all()

    data = []
    for u in sos_users:
        # Only include users with numeric coordinates
        try:
            lat = float(u.latitude)
            lon = float(u.longitude)
        except Exception:
            continue
        data.append({
            "id": u.id,
            "name": u.full_name or u.username,
            "phone": u.phone,
            "lat": lat,
            "lon": lon
        })

    return jsonify(data)
# ---------------------------------------------------------------------
# 🔟 Volunteer: Update live location
# ---------------------------------------------------------------------
@app.route("/update_vol_location", methods=["POST"])
@jwt_required()
def update_vol_location():
    vol = get_current_user_from_token()
    if not vol or not isinstance(vol, Volunteer):
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json() or {}
    lat = data.get("latitude")
    lon = data.get("longitude")
    try:
        vol.latitude = float(lat)
        vol.longitude = float(lon)
        db.session.commit()
        print(f"📍 Volunteer {vol.username} updated location: {lat}, {lon}")
        return jsonify({"success": True, "message": "Location updated"})
    except Exception as e:
        print("❌ Error updating volunteer location:", e)
        return jsonify({"error": "Invalid coordinates"}), 400
# ---------------------------------------------------------------------
# 11️⃣ Volunteer: Respond to SOS
# ---------------------------------------------------------------------
@app.route("/volunteer/respond", methods=["POST"])
@jwt_required()
def volunteer_respond():
    vol = get_current_user_from_token()
    if not vol or not isinstance(vol, Volunteer):
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json() or {}
    user_phone = data.get("user_phone")

    print(f"✅ Volunteer {vol.username} is responding to SOS from {user_phone}")

    # (Optional) — Send an SMS or push notification to the user or admin
    try:
        if user_phone:
            msg = f"🚑 Volunteer {vol.full_name or vol.username} is responding to your SOS request."
            client.messages.create(
                body=msg,
                from_=TWILIO_PHONE_NUMBER,
                to=user_phone
            )
    except Exception as e:
        print(f"⚠️ Failed to send response SMS: {e}")

    return jsonify({"success": True, "message": "Volunteer response recorded"})
# ---------------------------------------------------------------------
# 12️⃣ Get all volunteer live locations
# ---------------------------------------------------------------------
@app.route("/get_all_vol_locations", methods=["GET"])
def get_all_vol_locations():
    current = get_current_user_from_token()
    if not current:
        return jsonify({"error": "Unauthorized"}), 401

    volunteers = Volunteer.query.filter(
        Volunteer.latitude.isnot(None),
        Volunteer.longitude.isnot(None),
        Volunteer.is_active == True
    ).all()

    data = []
    for v in volunteers:
        data.append({
            "id": v.id,
            "name": v.full_name or v.username,
            "phone": v.phone,
            "lat": v.latitude,
            "lon": v.longitude
        })
    return jsonify(data)

REPORT_THRESHOLD = 3  # you can change this anytime
from flask_jwt_extended import jwt_required, get_jwt_identity

@app.route('/api/report_volunteer', methods=['POST'])
@jwt_required()
def report_volunteer():
    try: 
        print("🚨 Report endpoint hit")
        identity = get_jwt_identity()
        print("🔑 Identity from token:", identity)

        # ✅ Make sure only users (not volunteers/admins) can report
        if not identity or identity.get("user_type") != "user":
            print("❌ Unauthorized report attempt")
            return jsonify({"error": "Unauthorized"}), 401

        # ✅ Fetch user info from DB
        user = User.query.get(identity.get("user_id"))
        if not user:
            print("❌ User not found in DB")
            return jsonify({"error": "User not found"}), 404

        data = request.get_json() or {}
        print("📦 Request data:", data)
        volunteer_phone = data.get("volunteer_phone")
        reason = data.get("reason", "No reason provided")

        volunteer = Volunteer.query.filter_by(phone=volunteer_phone).first()
        if not volunteer:
            print("❌ Missing volunteer phone")
            return jsonify({"error": "Volunteer not found"}), 404

        if not volunteer.is_active:
            return jsonify({"error": "Volunteer is already blocked."}), 400

        # ✅ Save the report
        report = Report(
            reporter_id=user.id,
            volunteer_phone=volunteer.phone,
            volunteer_id=volunteer.id,
            reason=reason
        )
        db.session.add(report)

        volunteer.report_count = (volunteer.report_count or 0) + 1

        # 🚨 Auto-block if threshold reached
        if volunteer.report_count >= REPORT_THRESHOLD:
            volunteer.is_active = False
            db.session.commit()
            print(f"🚫 Volunteer {volunteer.full_name} blocked after {volunteer.report_count} reports.")
            notify_admin_of_block(volunteer, reason)
            return jsonify({
                "success": True,
                "message": f"{volunteer.full_name} blocked after {volunteer.report_count} reports. Admin will review."
            }), 200

        db.session.commit()
        print(f"⚠️ {user.username} reported {volunteer.full_name} - {reason}")
        return jsonify({
            "success": True,
            "message": f"Report against {volunteer.full_name} submitted successfully!"
        }), 200

    except Exception as e:
        print("❌ Error submitting volunteer report:", e)
        db.session.rollback()
        return jsonify({"error": "Internal server error"}), 500

   
def notify_admin_of_block(volunteer, last_reason):
    """
    Notify the admin when a volunteer is auto-blocked.
    Could be an email, dashboard alert, or log.
    """
    print(f"📩 ADMIN NOTICE: Volunteer '{volunteer.full_name}' ({volunteer.phone}) was auto-blocked.")
    print(f"Reason of last report: {last_reason}")

# ---------------------------------------------------------------------
# 13️⃣ Admin: View All Volunteer Reports
# ---------------------------------------------------------------------
@app.route("/view_reports", methods=["GET"])
def view_reports():
    """Admin route to see all user-submitted volunteer reports."""
    reports = Report.query.order_by(Report.timestamp.desc()).all()

    data = []
    for r in reports:
        reporter = User.query.get(r.reporter_id)
        data.append({
            "id": r.id,
            "reporter_name": reporter.full_name if reporter else "Unknown",
            "volunteer_phone": r.volunteer_phone,
            "reason": r.reason,
            "timestamp": r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        })

    return jsonify(data)
@app.route('/api/admin/blocked_volunteers', methods=['GET'])
def get_blocked_volunteers():
    admin = get_current_user_from_token()

    # ✅ Handle both token dicts and DB admins
    if not admin or (
        isinstance(admin, dict) and admin.get("role") != "admin"
    ) or (
        not isinstance(admin, dict) and getattr(admin, "role", None) != "admin"
    ):
        return jsonify({"error": "Unauthorized"}), 401

    # ✅ Fetch all blocked volunteers
    blocked = Volunteer.query.filter_by(is_active=False).all()

    if not blocked:
        print("ℹ️ No blocked volunteers found in DB.")
        return jsonify([])  # empty list still valid

    result = []
    for v in blocked:
        reports = Report.query.filter_by(volunteer_phone=v.phone).all()
        result.append({
            "volunteer_name": v.full_name,
            "phone": v.phone,
            "report_count": v.report_count,
            "reports": [
                {
                    "reason": r.reason,
                    "created_at": getattr(r, "created_at", getattr(r, "timestamp", None))
                }
                for r in reports
            ],
        })

    print("🚫 Blocked volunteers found:", [v.full_name for v in blocked])
    return jsonify(result), 200

@app.route('/api/admin/unblock_volunteer', methods=['POST'])
def unblock_volunteer():
    admin = get_current_user_from_token()
    if not admin or (isinstance(admin, dict) and admin.get("role") != "admin"):
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json() or {}
    phone = data.get("volunteer_phone")
    volunteer = Volunteer.query.filter_by(phone=phone).first()

    if not volunteer:
        return jsonify({"error": "Volunteer not found"}), 404

    volunteer.is_active = True
    volunteer.report_count = 0  # reset count after admin verification
    db.session.commit()
    print(f"✅ Admin {admin.get('email')} unblocked {volunteer.full_name}.")
    return jsonify({"message": f"{volunteer.full_name} has been unblocked successfully."}), 200


@app.route('/api/admin/all_active', methods=['GET'])
@jwt_required()
def get_all_active():
    admin = get_jwt_identity()

    if not admin or admin.get("role") != "admin":
        return jsonify({"error": "Unauthorized"}), 401

    volunteers = Volunteer.query.filter_by(is_active=True).all()
    users = User.query.all()

    return jsonify({
        "volunteers": [
            {"name": v.full_name, "phone": v.phone, "report_count": v.report_count}
            for v in volunteers
        ],
        "users": [
            {"name": u.full_name, "phone": u.phone, "trusted_contacts": u.trusted_contacts}
            for u in users
        ]
    }), 200
    
# ---------------------------------------------------------------------
# 10️⃣ Start the app
# ---------------------------------------------------------------------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
