from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from sqlalchemy import func
from werkzeug.exceptions import BadRequest
from sqlalchemy.exc import IntegrityError
from flask import current_app

from app import db
from models import (
    RoleEnum, Request, RequestStatus,
    Assignment, AssignmentStatus,
    User, Collector, Vendor,
)
from traccar_client import fetch_positions_by_device_ids, TraccarError
from utils import haversine_km  # distance helper (if you later restore lat/lon)

admin_bp = Blueprint("admin", __name__, template_folder="templates")


# ---------------------------
# GUARD: admin-only
# ---------------------------
@admin_bp.before_request
def guard():
    if request.blueprint == "admin":
        if not current_user.is_authenticated or current_user.role != RoleEnum.admin:
            return redirect(url_for("auth.login_role", role="admin"))


# ---------------------------
# DASHBOARD (no "New" count)
# ---------------------------
@admin_bp.route("/dashboard")
@login_required
def dashboard():
    total_requests = db.session.scalar(db.select(func.count(Request.id))) or 0
    collectors_count = Collector.query.count()
    vendors_count = Vendor.query.count()

    assigned_orders = db.session.scalar(
        db.select(func.count(Assignment.id)).where(Assignment.status == AssignmentStatus.ASSIGNED)
    ) or 0
    completed_orders = db.session.scalar(
        db.select(func.count(Assignment.id)).where(Assignment.status == AssignmentStatus.COMPLETED)
    ) or 0

    latest = Request.query.order_by(Request.created_at.desc()).limit(10).all()

    return render_template(
        "admin/dashboard.html",
        total_requests=total_requests,
        collectors_count=collectors_count,
        vendors_count=vendors_count,
        assigned_orders=assigned_orders,
        completed_orders=completed_orders,
        latest=latest,
    )


# ---------------------------
# COLLECTORS LIST
# ---------------------------
@admin_bp.route("/collectors")
@login_required
def collectors():
    # Build selectable columns safely
    cols = [
        Collector.id,
        Collector.display_name,
        Collector.phone,
        Collector.email,
        Collector.vehicle_number,
    ]
    if hasattr(Collector, "traccar_device_id"):
        cols.append(Collector.traccar_device_id)
    if hasattr(Collector, "status"):
        cols.append(Collector.status)

    cols += [User.username, User.is_active_flag]

    q = (Collector.query
         .join(User, Collector.user_id == User.id)
         .add_columns(*cols))

    if hasattr(Collector, "is_deleted"):
        q = q.filter(Collector.is_deleted == False)

    items = q.order_by(Collector.display_name).all()
    return render_template("admin/collectors.html", items=items)


# ---------------------------
# VENDORS LIST (with last request snapshot)
# ---------------------------
@admin_bp.route("/vendors")
@login_required
def vendors():
    # latest request per vendor_user_id
    subq = (
        db.session.query(
            Request.vendor_user_id.label("vuid"),
            func.max(Request.created_at).label("mx")
        )
        .group_by(Request.vendor_user_id)
        .subquery()
    )

    q = (
        db.session.query(
            Vendor.id,
            Vendor.display_name,
            Vendor.phone,
            Vendor.email,
            Vendor.gstin,
            Vendor.trade_license_number,
            User.username,

            # latest request fields (nullable)
            Request.address.label("req_address"),
            Request.waste_type.label("req_waste_type"),
            Request.approx_kg.label("req_approx_kg"),
            Request.comments.label("req_comments"),
        )
        .join(User, Vendor.user_id == User.id)
        .outerjoin(subq, subq.c.vuid == Vendor.user_id)
        .outerjoin(
            Request,
            db.and_(
                Request.vendor_user_id == Vendor.user_id,
                Request.created_at == subq.c.mx
            )
        )
    )

    if hasattr(Vendor, "is_deleted"):
        q = q.filter(Vendor.is_deleted == False)

    items = q.order_by(Vendor.display_name).all()
    return render_template("admin/vendors.html", items=items)


