from flask import Blueprint, render_template, redirect, url_for, request, flash
from flask_login import login_user, logout_user, login_required, current_user
from datetime import datetime
from app import db
from models import User, RoleEnum, Collector  # import Collector for status toggle

auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/login/<role>", methods=["GET", "POST"])
def login_role(role):
    role = (role or "").lower()
    if role not in ("admin", "collector", "vendor"):
        flash("Choose a valid role", "warning")
        return redirect(url_for("index"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        user = User.query.filter_by(username=username).first()
        if not user or not user.check_password(password):
            flash("Invalid username or password", "danger")
            return render_template("auth/login.html", role=role)

        # HARD role match: only the chosen role path can login that role
        if user.role.value != role:
            flash(f"Role mismatch: your account is '{user.role.value}'.", "danger")
            return render_template("auth/login.html", role=role)

        login_user(user)
        user.is_active_flag = True
        user.last_login = datetime.utcnow()

        # Mark collector ACTIVE when they log in
        if user.role == RoleEnum.collector:
            col = Collector.query.filter_by(user_id=user.id).first()
            if col:
                col.status = "active"

        db.session.commit()

        if user.role == RoleEnum.admin:
            return redirect(url_for("admin.dashboard"))
        elif user.role == RoleEnum.collector:
            return redirect(url_for("collector.dashboard"))
        else:
            return redirect(url_for("vendor.dashboard"))

    return render_template("auth/login.html", role=role)


@auth_bp.route("/logout")
@login_required
def logout():
    # Toggle status only if someone is logged in & is collector
    if current_user.is_authenticated and current_user.role == RoleEnum.collector:
        col = Collector.query.filter_by(user_id=current_user.id).first()
        if col:
            col.status = "inactive"
        current_user.is_active_flag = False
        db.session.commit()

    logout_user()
    return redirect(url_for("index"))
