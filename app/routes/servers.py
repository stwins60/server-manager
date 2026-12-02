from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from app.crypto_utils import encrypt
from app.extensions import db
from app.models import Server
from app.ssh_manager import test_connection

bp = Blueprint("servers", __name__, url_prefix="/servers")


@bp.route("/")
def list_servers():
    servers = Server.query.order_by(Server.group, Server.name).all()
    return render_template("servers/list.html", servers=servers)


@bp.route("/new", methods=["GET", "POST"])
def new_server():
    if request.method == "POST":
        server = _server_from_form(request.form, Server())
        db.session.add(server)
        db.session.commit()
        flash(f"Server '{server.name}' added.", "success")
        return redirect(url_for("servers.list_servers"))
    return render_template("servers/form.html", server=None)


@bp.route("/<int:server_id>/edit", methods=["GET", "POST"])
def edit_server(server_id):
    server = Server.query.get_or_404(server_id)
    if request.method == "POST":
        _server_from_form(request.form, server)
        db.session.commit()
        flash(f"Server '{server.name}' updated.", "success")
        return redirect(url_for("servers.list_servers"))
    return render_template("servers/form.html", server=server)


@bp.route("/<int:server_id>/delete", methods=["POST"])
def delete_server(server_id):
    server = Server.query.get_or_404(server_id)
    name = server.name
    db.session.delete(server)
    db.session.commit()
    flash(f"Server '{name}' deleted.", "info")
    return redirect(url_for("servers.list_servers"))


@bp.route("/<int:server_id>")
def detail(server_id):
    server = Server.query.get_or_404(server_id)
    snapshots = server.snapshots.limit(50).all()
    latest = server.latest_snapshot()
    latest_dict = latest.to_dict() if latest else None
    return render_template(
        "server_detail.html", server=server, snapshots=snapshots, latest=latest, latest_dict=latest_dict
    )


@bp.route("/<int:server_id>/test", methods=["POST"])
def test(server_id):
    server = Server.query.get_or_404(server_id)
    ok, message, latency = test_connection(server)
    return jsonify({"ok": ok, "message": message, "latency_ms": latency})


def _server_from_form(form, server):
    server.name = form["name"].strip()
    server.host = form["host"].strip()
    server.port = int(form.get("port") or 22)
    server.username = form["username"].strip()
    server.group = form.get("group", "").strip() or None
    server.description = form.get("description", "").strip() or None

    auth_type = form.get("auth_type", "password")
    server.auth_type = auth_type

    secret = form.get("secret_key") if auth_type == "key" else form.get("secret_password")
    if secret:  # only overwrite stored secret if a new value was actually provided
        server.secret_encrypted = encrypt(secret)

    passphrase = form.get("passphrase", "")
    if auth_type == "key" and passphrase:
        server.passphrase_encrypted = encrypt(passphrase)
    elif auth_type == "password":
        server.passphrase_encrypted = None

    return server
