# ZKTeco K70 Fingerprint Attendance System

A complete Flask/SQLite attendance application for a ZKTeco K70 fingerprint terminal.
The application receives fingerprint check-ins from the K70, stores attendance,
builds daily check-in/check-out reports, and exports CSV files.

## Requirements

- Windows or Linux computer on the same network as the K70
- Python 3.10 or newer
- K70 connected by Ethernet
- K70 device IP address (for example `192.168.1.201`)

## Install

```powershell
py -m pip install -r requirements.txt
```

## Configure and run

Set environment variables before starting:

```powershell
$env:DEVICE_IP="192.168.1.201"
$env:DEVICE_PORT="4370"
$env:DEVICE_PASSWORD="0"
py run.py
```

Open `http://localhost:5000`. For another computer, open
`http://SERVER-IP:5000`.

Open the **Devices** page to scan the local network, select a discovered
device, and connect it. User, sync, and live-capture actions remain disabled
until the device connection succeeds.

The scan page accepts a CIDR range. For the K70's previous
`192.168.1.201` address, scan `192.168.1.0/24`.

## Wireless device setup

The application communicates with the K70 over its IP address; it does not
require a USB cable between the PC and the device.

1. Connect the K70 to the same network and subnet as the PC, using Wi-Fi if
   the device supports it.
2. If the K70 has Ethernet only, connect it to a Wi-Fi-to-Ethernet bridge or
   wireless router that is on the same network as the PC.
3. Configure the K70's IP address and set `DEVICE_IP` to that address. For
   example, if the PC is `192.168.100.53`, configure the K70 as
   `192.168.100.X` with subnet mask `255.255.255.0`.
4. Start the application and open `http://localhost:5000`.
5. Click **Test Device**. It should report that the device is connected.

The PC and K70 must be able to reach each other on the network. A cable
between the PC and K70 is not required.

For a production Windows server:

```powershell
py -m attendance_system.server
```

## Enrollment workflow

1. Open **Users** in the application and add a numeric user ID and employee name.
2. On the K70, open **User Management**, select the user, and enroll the fingerprint.
3. The user scans the fingerprint for check-in or check-out.
4. The application receives the event live. If live capture is unavailable, click
   **Sync Now** to import all device logs.

Fingerprint templates are stored on the K70. The application cannot create a
fingerprint template from a browser; enrollment must happen on the device.

## Configuration

- `DEVICE_IP`: K70 IP address
- `DEVICE_PORT`: K70 TCP port, usually `4370`
- `DEVICE_PASSWORD`: device communication password, usually `0`
- `DEVICE_TIMEOUT`: connection timeout in seconds
- `DATABASE`: optional SQLite database path
- `LIVE_CAPTURE`: `true` or `false`

The SQLite database is stored in the Flask instance directory by default.