# ---------------------------
# ADD COLLECTOR
# ---------------------------
@admin_bp.route("/add-collector", methods=["GET", "POST"])
@login_required
def add_collector():
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = (request.form.get("password") or "").strip()
        name = (request.form.get("display_name") or "").strip()
        phone = request.form.get("phone") or None
        email = request.form.get("email") or None
        vehicle = request.form.get("vehicle_number") or None
        traccar_id = request.form.get("traccar_device_id") or None

        if not username or not password or not name:
            flash("Username, password and display name are required.", "danger")
            return render_template("admin/add_collector.html")

        if User.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
            return render_template("admin/add_collector.html")

        try:
            u = User(username=username, role=RoleEnum.collector)
            u.set_password(password)
            db.session.add(u); db.session.flush()

            c = Collector(
                user_id=u.id,
                display_name=name,
                phone=phone,
                email=email,
                vehicle_number=vehicle,
                traccar_device_id=int(traccar_id) if traccar_id else None,
                status="inactive"
            )
            db.session.add(c); db.session.commit()
            flash("Collector added.", "success")
            return redirect(url_for("admin.collectors"))
        except Exception as e:
            db.session.rollback()
            flash(f"Failed to add collector: {e}", "danger")
            return render_template("admin/add_collector.html")

    return render_template("admin/add_collector.html")


# ---------------------------
# EDIT COLLECTOR
# ---------------------------
@admin_bp.route("/collectors/<int:collector_id>/edit", methods=["GET", "POST"])
@login_required
def edit_collector(collector_id):
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    c = Collector.query.get_or_404(collector_id)
    if hasattr(c, "is_deleted") and c.is_deleted:
        flash("Collector is deleted.", "warning")
        return redirect(url_for("admin.collectors"))

    u = User.query.get(c.user_id)

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""  # optional
        name = (request.form.get("display_name") or "").strip()
        phone = request.form.get("phone") or None
        email = request.form.get("email") or None
        vehicle = request.form.get("vehicle_number") or None
        traccar_id = request.form.get("traccar_device_id") or None
        status = request.form.get("status") or c.status

        if username:
            clash = User.query.filter(User.username == username, User.id != u.id).first()
            if clash:
                flash("Username already taken.", "danger")
                return render_template("admin/edit_collector.html", c=c, u=u)

        if phone and hasattr(Collector, "is_deleted"):
            clash = Collector.query.filter(
                Collector.phone == phone, Collector.id != c.id, Collector.is_deleted == False
            ).first()
            if clash:
                flash("Phone already used by another collector.", "danger")
                return render_template("admin/edit_collector.html", c=c, u=u)
        if email and hasattr(Collector, "is_deleted"):
            clash = Collector.query.filter(
                Collector.email == email, Collector.id != c.id, Collector.is_deleted == False
            ).first()
            if clash:
                flash("Email already used by another collector.", "danger")
                return render_template("admin/edit_collector.html", c=c, u=u)

        if username:
            u.username = username
        if password:
            u.set_password(password)

        c.display_name = name or c.display_name
        c.phone = phone
        c.email = email
        c.vehicle_number = vehicle
        c.traccar_device_id = int(traccar_id) if traccar_id else None
        c.status = status

        db.session.commit()
        flash("Collector updated.", "success")
        return redirect(url_for("admin.collectors"))

    return render_template("admin/edit_collector.html", c=c, u=u)


# ---------------------------
# DELETE COLLECTOR (soft)
# ---------------------------
@admin_bp.route("/collectors/<int:collector_id>/delete", methods=["POST"])
@login_required
def delete_collector(collector_id):
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))
    c = Collector.query.get_or_404(collector_id)
    if hasattr(c, "is_deleted") and c.is_deleted:
        flash("Already deleted.", "info")
        return redirect(url_for("admin.collectors"))
    u = User.query.get(c.user_id)

    if hasattr(c, "is_deleted"):
        c.is_deleted = True
    c.status = "inactive"
    if u:
        u.is_active_flag = False
    db.session.commit()
    flash("Collector deleted (soft).", "success")
    return redirect(url_for("admin.collectors"))


