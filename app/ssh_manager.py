"""All SSH connectivity and remote metric collection lives here.

Everything is best-effort: a full connection failure raises
SSHConnectionError, but the failure of an individual metric command (e.g.
smartctl not installed, or requiring sudo) is swallowed so the rest of the
snapshot still gets recorded.

Metric collection assumes a Linux/Unix target with a POSIX shell. Windows
targets would need a different (WinRM-based) collector -- not implemented.
"""
import io
import json
import re
import socket
import time

import paramiko

from app.crypto_utils import decrypt


class SSHConnectionError(Exception):
    pass


def _load_private_key(key_body: str, passphrase):
    key_classes = [paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey, paramiko.DSSKey]
    last_exc = None
    for cls in key_classes:
        try:
            return cls.from_private_key(io.StringIO(key_body), password=passphrase or None)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            continue
    raise SSHConnectionError(f"Could not parse private key: {last_exc}")


def get_client(server, connect_timeout=8):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    secret = decrypt(server.secret_encrypted) if server.secret_encrypted else None
    passphrase = decrypt(server.passphrase_encrypted) if server.passphrase_encrypted else None

    try:
        if server.auth_type == "key":
            if not secret:
                raise SSHConnectionError("No private key stored for this server")
            pkey = _load_private_key(secret, passphrase)
            client.connect(
                hostname=server.host,
                port=server.port,
                username=server.username,
                pkey=pkey,
                timeout=connect_timeout,
                banner_timeout=connect_timeout,
                auth_timeout=connect_timeout,
            )
        else:
            client.connect(
                hostname=server.host,
                port=server.port,
                username=server.username,
                password=secret,
                timeout=connect_timeout,
                banner_timeout=connect_timeout,
                auth_timeout=connect_timeout,
            )
    except paramiko.AuthenticationException as exc:
        raise SSHConnectionError("Authentication failed") from exc
    except (socket.timeout, socket.gaierror, TimeoutError) as exc:
        raise SSHConnectionError(f"Connection timed out / host unreachable: {exc}") from exc
    except SSHConnectionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SSHConnectionError(str(exc)) from exc

    return client


def run_command(client, command, timeout=15):
    stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
    exit_code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    return out, err, exit_code


def test_connection(server, connect_timeout=8):
    start = time.time()
    try:
        client = get_client(server, connect_timeout=connect_timeout)
        latency_ms = (time.time() - start) * 1000
        client.close()
        return True, "Connected successfully", round(latency_ms, 1)
    except SSHConnectionError as exc:
        return False, str(exc), None


# ---- metric parsing helpers ------------------------------------------------

def _parse_loadavg(text):
    parts = text.strip().split()
    if len(parts) >= 3:
        try:
            return float(parts[0]), float(parts[1]), float(parts[2])
        except ValueError:
            pass
    return None, None, None


def _parse_free(text):
    mem_total = mem_used = swap_total = swap_used = None
    for line in text.splitlines():
        low = line.lower()
        if low.startswith("mem:"):
            cols = line.split()
            if len(cols) >= 3:
                mem_total, mem_used = float(cols[1]), float(cols[2])
        elif low.startswith("swap:"):
            cols = line.split()
            if len(cols) >= 3:
                swap_total, swap_used = float(cols[1]), float(cols[2])
    return mem_total, mem_used, swap_total, swap_used


def _parse_df(text):
    mounts = []
    lines = [l for l in text.splitlines() if l.strip()]
    for line in lines[1:]:
        cols = line.split(None, 5)
        if len(cols) < 6:
            continue
        source, size, used, avail, pcent, target = cols
        try:
            pcent_val = float(pcent.strip("%"))
        except ValueError:
            pcent_val = None
        mounts.append({
            "source": source, "size": size, "used": used,
            "avail": avail, "percent": pcent_val, "target": target,
        })
    return mounts


