import os
import tempfile
from pathlib import Path

os.environ["LIVE_CAPTURE"] = "false"

from attendance_system.app import create_app
from attendance_system.device import ZKTecoDevice


def test_device_must_be_connected_before_adding_user(monkeypatch):
    with tempfile.TemporaryDirectory() as directory:
        database = str(Path(directory) / "attendance.sqlite3")
        app = create_app(
            {
                "TESTING": True,
                "DATABASE": database,
                "LIVE_CAPTURE": False,
            }
        )
        client = app.test_client()

        response = client.post(
            "/users/add",
            data={"device_user_id": "1001", "name": "Test User"},
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"Connect the device first" in response.data

        monkeypatch.setattr(
            ZKTecoDevice,
            "test_connection",
            lambda self: {"firmware": "test"},
        )
        response = client.post(
            "/devices/add",
            data={
                "name": "K70",
                "ip": "192.168.100.202",
                "port": "4370",
                "password": "0",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"Device 192.168.100.202 connected and added" in response.data
        assert b"Connected" in response.data


def test_network_address_is_rejected():
    with tempfile.TemporaryDirectory() as directory:
        database = str(Path(directory) / "attendance.sqlite3")
        app = create_app(
            {
                "TESTING": True,
                "DATABASE": database,
                "LIVE_CAPTURE": False,
            }
        )
        client = app.test_client()

        response = client.post(
            "/devices/add",
            data={
                "name": "K70",
                "ip": "192.168.1.0",
                "port": "4370",
                "password": "0",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"valid K70 device IP address" in response.data
