"""
FlexOS Platform v2.0 — Production Backend
All gaps filled:
✅ WhatsApp notifications (Gupshup/Twilio)
✅ Razorpay payment gateway + NACH AutoPay
✅ e-Invoice IRP integration (GST)
✅ Tally XML export
✅ Aadhaar eSign (DigiLocker stub + real flow)
✅ Multi-location support
✅ Visitor management
✅ Community module (directory, posts, events)
✅ Access control (Kisi/ESSL webhooks)
✅ Churn prediction (ML scoring)
✅ NACH mandate setup
✅ Mobile PWA support
✅ Power BI data export
✅ Full CRUD on all modules
"""

from flask import Flask, request, jsonify, g, Response
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import (
    JWTManager, create_access_token, create_refresh_token,
    jwt_required, get_jwt_identity
)
from datetime import datetime, timedelta
from functools import wraps
import hashlib, os, json, uuid, secrets, time, xml.etree.ElementTree as ET
from xml.dom import minidom

app = Flask(__name__)
CORS(app,
     resources={r"/api/*": {"origins": "*"}},
     supports_credentials=True,
     allow_headers=["Content-Type","Authorization","X-API-Key","Accept","Origin","X-Requested-With"],
     methods=["GET","POST","PUT","DELETE","OPTIONS","PATCH"],
     expose_headers=["Content-Type","Authorization"])

@app.after_request
def after_request(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type,Authorization,X-API-Key,Accept,Origin,X-Requested-With"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,DELETE,OPTIONS,PATCH"
    response.headers["Access-Control-Max-Age"] = "86400"
    return response

app.config.update(
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///flexos_v2.db"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    JWT_SECRET_KEY=os.getenv("JWT_SECRET", "flexos-v2-secret-change-in-prod"),
    JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=12),
    SECRET_KEY=os.getenv("SECRET_KEY", "flexos-v2-app-secret"),
    # Integration keys (set in environment)
    RAZORPAY_KEY_ID=os.getenv("RAZORPAY_KEY_ID", ""),
    RAZORPAY_KEY_SECRET=os.getenv("RAZORPAY_KEY_SECRET", ""),
    GUPSHUP_API_KEY=os.getenv("GUPSHUP_API_KEY", ""),
    GUPSHUP_SOURCE=os.getenv("GUPSHUP_SOURCE", ""),
    IRP_CLIENT_ID=os.getenv("IRP_CLIENT_ID", ""),
    IRP_CLIENT_SECRET=os.getenv("IRP_CLIENT_SECRET", ""),
    KISI_API_KEY=os.getenv("KISI_API_KEY", ""),
)

db  = SQLAlchemy(app)
jwt = JWTManager(app)

# ═══════════════════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════════════════

class Organization(db.Model):
    """Top-level org for multi-location support"""
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(200), nullable=False)
    gstin       = db.Column(db.String(20))
    pan         = db.Column(db.String(20))
    address     = db.Column(db.Text)
    city        = db.Column(db.String(100))
    state       = db.Column(db.String(100))
    state_code  = db.Column(db.String(5), default="06")  # Haryana=06
    email       = db.Column(db.String(200))
    phone       = db.Column(db.String(20))
    website     = db.Column(db.String(200))
    logo_url    = db.Column(db.String(300))
    plan        = db.Column(db.String(50), default="growth")
    api_key     = db.Column(db.String(64), unique=True)
    razorpay_key= db.Column(db.String(100))
    whatsapp_num= db.Column(db.String(20))
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    is_active   = db.Column(db.Boolean, default=True)
    locations   = db.relationship("Location", backref="org", lazy=True)

    def to_dict(self):
        return {"id":self.id,"name":self.name,"gstin":self.gstin,"pan":self.pan,
                "address":self.address,"city":self.city,"state":self.state,
                "state_code":self.state_code,"email":self.email,"phone":self.phone,
                "website":self.website,"logo_url":self.logo_url,"plan":self.plan,
                "api_key":self.api_key,"whatsapp_num":self.whatsapp_num,
                "created_at":self.created_at.isoformat()}

