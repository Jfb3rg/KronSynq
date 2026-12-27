"""Inloggning: scrypt-lösenordshash, sessioner, CSRF och inloggningsbroms."""
import base64
import hashlib
import hmac
import secrets
import threading
import time

SESSION_IDLE = 12 * 3600
SESSION_MAX = 7 * 24 * 3600
MIN_PASSWORD = 10
_N, _R, _P = 2**14, 8, 1

_fail_lock = threading.Lock()
_failures = {}  # ip -> (antal, senaste)


def hash_password(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(pw, stored):
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                              dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def validate_new_password(pw, username=""):
    if not isinstance(pw, str) or len(pw) < MIN_PASSWORD:
        return f"Lösenordet måste ha minst {MIN_PASSWORD} tecken."
    if len(pw) > 256:
        return "Lösenordet är för långt."
    if username and pw.lower() == username.lower():
        return "Lösenordet får inte vara samma som användarnamnet."
    return None


def _th(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = int(time.time())
    conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?)", (_th(token), user_id, csrf, now, now))
    conn.execute("DELETE FROM sessions WHERE last_seen < ? OR created < ?", (now - SESSION_IDLE, now - SESSION_MAX))
    return token, csrf


def get_session(conn, token, *, touch=True):
    if not token or len(token) > 200:
        return None
    r = conn.execute("SELECT s.*, u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=?",
                     (_th(token),)).fetchone()
    if not r:
        return None
    now = int(time.time())
    if r["last_seen"] < now - SESSION_IDLE or r["created"] < now - SESSION_MAX:
        if touch:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (_th(token),))
        return None
    if touch and now - r["last_seen"] > 60:
        conn.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, _th(token)))
    return dict(r)


def delete_session(conn, token):
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (_th(token),))


def check_csrf(session, header_value):
    return bool(session and header_value and hmac.compare_digest(session["csrf"], header_value))


def login_delay(ip):
    """Sekunder kvar innan nytt försök tillåts (0 = ok)."""
    with _fail_lock:
        n, last = _failures.get(ip, (0, 0))
    if n < 5:
        return 0
    wait = min(300, 2 ** (n - 5) * 5)
    left = int(last + wait - time.time())
    return max(0, left)


def register_failure(ip):
    with _fail_lock:
        n, _ = _failures.get(ip, (0, 0))
        _failures[ip] = (n + 1, time.time())


def register_success(ip):
    with _fail_lock:
        _failures.pop(ip, None)


def reset_failures():
    with _fail_lock:
        _failures.clear()
