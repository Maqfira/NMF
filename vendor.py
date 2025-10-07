# vendor.py
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db
from models import Request, Vendor, RoleEnum
import re
import requests

vendor_bp = Blueprint("vendor", __name__, template_folder="templates")


@vendor_bp.before_request
def guard():
    if not current_user.is_authenticated or current_user.role != RoleEnum.vendor:
        return redirect(url_for("auth.login_role", role="vendor"))


@vendor_bp.route("/dashboard")
@login_required
def dashboard():
    items = (
        Request.query
        .filter_by(vendor_user_id=current_user.id)
        .order_by(Request.created_at.desc())
        .all()
    )
    return render_template("vendor/dashboard.html", items=items)


# --- helpers -----------------------------------------------------------------
_COORDS_RX = re.compile(
    r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$"
)

def to_readable_address(text_or_coords: str) -> str:
    """
    If input looks like 'lat,lon', try reverse geocoding to a human-readable
    address. Otherwise return the input as-is. Any network/parse error will
    just return the original text.
    """
    if not text_or_coords:
        return text_or_coords

    m = _COORDS_RX.match(text_or_coords)
    if not m:
        return text_or_coords

    lat, lon = m.group(1), m.group(2)
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "jsonv2"},
            headers={"User-Agent": "nmf-waste-app/1.0 (contact: admin@example.com)"},
            timeout=6,
        )
        if resp.ok:
            data = resp.json()
            # 'display_name' is a nice free-form human readable address
            human = data.get("display_name")
            if human:
                return human
    except Exception:
        pass  # silently fall back

    return text_or_coords
# -----------------------------------------------------------------------------


@vendor_bp.route("/add-request", methods=["GET", "POST"])
@login_required
def add_request():
    # fetch vendor profile for current user
    v = Vendor.query.filter_by(user_id=current_user.id).first()
    if not v:
        flash("Your vendor profile is missing. Please ask admin to add it.", "danger")
        return redirect(url_for("vendor.dashboard"))

    if request.method == "POST":
        waste_type = (request.form.get("waste_type") or "").strip() or "Dry Waste"
        approx_kg_raw = request.form.get("approx_kg")
        address_input = (request.form.get("address") or "").strip()
        comments_raw = request.form.get("comments")
        comments = (comments_raw or "").strip()  # keep empty-string if not given

        # parse approx_kg safely
        approx_kg = None
        if approx_kg_raw:
            try:
                approx_kg = float(approx_kg_raw)
            except ValueError:
                approx_kg = None

        if not address_input:
            flash("Address is required.", "warning")
            return render_template("vendor/submit.html")

        # 🔁 Convert "lat,lon" to human-readable address when needed
        address_human = to_readable_address(address_input)

        # ✅ auto-fill vendor fields from profile to satisfy NOT NULL constraints
        new_req = Request(
            vendor_user_id=current_user.id,
            vendor_name=v.display_name or (v.user.username if getattr(v, "user", None) else None),
            vendor_phone=v.phone,
            vendor_email=v.email,
            trade_license_number=v.trade_license_number,
            gstin=v.gstin,
            waste_type=waste_type,
            approx_kg=approx_kg,
            address=address_human,
            comments=comments,  # empty string is fine
        )

        # last safety: ensure vendor_name is not None
        if not new_req.vendor_name:
            flash("Vendor name missing from profile. Ask admin to complete your profile.", "danger")
            return render_template("vendor/submit.html")

        db.session.add(new_req)
        db.session.commit()
        flash("New waste collection request submitted successfully!", "success")
        return redirect(url_for("vendor.dashboard"))

    # GET: show the form you already have
    return render_template("vendor/submit.html")