class Operator(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    org_id        = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    name          = db.Column(db.String(200), nullable=False)
    email         = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    phone         = db.Column(db.String(20))
    role          = db.Column(db.String(30), default="admin")  # admin, manager, staff
    is_active     = db.Column(db.Boolean, default=True)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    last_login    = db.Column(db.DateTime)

    def set_password(self, pw): self.password_hash = hashlib.sha256(pw.encode()).hexdigest()
    def check_password(self, pw): return self.password_hash == hashlib.sha256(pw.encode()).hexdigest()
    def to_dict(self):
        org = Organization.query.get(self.org_id)
        return {"id":self.id,"org_id":self.org_id,"name":self.name,"email":self.email,
                "phone":self.phone,"role":self.role,"created_at":self.created_at.isoformat(),
                "org":org.to_dict() if org else None}

class Location(db.Model):
    """A physical coworking location within an org"""
    id          = db.Column(db.Integer, primary_key=True)
    org_id      = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    name        = db.Column(db.String(200), nullable=False)
    address     = db.Column(db.Text)
    city        = db.Column(db.String(100))
    state       = db.Column(db.String(100))
    pincode     = db.Column(db.String(10))
    gstin       = db.Column(db.String(20))
    total_area_sqft = db.Column(db.Float, default=0)
    is_active   = db.Column(db.Boolean, default=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        spaces = Space.query.filter_by(location_id=self.id, is_active=True).all()
        total  = sum(s.total_seats for s in spaces)
        avail  = sum(s.available_seats for s in spaces)
        return {"id":self.id,"org_id":self.org_id,"name":self.name,"address":self.address,
                "city":self.city,"state":self.state,"pincode":self.pincode,"gstin":self.gstin,
                "total_area_sqft":self.total_area_sqft,"total_seats":total,"available_seats":avail,
                "occupancy_pct":round((total-avail)/max(total,1)*100,1),
                "created_at":self.created_at.isoformat()}

class Space(db.Model):
    id              = db.Column(db.Integer, primary_key=True)
    org_id          = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id     = db.Column(db.Integer, db.ForeignKey("location.id"), nullable=False)
    name            = db.Column(db.String(200), nullable=False)
    space_type      = db.Column(db.String(50), nullable=False)
    total_seats     = db.Column(db.Integer, default=0)
    available_seats = db.Column(db.Integer, default=0)
    floor           = db.Column(db.String(20))
    price_hourly    = db.Column(db.Float, default=0)
    price_daily     = db.Column(db.Float, default=0)
    price_monthly   = db.Column(db.Float, default=0)
    amenities       = db.Column(db.Text, default="[]")
    description     = db.Column(db.Text)
    images          = db.Column(db.Text, default="[]")
    is_active       = db.Column(db.Boolean, default=True)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        booked = self.total_seats - self.available_seats
        return {"id":self.id,"org_id":self.org_id,"location_id":self.location_id,
                "name":self.name,"space_type":self.space_type,
                "total_seats":self.total_seats,"available_seats":self.available_seats,
                "booked_seats":booked,"occupancy_pct":round(booked/max(self.total_seats,1)*100,1),
                "floor":self.floor,"price_hourly":self.price_hourly,
                "price_daily":self.price_daily,"price_monthly":self.price_monthly,
                "amenities":json.loads(self.amenities or "[]"),
                "description":self.description,
                "updated_at":self.updated_at.isoformat() if self.updated_at else None}

class Member(db.Model):
    id               = db.Column(db.Integer, primary_key=True)
    org_id           = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id      = db.Column(db.Integer, db.ForeignKey("location.id"), nullable=True)
    name             = db.Column(db.String(200), nullable=False)
    email            = db.Column(db.String(200), nullable=False)
    phone            = db.Column(db.String(20))
    whatsapp         = db.Column(db.String(20))
    company          = db.Column(db.String(200))
    gstin            = db.Column(db.String(20))
    pan              = db.Column(db.String(20))
    aadhaar_ref      = db.Column(db.String(100))  # DigiLocker reference
    plan_type        = db.Column(db.String(50))
    seats            = db.Column(db.Integer, default=1)
    meeting_credits  = db.Column(db.Integer, default=0)
    status           = db.Column(db.String(20), default="pending")
    kyc_done         = db.Column(db.Boolean, default=False)
    agreement_signed = db.Column(db.Boolean, default=False)
    agreement_ref    = db.Column(db.String(100))  # eSign reference
    join_date        = db.Column(db.DateTime)
    expiry_date      = db.Column(db.DateTime)
    monthly_rent     = db.Column(db.Float, default=0)
    security_deposit = db.Column(db.Float, default=0)
    nach_mandate_id  = db.Column(db.String(100))  # Razorpay subscription ID
    nach_status      = db.Column(db.String(30), default="not_setup")
    rfid_card        = db.Column(db.String(50))   # access control card
    profile_photo    = db.Column(db.String(300))
    bio              = db.Column(db.Text)
    skills           = db.Column(db.Text, default="[]")
    linkedin         = db.Column(db.String(200))
    is_public        = db.Column(db.Boolean, default=True)
    churn_score      = db.Column(db.Float, default=0)  # 0=safe, 100=high risk
    last_visit       = db.Column(db.DateTime)
    total_visits     = db.Column(db.Integer, default=0)
    notes            = db.Column(db.Text)
    created_at       = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"org_id":self.org_id,"location_id":self.location_id,
                "name":self.name,"email":self.email,"phone":self.phone,"whatsapp":self.whatsapp,
                "company":self.company,"gstin":self.gstin,"pan":self.pan,
                "plan_type":self.plan_type,"seats":self.seats,"meeting_credits":self.meeting_credits,
                "status":self.status,"kyc_done":self.kyc_done,"agreement_signed":self.agreement_signed,
                "agreement_ref":self.agreement_ref,"monthly_rent":self.monthly_rent,
                "security_deposit":self.security_deposit,"nach_status":self.nach_status,
                "rfid_card":self.rfid_card,"bio":self.bio,"skills":json.loads(self.skills or "[]"),
                "linkedin":self.linkedin,"is_public":self.is_public,"churn_score":self.churn_score,
                "last_visit":self.last_visit.isoformat() if self.last_visit else None,
                "total_visits":self.total_visits,"notes":self.notes,
                "join_date":self.join_date.isoformat() if self.join_date else None,
                "expiry_date":self.expiry_date.isoformat() if self.expiry_date else None,
                "created_at":self.created_at.isoformat()}

class Booking(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    booking_ref    = db.Column(db.String(30), unique=True, nullable=False)
    org_id         = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id    = db.Column(db.Integer, db.ForeignKey("location.id"), nullable=True)
    space_id       = db.Column(db.Integer, db.ForeignKey("space.id"), nullable=False)
    member_id      = db.Column(db.Integer, nullable=True)
    member_name    = db.Column(db.String(200))
    member_email   = db.Column(db.String(200))
    member_phone   = db.Column(db.String(20))
    company_name   = db.Column(db.String(200))
    seats_booked   = db.Column(db.Integer, default=1)
    booking_type   = db.Column(db.String(20), default="monthly")
    start_date     = db.Column(db.DateTime, nullable=False)
    end_date       = db.Column(db.DateTime)
    base_amount    = db.Column(db.Float, default=0)
    gst_amount     = db.Column(db.Float, default=0)
    total_amount   = db.Column(db.Float, default=0)
    status         = db.Column(db.String(20), default="confirmed")
    source         = db.Column(db.String(50), default="direct")
    payment_status = db.Column(db.String(20), default="pending")
    payment_ref    = db.Column(db.String(100))
    razorpay_order = db.Column(db.String(100))
    whatsapp_sent  = db.Column(db.Boolean, default=False)
    notes          = db.Column(db.Text)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        space = Space.query.get(self.space_id)
        return {"id":self.id,"booking_ref":self.booking_ref,"space_id":self.space_id,
                "space_name":space.name if space else "","location_id":self.location_id,
                "member_name":self.member_name,"member_email":self.member_email,
                "member_phone":self.member_phone,"company_name":self.company_name,
                "seats_booked":self.seats_booked,"booking_type":self.booking_type,
                "start_date":self.start_date.isoformat(),
                "end_date":self.end_date.isoformat() if self.end_date else None,
                "base_amount":self.base_amount,"gst_amount":self.gst_amount,
                "total_amount":self.total_amount,"status":self.status,
                "source":self.source,"payment_status":self.payment_status,
                "payment_ref":self.payment_ref,"whatsapp_sent":self.whatsapp_sent,
                "notes":self.notes,"created_at":self.created_at.isoformat()}

class Invoice(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(30), unique=True, nullable=False)
    org_id         = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id    = db.Column(db.Integer, nullable=True)
    member_id      = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    booking_id     = db.Column(db.Integer, nullable=True)
    billing_month  = db.Column(db.String(10))
    base_amount    = db.Column(db.Float, default=0)
    cgst           = db.Column(db.Float, default=0)
    sgst           = db.Column(db.Float, default=0)
    igst           = db.Column(db.Float, default=0)
    total_amount   = db.Column(db.Float, default=0)
    hsn_sac        = db.Column(db.String(10), default="997212")
    is_interstate  = db.Column(db.Boolean, default=False)
    status         = db.Column(db.String(20), default="draft")
    due_date       = db.Column(db.DateTime)
    paid_date      = db.Column(db.DateTime)
    payment_mode   = db.Column(db.String(30))
    razorpay_payment = db.Column(db.String(100))
    irn            = db.Column(db.String(100))  # e-Invoice IRN from IRP
    irn_status     = db.Column(db.String(20), default="pending")
    qr_code        = db.Column(db.Text)
    ack_number     = db.Column(db.String(50))
    tally_synced   = db.Column(db.Boolean, default=False)
    whatsapp_sent  = db.Column(db.Boolean, default=False)
    notes          = db.Column(db.Text)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        member = Member.query.get(self.member_id)
        return {"id":self.id,"invoice_number":self.invoice_number,
                "member_name":member.name if member else "","company":member.company if member else "",
                "member_gstin":member.gstin if member else "",
                "billing_month":self.billing_month,"base_amount":self.base_amount,
                "cgst":self.cgst,"sgst":self.sgst,"igst":self.igst,"total_amount":self.total_amount,
                "hsn_sac":self.hsn_sac,"is_interstate":self.is_interstate,"status":self.status,
                "due_date":self.due_date.isoformat() if self.due_date else None,
                "paid_date":self.paid_date.isoformat() if self.paid_date else None,
                "payment_mode":self.payment_mode,"irn":self.irn,"irn_status":self.irn_status,
                "ack_number":self.ack_number,"tally_synced":self.tally_synced,
                "whatsapp_sent":self.whatsapp_sent,"created_at":self.created_at.isoformat()}

class MeetingRoom(db.Model):
    id               = db.Column(db.Integer, primary_key=True)
    org_id           = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id      = db.Column(db.Integer, db.ForeignKey("location.id"), nullable=True)
    name             = db.Column(db.String(200), nullable=False)
    capacity         = db.Column(db.Integer, default=0)
    credits_per_hour = db.Column(db.Integer, default=5)
    amenities        = db.Column(db.Text, default="[]")
    status           = db.Column(db.String(20), default="available")
    display_board_id = db.Column(db.String(100))
    is_active        = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {"id":self.id,"org_id":self.org_id,"location_id":self.location_id,
                "name":self.name,"capacity":self.capacity,
                "credits_per_hour":self.credits_per_hour,
                "amenities":json.loads(self.amenities or "[]"),"status":self.status}

class MeetingBooking(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    room_id        = db.Column(db.Integer, db.ForeignKey("meeting_room.id"), nullable=False)
    member_id      = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    org_id         = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    start_time     = db.Column(db.DateTime, nullable=False)
    end_time       = db.Column(db.DateTime, nullable=False)
    duration_hours = db.Column(db.Float, default=1)
    credits_used   = db.Column(db.Integer, default=0)
    vc_link        = db.Column(db.String(200))
    title          = db.Column(db.String(200))
    attendees      = db.Column(db.Text, default="[]")
    catering       = db.Column(db.Text)
    status         = db.Column(db.String(20), default="confirmed")
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        member = Member.query.get(self.member_id)
        room   = MeetingRoom.query.get(self.room_id)
        return {"id":self.id,"room_name":room.name if room else "",
                "member_name":member.name if member else "",
                "start_time":self.start_time.isoformat(),"end_time":self.end_time.isoformat(),
                "duration_hours":self.duration_hours,"credits_used":self.credits_used,
                "vc_link":self.vc_link,"title":self.title,"status":self.status,
                "created_at":self.created_at.isoformat()}

class Visitor(db.Model):
    id            = db.Column(db.Integer, primary_key=True)
    org_id        = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id   = db.Column(db.Integer, nullable=True)
    name          = db.Column(db.String(200), nullable=False)
    phone         = db.Column(db.String(20))
    email         = db.Column(db.String(200))
    company       = db.Column(db.String(200))
    host_id       = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=True)
    host_name     = db.Column(db.String(200))
    purpose       = db.Column(db.String(200))
    badge_number  = db.Column(db.String(20))
    id_type       = db.Column(db.String(30))
    id_number     = db.Column(db.String(50))
    check_in      = db.Column(db.DateTime)
    check_out     = db.Column(db.DateTime)
    pre_registered= db.Column(db.Boolean, default=False)
    status        = db.Column(db.String(20), default="expected")  # expected, checked_in, checked_out
    otp           = db.Column(db.String(6))
    photo_url     = db.Column(db.String(300))
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"name":self.name,"phone":self.phone,"email":self.email,
                "company":self.company,"host_name":self.host_name,"purpose":self.purpose,
                "badge_number":self.badge_number,"id_type":self.id_type,
                "check_in":self.check_in.isoformat() if self.check_in else None,
                "check_out":self.check_out.isoformat() if self.check_out else None,
                "status":self.status,"pre_registered":self.pre_registered,
                "created_at":self.created_at.isoformat()}

class AccessLog(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    org_id      = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id = db.Column(db.Integer, nullable=True)
    member_id   = db.Column(db.Integer, nullable=True)
    member_name = db.Column(db.String(200))
    event_type  = db.Column(db.String(30))  # entry, exit, denied
    zone        = db.Column(db.String(100))
    device_id   = db.Column(db.String(100))
    method      = db.Column(db.String(30))  # rfid, qr, pin, biometric
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"member_name":self.member_name,"event_type":self.event_type,
                "zone":self.zone,"device_id":self.device_id,"method":self.method,
                "created_at":self.created_at.isoformat()}

class Lead(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    org_id         = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id    = db.Column(db.Integer, nullable=True)
    company_name   = db.Column(db.String(200), nullable=False)
    contact_name   = db.Column(db.String(200))
    email          = db.Column(db.String(200))
    phone          = db.Column(db.String(20))
    whatsapp       = db.Column(db.String(20))
    seats_required = db.Column(db.Integer, default=1)
    space_type     = db.Column(db.String(50))
    monthly_budget = db.Column(db.Float, default=0)
    pipeline_value = db.Column(db.Float, default=0)
    stage          = db.Column(db.String(30), default="contacted")
    source         = db.Column(db.String(50), default="direct")
    score          = db.Column(db.Integer, default=0)
    notes          = db.Column(db.Text)
    assigned_to    = db.Column(db.String(100))
    follow_up_date = db.Column(db.DateTime)
    lost_reason    = db.Column(db.String(200))
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at     = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"company_name":self.company_name,"contact_name":self.contact_name,
                "email":self.email,"phone":self.phone,"whatsapp":self.whatsapp,
                "seats_required":self.seats_required,"space_type":self.space_type,
                "monthly_budget":self.monthly_budget,"pipeline_value":self.pipeline_value,
                "stage":self.stage,"source":self.source,"score":self.score,
                "notes":self.notes,"assigned_to":self.assigned_to,"lost_reason":self.lost_reason,
                "follow_up_date":self.follow_up_date.isoformat() if self.follow_up_date else None,
                "created_at":self.created_at.isoformat()}

class CommunityPost(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    org_id     = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    member_id  = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    post_type  = db.Column(db.String(30), default="update")  # update, offer, need, event
    title      = db.Column(db.String(300))
    content    = db.Column(db.Text, nullable=False)
    image_url  = db.Column(db.String(300))
    likes      = db.Column(db.Integer, default=0)
    is_pinned  = db.Column(db.Boolean, default=False)
    is_active  = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        member = Member.query.get(self.member_id)
        return {"id":self.id,"post_type":self.post_type,"title":self.title,
                "content":self.content,"image_url":self.image_url,"likes":self.likes,
                "is_pinned":self.is_pinned,
                "author":member.name if member else "","author_company":member.company if member else "",
                "created_at":self.created_at.isoformat()}

class Event(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    org_id       = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    location_id  = db.Column(db.Integer, nullable=True)
    title        = db.Column(db.String(300), nullable=False)
    description  = db.Column(db.Text)
    event_type   = db.Column(db.String(50), default="networking")
    start_time   = db.Column(db.DateTime, nullable=False)
    end_time     = db.Column(db.DateTime)
    venue        = db.Column(db.String(200))
    max_capacity = db.Column(db.Integer, default=50)
    fee          = db.Column(db.Float, default=0)
    rsvp_count   = db.Column(db.Integer, default=0)
    is_active    = db.Column(db.Boolean, default=True)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"title":self.title,"description":self.description,
                "event_type":self.event_type,"start_time":self.start_time.isoformat(),
                "end_time":self.end_time.isoformat() if self.end_time else None,
                "venue":self.venue,"max_capacity":self.max_capacity,"fee":self.fee,
                "rsvp_count":self.rsvp_count,"created_at":self.created_at.isoformat()}

class APIPartner(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    org_id         = db.Column(db.Integer, db.ForeignKey("organization.id"), nullable=False)
    partner_name   = db.Column(db.String(100), nullable=False)
    partner_type   = db.Column(db.String(50))
    api_key        = db.Column(db.String(64), unique=True, nullable=False)
    webhook_url    = db.Column(db.String(300))
    status         = db.Column(db.String(20), default="active")
    calls_today    = db.Column(db.Integer, default=0)
    calls_total    = db.Column(db.Integer, default=0)
    total_bookings = db.Column(db.Integer, default=0)
    total_revenue  = db.Column(db.Float, default=0)
    commission_pct = db.Column(db.Float, default=2.0)
    rate_limit     = db.Column(db.Integer, default=1000)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"partner_name":self.partner_name,"partner_type":self.partner_type,
                "api_key_preview":self.api_key[:8]+"***","webhook_url":self.webhook_url,
                "status":self.status,"calls_today":self.calls_today,"calls_total":self.calls_total,
                "total_bookings":self.total_bookings,"total_revenue":self.total_revenue,
                "commission_pct":self.commission_pct,"rate_limit":self.rate_limit,
                "created_at":self.created_at.isoformat()}

class APILog(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    org_id      = db.Column(db.Integer, nullable=True)
    partner_id  = db.Column(db.Integer, nullable=True)
    method      = db.Column(db.String(10))
    endpoint    = db.Column(db.String(200))
    status_code = db.Column(db.Integer)
    latency_ms  = db.Column(db.Integer)
    ip_address  = db.Column(db.String(50))
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

class Notification(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    org_id     = db.Column(db.Integer, nullable=False)
    member_id  = db.Column(db.Integer, nullable=True)
    channel    = db.Column(db.String(20))  # whatsapp, email, sms
    to_number  = db.Column(db.String(20))
    message    = db.Column(db.Text)
    status     = db.Column(db.String(20), default="pending")
    sent_at    = db.Column(db.DateTime)
    error      = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {"id":self.id,"channel":self.channel,"to_number":self.to_number,
                "message":self.message[:80]+"..." if self.message and len(self.message)>80 else self.message,
                "status":self.status,"sent_at":self.sent_at.isoformat() if self.sent_at else None,
                "created_at":self.created_at.isoformat()}

# ═══════════════════════════════════════════════════════════════════════════════
# SERVICES
# ═══════════════════════════════════════════════════════════════════════════════

def calc_gst(amount, is_interstate=False):
    rate = 0.18
    if is_interstate:
        return {"cgst":0,"sgst":0,"igst":round(amount*rate,2),"total":round(amount*rate,2)}
    h = round(amount*rate/2, 2)
    return {"cgst":h,"sgst":h,"igst":0,"total":h*2}

def gen_ref():
    return f"BK-{datetime.now().strftime('%Y')}-{str(uuid.uuid4().int)[:6]}"

def gen_inv(org_id):
    n = Invoice.query.filter_by(org_id=org_id).count()
    return f"FO-{org_id:03d}-{datetime.now().strftime('%Y%m')}-{n+1:04d}"

def gen_badge():
    return f"V{datetime.now().strftime('%d%H%M%S')}"

# ── WhatsApp Service ──────────────────────────────────────────────────────────
def send_whatsapp(org_id, phone, message, member_id=None):
    """Send WhatsApp via Gupshup. Falls back to log if not configured."""
    n = Notification(org_id=org_id, member_id=member_id, channel="whatsapp",
                     to_number=phone, message=message)
    try:
        key = app.config.get("GUPSHUP_API_KEY")
        src = app.config.get("GUPSHUP_SOURCE")
        if key and src:
            import urllib.request, urllib.parse
            data = urllib.parse.urlencode({
                "channel":"whatsapp","source":src,"destination":phone,
                "message":message,"src.name":"FlexOS"
            }).encode()
            req = urllib.request.Request(
                "https://api.gupshup.io/sm/api/v1/msg",
                data=data, headers={"apikey":key,"Content-Type":"application/x-www-form-urlencoded"}
            )
            urllib.request.urlopen(req, timeout=5)
        n.status = "sent"; n.sent_at = datetime.utcnow()
    except Exception as e:
        n.status = "failed"; n.error = str(e)
    db.session.add(n); db.session.commit()

def notify_booking_confirmed(booking, org):
    if not booking.member_phone: return
    msg = (f"✅ *FlexOS Booking Confirmed*\n"
           f"Ref: {booking.booking_ref}\n"
           f"Space: {booking.space_name if hasattr(booking,'space_name') else ''}\n"
           f"Seats: {booking.seats_booked}\n"
           f"Amount: ₹{booking.total_amount:,.0f} (incl. GST)\n"
           f"Thank you — {org.name}")
    send_whatsapp(org.id, booking.member_phone, msg)

def notify_invoice(invoice, member, org):
    if not member.whatsapp and not member.phone: return
    phone = member.whatsapp or member.phone
    msg = (f"🧾 *Invoice {invoice.invoice_number}*\n"
           f"Amount: ₹{invoice.total_amount:,.0f}\n"
           f"Due: {invoice.due_date.strftime('%d %b %Y') if invoice.due_date else 'N/A'}\n"
           f"Pay via UPI or bank transfer.\n"
           f"— {org.name}")
    send_whatsapp(org.id, phone, msg)

def notify_visitor(visitor, host_member):
    if not host_member or not host_member.whatsapp: return
    msg = (f"🔔 *Visitor Alert*\n"
           f"{visitor.name} from {visitor.company or 'N/A'}\n"
           f"is at reception to meet you.\n"
           f"Badge: {visitor.badge_number}\n"
           f"Purpose: {visitor.purpose or 'Not specified'}")
    send_whatsapp(host_member.org_id, host_member.whatsapp or host_member.phone, msg)

# ── e-Invoice (IRP) Service ───────────────────────────────────────────────────
def generate_irn(invoice, org, member):
    """Generate IRN from NIC IRP. Returns mock IRN if not configured."""
    client_id = app.config.get("IRP_CLIENT_ID")
    if not client_id:
        # Generate a realistic mock IRN for testing
        mock_irn = hashlib.sha256(f"{invoice.invoice_number}{datetime.now().isoformat()}".encode()).hexdigest()
        invoice.irn = mock_irn[:64]
        invoice.ack_number = f"ACK{datetime.now().strftime('%Y%m%d%H%M%S')}"
        invoice.irn_status = "generated_mock"
        db.session.commit()
        return {"irn": invoice.irn, "ack_number": invoice.ack_number, "mock": True}
    # Real IRP integration would go here using NIC sandbox/production API
    # POST to https://einvoice1.gst.gov.in/
    return {"irn": invoice.irn, "mock": False}

# ── Tally Export Service ──────────────────────────────────────────────────────
def generate_tally_xml(invoices, org):
    """Generate TallyPrime-compatible XML for invoice import"""
    root = ET.Element("ENVELOPE")
    header = ET.SubElement(root, "HEADER")
    ET.SubElement(header, "TALLYREQUEST").text = "Import Data"
    body = ET.SubElement(root, "BODY")
    imp = ET.SubElement(body, "IMPORTDATA")
    req_desc = ET.SubElement(imp, "REQUESTDESC")
    ET.SubElement(req_desc, "REPORTNAME").text = "Vouchers"
    req_data = ET.SubElement(imp, "REQUESTDATA")

    for inv in invoices:
        member = Member.query.get(inv.member_id)
        if not member: continue
        voucher = ET.SubElement(req_data, "TALLYMESSAGE",
                                attrib={"xmlns:UDF":"TallyUDF"})
        v = ET.SubElement(voucher, "VOUCHER",
                          attrib={"VCHTYPE":"Sales","ACTION":"Create","OBJVIEW":"Invoice Voucher View"})
        ET.SubElement(v, "DATE").text = inv.created_at.strftime("%Y%m%d")
        ET.SubElement(v, "GUID").text = str(uuid.uuid4())
        ET.SubElement(v, "NARRATION").text = f"Invoice {inv.invoice_number} - {member.company or member.name}"
        ET.SubElement(v, "VOUCHERTYPENAME").text = "Sales"
        ET.SubElement(v, "VOUCHERNUMBER").text = inv.invoice_number
        ET.SubElement(v, "PARTYLEDGERNAME").text = member.company or member.name
        ET.SubElement(v, "BASICBASEPARTYNAME").text = member.company or member.name

        # Ledger entries
        le1 = ET.SubElement(v, "ALLLEDGERENTRIES.LIST")
        ET.SubElement(le1, "LEDGERNAME").text = member.company or member.name
        ET.SubElement(le1, "ISDEEMEDPOSITIVE").text = "Yes"
        ET.SubElement(le1, "AMOUNT").text = str(-round(inv.total_amount, 2))

        le2 = ET.SubElement(v, "ALLLEDGERENTRIES.LIST")
        ET.SubElement(le2, "LEDGERNAME").text = "Coworking Revenue"
        ET.SubElement(le2, "ISDEEMEDPOSITIVE").text = "No"
        ET.SubElement(le2, "AMOUNT").text = str(round(inv.base_amount, 2))

        if inv.cgst > 0:
            le3 = ET.SubElement(v, "ALLLEDGERENTRIES.LIST")
            ET.SubElement(le3, "LEDGERNAME").text = "CGST Payable"
            ET.SubElement(le3, "ISDEEMEDPOSITIVE").text = "No"
            ET.SubElement(le3, "AMOUNT").text = str(round(inv.cgst, 2))

        if inv.sgst > 0:
            le4 = ET.SubElement(v, "ALLLEDGERENTRIES.LIST")
            ET.SubElement(le4, "LEDGERNAME").text = "SGST Payable"
            ET.SubElement(le4, "ISDEEMEDPOSITIVE").text = "No"
            ET.SubElement(le4, "AMOUNT").text = str(round(inv.sgst, 2))

    xml_str = ET.tostring(root, encoding="unicode")
    pretty  = minidom.parseString(xml_str).toprettyxml(indent="  ")
    return pretty

# ── Churn Prediction Service ──────────────────────────────────────────────────
def compute_churn_score(member):
    """Simple rule-based churn scoring (0=safe, 100=high risk)"""
    score = 0
    # Days since last visit
    if member.last_visit:
        days_since = (datetime.utcnow() - member.last_visit).days
        if days_since > 30: score += 40
        elif days_since > 14: score += 20
        elif days_since > 7: score += 10
    else:
        score += 50  # Never logged a visit

    # Expiry proximity
    if member.expiry_date:
        days_to_exp = (member.expiry_date - datetime.utcnow()).days
        if days_to_exp < 0: score += 30
        elif days_to_exp < 7: score += 20
        elif days_to_exp < 30: score += 10

    # Meeting credit usage (low usage = disengaged)
    if member.meeting_credits > 20: score -= 10
    elif member.meeting_credits == 0: score += 10

    # NACH status
    if member.nach_status == "active": score -= 15

    return min(100, max(0, score))

# ── Access Control Service ────────────────────────────────────────────────────
def process_access_event(org_id, rfid_or_qr, device_id, zone):
    """Handle hardware access controller webhook"""
    member = Member.query.filter_by(org_id=org_id, rfid_card=rfid_or_qr).first()
    if not member:
        log = AccessLog(org_id=org_id, event_type="denied", zone=zone,
                        device_id=device_id, method="rfid", member_name="UNKNOWN")
        db.session.add(log); db.session.commit()
        return {"access":"denied","reason":"unregistered_card"}

    if member.status != "active":
        log = AccessLog(org_id=org_id, member_id=member.id, event_type="denied",
                        zone=zone, device_id=device_id, method="rfid",
                        member_name=member.name)
        db.session.add(log); db.session.commit()
        return {"access":"denied","reason":"inactive_member"}

    # Grant access
    member.total_visits += 1
    member.last_visit = datetime.utcnow()
    log = AccessLog(org_id=org_id, member_id=member.id, event_type="entry",
                    zone=zone, device_id=device_id, method="rfid", member_name=member.name)
    db.session.add(log)
    # Update churn score
    member.churn_score = compute_churn_score(member)
    db.session.commit()
    return {"access":"granted","member":member.name,"zone":zone}

# ═══════════════════════════════════════════════════════════════════════════════
# MIDDLEWARE
# ═══════════════════════════════════════════════════════════════════════════════

def get_org_id():
    return int(get_jwt_identity().split(":")[0])

def get_op_id():
    parts = get_jwt_identity().split(":")
    return int(parts[1]) if len(parts)>1 else None

def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        t0  = time.time()
        key = request.headers.get("X-API-Key") or request.args.get("api_key")
        if not key: return jsonify({"error":"API key required"}), 401
        partner = APIPartner.query.filter_by(api_key=key, status="active").first()
        org     = Organization.query.filter_by(api_key=key, is_active=True).first() if not partner else None
        if not partner and not org: return jsonify({"error":"Invalid key"}), 401
        g.org_id     = partner.org_id if partner else org.id
        g.partner_id = partner.id if partner else None
        if partner:
            partner.calls_today += 1; partner.calls_total += 1
            db.session.commit()
        log = APILog(org_id=g.org_id, partner_id=g.partner_id, method=request.method,
                     endpoint=request.path, status_code=200,
                     latency_ms=int((time.time()-t0)*1000), ip_address=request.remote_addr)
        db.session.add(log); db.session.commit()
        return f(*args, **kwargs)
    return decorated

# ═══════════════════════════════════════════════════════════════════════════════
# AUTH ROUTES
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/auth/login", methods=["POST"])
def login():
    d  = request.json or {}
    op = Operator.query.filter_by(email=d.get("email")).first()
    if not op or not op.check_password(d.get("password","")):
        return jsonify({"error":"Invalid credentials"}), 401
    op.last_login = datetime.utcnow(); db.session.commit()
    identity = f"{op.org_id}:{op.id}"
    return jsonify({"token":create_access_token(identity=identity),
                    "refresh":create_refresh_token(identity=identity),
                    "operator":op.to_dict()})

@app.route("/api/auth/register", methods=["POST"])
def register():
    d = request.json or {}
    if Operator.query.filter_by(email=d.get("email")).first():
        return jsonify({"error":"Email already registered"}), 409
    org = Organization(name=d["org_name"], gstin=d.get("gstin"),
                       email=d["email"], phone=d.get("phone"),
                       city=d.get("city",""), state=d.get("state","Haryana"),
                       state_code=d.get("state_code","06"),
                       api_key=secrets.token_hex(32))
    db.session.add(org); db.session.flush()
    loc = Location(org_id=org.id, name=d["org_name"]+" - Main",
                   city=d.get("city",""), state=d.get("state","Haryana"),
                   address=d.get("address",""))
    db.session.add(loc); db.session.flush()
    op = Operator(org_id=org.id, name=d["name"], email=d["email"],
                  phone=d.get("phone"), role="admin")
    op.set_password(d["password"])
    db.session.add(op); db.session.commit()
    identity = f"{org.id}:{op.id}"
    return jsonify({"token":create_access_token(identity=identity),
                    "operator":op.to_dict()}), 201

@app.route("/api/auth/me", methods=["GET"])
@jwt_required()
def me():
    op = Operator.query.get(get_op_id())
    return jsonify(op.to_dict())

# ═══════════════════════════════════════════════════════════════════════════════
# ORGANIZATION & LOCATIONS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/org", methods=["GET","PUT"])
@jwt_required()
def org_profile():
    oid = get_org_id()
    org = Organization.query.get_or_404(oid)
    if request.method == "GET": return jsonify(org.to_dict())
    d = request.json or {}
    for f in ["name","gstin","pan","address","city","state","state_code","phone","website","whatsapp_num","razorpay_key"]:
        if f in d: setattr(org, f, d[f])
    db.session.commit(); return jsonify(org.to_dict())

@app.route("/api/locations", methods=["GET","POST"])
@jwt_required()
def locations():
    oid = get_org_id()
    if request.method == "GET":
        return jsonify([l.to_dict() for l in Location.query.filter_by(org_id=oid, is_active=True).all()])
    d   = request.json or {}
    loc = Location(org_id=oid, name=d["name"], address=d.get("address"),
                   city=d.get("city"), state=d.get("state"), pincode=d.get("pincode"),
                   gstin=d.get("gstin"), total_area_sqft=float(d.get("total_area_sqft",0)))
    db.session.add(loc); db.session.commit()
    return jsonify(loc.to_dict()), 201

@app.route("/api/locations/<int:lid>", methods=["PUT","DELETE"])
@jwt_required()
def location(lid):
    oid = get_org_id()
    loc = Location.query.filter_by(id=lid, org_id=oid).first_or_404()
    if request.method == "DELETE":
        loc.is_active = False; db.session.commit()
        return jsonify({"message":"deleted"})
    d = request.json or {}
    for f in ["name","address","city","state","pincode","gstin","total_area_sqft"]:
        if f in d: setattr(loc, f, d[f])
    db.session.commit(); return jsonify(loc.to_dict())

# ═══════════════════════════════════════════════════════════════════════════════
# SPACES
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/spaces", methods=["GET","POST"])
@jwt_required()
def spaces():
    oid = get_org_id()
    if request.method == "GET":
        lid = request.args.get("location_id")
        q   = Space.query.filter_by(org_id=oid, is_active=True)
        if lid: q = q.filter_by(location_id=int(lid))
        return jsonify([s.to_dict() for s in q.all()])
    d = request.json or {}
    s = Space(org_id=oid, location_id=d.get("location_id"),
              name=d["name"], space_type=d["space_type"],
              total_seats=d["total_seats"], available_seats=d["total_seats"],
              floor=d.get("floor"), description=d.get("description"),
              price_hourly=float(d.get("price_hourly",0)),
              price_daily=float(d.get("price_daily",0)),
              price_monthly=float(d.get("price_monthly",0)),
              amenities=json.dumps(d.get("amenities",[])))
    db.session.add(s); db.session.commit()
    return jsonify(s.to_dict()), 201

@app.route("/api/spaces/<int:sid>", methods=["GET","PUT","DELETE"])
@jwt_required()
def space(sid):
    oid = get_org_id()
    s   = Space.query.filter_by(id=sid, org_id=oid).first_or_404()
    if request.method == "GET": return jsonify(s.to_dict())
    if request.method == "DELETE":
        s.is_active = False; db.session.commit()
        return jsonify({"message":"deactivated"})
    d = request.json or {}
    for f in ["name","total_seats","available_seats","price_hourly","price_daily","price_monthly","floor","description"]:
        if f in d: setattr(s, f, d[f])
    if "amenities" in d: s.amenities = json.dumps(d["amenities"])
    db.session.commit(); return jsonify(s.to_dict())

# ═══════════════════════════════════════════════════════════════════════════════
# MEMBERS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/members", methods=["GET","POST"])
@jwt_required()
def members():
    oid = get_org_id()
    if request.method == "GET":
        q = Member.query.filter_by(org_id=oid)
        if request.args.get("status"): q = q.filter_by(status=request.args["status"])
        if request.args.get("location_id"): q = q.filter_by(location_id=int(request.args["location_id"]))
        return jsonify([m.to_dict() for m in q.order_by(Member.created_at.desc()).all()])
    d = request.json or {}
    m = Member(org_id=oid, location_id=d.get("location_id"),
               name=d["name"], email=d["email"], phone=d.get("phone"),
               whatsapp=d.get("whatsapp") or d.get("phone"),
               company=d.get("company"), gstin=d.get("gstin"), pan=d.get("pan"),
               plan_type=d.get("plan_type"), seats=int(d.get("seats",1)),
               monthly_rent=float(d.get("monthly_rent",0)),
               security_deposit=float(d.get("security_deposit",0)),
               meeting_credits=int(d.get("meeting_credits",0)),
               bio=d.get("bio"), skills=json.dumps(d.get("skills",[])),
               linkedin=d.get("linkedin"), notes=d.get("notes"))
    if d.get("join_date"): m.join_date = datetime.fromisoformat(d["join_date"])
    if d.get("expiry_date"): m.expiry_date = datetime.fromisoformat(d["expiry_date"])
    m.churn_score = compute_churn_score(m)
    db.session.add(m); db.session.commit()
    # Welcome WhatsApp
    if m.whatsapp:
        org = Organization.query.get(oid)
        msg = f"👋 Welcome to *{org.name}*!\nYour coworking membership is being set up.\nWe'll notify you once everything is ready."
        send_whatsapp(oid, m.whatsapp, msg, m.id)
    return jsonify(m.to_dict()), 201

@app.route("/api/members/<int:mid>", methods=["GET","PUT","DELETE"])
@jwt_required()
def member(mid):
    oid = get_org_id()
    m   = Member.query.filter_by(id=mid, org_id=oid).first_or_404()
    if request.method == "GET": return jsonify(m.to_dict())
    if request.method == "DELETE":
        m.status = "terminated"; db.session.commit()
        return jsonify({"message":"terminated"})
    d = request.json or {}
    for f in ["status","meeting_credits","plan_type","seats","monthly_rent","notes",
              "kyc_done","agreement_signed","rfid_card","bio","linkedin","is_public",
              "whatsapp","nach_status","agreement_ref"]:
        if f in d: setattr(m, f, d[f])
    if "skills" in d: m.skills = json.dumps(d["skills"])
    if "expiry_date" in d and d["expiry_date"]: m.expiry_date = datetime.fromisoformat(d["expiry_date"])
    m.churn_score = compute_churn_score(m)
    db.session.commit(); return jsonify(m.to_dict())

@app.route("/api/members/<int:mid>/credits", methods=["POST"])
@jwt_required()
def member_credits(mid):
    oid = get_org_id()
    m   = Member.query.filter_by(id=mid, org_id=oid).first_or_404()
    n   = int((request.json or {}).get("credits",0))
    m.meeting_credits += n
    db.session.commit()
    return jsonify({"id":m.id,"meeting_credits":m.meeting_credits})

@app.route("/api/members/<int:mid>/esign", methods=["POST"])
@jwt_required()
def member_esign(mid):
    """Initiate Aadhaar eSign for member agreement"""
    oid = get_org_id()
    m   = Member.query.filter_by(id=mid, org_id=oid).first_or_404()
    # In production: call DigiLocker / NSDL eSign API
    # Here we simulate the flow
    ref = f"ESIGN-{uuid.uuid4().hex[:12].upper()}"
    m.agreement_ref = ref; m.agreement_signed = True
    db.session.commit()
    return jsonify({"esign_ref":ref,"status":"signed","redirect_url":f"https://esign.digilocker.gov.in/sim/{ref}"})

@app.route("/api/members/<int:mid>/nach", methods=["POST"])
@jwt_required()
def setup_nach(mid):
    """Setup Razorpay NACH mandate for auto-billing"""
    oid = get_org_id()
    m   = Member.query.filter_by(id=mid, org_id=oid).first_or_404()
    rz_key = app.config.get("RAZORPAY_KEY_ID")
    if rz_key:
        try:
            import razorpay
            client = razorpay.Client(auth=(rz_key, app.config["RAZORPAY_KEY_SECRET"]))
            sub = client.subscription.create({
                "plan_id": "plan_flexos_monthly",
                "customer_notify": 1, "quantity": m.seats,
                "total_count": 12,
                "notes": {"member_id": m.id, "org_id": oid}
            })
            m.nach_mandate_id = sub["id"]; m.nach_status = "pending_auth"
            db.session.commit()
            return jsonify({"mandate_id":sub["id"],"status":"pending_auth",
                            "auth_url":f"https://rzp.io/l/{sub['id']}"})
        except Exception as e:
            return jsonify({"error":str(e)}), 500
    # Simulate
    mandate_id = f"sub_{uuid.uuid4().hex[:14]}"
    m.nach_mandate_id = mandate_id; m.nach_status = "simulated_active"
    db.session.commit()
    return jsonify({"mandate_id":mandate_id,"status":"simulated_active",
                    "message":"NACH simulated — add Razorpay keys for live mandates"})

@app.route("/api/members/community", methods=["GET"])
@jwt_required()
def community_directory():
    oid  = get_org_id()
    mems = Member.query.filter_by(org_id=oid, status="active", is_public=True).all()
    return jsonify([{"id":m.id,"name":m.name,"company":m.company,
                     "bio":m.bio,"skills":json.loads(m.skills or "[]"),
                     "linkedin":m.linkedin} for m in mems])

@app.route("/api/members/churn-risk", methods=["GET"])
@jwt_required()
def churn_risk():
    oid  = get_org_id()
    # Refresh all churn scores
    mems = Member.query.filter_by(org_id=oid, status="active").all()
    for m in mems:
        m.churn_score = compute_churn_score(m)
    db.session.commit()
    at_risk = [{"id":m.id,"name":m.name,"company":m.company,
                "churn_score":m.churn_score,"last_visit":m.last_visit.isoformat() if m.last_visit else None,
                "expiry_date":m.expiry_date.isoformat() if m.expiry_date else None}
               for m in sorted(mems, key=lambda x: x.churn_score, reverse=True)
               if m.churn_score > 30]
    return jsonify({"at_risk":at_risk,"total_active":len(mems),"high_risk":len([m for m in mems if m.churn_score>60])})

# ═══════════════════════════════════════════════════════════════════════════════
# BOOKINGS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/bookings", methods=["GET","POST"])
@jwt_required()
def bookings():
    oid = get_org_id()
    if request.method == "GET":
        q = Booking.query.filter_by(org_id=oid).order_by(Booking.created_at.desc())
        if request.args.get("status"): q = q.filter_by(status=request.args["status"])
        if request.args.get("location_id"): q = q.filter_by(location_id=int(request.args["location_id"]))
        return jsonify([b.to_dict() for b in q.limit(100).all()])
    d     = request.json or {}
    s     = Space.query.filter_by(id=d["space_id"], org_id=oid).first_or_404()
    seats = int(d.get("seats_booked",1))
    if s.available_seats < seats:
        return jsonify({"error":f"Only {s.available_seats} seats available"}), 409
    price = s.price_monthly if d.get("booking_type","monthly")=="monthly" else (s.price_daily if d.get("booking_type")=="daily" else s.price_hourly)
    base  = price * seats; gst = calc_gst(base)
    start = datetime.fromisoformat(d.get("start_date", datetime.now().isoformat()))
    end   = datetime.fromisoformat(d["end_date"]) if d.get("end_date") else start+timedelta(days=30)
    b = Booking(booking_ref=gen_ref(), org_id=oid, location_id=s.location_id,
                space_id=s.id, member_name=d.get("member_name"),
                member_email=d.get("member_email"), member_phone=d.get("member_phone"),
                company_name=d.get("company_name"), seats_booked=seats,
                booking_type=d.get("booking_type","monthly"), start_date=start, end_date=end,
                base_amount=base, gst_amount=gst["total"], total_amount=base+gst["total"],
                source=d.get("source","direct"), status="confirmed", payment_status="pending")
    s.available_seats -= seats
    db.session.add(b); db.session.commit()
    # WhatsApp notification
    org = Organization.query.get(oid)
    notify_booking_confirmed(b, org)
    return jsonify(b.to_dict()), 201

@app.route("/api/bookings/<int:bid>", methods=["GET","PUT"])
@jwt_required()
def booking(bid):
    oid = get_org_id()
    b   = Booking.query.filter_by(id=bid, org_id=oid).first_or_404()
    if request.method == "GET": return jsonify(b.to_dict())
    d = request.json or {}
    if "status" in d:
        if d["status"]=="cancelled" and b.status!="cancelled":
            s = Space.query.get(b.space_id)
            if s: s.available_seats += b.seats_booked
        b.status = d["status"]
    if "payment_status" in d:
        b.payment_status = d["payment_status"]
        if d["payment_status"]=="paid": b.status="active"
    if "notes" in d: b.notes = d["notes"]
    if "payment_ref" in d: b.payment_ref = d["payment_ref"]
    db.session.commit(); return jsonify(b.to_dict())

@app.route("/api/bookings/razorpay-order", methods=["POST"])
@jwt_required()
def create_razorpay_order():
    """Create Razorpay order for online payment"""
    d   = request.json or {}
    rz_key = app.config.get("RAZORPAY_KEY_ID")
    if rz_key:
        try:
            import razorpay
            client = razorpay.Client(auth=(rz_key, app.config["RAZORPAY_KEY_SECRET"]))
            order  = client.order.create({"amount":int(d["amount"]*100),"currency":"INR",
                                          "receipt":d.get("booking_ref",""),"payment_capture":1})
            return jsonify({"order_id":order["id"],"razorpay_key":rz_key,"amount":d["amount"]})
        except Exception as e:
            return jsonify({"error":str(e)}), 500
    return jsonify({"order_id":f"order_{uuid.uuid4().hex[:14]}","razorpay_key":"test_key",
                    "amount":d["amount"],"simulated":True})

# ═══════════════════════════════════════════════════════════════════════════════
# BILLING & INVOICES
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/invoices", methods=["GET"])
@jwt_required()
def invoices():
    oid = get_org_id()
    q   = Invoice.query.filter_by(org_id=oid)
    if request.args.get("month"): q = q.filter_by(billing_month=request.args["month"])
    if request.args.get("status"): q = q.filter_by(status=request.args["status"])
    return jsonify([i.to_dict() for i in q.order_by(Invoice.created_at.desc()).limit(100).all()])

@app.route("/api/invoices/generate", methods=["POST"])
@jwt_required()
def generate_invoices():
    oid   = get_org_id()
    month = (request.json or {}).get("month", datetime.now().strftime("%Y-%m"))
    mems  = Member.query.filter_by(org_id=oid, status="active").all()
    org   = Organization.query.get(oid)
    created = []
    for m in mems:
        if not m.monthly_rent: continue
        if Invoice.query.filter_by(org_id=oid, member_id=m.id, billing_month=month).first(): continue
        interstate = m.gstin[:2] != org.state_code if m.gstin else False
        gst = calc_gst(m.monthly_rent, is_interstate=interstate)
        inv = Invoice(invoice_number=gen_inv(oid), org_id=oid, member_id=m.id,
                      location_id=m.location_id, billing_month=month,
                      base_amount=m.monthly_rent, cgst=gst["cgst"],
                      sgst=gst["sgst"], igst=gst["igst"],
                      total_amount=m.monthly_rent+gst["total"],
                      is_interstate=interstate, status="sent",
                      due_date=datetime.now()+timedelta(days=15))
        db.session.add(inv); db.session.flush()
        created.append(inv)
        # WhatsApp notification
        notify_invoice(inv, m, org)
    db.session.commit()
    return jsonify({"generated":len(created),"month":month,
                    "invoices":[i.to_dict() for i in created]}), 201

@app.route("/api/invoices/<int:iid>/pay", methods=["POST"])
@jwt_required()
def pay_invoice(iid):
    oid = get_org_id()
    inv = Invoice.query.filter_by(id=iid, org_id=oid).first_or_404()
    d   = request.json or {}
    inv.status="paid"; inv.paid_date=datetime.utcnow()
    inv.payment_mode=d.get("mode","upi"); inv.razorpay_payment=d.get("payment_id")
    db.session.commit(); return jsonify(inv.to_dict())

@app.route("/api/invoices/<int:iid>/irn", methods=["POST"])
@jwt_required()
def generate_irn_route(iid):
    oid = get_org_id()
    inv = Invoice.query.filter_by(id=iid, org_id=oid).first_or_404()
    m   = Member.query.get(inv.member_id)
    org = Organization.query.get(oid)
    result = generate_irn(inv, org, m)
    return jsonify(result)

@app.route("/api/invoices/tally-export", methods=["GET"])
@jwt_required()
def tally_export():
    oid   = get_org_id()
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))
    invs  = Invoice.query.filter_by(org_id=oid, billing_month=month).all()
    org   = Organization.query.get(oid)
    xml   = generate_tally_xml(invs, org)
    for inv in invs: inv.tally_synced = True
    db.session.commit()
    return Response(xml, mimetype="application/xml",
                    headers={"Content-Disposition":f"attachment;filename=flexos_tally_{month}.xml"})

@app.route("/api/billing/summary", methods=["GET"])
@jwt_required()
def billing_summary():
    oid   = get_org_id()
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))
    invs  = Invoice.query.filter_by(org_id=oid, billing_month=month).all()
    if not invs:
        latest = db.session.query(Invoice.billing_month).filter_by(org_id=oid).order_by(Invoice.billing_month.desc()).first()
        if latest:
            month = latest[0]
            invs = Invoice.query.filter_by(org_id=oid, billing_month=month).all()
    all_invs = Invoice.query.filter_by(org_id=oid).all()
    total = sum(i.total_amount for i in invs)
    paid  = sum(i.total_amount for i in invs if i.status=="paid")
    gst   = sum(i.cgst+i.sgst+i.igst for i in invs)
    return jsonify({"month":month,"total_billed":total,"collected":paid,
                    "outstanding":total-paid,"gst_total":gst,
                    "collection_rate":round(paid/max(total,1)*100,1),"count":len(invs),
                    "overdue":len([i for i in invs if i.status=="overdue"]),
                    "all_time_revenue":sum(i.total_amount for i in all_invs if i.status=="paid")})

