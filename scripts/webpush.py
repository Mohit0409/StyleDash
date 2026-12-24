"""Sends the "there is a new offer" wake-up to customers' browsers (admin service only).

The push carries NO text.  The customer's browser wakes our service worker, which asks this site for the current offer
and shows it.  So no offer text passes through Google, Mozilla, Apple or Microsoft, and no message encryption is needed;
all we do is prove who we are with a VAPID signature (RFC 8292).

The signing key is created once by this service and kept in the data root.  Only its public half is given to browsers.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

try:
    from announcements import OfferError, OfferStore, clean_endpoint
except ModuleNotFoundError:  # Repository test import path.
    from scripts.announcements import OfferError, OfferStore, clean_endpoint

KEY_FILE_NAME = "offer-push-vapid.pem"
VAPID_SUBJECT = "https://vibe4you.in"
PUSH_TTL_SECONDS = 24 * 3600
REQUEST_TIMEOUT_SECONDS = 10
BATCH_SIZE = 200
WORKERS = 8
GIVE_UP_AFTER_REJECTIONS = 20  # a signature the services refuse is not retried hundreds of times
START_DELAY_SECONDS = 4  # longer than the 2 second cache of the public offer, so the phone fetches the NEW offer

Transport = Callable[[str, dict[str, str]], int]


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class VapidKey:
    def __init__(self, private: ec.EllipticCurvePrivateKey) -> None:
        self.private = private
        point = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.public_b64 = b64url(point)


def load_or_create_key(root: Path | str) -> VapidKey:
    path = Path(root) / KEY_FILE_NAME
    if not path.exists():
        private = ec.generate_private_key(ec.SECP256R1())
        pem = private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        temporary = path.with_name(f"{KEY_FILE_NAME}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(pem)
            try:
                os.link(temporary, path)  # never replaces a key another start already made
            except FileExistsError:
                pass
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
    private = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(private, ec.EllipticCurvePrivateKey) or not isinstance(private.curve, ec.SECP256R1):
        raise ValueError("The offer push key is not a P-256 key.")
    return VapidKey(private)


def vapid_authorization(endpoint: str, key: VapidKey, now: int | None = None) -> str:
    parts = urlsplit(endpoint)
    audience = f"{parts.scheme}://{parts.netloc}"
    stamp = int(time.time()) if now is None else now
    header = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64url(json.dumps({"aud": audience, "exp": stamp + 12 * 3600, "sub": VAPID_SUBJECT}, separators=(",", ":")).encode())
    signing_input = f"{header}.{claims}".encode("ascii")
    r, s = decode_dss_signature(key.private.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={header}.{claims}.{signature}, k={key.public_b64}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a push service answering with a redirect is never followed
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def post_to_push_service(endpoint: str, headers: dict[str, str]) -> int:
    """HTTP status of an empty POST, or 0 when the service could not be reached."""
    request = urllib.request.Request(endpoint, data=b"", headers=headers, method="POST")
    try:
        with _OPENER.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)
    except Exception:  # noqa: BLE001 - any network/TLS problem is "not delivered", never a crash
        return 0


def deliver(endpoint: str, key: VapidKey, transport: Transport, topic: str = "v4y-offer", urgency: str = "normal") -> int:
    try:
        address = clean_endpoint(endpoint)
    except OfferError:
        return 410  # a stored address that no longer passes our checks is dropped, never called
    headers = {
        "Authorization": vapid_authorization(address, key),
        "TTL": str(PUSH_TTL_SECONDS),
        "Urgency": urgency,
        "Topic": topic,  # the push service keeps one waiting message per topic: a quote must not replace an offer
        "Content-Length": "0",
    }
    return transport(address, headers)


def send_offer_push(
    store: OfferStore, key: VapidKey, offer_id: str, transport: Transport | None = None, workers: int = WORKERS
) -> tuple[int, int, int]:
    """Try every stored address once.  Returns (delivered, expired and removed, failed)."""
    send = transport or post_to_push_service
    sent = gone = failed = 0
    # Start at a random place in the list and wrap round, so nobody can arrange for their own addresses to be tried
    # first and trip the give-up rule below for everyone else.
    start = secrets.token_hex(32)
    after = start
    wrapped = False
    rejected = 0
    stop = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while not stop:
            batch = store.subscription_batch(after, BATCH_SIZE)
            if wrapped:
                batch = [item for item in batch if item[0] <= start]
            if not batch:
                if wrapped:
                    break
                wrapped, after = True, ""
                continue
            after = batch[-1][0]
            for (digest, _endpoint), status in zip(batch, pool.map(lambda item: deliver(item[1], key, send), batch)):
                if 200 <= status < 300:
                    sent += 1
                    rejected = 0
                    store.note_delivery(digest, True)
                elif status in (404, 410):
                    gone += 1
                    store.drop_subscription(digest)
                else:
                    failed += 1
                    store.note_delivery(digest, False)
                    rejected = rejected + 1 if status in (400, 401, 403) else 0
                    if rejected >= GIVE_UP_AFTER_REJECTIONS and sent == 0:
                        stop = True
    return sent, gone, failed


def run_push_job(
    store: OfferStore, key: VapidKey, offer_id: str, transport: Transport | None = None, delay: float = 0.0
) -> None:
    try:
        if delay > 0:
            time.sleep(delay)
        sent, gone, failed = send_offer_push(store, key, offer_id, transport)
        # nothing delivered and only failures: say so, rather than a "done" that looks like a send
        store.finish_push(offer_id, sent, gone, failed, "done" if sent or gone or not failed else "failed")
    except Exception:  # noqa: BLE001 - the job row must never stay "sending" forever
        store.finish_push(offer_id, 0, 0, 0, "failed")


def send_quote_push(
    store: OfferStore, key: VapidKey, devices: list[tuple[str, str]], transport: Transport | None = None
) -> None:
    send = transport or post_to_push_service
    for digest, endpoint in devices:
        status = deliver(endpoint, key, send, topic="v4y-quote", urgency="high")
        if 200 <= status < 300:
            store.note_account_delivery(digest, True)
        elif status in (404, 410):
            store.drop_account_device(digest)
        else:
            store.note_account_delivery(digest, False)


def start_quote_push(store: OfferStore, key: VapidKey, user_id: str, transport: Transport | None = None) -> int:
    """Wake the customer's own devices in the background.  Returns how many will be tried."""
    devices = store.flag_notice(user_id)
    if devices:
        threading.Thread(target=send_quote_push, args=(store, key, devices, transport), name="quote-push", daemon=True).start()
    return len(devices)


def start_push_job(
    store: OfferStore, key: VapidKey, offer_id: str, transport: Transport | None = None, delay: float = START_DELAY_SECONDS
) -> int:
    """Reserve the offer's one notification and send it in the background.  Returns the devices that will be tried."""
    target = store.claim_push(offer_id)
    thread = threading.Thread(target=run_push_job, args=(store, key, offer_id, transport, delay), name="offer-push", daemon=True)
    thread.start()
    return target
