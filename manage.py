import click
from flask.cli import FlaskGroup
from app import create_app, db

app = create_app()
cli = FlaskGroup(create_app=create_app)

@cli.command("create_db")
def create_db():
    with app.app_context():
        db.drop_all()
        db.create_all()
        click.echo(f"✅ Tables created in: {db.engine.url}")

@cli.command("create_admin")
@click.option("--username", required=True, help="Admin login username")
@click.option("--password", required=True, help="Admin login password")
def create_admin(username, password):
    """Create an Admin user without any registration page."""
    from models import User, RoleEnum
    with app.app_context():
        if User.query.filter_by(username=username).first():
            click.echo("❌ A user with that username already exists")
            return
        u = User(username=username, role=RoleEnum.admin)
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo(f"✅ Admin created: {username}")

@cli.command("create_collector")
@click.option("--username", required=True, help="Collector login username")
@click.option("--password", required=True, help="Collector login password")
@click.option("--name", required=True, help="Collector display name")
@click.option("--phone", default="", help="Phone")
@click.option("--email", default="", help="Email")
@click.option("--vehicle", default="", help="Vehicle number")
@click.option("--traccar-device-id", default=0, type=int, help="Traccar device id (optional)")
def create_collector(username, password, name, phone, email, vehicle, traccar_device_id):
    """Create a Collector user + profile (sets correct user_id FK)."""
    from models import User, RoleEnum, Collector
    with app.app_context():
        try:
            if User.query.filter_by(username=username).first():
                click.echo("❌ Username already exists")
                return
            # user first
            u = User(username=username, role=RoleEnum.collector)
            u.set_password(password)
            db.session.add(u)
            db.session.flush()  # get u.id without committing yet

            c = Collector(
                user_id=u.id,
                display_name=name,
                phone=phone or None,
                email=email or None,
                vehicle_number=vehicle or None,
                traccar_device_id=traccar_device_id or None,
            )
            db.session.add(c)
            db.session.commit()
            click.echo(f"✅ Collector created: {name} (username={username})")
        except Exception as e:
            db.session.rollback()
            click.echo(f"❌ Error: {e}")

@cli.command("create_vendor")
@click.option("--username", required=True, help="Vendor login username")
@click.option("--password", required=True, help="Vendor login password")
@click.option("--name", required=True, help="Vendor display name")
@click.option("--phone", default="", help="Phone")
@click.option("--email", default="", help="Email")
@click.option("--gstin", default="", help="GST number")
@click.option("--tln", default="", help="Trade License number")
@click.option("--traccar-device-id", default=0, type=int, help="Traccar device id (optional)")
def create_vendor(username, password, name, phone, email, gstin, tln, traccar_device_id):
    """Create a Vendor user + profile (sets correct user_id FK)."""
    from models import User, RoleEnum, Vendor
    with app.app_context():
        try:
            if User.query.filter_by(username=username).first():
                click.echo("❌ Username already exists")
                return
            # user first
            u = User(username=username, role=RoleEnum.vendor)
            u.set_password(password)
            db.session.add(u)
            db.session.flush()

            v = Vendor(
                user_id=u.id,
                display_name=name,
                phone=phone or None,
                email=email or None,
                gstin=gstin or None,
                trade_license_number=tln or None,
                traccar_device_id=traccar_device_id or None,
            )
            db.session.add(v)
            db.session.commit()
            click.echo(f"✅ Vendor created: {name} (username={username})")
        except Exception as e:
            db.session.rollback()
            click.echo(f"❌ Error: {e}")

if __name__ == "__main__":
    cli()
