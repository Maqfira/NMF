from datetime import datetime, date

from flask import Blueprint, render_template, redirect, url_for, flash
from flask_login import login_required, current_user
from sqlalchemy import select, func

from app import db
from models import (
    RoleEnum,
    Assignment, AssignmentStatus,
    Request, Collector
)

collector_bp = Blueprint("collector", __name__, template_folder="templates")

# ---------------------------------
# Guard: only collectors can access
# ---------------------------------
@collector_bp.before_request
def guard():
    if not (current_user.is_authenticated and current_user.role == RoleEnum.collector):
        return redirect(url_for("auth.login_role", role="collector"))

# Helper to fetch collector profile for current user
def _current_collector():
    return db.session.execute(
        select(Collector).where(Collector.user_id == current_user.id)
    ).scalar_one_or_none()

# ---------------------------
# Dashboard
# ---------------------------
@collector_bp.route("/dashboard")
@login_required
def dashboard():
    col = _current_collector()
    if not col:
        flash("Your collector profile is missing. Please contact admin.", "warning")
        # Provide empty objects so template does not break
        return render_template(
            "collector/dashboard.html",
            collector=None,
            stats={
                "total_assigned_all": 0,
                "pending_now": 0,
                "completed_all": 0,
                "completed_today": 0,
                "last_assigned_at": None,
            },
            recent_items=[],
            next_pick=None,
        )

    # ---- Counters ----
    total_assigned_all = db.session.scalar(
        select(func.count(Assignment.id)).where(Assignment.collector_id == col.id)
    ) or 0

    pending_now = db.session.scalar(
        select(func.count(Assignment.id)).where(
            Assignment.collector_id == col.id,
            Assignment.status == AssignmentStatus.ASSIGNED
        )
    ) or 0

    completed_all = db.session.scalar(
        select(func.count(Assignment.id)).where(
            Assignment.collector_id == col.id,
            Assignment.status == AssignmentStatus.COMPLETED
        )
    ) or 0

    # Completed today (if your model has completed_at; otherwise remains 0)
    completed_today = 0
    if hasattr(Assignment, "completed_at"):
        start_of_day = datetime.combine(date.today(), datetime.min.time())
        completed_today = db.session.scalar(
            select(func.count(Assignment.id)).where(
                Assignment.collector_id == col.id,
                Assignment.status == AssignmentStatus.COMPLETED,
                Assignment.completed_at >= start_of_day,
            )
        ) or 0

    # Last assigned timestamp (if available)
    last_assigned_at = None
    if hasattr(Assignment, "assigned_at"):
        last_assigned_at = db.session.scalar(
            select(func.max(Assignment.assigned_at)).where(
                Assignment.collector_id == col.id
            )
        )

    # Next pickup (oldest pending), joined with Request
    next_pick = db.session.execute(
        select(Assignment, Request)
        .join(Request, Assignment.request_id == Request.id)
        .where(
            Assignment.collector_id == col.id,
            Assignment.status == AssignmentStatus.ASSIGNED
        )
        .order_by(
            Assignment.assigned_at.asc() if hasattr(Assignment, "assigned_at") else Assignment.id.asc()
        )
        .limit(1)
    ).first()

    # Recent items (latest 5 for this collector)
    recent_items = db.session.execute(
        select(Assignment, Request)
        .join(Request, Assignment.request_id == Request.id)
        .where(Assignment.collector_id == col.id)
        .order_by(Assignment.id.desc())
        .limit(5)
    ).all()

    stats = {
        "total_assigned_all": total_assigned_all,
        "pending_now": pending_now,
        "completed_all": completed_all,
        "completed_today": completed_today,
        "last_assigned_at": last_assigned_at,
    }

    return render_template(
        "collector/dashboard.html",
        collector=col,
        stats=stats,
        recent_items=recent_items,
        next_pick=next_pick,
    )

# ---------------------------
# Side menu stubs (create templates as needed)
# ---------------------------
@collector_bp.route("/add-details")
@login_required
def add_details():
    col = _current_collector()
    return render_template("collector/add_details.html", collector=col)

@collector_bp.route("/assignments")
@login_required
def assignments():
    col = _current_collector()
    items = []
    if col:
        items = db.session.execute(
            select(Assignment, Request)
            .join(Request, Assignment.request_id == Request.id)
            .where(Assignment.collector_id == col.id)
            .order_by(Assignment.id.desc())
        ).all()
    return render_template("collector/assignments.html", items=items, collector=col)

@collector_bp.route("/start-shift")
@login_required
def start_shift():
    col = _current_collector()
    return render_template("collector/start_shift.html", collector=col)

@collector_bp.route("/track-vehicle")
@login_required
def track_vehicle():
    col = _current_collector()
    return render_template("collector/track_vehicle.html", collector=col)

@collector_bp.route("/pickup-update")
@login_required
def pickup_update():
    col = _current_collector()
    return render_template("collector/pickup_update.html", collector=col)

@collector_bp.route("/daily-report")
@login_required
def daily_report():
    col = _current_collector()
    return render_template("collector/daily_report.html", collector=col)

@collector_bp.route("/history")
@login_required
def history():
    col = _current_collector()
    return render_template("collector/history.html", collector=col)

@collector_bp.route("/settings")
@login_required
def settings():
    col = _current_collector()
    return render_template("collector/settings.html", collector=col)
