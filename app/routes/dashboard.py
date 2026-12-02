from flask import Blueprint, render_template

from app.models import Server

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    servers = Server.query.order_by(Server.group, Server.name).all()
    return render_template("dashboard.html", servers=servers)