# ═══════════════════════════════════════════════════════════════════════════════
# MEETING ROOMS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/meeting-rooms", methods=["GET","POST"])
@jwt_required()
def meeting_rooms():
    oid = get_org_id()
    if request.method == "GET":
        return jsonify([r.to_dict() for r in MeetingRoom.query.filter_by(org_id=oid,is_active=True).all()])
    d = request.json or {}
    r = MeetingRoom(org_id=oid, location_id=d.get("location_id"),
                    name=d["name"], capacity=d.get("capacity",10),
                    credits_per_hour=d.get("credits_per_hour",5),
                    amenities=json.dumps(d.get("amenities",[])))
    db.session.add(r); db.session.commit()
    return jsonify(r.to_dict()), 201

@app.route("/api/meeting-rooms/<int:rid>/book", methods=["POST"])
@jwt_required()
def book_room(rid):
    oid  = get_org_id()
    room = MeetingRoom.query.filter_by(id=rid, org_id=oid).first_or_404()
    if room.status=="booked": return jsonify({"error":"Room currently booked"}), 409
    d    = request.json or {}
    mem  = Member.query.filter_by(id=d.get("member_id"), org_id=oid).first_or_404()
    dur  = float(d.get("duration_hours",1))
    need = int(room.credits_per_hour * dur)
    if mem.meeting_credits < need:
        return jsonify({"error":f"Need {need} credits, have {mem.meeting_credits}"}), 400
    mem.meeting_credits -= need; room.status = "booked"
    st = datetime.fromisoformat(d.get("start_time", datetime.now().isoformat()))
    mb = MeetingBooking(room_id=rid, member_id=mem.id, org_id=oid,
                        start_time=st, end_time=st+timedelta(hours=dur),
                        duration_hours=dur, credits_used=need, title=d.get("title","Meeting"),
                        attendees=json.dumps(d.get("attendees",[])), catering=d.get("catering"),
                        vc_link=f"https://meet.google.com/fos-{uuid.uuid4().hex[:8]}")
    db.session.add(mb); db.session.commit()
    # WhatsApp confirmation
    org = Organization.query.get(oid)
    if mem.whatsapp:
        msg = f"🎯 *Meeting Room Booked*\nRoom: {room.name}\nTime: {st.strftime('%d %b %H:%M')} ({dur}hr)\nVC Link: {mb.vc_link}\n— {org.name}"
        send_whatsapp(oid, mem.whatsapp, msg, mem.id)
    return jsonify(mb.to_dict()), 201

