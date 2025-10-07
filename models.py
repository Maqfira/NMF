from flask_login import UserMixin
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String, Integer, Enum, Boolean, ForeignKey, DateTime, Float, Text
from datetime import datetime
import enum
from app import db, bcrypt

# ---------------------------
# ENUMS
# ---------------------------
class RoleEnum(enum.Enum):
    admin = "admin"
    collector = "collector"
    vendor = "vendor"

class RequestStatus(enum.Enum):
    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"

class AssignmentStatus(enum.Enum):
    ASSIGNED = "ASSIGNED"
    UNASSIGNED = "UNASSIGNED"
    COMPLETED = "COMPLETED"

# ---------------------------
# MODELS
# ---------------------------
class User(UserMixin, db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[RoleEnum] = mapped_column(Enum(RoleEnum), nullable=False)
    is_active_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # relationships
    collector_profile: Mapped["Collector"] = relationship("Collector", back_populates="user", uselist=False)
    vendor_profile: Mapped["Vendor"] = relationship("Vendor", back_populates="user", uselist=False)

    def set_password(self, pw: str):
        self.password_hash = bcrypt.generate_password_hash(pw).decode("utf-8")

    def check_password(self, pw: str) -> bool:
        return bcrypt.check_password_hash(self.password_hash, pw)

    @property
    def is_active(self):  # Flask-Login compatibility
        return True


class Collector(db.Model):
    __tablename__ = "collectors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(120))
    vehicle_number: Mapped[str] = mapped_column(String(50))
    traccar_device_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="inactive")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)   # <-- NEW

    user: Mapped["User"] = relationship("User", back_populates="collector_profile")

class Vendor(db.Model):
    __tablename__ = "vendors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(120))
    gstin: Mapped[str] = mapped_column(String(32))
    trade_license_number: Mapped[str] = mapped_column(String(64))
    # traccar_device_id: Mapped[int] = mapped_column(Integer, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)   # <-- NEW

    user: Mapped["User"] = relationship("User", back_populates="vendor_profile")

class Request(db.Model):
    __tablename__ = "requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=True)
    vendor_name: Mapped[str] = mapped_column(String(150), nullable=False)
    vendor_phone: Mapped[str] = mapped_column(String(32))
    vendor_email: Mapped[str] = mapped_column(String(120))
    trade_license_number: Mapped[str] = mapped_column(String(64))
    gstin: Mapped[str] = mapped_column(String(32))
    waste_type: Mapped[str] = mapped_column(String(32), default="Dry Waste")
    approx_kg: Mapped[float] = mapped_column(Float)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    address: Mapped[str] = mapped_column(String(255))
    comments: Mapped[str|None] = mapped_column(Text,nullable=True)
    # status: Mapped[RequestStatus] = mapped_column(Enum(RequestStatus), default=RequestStatus.NEW, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    remarks = db.Column(db.Text, nullable=True)

class Assignment(db.Model):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), nullable=False)
    collector_id: Mapped[int] = mapped_column(ForeignKey("collectors.id"), nullable=False)
    status: Mapped[AssignmentStatus] = mapped_column(Enum(AssignmentStatus), default=AssignmentStatus.ASSIGNED)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
