from attendance_system import device


def test_scan_devices_returns_open_ports(monkeypatch):
    monkeypatch.setattr(device, "get_local_ipv4", lambda: "192.168.100.53")

    def probe(ip, port, timeout):
        return ip if ip == "192.168.100.202" else None

    monkeypatch.setattr(device, "_probe_port", probe)
    assert device.scan_devices(port=4370, timeout=0.1) == ["192.168.100.202"]


def test_scan_devices_accepts_custom_cidr(monkeypatch):
    def probe(ip, port, timeout):
        return ip if ip == "192.168.1.201" else None

    monkeypatch.setattr(device, "_probe_port", probe)
    assert device.scan_devices(
        port=4370,
        timeout=0.1,
        cidr="192.168.1.0/24",
    ) == ["192.168.1.201"]


def test_test_connection_uses_supported_pyzk_methods(monkeypatch):
    class Connection:
        is_connect = True

        def connect(self):
            return self

        def get_device_name(self):
            return "K70"

        def get_firmware_version(self):
            return "Ver 6.60"

        def get_platform(self):
            return "ZLM80_TFT"

        def get_mac(self):
            return "00:17:61:11:E3:2F"

        def disconnect(self):
            self.is_connect = False

    device_instance = device.ZKTecoDevice("192.168.1.201")
    monkeypatch.setattr(device_instance, "_create_connection", lambda: Connection())

    assert device_instance.test_connection() == {
        "name": "K70",
        "firmware": "Ver 6.60",
        "platform": "ZLM80_TFT",
        "mac": "00:17:61:11:E3:2F",
    }