# ---------------------------
# ADD VENDOR
# ---------------------------
@admin_bp.route("/add-vendor", methods=["GET", "POST"])
@login_required
def add_vendor():
    # must be logged in as admin
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    if request.method == "POST":
        form = {k: (v.strip() if isinstance(v, str) else v) for k, v in request.form.items()}
        current_app.logger.info("POST /add-vendor payload: %s", form)

        username = form.get("username", "")
        password = form.get("password", "")
        name     = form.get("display_name", "")
        phone    = form.get("phone") or None
        email    = form.get("email") or None
        gstin    = form.get("gstin") or None
        tln      = form.get("trade_license_number") or None

        # basic requireds
        if not username or not password or not name:
            flash("Username, password, and display name are required.", "danger")
            return render_template("admin/add_vendor.html")

        # username must be unique
        if User.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
            return render_template("admin/add_vendor.html")

        try:
            # create login user
            u = User(username=username, role=RoleEnum.vendor)
            u.set_password(password)
            db.session.add(u)
            db.session.flush()   # get u.id before creating Vendor

            # create vendor profile
            v = Vendor(
                user_id=u.id,
                display_name=name,
                phone=phone,
                email=email,
                gstin=gstin,
                trade_license_number=tln
            )
            db.session.add(v)
            db.session.commit()

            flash("✅ Vendor created successfully.", "success")
            return redirect(url_for("admin.vendors"))

        except IntegrityError as ie:
            db.session.rollback()
            current_app.logger.exception("IntegrityError while adding vendor")
            # Common causes: NOT NULL or UNIQUE constraints
            flash(f"Database constraint error: {ie.orig}", "danger")
            return render_template("admin/add_vendor.html")

        except Exception as e:
            db.session.rollback()
            current_app.logger.exception("Unexpected error while adding vendor")
            flash(f"Failed to add vendor: {e}", "danger")
            return render_template("admin/add_vendor.html")

    # GET
    return render_template("admin/add_vendor.html")
# ---------------------------
# EDIT VENDOR
# ---------------------------
@admin_bp.route("/vendors/<int:vendor_id>/edit", methods=["GET", "POST"])
@login_required
def edit_vendor(vendor_id):
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    v = Vendor.query.get_or_404(vendor_id)
    if hasattr(v, "is_deleted") and v.is_deleted:
        flash("Vendor is deleted.", "warning")
        return redirect(url_for("admin.vendors"))

    u = User.query.get(v.user_id)

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""  # optional
        name = (request.form.get("display_name") or "").strip()
        phone = request.form.get("phone") or None
        email = request.form.get("email") or None
        gst = request.form.get("gstin") or None
        tln = request.form.get("trade_license_number") or None
        traccar_id = request.form.get("traccar_device_id") or None

        if username:
            clash = User.query.filter(User.username == username, User.id != u.id).first()
            if clash:
                flash("Username already taken.", "danger")
                return render_template("admin/edit_vendor.html", v=v, u=u)

        if phone and hasattr(Vendor, "is_deleted"):
            clash = Vendor.query.filter(
                Vendor.phone == phone, Vendor.id != v.id, Vendor.is_deleted == False
            ).first()
            if clash:
                flash("Phone already used by another vendor.", "danger")
                return render_template("admin/edit_vendor.html", v=v, u=u)
        if email and hasattr(Vendor, "is_deleted"):
            clash = Vendor.query.filter(
                Vendor.email == email, Vendor.id != v.id, Vendor.is_deleted == False
            ).first()
            if clash:
                flash("Email already used by another vendor.", "danger")
                return render_template("admin/edit_vendor.html", v=v, u=u)

        if username:
            u.username = username
        if password:
            u.set_password(password)

        v.display_name = name or v.display_name
        v.phone = phone
        v.email = email
        v.gstin = gst
        v.trade_license_number = tln
        v.traccar_device_id = int(traccar_id) if traccar_id else None

        db.session.commit()
        flash("Vendor updated.", "success")
        return redirect(url_for("admin.vendors"))

    return render_template("admin/edit_vendor.html", v=v, u=u)