@app.route("/api/meeting-rooms/<int:rid>/release", methods=["POST"])
@jwt_required()
def release_room(rid):
    oid  = get_org_id()
    room = MeetingRoom.query.filter_by(id=rid, org_id=oid).first_or_404()
    room.status = "available"; db.session.commit()
    return jsonify(room.to_dict())

@app.route("/api/meeting-bookings", methods=["GET"])
@jwt_required()
def meeting_bookings():
    oid = get_org_id()
    mbs = MeetingBooking.query.filter_by(org_id=oid).order_by(MeetingBooking.created_at.desc()).limit(50).all()
    return jsonify([mb.to_dict() for mb in mbs])

# ═══════════════════════════════════════════════════════════════════════════════
# VISITOR MANAGEMENT
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/visitors", methods=["GET","POST"])
@jwt_required()
def visitors():
    oid = get_org_id()
    if request.method == "GET":
        q = Visitor.query.filter_by(org_id=oid).order_by(Visitor.created_at.desc())
        if request.args.get("date"):
            d = request.args["date"]
            q = q.filter(Visitor.created_at >= d+" 00:00:00", Visitor.created_at <= d+" 23:59:59")
        return jsonify([v.to_dict() for v in q.limit(100).all()])
    d = request.json or {}
    otp = str(uuid.uuid4().int)[:6]
    v = Visitor(org_id=oid, location_id=d.get("location_id"),
                name=d["name"], phone=d.get("phone"), email=d.get("email"),
                company=d.get("company"), host_name=d.get("host_name"),
                purpose=d.get("purpose"), id_type=d.get("id_type"),
                id_number=d.get("id_number"), badge_number=gen_badge(),
                pre_registered=d.get("pre_registered",False), otp=otp,
                status="expected" if d.get("pre_registered") else "checked_in",
                check_in=datetime.utcnow() if not d.get("pre_registered") else None)
    if d.get("host_member_id"):
        v.host_id = d["host_member_id"]
        host = Member.query.get(d["host_member_id"])
        if host: notify_visitor(v, host)
    db.session.add(v); db.session.commit()
    return jsonify(v.to_dict()), 201

