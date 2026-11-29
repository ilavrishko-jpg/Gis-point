#!/usr/bin/env python3
"""Простий пульт для Samsung Smart TV (Tizen, 2016+) через Wi-Fi.

Запуск:   python3 remote.py            (телевізор знайдеться сам)
          python3 remote.py --ip 192.168.1.50
Потім відкрий у браузері адресу, яку надрукує програма (можна з телефона).
Потрібен лише Python 3.8+, жодних додаткових бібліотек.
"""
import argparse
import base64
import ipaddress
import json
import os
import re
import select
import socket
import ssl
import struct
import sys
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".samsung_tv_remote.json")
APP_NAME = "Pult"
ALLOWED_KEY = re.compile(r"^KEY_[A-Z0-9_]{1,30}$")


# ---------------------------------------------------------------- налаштування
def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# ------------------------------------------------------------ пошук телевізора
_TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
_TLS.check_hostname = False  # у телевізора самопідписаний сертифікат
_TLS.verify_mode = ssl.CERT_NONE
_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=_TLS))


def tv_info(ip, timeout=2.0):
    """Повертає опис телевізора (назва, MAC) або None, якщо за адресою не Samsung TV."""
    for url in (f"http://{ip}:8001/api/v2/", f"https://{ip}:8002/api/v2/"):
        try:
            with _OPENER.open(url, timeout=timeout) as r:
                return json.load(r).get("device", {})
        except (OSError, ValueError):
            pass
    return None


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.255.255", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def local_ips():
    """Усі локальні IPv4-адреси комп'ютера (Wi-Fi, кабель; VPN теж потрапляє)."""
    ips = [lan_ip()]
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    for cmd in (["ifconfig"], ["ip", "-4", "addr"], ["ipconfig"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        ips += re.findall(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])", out)
    good = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        last = int(ip.rsplit(".", 1)[1])
        if (a.is_private and not a.is_loopback and not a.is_link_local
                and last not in (0, 255) and ip not in good):
            good.append(ip)
    # домашні мережі 192.168.x.x перевіряємо першими
    return sorted(good, key=lambda ip: not ip.startswith("192.168."))


def ssdp_search(timeout=2.0, st="urn:samsung.com:device:RemoteControlReceiver:1",
                replies=None):
    """IP-адреси пристроїв, що відгукнулися на SSDP-запит (типово — лише Samsung)."""
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        f"ST: {st}\r\n\r\n"
    ).encode()
    socks = []
    for me in local_ips() or [""]:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind((me, 0))  # шукаємо через кожен мережевий інтерфейс
            for _ in range(2):
                sock.sendto(msg, ("239.255.255.250", 1900))
            socks.append(sock)
        except OSError:
            pass
    ips = []
    deadline = time.time() + timeout
    while socks and time.time() < deadline:
        ready = select.select(socks, [], [], max(0, deadline - time.time()))[0]
        for sock in ready:
            try:
                data, addr = sock.recvfrom(4096)
            except OSError:
                continue
            if replies is not None:
                replies.setdefault(addr[0], []).append(data.decode("utf-8", "replace"))
            if addr[0] not in ips:
                ips.append(addr[0])
    for sock in socks:
        sock.close()
    return ips


def probe(ips, timeout):
    """Перевіряє адреси паралельно, повертає знайдені телевізори."""
    def check(ip):
        info = tv_info(ip, timeout)
        return None if info is None else {"ip": ip, "name": info.get("name", "Samsung TV")}
    if not ips:
        return []
    with ThreadPoolExecutor(max_workers=64) as pool:
        return [tv for tv in pool.map(check, ips) if tv]


def scan_subnet(prefix, skip=None):
    """Перебирає всі адреси prefix.1–254 (коли SSDP у мережі не працює)."""
    ips = [f"{prefix}.{i}" for i in range(1, 255)]
    return probe([ip for ip in ips if ip != skip], timeout=0.7)


def discover():
    """Шукає телевізори Samsung у локальній мережі."""
    found = probe(ssdp_search(), timeout=2.0)
    done = set()
    for me in local_ips():
        prefix = me.rsplit(".", 1)[0]
        if found:
            break
        if prefix not in done:
            done.add(prefix)
            found = scan_subnet(prefix, skip=me)
    return found


