# app.py
from flask import Flask, render_template, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, current_user
from dotenv import load_dotenv
from pathlib import Path
import os

db = SQLAlchemy()
bcrypt = Bcrypt()
login_manager = LoginManager()
login_manager.login_view = "auth.login_role"

def create_app():
    # Load .env next to this file
    env_path = Path(__file__).resolve().parent / ".env"
    load_dotenv(dotenv_path=env_path, override=True)

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("SQLALCHEMY_DATABASE_URI", "sqlite:///nmf.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Init extensions BEFORE importing models
    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)

    # Import models AFTER db/bcrypt are defined to avoid circular import
    from models import User, RoleEnum

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Blueprints
    from auth import auth_bp
    from admin import admin_bp
    from collector import collector_bp
    from vendor import vendor_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(collector_bp, url_prefix="/collector")
    app.register_blueprint(vendor_bp, url_prefix="/vendor")

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            if current_user.role == RoleEnum.admin:
                return redirect(url_for("admin.dashboard"))
            elif current_user.role == RoleEnum.collector:
                return redirect(url_for("collector.dashboard"))
            elif current_user.role == RoleEnum.vendor:
                return redirect(url_for("vendor.dashboard"))
        return render_template("home.html")

    return app

app = create_app()