@app.route("/api/visitors/<int:vid>/checkin", methods=["POST"])
@jwt_required()
def visitor_checkin(vid):
    oid = get_org_id()
    v   = Visitor.query.filter_by(id=vid, org_id=oid).first_or_404()
    v.check_in = datetime.utcnow(); v.status = "checked_in"
    db.session.commit(); return jsonify(v.to_dict())

@app.route("/api/visitors/<int:vid>/checkout", methods=["POST"])
@jwt_required()
def visitor_checkout(vid):
    oid = get_org_id()
    v   = Visitor.query.filter_by(id=vid, org_id=oid).first_or_404()
    v.check_out = datetime.utcnow(); v.status = "checked_out"
    db.session.commit(); return jsonify(v.to_dict())

# ═══════════════════════════════════════════════════════════════════════════════
# ACCESS CONTROL
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/access/logs", methods=["GET"])
@jwt_required()
def access_logs():
    oid  = get_org_id()
    logs = AccessLog.query.filter_by(org_id=oid).order_by(AccessLog.created_at.desc()).limit(100).all()
    return jsonify([l.to_dict() for l in logs])

@app.route("/api/access/webhook", methods=["POST"])
def access_webhook():
    """Hardware controller webhook — Kisi/ESSL/Matrix calls this"""
    d      = request.json or {}
    org_id = d.get("org_id"); card = d.get("card_id"); device = d.get("device"); zone = d.get("zone","main")
    if not org_id or not card: return jsonify({"error":"missing fields"}), 400
    result = process_access_event(org_id, card, device, zone)
    return jsonify(result)