def port_open(ip, port, timeout=0.5):
    try:
        socket.create_connection((ip, port), timeout=timeout).close()
        return True
    except OSError as e:
        return e


def ping(ip):
    if sys.platform == "darwin":
        cmd = ["ping", "-c", "1", "-t", "1", ip]
    elif sys.platform.startswith("win"):
        cmd = ["ping", "-n", "1", "-w", "800", ip]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=4).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def arp_table():
    """IP → (MAC, ім'я) з таблиці сусідів операційної системи."""
    table = {}
    try:
        out = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return table
    for line in out.splitlines():
        ip = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
        mac = re.search(r"((?:[0-9a-fA-F]{1,2}[:-]){5}[0-9a-fA-F]{1,2})", line)
        if ip and mac and mac.group(1).lower().replace("-", ":") != "ff:ff:ff:ff:ff:ff":
            name = line.split()[0] if line.strip() and line.split()[0] not in ("?", ip.group(1)) else ""
            table[ip.group(1)] = (mac.group(1).lower(), name.strip("()"))
    return table


def upnp_names():
    """IP → опис пристрою (назва, виробник, модель), який він сам повідомляє в мережі."""
    replies = {}
    ssdp_search(timeout=3.0, st="ssdp:all", replies=replies)
    names = {}
    for ip, msgs in replies.items():
        urls = []
        for m in msgs:
            loc = re.search(r"(?im)^location:\s*(\S+)", m)
            if loc and loc.group(1) not in urls:
                urls.append(loc.group(1))
        for url in urls[:4]:
            try:
                with _OPENER.open(url, timeout=2) as r:
                    xml = r.read(200000).decode("utf-8", "replace")
            except (OSError, ValueError):
                continue
            parts = [re.search(rf"<{t}>([^<]*)</{t}>", xml) for t in
                     ("friendlyName", "manufacturer", "modelName")]
            text = ", ".join(x.group(1).strip() for x in parts if x and x.group(1).strip())
            if text:
                names[ip] = text
                break
        names.setdefault(ip, "відповідає на пошук, але без назви")
    return names


def list_devices():
    """Друкує всі пристрої, які видно в мережі, і позначає схожі на телевізор."""
    ips = local_ips()
    print("Адреси цього комп'ютера:", ", ".join(ips) or "не знайдено (немає мережі?)")
    hosts = []
    for me in ips:
        prefix = me.rsplit(".", 1)[0]
        hosts += [h for h in (f"{prefix}.{i}" for i in range(1, 255))
                  if h not in hosts and h != me]
    print(f"Опитую {len(hosts)} адрес, це займе до пів хвилини…")
    with ThreadPoolExecutor(max_workers=64) as pool:
        alive = {h for h, ok in zip(hosts, pool.map(ping, hosts)) if ok}
    arp = arp_table()
    names = upnp_names()
    seen = sorted((alive | set(names) | {h for h in arp if h in hosts}),
                  key=lambda ip: tuple(int(x) for x in ip.split(".")))
    tv_ports = (8001, 8002, 55000, 7676, 9197)
    print(f"\nЗнайдено пристроїв: {len(seen)}")
    likely = []
    for ip in seen:
        mac, host = arp.get(ip, ("", ""))
        with ThreadPoolExecutor(max_workers=8) as pool:
            opened = [p for p, r in zip(tv_ports, pool.map(
                lambda p: port_open(ip, p), tv_ports)) if r is True]
        info = tv_info(ip, 1.5) if (8001 in opened or 8002 in opened) else None
        desc = names.get(ip, "")
        if info is not None:
            desc = f"Samsung TV «{info.get('name', '?')}», модель {info.get('modelName', '?')}"
        label = "; ".join(x for x in (desc, host, mac and f"MAC {mac}") if x) or "без назви"
        is_tv = info is not None or bool(opened) or bool(
            re.search(r"samsung|\btv\b|tizen", desc + " " + host, re.I))
        if is_tv:
            likely.append(ip)
        ports = f" [порти ТВ: {', '.join(map(str, opened))}]" if opened else ""
        print(f"  {ip:<16}{label}{ports}" + ("   <-- схоже на телевізор" if is_tv else ""))
    print()
    if likely:
        print("Схоже на телевізор:", ", ".join(likely))
        print(f"Запуск пульта:  python3 remote.py --ip {likely[0]}")
    elif len(seen) <= 1:
        print("Комп'ютер майже нікого не бачить у мережі. Причина — заборона доступу до\n"
              "локальної мережі для Термінала в macOS, гостьовий Wi-Fi або ізоляція\n"
              "пристроїв на роутері.")
    else:
        print("Жоден пристрій не схожий на Samsung TV: телевізор не в цій мережі, вимкнений\n"
              "або не дозволяє керування з мережі.")