# ---------------------------
# DELETE VENDOR (soft)
# ---------------------------
@admin_bp.route("/vendors/<int:vendor_id>/delete", methods=["POST"])
@login_required
def delete_vendor(vendor_id):
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))
    v = Vendor.query.get_or_404(vendor_id)
    if hasattr(v, "is_deleted") and v.is_deleted:
        flash("Already deleted.", "info")
        return redirect(url_for("admin.vendors"))
    u = User.query.get(v.user_id)

    if hasattr(v, "is_deleted"):
        v.is_deleted = True
    if u:
        u.is_active_flag = False
    db.session.commit()
    flash("Vendor deleted (soft).", "success")
    return redirect(url_for("admin.vendors"))


# ---------------------------
# VENDOR REQUESTS (nearest collectors placeholder)
# ---------------------------
@admin_bp.route("/vendor-requests", methods=["GET"])
@login_required
def vendor_requests():
    items = Request.query.order_by(Request.created_at.desc()).all()

    # collectors: include login flag & status; exclude soft-deleted
    q = (Collector.query
         .join(User, Collector.user_id == User.id)
         .add_columns(
            Collector.id, Collector.display_name, Collector.traccar_device_id,
            Collector.status, User.is_active_flag
         ))
    if hasattr(Collector, "is_deleted"):
        q = q.filter(Collector.is_deleted == False)
    collectors = q.all()

    # Choose active collectors (either logged-in or status 'active')
    c_map = {}
    device_ids = []
    for c in collectors:
        is_active = (getattr(c, "status", None) == "active") or bool(getattr(c, "is_active_flag", False))
        if c.traccar_device_id and is_active:
            c_map[c.traccar_device_id] = c
            device_ids.append(c.traccar_device_id)

    # Positions from Traccar (optional)
    positions = {}
    if device_ids:
        try:
            positions = fetch_positions_by_device_ids(device_ids)
        except TraccarError:
            positions = {}

    # Without latitude/longitude on requests, we cannot compute distances.
    # We'll still build an empty 'nearest' mapping for the template.
    nearest = {r.id: [] for r in items}

    return render_template("admin/vendor_requests.html", items=items, collectors=collectors, nearest=nearest)


# ---------------------------
# ASSIGN / UNASSIGN
# ---------------------------
@admin_bp.route("/assign/<int:request_id>", methods=["POST"])
@login_required
def assign_request(request_id):
    req = Request.query.get_or_404(request_id)
    collector_id = request.form.get("collector_id")
    if collector_id:
        a = Assignment(request_id=req.id, collector_id=int(collector_id))
        # if your Request has status, update it too
        if hasattr(req, "status"):
            req.status = RequestStatus.ASSIGNED
        db.session.add(a)
        db.session.commit()
        flash("Assigned to collector.", "success")
    else:
        flash("Please choose a collector.", "warning")
    return redirect(url_for("admin.vendor_requests"))


@admin_bp.route("/unassign/<int:request_id>", methods=["POST"])
@login_required
def unassign_request(request_id):
    req = Request.query.get_or_404(request_id)
    last = Assignment.query.filter_by(request_id=req.id).order_by(Assignment.id.desc()).first()
    if last:
        last.status = AssignmentStatus.UNASSIGNED
    if hasattr(req, "status"):
        req.status = RequestStatus.NEW
    db.session.commit()
    flash("Unassigned.", "info")
    return redirect(url_for("admin.vendor_requests"))


# ---------------------------
# ASSIGNED & COMPLETED (tables)
# ---------------------------
@admin_bp.route("/assigned-orders")
@login_required
def assigned_orders():
    items = db.session.execute(
        db.select(Assignment, Request, Collector)
        .join(Request, Assignment.request_id == Request.id)
        .join(Collector, Assignment.collector_id == Collector.id)
        .where(Assignment.status == AssignmentStatus.ASSIGNED)
        .order_by(Assignment.assigned_at.desc())
    ).all()
    return render_template("admin/assigned_orders.html", items=items)


@admin_bp.route("/completed-orders")
@login_required
def completed_orders():
    items = db.session.execute(
        db.select(Assignment, Request, Collector)
        .join(Request, Assignment.request_id == Request.id)
        .join(Collector, Assignment.collector_id == Collector.id)
        .where(Assignment.status == AssignmentStatus.COMPLETED)
        .order_by(Assignment.assigned_at.desc())
    ).all()
    return render_template("admin/completed_orders.html", items=items)