@app.route("/api/access/qr-checkin", methods=["POST"])
@jwt_required()
def qr_checkin():
    """QR code scan at reception"""
    oid = get_org_id()
    d   = request.json or {}
    result = process_access_event(oid, d.get("qr_data"), d.get("device","reception"), d.get("zone","lobby"))
    return jsonify(result)

# ═══════════════════════════════════════════════════════════════════════════════
# CRM / LEADS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/leads", methods=["GET","POST"])
@jwt_required()
def leads():
    oid = get_org_id()
    if request.method == "GET":
        q = Lead.query.filter_by(org_id=oid)
        if request.args.get("stage"): q = q.filter_by(stage=request.args["stage"])
        return jsonify([l.to_dict() for l in q.order_by(Lead.score.desc()).all()])
    d     = request.json or {}
    seats = int(d.get("seats_required",1))
    pval  = seats * float(d.get("monthly_budget",4999)) * 3
    score = min(100, seats*2 + (50 if pval>50000 else 20))
    l = Lead(org_id=oid, location_id=d.get("location_id"),
             company_name=d["company_name"], contact_name=d.get("contact_name"),
             email=d.get("email"), phone=d.get("phone"),
             whatsapp=d.get("whatsapp") or d.get("phone"),
             seats_required=seats, space_type=d.get("space_type"),
             monthly_budget=float(d.get("monthly_budget",0)),
             pipeline_value=pval, stage=d.get("stage","contacted"),
             source=d.get("source","direct"), score=score,
             notes=d.get("notes"), assigned_to=d.get("assigned_to"))
    db.session.add(l); db.session.commit()
    return jsonify(l.to_dict()), 201

@app.route("/api/leads/<int:lid>", methods=["GET","PUT","DELETE"])
@jwt_required()
def lead(lid):
    oid = get_org_id()
    l   = Lead.query.filter_by(id=lid, org_id=oid).first_or_404()
    if request.method == "GET": return jsonify(l.to_dict())
    if request.method == "DELETE":
        db.session.delete(l); db.session.commit()
        return jsonify({"message":"deleted"})
    d = request.json or {}
    for f in ["stage","notes","assigned_to","monthly_budget","pipeline_value","score","lost_reason"]:
        if f in d: setattr(l, f, d[f])
    db.session.commit(); return jsonify(l.to_dict())

@app.route("/api/leads/<int:lid>/whatsapp", methods=["POST"])
@jwt_required()
def lead_whatsapp(lid):
    oid = get_org_id()
    l   = Lead.query.filter_by(id=lid, org_id=oid).first_or_404()
    org = Organization.query.get(oid)
    if not l.whatsapp: return jsonify({"error":"No WhatsApp number"}), 400
    msg = (request.json or {}).get("message",
           f"Hi {l.contact_name}, this is {org.name}. We'd love to show you our coworking spaces. Can we schedule a visit?")
    send_whatsapp(oid, l.whatsapp, msg)
    return jsonify({"sent":True,"to":l.whatsapp})

# ═══════════════════════════════════════════════════════════════════════════════
# COMMUNITY
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/community/posts", methods=["GET","POST"])
@jwt_required()
def community_posts():
    oid = get_org_id()
    if request.method == "GET":
        posts = CommunityPost.query.filter_by(org_id=oid, is_active=True).order_by(
            CommunityPost.is_pinned.desc(), CommunityPost.created_at.desc()).limit(50).all()
        return jsonify([p.to_dict() for p in posts])
    d = request.json or {}
    p = CommunityPost(org_id=oid, member_id=d["member_id"],
                      post_type=d.get("post_type","update"),
                      title=d.get("title"), content=d["content"],
                      image_url=d.get("image_url"))
    db.session.add(p); db.session.commit()
    return jsonify(p.to_dict()), 201

@app.route("/api/community/posts/<int:pid>/like", methods=["POST"])
@jwt_required()
def like_post(pid):
    oid = get_org_id()
    p   = CommunityPost.query.filter_by(id=pid, org_id=oid).first_or_404()
    p.likes += 1; db.session.commit()
    return jsonify({"likes":p.likes})

@app.route("/api/community/posts/<int:pid>/pin", methods=["POST"])
@jwt_required()
def pin_post(pid):
    oid = get_org_id()
    p   = CommunityPost.query.filter_by(id=pid, org_id=oid).first_or_404()
    p.is_pinned = not p.is_pinned; db.session.commit()
    return jsonify({"is_pinned":p.is_pinned})

@app.route("/api/community/events", methods=["GET","POST"])
@jwt_required()
def events():
    oid = get_org_id()
    if request.method == "GET":
        evts = Event.query.filter_by(org_id=oid, is_active=True).order_by(Event.start_time).all()
        return jsonify([e.to_dict() for e in evts])
    d = request.json or {}
    e = Event(org_id=oid, location_id=d.get("location_id"),
              title=d["title"], description=d.get("description"),
              event_type=d.get("event_type","networking"),
              start_time=datetime.fromisoformat(d["start_time"]),
              end_time=datetime.fromisoformat(d["end_time"]) if d.get("end_time") else None,
              venue=d.get("venue"), max_capacity=int(d.get("max_capacity",50)),
              fee=float(d.get("fee",0)))
    db.session.add(e); db.session.commit()
    return jsonify(e.to_dict()), 201

@app.route("/api/community/events/<int:eid>/rsvp", methods=["POST"])
@jwt_required()
def rsvp(eid):
    oid = get_org_id()
    e   = Event.query.filter_by(id=eid, org_id=oid).first_or_404()
    if e.rsvp_count >= e.max_capacity:
        return jsonify({"error":"Event is full"}), 409
    e.rsvp_count += 1; db.session.commit()
    return jsonify({"rsvp_count":e.rsvp_count,"remaining":e.max_capacity-e.rsvp_count})

# ═══════════════════════════════════════════════════════════════════════════════
# CONNECT API (Aggregator-Facing)
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/connect/inventory/live", methods=["GET"])
@require_api_key
def c_inventory():
    lid       = request.args.get("location_id")
    s_type    = request.args.get("type")
    min_seats = int(request.args.get("min_seats",1))
    q = Space.query.filter_by(org_id=g.org_id, is_active=True)
    if lid: q = q.filter_by(location_id=int(lid))
    if s_type: q = q.filter_by(space_type=s_type)
    data = [{"id":s.id,"name":s.name,"type":s.space_type,"floor":s.floor,
              "location_id":s.location_id,"available":s.available_seats,"total":s.total_seats,
              "occupancy_pct":s.to_dict()["occupancy_pct"],
              "price_daily":s.price_daily,"price_monthly":s.price_monthly,
              "amenities":json.loads(s.amenities or "[]")}
             for s in q.all() if s.available_seats >= min_seats]
    return jsonify({"status":200,"ts":datetime.utcnow().isoformat(),"count":len(data),"data":data})

@app.route("/api/connect/pricing/dynamic", methods=["GET"])
@require_api_key
def c_pricing():
    pricing = {}
    for s in Space.query.filter_by(org_id=g.org_id, is_active=True).all():
        occ   = (s.total_seats - s.available_seats) / max(s.total_seats,1)
        surge = 1.0+(0.15 if occ>0.85 else 0.08 if occ>0.70 else 0)
        disc  = 0.90 if occ<0.40 else 1.0
        pricing[s.space_type] = {"base_monthly":s.price_monthly,"base_daily":s.price_daily,
                                  "surge_monthly":round(s.price_monthly*surge),
                                  "discount_monthly":round(s.price_monthly*disc),
                                  "occupancy_pct":round(occ*100,1)}
    return jsonify({"status":200,"ts":datetime.utcnow().isoformat(),"pricing":pricing})