def diagnose():
    """Друкує, що саме бачить програма в мережі (запуск: remote.py --check)."""
    ips = local_ips()
    print("Адреси цього комп'ютера:", ", ".join(ips) or "не знайдено (немає мережі?)")
    replies = ssdp_search()
    print("Відповіли на пошук (SSDP):", ", ".join(replies) or "ніхто")
    errors = {}
    for me in ips:
        prefix = me.rsplit(".", 1)[0]
        hosts = [f"{prefix}.{i}" for i in range(1, 255) if f"{prefix}.{i}" != me]
        with ThreadPoolExecutor(max_workers=64) as pool:
            r1 = list(pool.map(lambda h: port_open(h, 8001), hosts))
            r2 = list(pool.map(lambda h: port_open(h, 8002), hosts))
        cand = [h for h, a, b in zip(hosts, r1, r2) if a is True or b is True]
        for e in r1:
            if e is not True:
                errors[type(e).__name__ + ": " + str(e)] = errors.get(
                    type(e).__name__ + ": " + str(e), 0) + 1
        print(f"Мережа {prefix}.x — пристрої з відкритим портом ТВ (8001/8002):",
              ", ".join(cand) or "немає")
        for h in cand:
            info = tv_info(h)
            print(f"  {h}: " + (f"Samsung TV «{info.get('name', '?')}», "
                                f"модель {info.get('modelName', '?')}"
                                if info is not None else "не відповідає як Samsung TV"))
    top = sorted(errors.items(), key=lambda kv: -kv[1])[:3]
    print("Найчастіші помилки з'єднання:", "; ".join(f"{k} ×{v}" for k, v in top) or "немає")
    tvs = discover()
    print("Підсумок:", ", ".join(f"{t['name']} ({t['ip']})" for t in tvs) or "телевізор НЕ знайдено")


def wake_on_lan(mac):
    raw = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", mac))
    if len(raw) != 6:
        return
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    for _ in range(3):
        s.sendto(b"\xff" * 6 + raw * 16, ("255.255.255.255", 9))
    s.close()