def _collect_smart(safe_run):
    """Best-effort SMART disk health via smartctl. Returns None if the tool
    isn't installed or no disks could be enumerated."""
    has_smartctl = safe_run("command -v smartctl").strip()
    if not has_smartctl:
        return None

    devices_raw = safe_run("lsblk -dn -o NAME,TYPE 2>/dev/null | awk '$2==\"disk\"{print $1}'")
    devices = [d.strip() for d in devices_raw.splitlines() if d.strip()]
    if not devices:
        return None

    summary = []
    for dev in devices[:8]:
        health_raw = safe_run(f"sudo -n smartctl -H /dev/{dev} 2>&1")
        if not health_raw:
            summary.append({"device": dev, "health": "unavailable (needs smartctl + passwordless sudo)"})
            continue
        match = re.search(r"overall-health.*:\s*(\w+)", health_raw, re.IGNORECASE)
        if match:
            summary.append({"device": dev, "health": match.group(1)})
        else:
            last_line = health_raw.strip().splitlines()[-1] if health_raw.strip() else "unknown"
            summary.append({"device": dev, "health": last_line})
    return summary or None


def collect_metrics(server, ssh_command_timeout=15, connect_timeout=8):
    """Connect to a server over SSH and gather disk/memory/cpu/uptime info.

    Raises SSHConnectionError only if the SSH connection itself fails.
    Individual metric commands fail gracefully (missing tools, permissions).
    """
    start = time.time()
    client = get_client(server, connect_timeout=connect_timeout)
    latency_ms = round((time.time() - start) * 1000, 1)

    result = {"status": "success", "error_message": None, "latency_ms": latency_ms}

    def safe_run(cmd):
        try:
            out, err, code = run_command(client, cmd, timeout=ssh_command_timeout)
            return out if code == 0 else ""
        except Exception:  # noqa: BLE001
            return ""

    try:
        hostname = safe_run("hostname").strip()

        os_release = safe_run("cat /etc/os-release 2>/dev/null | grep PRETTY_NAME")
        os_info = os_release.split("=", 1)[-1].strip().strip('"') if os_release else None

        uptime_str = safe_run("uptime -p").strip() or None

        loadavg_raw = safe_run("cat /proc/loadavg")
        load1, load5, load15 = _parse_loadavg(loadavg_raw) if loadavg_raw else (None, None, None)

        nproc_raw = safe_run("nproc").strip()
        cpu_cores = int(nproc_raw) if nproc_raw.isdigit() else None
        cpu_percent = round((load1 / cpu_cores) * 100, 1) if load1 is not None and cpu_cores else None

        free_raw = safe_run("free -m")
        mem_total, mem_used, swap_total, swap_used = (
            _parse_free(free_raw) if free_raw else (None, None, None, None)
        )
        mem_percent = round((mem_used / mem_total) * 100, 1) if mem_total and mem_used is not None else None

        df_raw = safe_run("df -hP -x tmpfs -x devtmpfs -x squashfs")
        mounts = _parse_df(df_raw) if df_raw else []
        root_mount = next((m for m in mounts if m["target"] == "/"), None)
        disk_root_percent = (
            root_mount["percent"] if root_mount else (mounts[0]["percent"] if mounts else None)
        )

        smart_summary = _collect_smart(safe_run)

        result.update({
            "hostname": hostname or server.host,
            "os_info": os_info or None,
            "uptime_str": uptime_str,
            "load_1": load1, "load_5": load5, "load_15": load15,
            "cpu_cores": cpu_cores, "cpu_percent": cpu_percent,
            "mem_total_mb": mem_total, "mem_used_mb": mem_used, "mem_percent": mem_percent,
            "swap_total_mb": swap_total, "swap_used_mb": swap_used,
            "disk_json": json.dumps(mounts), "disk_root_percent": disk_root_percent,
            "smart_json": json.dumps(smart_summary) if smart_summary else None,
        })
    finally:
        client.close()

    return result