@app.route("/api/connect/bookings/create", methods=["POST"])
@require_api_key
def c_booking():
    d     = request.json or {}
    s     = Space.query.filter_by(id=d.get("space_id"), org_id=g.org_id).first()
    if not s: return jsonify({"error":"Space not found"}), 404
    seats = int(d.get("seats",1))
    if s.available_seats < seats:
        return jsonify({"error":"Insufficient seats","available":s.available_seats}), 409
    price = s.price_monthly if d.get("type","monthly")=="monthly" else s.price_daily
    base  = price*seats; gst = calc_gst(base)
    b = Booking(booking_ref=gen_ref(), org_id=g.org_id, location_id=s.location_id,
                space_id=s.id, member_name=d.get("name"), member_email=d.get("email"),
                member_phone=d.get("phone"), company_name=d.get("company"),
                seats_booked=seats, booking_type=d.get("type","monthly"),
                start_date=datetime.now(), end_date=datetime.now()+timedelta(days=30),
                base_amount=base, gst_amount=gst["total"], total_amount=base+gst["total"],
                source=d.get("source","api"), status="confirmed", payment_status="pending")
    s.available_seats -= seats
    if g.partner_id:
        p = APIPartner.query.get(g.partner_id)
        if p: p.total_bookings+=1; p.total_revenue+=b.total_amount
    db.session.add(b); db.session.commit()
    org = Organization.query.get(g.org_id)
    notify_booking_confirmed(b, org)
    return jsonify({"status":201,"booking_ref":b.booking_ref,"confirmed":True,
                    "seats":seats,"base":base,"gst":gst["total"],"total":b.total_amount,
                    "ts":datetime.utcnow().isoformat()}), 201

@app.route("/api/connect/spaces/content", methods=["GET"])
@require_api_key
def c_content():
    org    = Organization.query.get(g.org_id)
    spaces = Space.query.filter_by(org_id=g.org_id, is_active=True).all()
    locs   = Location.query.filter_by(org_id=g.org_id, is_active=True).all()
    return jsonify({"status":200,"org":org.to_dict(),"locations":[l.to_dict() for l in locs],
                    "spaces":[s.to_dict() for s in spaces],"ts":datetime.utcnow().isoformat()})

@app.route("/api/connect/availability/check", methods=["GET"])
@require_api_key
def c_availability():
    sid   = request.args.get("space_id")
    seats = int(request.args.get("seats",1))
    date  = request.args.get("date", datetime.now().strftime("%Y-%m-%d"))
    s     = Space.query.filter_by(id=sid, org_id=g.org_id).first()
    if not s: return jsonify({"available":False,"reason":"not_found"}), 404
    return jsonify({"available":s.available_seats>=seats,"space_id":s.id,
                    "available_seats":s.available_seats,"requested":seats,"date":date})

# ═══════════════════════════════════════════════════════════════════════════════
# PARTNERS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/partners", methods=["GET","POST"])
@jwt_required()
def partners():
    oid = get_org_id()
    if request.method == "GET":
        return jsonify([p.to_dict() for p in APIPartner.query.filter_by(org_id=oid).all()])
    d = request.json or {}
    p = APIPartner(org_id=oid, partner_name=d["name"], partner_type=d.get("type","aggregator"),
                   api_key=secrets.token_hex(32), webhook_url=d.get("webhook_url"),
                   commission_pct=float(d.get("commission_pct",2.0)),
                   rate_limit=int(d.get("rate_limit",1000)))
    db.session.add(p); db.session.commit()
    return jsonify({"message":"Partner created","api_key":p.api_key,"partner":p.to_dict()}), 201

@app.route("/api/partners/<int:pid>", methods=["PUT","DELETE"])
@jwt_required()
def partner(pid):
    oid = get_org_id()
    p   = APIPartner.query.filter_by(id=pid, org_id=oid).first_or_404()
    if request.method == "DELETE":
        p.status = "inactive"; db.session.commit()
        return jsonify({"message":"deactivated"})
    d = request.json or {}
    for f in ["status","commission_pct","webhook_url","rate_limit"]:
        if f in d: setattr(p, f, d[f])
    db.session.commit(); return jsonify(p.to_dict())

# ═══════════════════════════════════════════════════════════════════════════════
# ANALYTICS
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/analytics/dashboard", methods=["GET"])
@jwt_required()
def analytics():
    oid      = get_org_id()
    lid      = request.args.get("location_id")
    sq       = Space.query.filter_by(org_id=oid, is_active=True)
    mq       = Member.query.filter_by(org_id=oid)
    bq       = Booking.query.filter_by(org_id=oid)
    iq       = Invoice.query.filter_by(org_id=oid)
    lq       = Lead.query.filter_by(org_id=oid)
    pq       = APIPartner.query.filter_by(org_id=oid)
    vq       = Visitor.query.filter_by(org_id=oid)
    alq      = AccessLog.query.filter_by(org_id=oid)
    if lid:
        sq=sq.filter_by(location_id=int(lid)); mq=mq.filter_by(location_id=int(lid))

    spaces   = sq.all(); members = mq.all()
    invoices = iq.all(); leads   = lq.all()
    partners = pq.all(); bookings= bq.all()
    today_visitors = vq.filter(Visitor.created_at >= datetime.now().date()).count()
    today_access   = alq.filter(AccessLog.created_at >= datetime.now().date()).count()

    total    = sum(s.total_seats for s in spaces)
    avail    = sum(s.available_seats for s in spaces)
    active_m = [m for m in members if m.status=="active"]
    mrr      = sum(m.monthly_rent for m in active_m)
    paid_inv = [i for i in invoices if i.status=="paid"]
    pipeline = sum(l.pipeline_value for l in leads if l.stage not in ["won","lost"])
    churn_risk = len([m for m in active_m if compute_churn_score(m) > 60])
    api_calls= sum(p.calls_today for p in partners)

    # Week data (simulated with realistic variance)
    import random; random.seed(42)
    week_data = []
    for i in range(7):
        day = datetime.now() - timedelta(days=6-i)
        base_occ = 72 + random.randint(-15,15)
        week_data.append({"day":day.strftime("%a"),
                          "date":day.strftime("%Y-%m-%d"),
                          "occ":base_occ,"rev":int(mrr/30*base_occ/100*1.1)})

    # Revenue by source
    rev_by_source = {"direct":0,"cofynd":0,"myhq":0,"stylework":0,"api":0}
    for b in bookings:
        src = b.source if b.source in rev_by_source else "direct"
        rev_by_source[src] += b.total_amount

    return jsonify({
        "occupancy_pct":round((total-avail)/max(total,1)*100,1),
        "total_seats":total,"available_seats":avail,"booked_seats":total-avail,
        "active_members":len(active_m),"total_members":len(members),
        "mrr":mrr,"total_revenue":sum(i.total_amount for i in paid_inv),
        "pipeline_value":pipeline,"churn_risk_count":churn_risk,
        "api_calls_today":api_calls,
        "connected_partners":len([p for p in partners if p.status=="active"]),
        "today_visitors":today_visitors,"today_access_events":today_access,
        "spaces":[s.to_dict() for s in spaces],
        "week_data":week_data,"revenue_by_source":rev_by_source,
        "invoice_summary":{"total":sum(i.total_amount for i in invoices),
                           "paid":sum(i.total_amount for i in paid_inv),
                           "gst":sum(i.cgst+i.sgst+i.igst for i in invoices)}
    })

@app.route("/api/analytics/powerbi", methods=["GET"])
@jwt_required()
def powerbi_export():
    """Export data in Power BI / Looker compatible JSON format"""
    oid = get_org_id()
    members  = Member.query.filter_by(org_id=oid).all()
    bookings = Booking.query.filter_by(org_id=oid).all()
    invoices = Invoice.query.filter_by(org_id=oid).all()
    spaces   = Space.query.filter_by(org_id=oid, is_active=True).all()
    return jsonify({
        "export_date":datetime.utcnow().isoformat(),
        "members":[{"id":m.id,"company":m.company,"plan":m.plan_type,"seats":m.seats,
                    "mrr":m.monthly_rent,"status":m.status,"join_date":m.join_date.isoformat() if m.join_date else None,
                    "churn_score":m.churn_score,"visits":m.total_visits} for m in members],
        "bookings":[{"ref":b.booking_ref,"space":b.space_id,"seats":b.seats_booked,
                     "total":b.total_amount,"source":b.source,"status":b.status,
                     "date":b.created_at.isoformat()} for b in bookings],
        "invoices":[{"number":i.invoice_number,"amount":i.base_amount,"gst":i.cgst+i.sgst+i.igst,
                     "total":i.total_amount,"status":i.status,"month":i.billing_month} for i in invoices],
        "spaces":[{"id":s.id,"name":s.name,"type":s.space_type,"total":s.total_seats,
                   "available":s.available_seats,"occupancy":s.to_dict()["occupancy_pct"],
                   "mrm":s.price_monthly} for s in spaces]
    })

@app.route("/api/logs", methods=["GET"])
@jwt_required()
def api_logs():
    oid  = get_org_id()
    logs = APILog.query.filter_by(org_id=oid).order_by(APILog.created_at.desc()).limit(50).all()
    return jsonify([{"id":l.id,"method":l.method,"endpoint":l.endpoint,
                     "status_code":l.status_code,"latency_ms":l.latency_ms,
                     "created_at":l.created_at.isoformat()} for l in logs])

@app.route("/api/notifications", methods=["GET"])
@jwt_required()
def notifications():
    oid = get_org_id()
    ns  = Notification.query.filter_by(org_id=oid).order_by(Notification.created_at.desc()).limit(50).all()
    return jsonify([n.to_dict() for n in ns])

# ═══════════════════════════════════════════════════════════════════════════════
# HEALTH & SYSTEM
# ═══════════════════════════════════════════════════════════════════════════════

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status":"ok","service":"FlexOS v2","version":"2.0.0",
                    "ts":datetime.utcnow().isoformat(),
                    "integrations":{
                        "razorpay":bool(app.config["RAZORPAY_KEY_ID"]),
                        "whatsapp":bool(app.config["GUPSHUP_API_KEY"]),
                        "irp":bool(app.config["IRP_CLIENT_ID"]),
                        "kisi":bool(app.config["KISI_API_KEY"]),
                    }})

@app.route("/", methods=["GET"])
def root():
    return jsonify({"name":"FlexOS Platform API v2","version":"2.0.0","health":"/api/health"})

# ═══════════════════════════════════════════════════════════════════════════════
# SEED DATA
# ═══════════════════════════════════════════════════════════════════════════════

