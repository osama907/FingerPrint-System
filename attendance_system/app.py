import csv
import ipaddress
import io
import os
from datetime import date

from flask import (
    Flask,
    Response,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from . import db
from .device import LiveCaptureService, ZKTecoDevice


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", os.urandom(32)),
        DATABASE=os.environ.get(
            "DATABASE",
            os.path.join(app.instance_path, "attendance.sqlite3"),
        ),
        DEVICE_IP=os.environ.get("DEVICE_IP", "192.168.1.201"),
        DEVICE_PORT=int(os.environ.get("DEVICE_PORT", "4370")),
        DEVICE_PASSWORD=int(os.environ.get("DEVICE_PASSWORD", "0")),
        DEVICE_TIMEOUT=int(os.environ.get("DEVICE_TIMEOUT", "5")),
        LIVE_CAPTURE=os.environ.get("LIVE_CAPTURE", "true").lower() == "true",
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    db.initialize(app.config["DATABASE"])

    active_device = db.get_active_device(app.config["DATABASE"])
    device = None
    if active_device:
        device = ZKTecoDevice(
            active_device["ip"],
            port=active_device["port"],
            password=active_device["password"],
            timeout=app.config["DEVICE_TIMEOUT"],
        )
    app.extensions["device"] = device
    app.extensions["device_connected"] = False
    app.extensions["live_capture"] = (
        LiveCaptureService(device, app.config["DATABASE"])
        if device else None
    )

    def require_device():
        if not app.extensions["device_connected"]:
            flash("Connect the device first.", "danger")
            return False
        return True

    def start_live_capture():
        live_capture = app.extensions["live_capture"]
        if app.config["LIVE_CAPTURE"] and live_capture:
            live_capture.start()

    @app.route("/")
    def dashboard():
        current_device = db.get_active_device(app.config["DATABASE"])
        return render_template(
            "dashboard.html",
            stats=db.dashboard_stats(app.config["DATABASE"]),
            logs=db.attendance_logs(app.config["DATABASE"], limit=10),
            active_device=current_device,
            device_connected=app.extensions["device_connected"],
        )

    @app.route("/users")
    def users():
        return render_template(
            "users.html",
            users=db.list_users(app.config["DATABASE"]),
            device_connected=app.extensions["device_connected"],
        )

    @app.route("/users/add", methods=["POST"])
    def add_user():
        if not require_device():
            return redirect(url_for("users"))
        device_user_id = request.form.get("device_user_id", "").strip()
        name = request.form.get("name", "").strip()
        role = request.form.get("role", "student").strip()
        if not device_user_id.isdigit() or not name:
            flash("Enter a numeric user ID and a name.", "danger")
            return redirect(url_for("users"))
        if db.get_user_by_device_id(app.config["DATABASE"], device_user_id):
            flash("That user ID already exists.", "danger")
            return redirect(url_for("users"))
        try:
            app.extensions["device"].add_user(device_user_id, name)
            db.upsert_user(app.config["DATABASE"], device_user_id, name, role=role)
            flash(
                "User added. On the K70, open User Management and enroll "
                "the fingerprint for this user.",
                "success",
            )
        except Exception as error:
            flash(f"Could not add the user to the device: {error}", "danger")
        return redirect(url_for("users"))

    @app.route("/attendance")
    def attendance():
        start_date = request.args.get("start_date") or date.today().isoformat()
        end_date = request.args.get("end_date") or date.today().isoformat()
        user_id = request.args.get("user_id")
        rows = db.attendance_report(
            app.config["DATABASE"],
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
        return render_template(
            "attendance.html",
            rows=rows,
            users=db.list_users(app.config["DATABASE"]),
            start_date=start_date,
            end_date=end_date,
            selected_user=user_id,
        )

    @app.route("/sync", methods=["POST"])
    def sync():
        if not require_device():
            return redirect(request.referrer or url_for("dashboard"))
        try:
            current_device = app.extensions["device"]
            users_count = current_device.sync_users(app.config["DATABASE"])
            logs_count = current_device.sync_attendance(app.config["DATABASE"])
            flash(
                f"Synced {users_count} users and added {logs_count} attendance logs.",
                "success",
            )
        except Exception as error:
            flash(f"Device sync failed: {error}", "danger")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/device/test", methods=["GET", "POST"])
    def test_device():
        if not app.extensions["device"]:
            flash("Scan and add a device first.", "danger")
            return redirect(url_for("devices"))
        try:
            info = app.extensions["device"].test_connection()
            app.extensions["device_connected"] = True
            start_live_capture()
            flash(f"Device connected: {info}", "success")
        except Exception as error:
            app.extensions["device_connected"] = False
            flash(f"Device connection failed: {error}", "danger")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/devices")
    def devices():
        return render_template(
            "devices.html",
            active_device=db.get_active_device(app.config["DATABASE"]),
            device_connected=app.extensions["device_connected"],
            found_devices=[],
        )

    @app.route("/devices/scan", methods=["POST"])
    def scan_devices():
        try:
            from .device import scan_devices as scan_local_devices
            port = int(request.form.get("port", "4370"))
            timeout = float(request.form.get("timeout", "0.35"))
            cidr = request.form.get("network", "").strip() or None
            found_devices = scan_local_devices(
                port=port,
                timeout=timeout,
                cidr=cidr,
            )
            if not found_devices:
                flash("No devices found on the local network.", "danger")
        except Exception as error:
            found_devices = []
            flash(f"Device scan failed: {error}", "danger")
        return render_template(
            "devices.html",
            active_device=db.get_active_device(app.config["DATABASE"]),
            device_connected=app.extensions["device_connected"],
            found_devices=found_devices,
            scan_port=request.form.get("port", "4370"),
            scan_network=request.form.get("network", ""),
        )

    @app.route("/devices/add", methods=["POST"])
    def add_device():
        name = request.form.get("name", "").strip() or "K70"
        ip = request.form.get("ip", "").strip()
        try:
            port = int(request.form.get("port", "4370"))
            password = int(request.form.get("password", "0"))
        except ValueError:
            flash("Port and password must be numbers.", "danger")
            return redirect(url_for("devices"))
        if not ip:
            flash("Enter a device IP address.", "danger")
            return redirect(url_for("devices"))
        try:
            address = ipaddress.ip_address(ip)
            network = ipaddress.ip_network(f"{address}/24", strict=False)
            if address in (network.network_address, network.broadcast_address):
                raise ValueError("network or broadcast address")
        except ValueError:
            flash(
                "Enter a valid K70 device IP address, not a network address.",
                "danger",
            )
            return redirect(url_for("devices"))
        candidate = ZKTecoDevice(
            ip,
            port=port,
            password=password,
            timeout=app.config["DEVICE_TIMEOUT"],
        )
        try:
            candidate.test_connection()
            db.save_device(app.config["DATABASE"], name, ip, port, password)
            old_live_capture = app.extensions["live_capture"]
            if old_live_capture:
                old_live_capture.stop()
            app.extensions["device"] = candidate
            app.extensions["device_connected"] = True
            app.extensions["live_capture"] = LiveCaptureService(
                candidate,
                app.config["DATABASE"],
            )
            start_live_capture()
            flash(f"Device {ip} connected and added.", "success")
        except Exception as error:
            app.extensions["device_connected"] = False
            flash(f"Could not connect to device {ip}: {error}", "danger")
        return redirect(url_for("devices"))

    @app.route("/export")
    def export():
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")
        user_id = request.args.get("user_id")
        rows = db.attendance_report(
            app.config["DATABASE"],
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["User ID", "Name", "Date", "Check In", "Check Out", "Status"]
        )
        for row in rows:
            writer.writerow(
                [
                    row["device_user_id"],
                    row["name"],
                    row["work_date"],
                    row["check_in"] or "",
                    row["check_out"] or "",
                    row["status"],
                ]
            )
        response = Response(output.getvalue(), mimetype="text/csv")
        response.headers["Content-Disposition"] = "attachment; filename=attendance.csv"
        return response

    @app.route("/leave/mark", methods=["POST"])
    def mark_leave():
        """Mark a teacher/student as on leave for a specific date"""
        if not db.get_active_device(app.config["DATABASE"]):
            flash("No device connected", "danger")
            return redirect(url_for("users"))
        
        user_id = request.form.get("user_id")
        leave_date = request.form.get("leave_date")
        reason = request.form.get("reason", "").strip()
        
        if not user_id or not leave_date:
            flash("User ID and date are required", "danger")
            return redirect(url_for("users"))
        
        db.record_leave(app.config["DATABASE"], int(user_id), leave_date, reason)
        flash(f"Leave marked for user {user_id} on {leave_date}", "success")
        return redirect(url_for("users"))

    @app.route("/leave/unmark", methods=["POST"])
    def unmark_leave():
        """Remove a leave mark for a teacher/student"""
        if not db.get_active_device(app.config["DATABASE"]):
            flash("No device connected", "danger")
            return redirect(url_for("users"))
        
        user_id = request.form.get("user_id")
        leave_date = request.form.get("leave_date")
        
        if not user_id or not leave_date:
            flash("User ID and date are required", "danger")
            return redirect(url_for("users"))
        
        db.delete_leave(app.config["DATABASE"], int(user_id), leave_date)
        flash(f"Leave removed for user {user_id} on {leave_date}", "success")
        return redirect(url_for("users"))

    @app.route("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()