@admin_bp.post("/assignments/<int:assignment_id>/complete")
@login_required
def mark_assignment_completed(assignment_id):
    assignment = db.session.get(Assignment, assignment_id)
    if not assignment:
        flash("Assignment not found.", "danger")
        return redirect(url_for("admin.assigned_orders"))

    assignment.status = AssignmentStatus.COMPLETED
    if hasattr(assignment, "completed_at"):
        assignment.completed_at = datetime.utcnow()

    # Update linked request if model has status
    req = db.session.get(Request, assignment.request_id)
    if req and hasattr(req, "status"):
        req.status = RequestStatus.COMPLETED

    db.session.commit()
    flash("Order marked as completed.", "success")
    return redirect(url_for("admin.assigned_orders"))


# ---------------------------
# ADD ADMIN (UI) + LIST
# ---------------------------
@admin_bp.route("/add-admin", methods=["GET", "POST"])
@login_required
def add_admin():
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = (request.form.get("password") or "").strip()

        if not username or not password:
            flash("Username and password are required.", "danger")
            return render_template("admin/add_admin.html")

        if User.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
            return render_template("admin/add_admin.html")

        u = User(username=username, role=RoleEnum.admin)
        u.set_password(password)
        db.session.add(u)
        db.session.commit()

        flash("Admin user created.", "success")
        return redirect(url_for("admin.admins"))

    return render_template("admin/add_admin.html")


@admin_bp.route("/admins")
@login_required
def admins():
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))
    items = User.query.filter_by(role=RoleEnum.admin).order_by(User.username).all()
    return render_template("admin/admins.html", items=items)


# ---------------------------
# LIVE MAP + API
# ---------------------------
@admin_bp.route("/live-map")
@login_required
def live_map():
    return render_template("admin/live_map.html")

@admin_bp.route("/requests/<int:request_id>/remarks", methods=["POST"])
@login_required
def update_remarks(request_id):
    if current_user.role != RoleEnum.admin:
        flash("Only admin can update remarks.", "danger")
        return redirect(url_for("admin.vendor_requests"))

    req = Request.query.get_or_404(request_id)
    req.remarks = request.form.get("remarks") or None
    db.session.commit()
    flash("Remarks updated successfully!", "success")
    return redirect(url_for("admin.vendor_requests"))
from flask import jsonify

@admin_bp.post("/requests/<int:req_id>/remarks")
@login_required
def update_request_remarks(req_id):
    if current_user.role != RoleEnum.admin:
        return redirect(url_for("auth.login_role", role="admin"))

    req = Request.query.get_or_404(req_id)
    new_remarks = (request.form.get("remarks") or "").strip()
    req.remarks = new_remarks if new_remarks else None
    db.session.commit()
    flash("Remarks updated.", "success")
    # back to the vendor requests list
    return redirect(url_for("admin.vendor_requests"))


@admin_bp.route("/api/locations")
@login_required
def api_locations():
    collectors = (Collector.query
                  .join(User, Collector.user_id == User.id)
                  .add_columns(
                      Collector.id, Collector.display_name, Collector.vehicle_number,
                      Collector.traccar_device_id, User.is_active_flag, Collector.status
                  ))
    if hasattr(Collector, "is_deleted"):
        collectors = collectors.filter(Collector.is_deleted == False)
    collectors = collectors.all()

    c_map = {}
    device_ids = []
    for c in collectors:
        is_active = (getattr(c, "status", None) == "active") or bool(getattr(c, "is_active_flag", False))
        if c.traccar_device_id and is_active:
            c_map[c.traccar_device_id] = c
            device_ids.append(c.traccar_device_id)

    data = {"collectors": []}
    if device_ids:
        try:
            positions = fetch_positions_by_device_ids(device_ids)
            for did, pos in positions.items():
                lat = pos.get("latitude")
                lon = pos.get("longitude")
                c = c_map.get(did)
                if not c:
                    continue
                data["collectors"].append({
                    "id": c.id,
                    "name": c.display_name,
                    "vehicle": c.vehicle_number,
                    "lat": lat,
                    "lon": lon
                })
        except TraccarError as e:
            return {"error": str(e), "collectors": []}, 500

    return data

