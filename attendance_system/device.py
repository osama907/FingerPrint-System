import logging
import ipaddress
import socket
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db


logger = logging.getLogger(__name__)


def get_local_ipv4():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        return probe.getsockname()[0]
    except OSError:
        addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for address in addresses:
            ip = address[4][0]
            if not ip.startswith("127."):
                return ip
        raise RuntimeError("No local IPv4 address found.")
    finally:
        probe.close()


def _probe_port(ip, port, timeout):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return ip
    except OSError:
        return None


def scan_devices(port=4370, timeout=0.35, cidr=None):
    local_ip = None
    if cidr:
        network = ipaddress.ip_network(cidr, strict=False)
    else:
        local_ip = get_local_ipv4()
        network = ipaddress.ip_network(f"{local_ip}/24", strict=False)
    candidates = [
        str(ip)
        for ip in network.hosts()
        if local_ip is None or str(ip) != local_ip
    ]
    found = []
    with ThreadPoolExecutor(max_workers=64) as executor:
        futures = {
            executor.submit(_probe_port, ip, port, timeout): ip
            for ip in candidates
        }
        for future in as_completed(futures):
            ip = future.result()
            if ip:
                found.append(ip)
    return sorted(found, key=ipaddress.ip_address)


class ZKTecoDevice:
    def __init__(self, ip, port=4370, password=0, timeout=5):
        self.ip = ip
        self.port = port
        self.password = password
        self.timeout = timeout
        self._lock = threading.Lock()

    def _create_connection(self):
        try:
            from zk import ZK
        except ImportError as error:
            raise RuntimeError("Install dependencies with pip install -r requirements.txt") from error
        return ZK(
            self.ip,
            port=self.port,
            timeout=self.timeout,
            password=self.password,
            force_udp=False,
            ommit_ping=True,
        )

    @staticmethod
    def _disconnect(connection):
        if connection.is_connect:
            connection.disconnect()

    def sync_users(self, db_path):
        with self._lock:
            connection = self._create_connection()
            try:
                connection.connect()
                users = connection.get_users()
                for user in users:
                    db.upsert_user(
                        db_path,
                        user.user_id,
                        user.name,
                        card=user.card,
                        privilege=user.privilege,
                        password=user.password,
                        group_id=user.group_id,
                    )
                return len(users)
            finally:
                self._disconnect(connection)

    def sync_attendance(self, db_path):
        with self._lock:
            connection = self._create_connection()
            try:
                connection.connect()
                records = connection.get_attendance()
                inserted = 0
                for record in records:
                    if db.record_attendance(
                        db_path,
                        record.user_id,
                        record.timestamp,
                        device_uid=record.uid,
                        status=record.status,
                        punch=record.punch,
                    ):
                        inserted += 1
                return inserted
            finally:
                self._disconnect(connection)

    def add_user(self, device_user_id, name):
        uid = int(device_user_id)
        with self._lock:
            connection = self._create_connection()
            try:
                connection.connect()
                connection.set_user(
                    uid=uid,
                    name=name,
                    privilege=0,
                    password="",
                    group_id="",
                    user_id=str(device_user_id),
                    card=0,
                )
            finally:
                self._disconnect(connection)

    def test_connection(self):
        with self._lock:
            connection = self._create_connection()
            try:
                connection.connect()
                return {
                    "name": connection.get_device_name(),
                    "firmware": connection.get_firmware_version(),
                    "platform": connection.get_platform(),
                    "mac": connection.get_mac(),
                }
            finally:
                self._disconnect(connection)


class LiveCaptureService:
    def __init__(self, device, db_path, retry_seconds=10):
        self.device = device
        self.db_path = db_path
        self.retry_seconds = retry_seconds
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=self._run,
            name="zk-live-capture",
            daemon=True,
        )
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _run(self):
        while not self.stop_event.is_set():
            connection = None
            try:
                connection = self.device._create_connection()
                connection.connect()
                for record in connection.live_capture():
                    if self.stop_event.is_set():
                        break
                    if record is None:
                        continue
                    db.record_attendance(
                        self.db_path,
                        record.user_id,
                        record.timestamp,
                        device_uid=record.uid,
                        status=record.status,
                        punch=record.punch,
                    )
            except Exception as error:
                logger.warning("Live capture stopped: %s", error)
            finally:
                if connection:
                    try:
                        connection.disconnect()
                    except Exception:
                        pass
            self.stop_event.wait(self.retry_seconds)