# ------------------------------------------------- мінімальний WebSocket-клієнт
class WebSocket:
    def __init__(self, host, port, path, tls, timeout=5):
        sock = socket.create_connection((host, port), timeout=timeout)
        if tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False  # у телевізора самопідписаний сертифікат
            ctx.verify_mode = ssl.CERT_NONE
            sock = ctx.wrap_socket(sock)
        self.sock = sock
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall(
            (
                f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(1)
            if not chunk:
                raise ConnectionError("телевізор закрив з'єднання")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("телевізор відхилив з'єднання")

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("з'єднання розірвано")
            buf += chunk
        return buf

    def _send_frame(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + body)

    def send(self, text):
        self._send_frame(0x1, text.encode())

    def _read_frame(self):
        """Читає один кадр; на ping відповідає сам. Повертає текст або None."""
        b1, b2 = self._read(2)
        n = b2 & 0x7F
        if n == 126:
            (n,) = struct.unpack("!H", self._read(2))
        elif n == 127:
            (n,) = struct.unpack("!Q", self._read(8))
        payload = self._read(n)
        opcode = b1 & 0x0F
        if opcode == 0x8:
            raise ConnectionError("телевізор закрив з'єднання")
        if opcode == 0x9:
            self._send_frame(0xA, payload)
        if opcode == 0x1:
            return payload.decode("utf-8", "replace")
        return None

    def recv(self, timeout):
        """Повертає наступне текстове повідомлення."""
        self.sock.settimeout(timeout)
        while True:
            text = self._read_frame()
            if text is not None:
                return text

    def drain(self):
        """Обробляє все, що телевізор надіслав у паузі (ping, close)."""
        self.sock.settimeout(2)
        while (getattr(self.sock, "pending", lambda: 0)() or
               select.select([self.sock], [], [], 0)[0]):
            self._read_frame()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------ телевізор
class SamsungTV:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ws = None
        self.lock = threading.Lock()
        self.last_search = 0.0

    @property
    def ip(self):
        return self.cfg.get("ip")

    def set_ip(self, ip, name=None):
        with self.lock:
            self._set_ip(ip, name)

    def _set_ip(self, ip, name=None):
        self._drop()
        if ip != self.cfg.get("ip"):
            for k in ("token", "mac", "name"):
                self.cfg.pop(k, None)
        self.cfg["ip"] = ip
        if name:
            self.cfg["name"] = name
        save_config(self.cfg)

    def _connect_auto(self):
        """Під'єднується до збереженого ТВ; якщо його немає — шукає в мережі."""
        err = None
        if self.ip:
            try:
                return self._connect()
            except PermissionError:
                raise
            except OSError as e:
                err = e
        if time.time() - self.last_search > 20:
            tvs = discover()
            self.last_search = time.time()
            if tvs and tvs[0]["ip"] != self.ip:
                self._set_ip(tvs[0]["ip"], tvs[0]["name"])
                return self._connect()
            if not tvs and not self.ip:
                err = None
        raise err or ConnectionError(
            "Телевізор у мережі не знайдено. Перевір, що він увімкнений "
            "і в тому самому Wi-Fi."
        )

    def connect(self):
        """Гарантує з'єднання; повертає опис під'єднаного телевізора."""
        with self.lock:
            if self.ws is not None:
                try:
                    self.ws.drain()
                except OSError:
                    self._drop()
            if self.ws is None:
                self._connect_auto()
            return {"ip": self.ip, "name": self.cfg.get("name", "Samsung TV")}

    def _drop(self):
        if self.ws:
            self.ws.close()
            self.ws = None

    def _connect(self):
        if not self.ip:
            raise ConnectionError("Не вказано IP телевізора")
        name = base64.b64encode(APP_NAME.encode()).decode()
        last = None
        # 8002 (wss) — моделі з 2018 року, 8001 (ws) — старіші
        for port, tls in ((8002, True), (8001, False)):
            path = f"/api/v2/channels/samsung.remote.control?name={quote(name)}"
            if tls and self.cfg.get("token"):
                path += f"&token={quote(str(self.cfg['token']))}"
            try:
                ws = WebSocket(self.ip, port, path, tls, timeout=3)
                # До 30 с чекаємо, поки на екрані ТВ натиснуть «Дозволити»
                while True:
                    msg = json.loads(ws.recv(30))
                    event = msg.get("event")
                    if event == "ms.channel.connect":
                        break
                    if event in ("ms.channel.unauthorized", "ms.channel.timeOut"):
                        ws.close()
                        self.cfg.pop("token", None)
                        raise PermissionError(
                            "Телевізор не дав дозвіл. Натисни «Дозволити» на екрані ТВ "
                            "і спробуй ще раз."
                        )
                token = (msg.get("data") or {}).get("token")
                if token:
                    self.cfg["token"] = token
                self._remember_mac()
                save_config(self.cfg)
                self.ws = ws
                return
            except PermissionError:
                raise
            except (OSError, ValueError) as e:
                last = e
        raise ConnectionError(f"Не вдалося під'єднатися до {self.ip}: {last}")

    def _remember_mac(self):
        if not (self.cfg.get("mac") and self.cfg.get("name")):
            info = tv_info(self.ip) or {}
            if info.get("wifiMac"):
                self.cfg["mac"] = info["wifiMac"]
            if info.get("name"):
                self.cfg["name"] = info["name"]

    def send_key(self, key):
        payload = json.dumps({
            "method": "ms.remote.control",
            "params": {
                "Cmd": "Click",
                "DataOfCmd": key,
                "Option": "false",
                "TypeOfRemote": "SendRemoteKey",
            },
        })
        with self.lock:
            # повторюємо лише коли обірвалося старе з'єднання
            attempts = 2 if self.ws is not None else 1
            for attempt in range(1, attempts + 1):
                try:
                    if self.ws is None:
                        self._connect_auto()
                    self.ws.drain()
                    self.ws.send(payload)
                    return
                except PermissionError:
                    self._drop()
                    raise
                except OSError:
                    self._drop()
                    if attempt == attempts:
                        # Телевізор вимкнений: пробуємо розбудити через Wake-on-LAN
                        if key == "KEY_POWER" and self.cfg.get("mac"):
                            wake_on_lan(self.cfg["mac"])
                            return
                        raise


# ------------------------------------------------------------------ вебсторінка
PAGE = r"""<!doctype html>
<html lang="uk"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>Пульт Samsung TV</title>
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:#111418;color:#e8eaed;font:16px system-ui,sans-serif;
 display:flex;justify-content:center}
main{width:100%;max-width:360px;padding:16px}
h1{font-size:17px;margin:4px 0 12px;text-align:center;font-weight:600}
.row{display:grid;gap:10px;margin-bottom:10px}
.c3{grid-template-columns:repeat(3,1fr)}.c4{grid-template-columns:repeat(4,1fr)}
button{background:#262b33;color:inherit;border:0;border-radius:14px;height:56px;
 font-size:17px;cursor:pointer;touch-action:manipulation;user-select:none}
button:active{background:#3d4654;transform:scale(.96)}
.power{background:#b3261e}.ok{background:#1a5fb4;font-weight:700}
.sm{font-size:14px}.gap{height:10px}
#bar{display:flex;gap:8px;margin-bottom:12px}
#ip{flex:1;min-width:0;background:#1b1f25;border:1px solid #333a44;color:inherit;
 border-radius:10px;padding:0 10px;height:40px;font-size:15px}
#bar button{height:40px;padding:0 12px;font-size:14px;border-radius:10px}
#status{min-height:40px;text-align:center;font-size:14px;color:#9aa4b2;margin-top:6px}
#status.err{color:#ff8a80}
</style></head><body><main>
<h1>Пульт Samsung TV</h1>
<div id="bar">
 <input id="ip" placeholder="IP телевізора" inputmode="decimal" value="__IP__">
 <button onclick="saveIp()">OK</button>
 <button onclick="find()">Знайти</button>
</div>
<div class="row c3">
 <button class="power" data-k="KEY_POWER">⏻</button>
 <button class="sm" data-k="KEY_SOURCE">Джерело</button>
 <button data-k="KEY_MUTE">🔇</button>
</div>
<div class="row c3">
 <button data-k="KEY_VOLUP">Гучн +</button>
 <button data-k="KEY_UP">▲</button>
 <button data-k="KEY_CHUP">Канал +</button>
</div>
<div class="row c3">
 <button data-k="KEY_LEFT">◀</button>
 <button class="ok" data-k="KEY_ENTER">OK</button>
 <button data-k="KEY_RIGHT">▶</button>
</div>
<div class="row c3">
 <button data-k="KEY_VOLDOWN">Гучн −</button>
 <button data-k="KEY_DOWN">▼</button>
 <button data-k="KEY_CHDOWN">Канал −</button>
</div>
<div class="row c3">
 <button class="sm" data-k="KEY_RETURN">↩ Назад</button>
 <button class="sm" data-k="KEY_HOME">⌂ Дім</button>
 <button class="sm" data-k="KEY_MENU">Меню</button>
</div>
<div class="row c4">
 <button data-k="KEY_REWIND">⏪</button>
 <button data-k="KEY_PLAY">▶</button>
 <button data-k="KEY_PAUSE">⏸</button>
 <button data-k="KEY_FF">⏩</button>
</div>
<div class="gap"></div>
<div class="row c3" id="nums"></div>
<div id="status"></div>
</main><script>
const st=document.getElementById('status');
function show(t,err){st.textContent=t;st.className=err?'err':''}
const nums=document.getElementById('nums');
for(const n of [1,2,3,4,5,6,7,8,9,0]){
 const b=document.createElement('button');b.textContent=n;b.dataset.k='KEY_'+n;
 if(n===0)b.style.gridColumn='2';nums.appendChild(b)}
async function api(url){
 const r=await fetch(url,{method:'POST'});const j=await r.json();
 if(!r.ok)throw new Error(j.error||'Помилка');return j}
let busy=false;
async function press(k){
 if(navigator.vibrate)navigator.vibrate(15);
 if(busy)return;busy=true;
 const t=setTimeout(()=>show('З\'єднання… якщо на ТВ з\'явився запит — натисни «Дозволити»'),700);
 try{await api('/key?k='+k);show('')}catch(e){show(e.message,true)}
 finally{clearTimeout(t);busy=false}}
document.addEventListener('click',e=>{const k=e.target.dataset&&e.target.dataset.k;if(k)press(k)});
async function link(){
 show('Шукаю телевізор і під\'єднуюся… якщо на ТВ з\'явився запит — натисни «Дозволити»');
 try{const j=await api('/connect');document.getElementById('ip').value=j.ip;
 show('Під\'єднано: '+j.name+' ('+j.ip+')')}catch(e){show(e.message,true)}}
async function saveIp(){
 try{await api('/ip?ip='+encodeURIComponent(document.getElementById('ip').value.trim()));
 await link()}catch(e){show(e.message,true)}}
async function find(){
 show('Шукаю телевізор…');
 try{const j=await api('/discover');
 if(!j.tvs.length){show('Телевізор не знайдено. Перевір, що він увімкнений і в тій самій мережі, або введи IP вручну.',true);return}
 document.getElementById('ip').value=j.tvs[0].ip;await saveIp()}catch(e){show(e.message,true)}}
link();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    tv = None

    def log_message(self, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urlparse(self.path).path != "/":
            self.send_error(404)
            return
        body = PAGE.replace("__IP__", self.tv.ip or "").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        try:
            if url.path == "/key":
                key = q.get("k", [""])[0]
                if not ALLOWED_KEY.match(key):
                    return self._json(400, {"error": "Невідома кнопка"})
                self.tv.send_key(key)
                return self._json(200, {"ok": True})
            if url.path == "/ip":
                ip = q.get("ip", [""])[0]
                try:
                    socket.inet_aton(ip)
                    assert ip.count(".") == 3
                except (OSError, AssertionError):
                    return self._json(400, {"error": "Невірний IP, приклад: 192.168.1.50"})
                self.tv.set_ip(ip)
                return self._json(200, {"ok": True})
            if url.path == "/connect":
                return self._json(200, self.tv.connect())
            if url.path == "/discover":
                return self._json(200, {"tvs": discover()})
            self._json(404, {"error": "Не знайдено"})
        except (PermissionError, ConnectionError) as e:
            self._json(502, {"error": str(e)})
        except OSError as e:
            self._json(502, {"error": f"Немає зв'язку з телевізором: {e}"})


def main():
    ap = argparse.ArgumentParser(description="Пульт для Samsung Smart TV через Wi-Fi")
    ap.add_argument("--ip", help="IP-адреса телевізора (якщо не вказати — пошук у мережі)")
    ap.add_argument("--port", type=int, default=8080, help="порт вебсторінки пульта")
    ap.add_argument("--check", action="store_true",
                    help="лише перевірити мережу й показати, що знайдено")
    ap.add_argument("--devices", action="store_true",
                    help="показати всі пристрої в мережі та знайти серед них телевізор")
    args = ap.parse_args()
    if args.devices:
        list_devices()
        return
    if args.check:
        diagnose()
        return

    cfg = load_config()
    tv = SamsungTV(cfg)
    if args.ip:
        tv.set_ip(args.ip)

    def auto_connect():
        print("Шукаю телевізор Samsung і під'єднуюся…")
        try:
            info = tv.connect()
            print(f"Під'єднано: {info['name']} ({info['ip']})")
        except OSError as e:
            print(f"Поки не під'єднано: {e}")

    threading.Thread(target=auto_connect, daemon=True).start()

    Handler.tv = tv
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"\nПульт готовий. Відкрий у браузері:\n"
          f"  на цьому комп'ютері:  http://localhost:{args.port}\n"
          f"  з телефона (той самий Wi-Fi):  http://{lan_ip()}:{args.port}\n"
          f"Зупинити: Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nБувай!")


if __name__ == "__main__":
    main()