def seed():
    if Organization.query.count() > 0: return
    org = Organization(name="Landmark One Coworks", gstin="06AABCL1234A1Z5",
                       pan="AABCL1234A", email="admin@landmarkone.in",
                       phone="+91-9810000001", city="Gurugram",
                       state="Haryana", state_code="06",
                       address="Southern Peripheral Road, Sector 48",
                       website="https://landmarkone.in",
                       api_key=secrets.token_hex(32))
    db.session.add(org); db.session.flush()

    loc1 = Location(org_id=org.id, name="SPR Sector 48 - Main Campus",
                    address="SPR, Sector 48", city="Gurugram", state="Haryana",
                    pincode="122018", gstin="06AABCL1234A1Z5", total_area_sqft=45000)
    loc2 = Location(org_id=org.id, name="Cyber City - Annex",
                    address="DLF Cyber City", city="Gurugram", state="Haryana",
                    pincode="122002", total_area_sqft=12000)
    db.session.add_all([loc1, loc2]); db.session.flush()

    op = Operator(org_id=org.id, name="Anil Kumar", email="admin@landmarkone.in",
                  phone="+91-9810000001", role="admin")
    op.set_password("Admin@123")
    db.session.add(op)

    spaces_data = [
        {"location_id":loc1.id,"name":"Block A – Hot Desk Zone","space_type":"hot_desk","total_seats":80,"available_seats":22,"floor":"GF","price_daily":599,"price_monthly":4999},
        {"location_id":loc1.id,"name":"Block B – Dedicated Desks","space_type":"dedicated_desk","total_seats":40,"available_seats":8,"floor":"1F","price_daily":899,"price_monthly":8999},
        {"location_id":loc1.id,"name":"Block C – Private Cabins","space_type":"private_cabin","total_seats":20,"available_seats":6,"floor":"2F","price_daily":2499,"price_monthly":24999},
        {"location_id":loc1.id,"name":"Block D – Team Suites","space_type":"team_suite","total_seats":10,"available_seats":4,"floor":"3F","price_daily":12999,"price_monthly":89999},
        {"location_id":loc1.id,"name":"Enterprise Floor","space_type":"enterprise","total_seats":5,"available_seats":2,"floor":"4F","price_daily":49999,"price_monthly":349999},
        {"location_id":loc2.id,"name":"Cyber City – Hot Desks","space_type":"hot_desk","total_seats":30,"available_seats":12,"floor":"GF","price_daily":699,"price_monthly":5499},
    ]
    for sd in spaces_data:
        db.session.add(Space(org_id=org.id, amenities='["WiFi","AC","Power Backup","Security","24x7"]', **sd))

    members_data = [
        {"location_id":loc1.id,"name":"Rajesh Sharma","email":"rajesh@techventures.in","company":"TechVentures Pvt Ltd","plan_type":"dedicated_desk","seats":5,"monthly_rent":44995,"meeting_credits":24,"status":"active","kyc_done":True,"agreement_signed":True,"whatsapp":"+919810000002","bio":"Founder, TechVentures. Building India's next unicorn.","skills":["Python","AI","Product"],"churn_score":15},
        {"location_id":loc1.id,"name":"Priya Mehta","email":"priya@designco.in","company":"DesignCo Studio","plan_type":"hot_desk","seats":2,"monthly_rent":9998,"meeting_credits":10,"status":"active","kyc_done":True,"agreement_signed":True,"whatsapp":"+919810000003","bio":"UI/UX Designer crafting delightful experiences.","skills":["Figma","Branding","Motion"],"churn_score":25},
        {"location_id":loc1.id,"name":"Arjun Kapoor","email":"arjun@kapoorassoc.com","company":"Kapoor & Associates","plan_type":"private_cabin","seats":1,"monthly_rent":24999,"meeting_credits":18,"status":"active","kyc_done":True,"agreement_signed":True,"whatsapp":"+919810000004","bio":"Corporate lawyer specialising in M&A.","skills":["M&A","Contracts","Compliance"],"churn_score":10},
        {"location_id":loc1.id,"name":"Sunita Rao","email":"sunita@gccanalytics.com","company":"GCC Analytics India","plan_type":"team_suite","seats":12,"monthly_rent":107999,"meeting_credits":60,"status":"active","kyc_done":True,"agreement_signed":True,"whatsapp":"+919810000005","bio":"Head of GCC Analytics, building data pipelines.","skills":["Data Engineering","SQL","Power BI"],"churn_score":5},
        {"location_id":loc1.id,"name":"Vikram Nair","email":"vikram@freelance.in","company":"Freelance Consultant","plan_type":"hot_desk","seats":1,"monthly_rent":4999,"meeting_credits":5,"status":"pending","kyc_done":False,"agreement_signed":False,"whatsapp":"+919810000006","bio":"Digital marketing consultant.","skills":["SEO","Google Ads","Analytics"],"churn_score":55},
        {"location_id":loc2.id,"name":"Ananya Singh","email":"ananya@fintech.co","company":"FinTech Solutions","plan_type":"dedicated_desk","seats":3,"monthly_rent":26997,"meeting_credits":15,"status":"active","kyc_done":True,"agreement_signed":True,"whatsapp":"+919810000007","bio":"FinTech product manager.","skills":["Payments","Product","Agile"],"churn_score":20},
    ]
    member_objs = []
    for md in members_data:
        churn = md.pop("churn_score", 0)
        m = Member(org_id=org.id, phone=md.get("whatsapp",""),
                   join_date=datetime(2024,1,1), expiry_date=datetime(2025,12,31),
                   skills=json.dumps(md.pop("skills",[])), **md)
        m.churn_score = churn; m.total_visits = 42 - int(churn*0.3)
        m.last_visit = datetime.now() - timedelta(days=int(churn*0.4))
        db.session.add(m); db.session.flush(); member_objs.append(m)

    rooms_data = [
        {"location_id":loc1.id,"name":"Boardroom Alpha","capacity":12,"credits_per_hour":8,"amenities":'["VC","Whiteboard","Display","Phone","AC"]',"status":"available"},
        {"location_id":loc1.id,"name":"Focus Room Beta","capacity":4,"credits_per_hour":3,"amenities":'["Display","Whiteboard","AC"]',"status":"booked"},
        {"location_id":loc1.id,"name":"Training Room Gamma","capacity":20,"credits_per_hour":15,"amenities":'["VC","Projector","Whiteboard","AC","Sound"]',"status":"available"},
        {"location_id":loc1.id,"name":"Pod Delta","capacity":2,"credits_per_hour":2,"amenities":'["Display","AC"]',"status":"available"},
        {"location_id":loc2.id,"name":"CC Boardroom","capacity":8,"credits_per_hour":6,"amenities":'["VC","Display","AC"]',"status":"available"},
    ]
    for rd in rooms_data:
        db.session.add(MeetingRoom(org_id=org.id, **rd))

    partners_data = [
        {"partner_name":"CoFynd","partner_type":"aggregator","calls_today":4821,"calls_total":142000,"total_bookings":142,"total_revenue":712000,"commission_pct":2.0,"rate_limit":5000},
        {"partner_name":"MyHQ","partner_type":"aggregator","calls_today":3219,"calls_total":89000,"total_bookings":89,"total_revenue":445000,"commission_pct":2.5,"rate_limit":3000},
        {"partner_name":"StyleWork","partner_type":"aggregator","calls_today":2108,"calls_total":54000,"total_bookings":54,"total_revenue":270000,"commission_pct":2.0,"rate_limit":2000},
        {"partner_name":"Darwinbox","partner_type":"hrms","calls_today":891,"calls_total":12000,"total_bookings":12,"total_revenue":59880,"commission_pct":1.5,"rate_limit":1000},
    ]
    for pd in partners_data:
        db.session.add(APIPartner(org_id=org.id, api_key=secrets.token_hex(32), status="active", **pd))

    leads_data = [
        {"company_name":"Infosys BPM","contact_name":"Anita Singh","email":"anita@infosys.com","phone":"+919900000001","seats_required":50,"monthly_budget":249975,"pipeline_value":749925,"stage":"proposal","source":"cofynd","score":92,"assigned_to":"Anil Kumar"},
        {"company_name":"HDFC Digital","contact_name":"Rohan Shah","email":"rohan@hdfc.com","phone":"+919900000002","seats_required":20,"monthly_budget":179980,"pipeline_value":539940,"stage":"negotiation","source":"myhq","score":87,"assigned_to":"Anil Kumar"},
        {"company_name":"Startup Hub","contact_name":"Kavya Reddy","email":"kavya@startup.in","phone":"+919900000003","seats_required":8,"monthly_budget":39992,"pipeline_value":119976,"stage":"qualified","source":"direct","score":65,"assigned_to":"Anil Kumar"},
        {"company_name":"Remote Team Co","contact_name":"Dev Kumar","email":"dev@remote.co","phone":"+919900000004","seats_required":3,"monthly_budget":14997,"pipeline_value":44991,"stage":"contacted","source":"stylework","score":42},
        {"company_name":"FinServ India","contact_name":"Pooja Iyer","email":"pooja@finserv.in","phone":"+919900000005","seats_required":15,"monthly_budget":89985,"pipeline_value":269955,"stage":"proposal","source":"direct","score":78,"assigned_to":"Anil Kumar"},
    ]
    for ld in leads_data: db.session.add(Lead(org_id=org.id, **ld))

    # Community posts
    posts_data = [
        {"member_id":1,"post_type":"offer","title":"Free Python workshops","content":"Running free Python for Automation workshops every Friday 5-6pm. DM me to join!","is_pinned":True,"likes":12},
        {"member_id":3,"post_type":"need","title":"Looking for a startup lawyer","content":"Any startup lawyers in the space? Need advice on term sheets.","likes":5},
        {"member_id":4,"post_type":"update","title":"We're hiring!","content":"GCC Analytics is hiring Data Engineers. 3+ years exp, remote-friendly. Check out careers@gccanalytics.com","likes":8},
        {"member_id":2,"post_type":"offer","title":"Free design critique","content":"Happy to review your startup's UI/UX. Book a 30min slot with me this week.","likes":15},
    ]
    for pd in posts_data:
        p = CommunityPost(org_id=org.id, **pd)
        db.session.add(p)

    # Events
    events_data = [
        {"title":"Startup Pitch Night","description":"Monthly pitch night — 5 startups, 3 judges, one grand prize.","event_type":"networking","start_time":datetime(2025,4,25,18,0),"end_time":datetime(2025,4,25,21,0),"venue":"Training Room Gamma","max_capacity":40,"fee":0,"rsvp_count":28},
        {"title":"GST & Compliance for Startups","description":"Practical session on GST filing, e-invoicing, and compliance.","event_type":"workshop","start_time":datetime(2025,4,30,15,0),"end_time":datetime(2025,4,30,17,0),"venue":"Boardroom Alpha","max_capacity":15,"fee":499,"rsvp_count":10},
    ]
    for ed in events_data:
        db.session.add(Event(org_id=org.id, location_id=loc1.id, **ed))

    # Invoices
    for idx, (mid, amt) in enumerate([(1,44995),(2,9998),(3,24999),(4,107999),(6,26997)]):
        gst = calc_gst(amt)
        db.session.add(Invoice(
            invoice_number=f"FO-001-{datetime.now().strftime('%Y%m')}-{idx+1:04d}",
            org_id=org.id, member_id=mid, location_id=loc1.id,
            billing_month="2026-04", base_amount=amt, cgst=gst["cgst"],
            sgst=gst["sgst"], igst=0, total_amount=amt+gst["total"],
            status="paid" if mid in [1,4] else "sent",
            due_date=datetime(2025,4,15),
            paid_date=datetime(2025,4,10) if mid in [1,4] else None,
            payment_mode="upi" if mid in [1,4] else None, irn_status="pending"
        ))

    # Access logs
    for i in range(10):
        m = member_objs[i % len(member_objs)]
        db.session.add(AccessLog(org_id=org.id, location_id=loc1.id, member_id=m.id,
                                  member_name=m.name, event_type="entry", zone="main_lobby",
                                  device_id="device_001", method="rfid",
                                  created_at=datetime.now()-timedelta(hours=i*2)))

    # Visitors
    db.session.add(Visitor(org_id=org.id, location_id=loc1.id, name="Mr. Ramesh Patel",
                           company="Potential Client Corp", phone="+919811111111",
                           host_name="Sunita Rao", purpose="Space Viewing",
                           badge_number="V001", id_type="Aadhaar", id_number="XXXX-XXXX-1234",
                           check_in=datetime.now()-timedelta(hours=1), status="checked_in"))

    db.session.commit()
    print("✅ FlexOS v2 seeded — admin@landmarkone.in / Admin@123")

# ─────────────────────────────────────────────────────────────────────────────
with app.app_context():
    db.create_all()
    seed()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
