"""A sandbox admin service with an empty test database, for check_package.py.

    python -B sandbox_admin.py TREE     prints SANDBOX:<port>, stops when a line arrives on stdin
"""
import contextlib
import io
import os
import sys
from pathlib import Path

tree = Path(sys.argv[1]).resolve()
for key in list(os.environ):
    if key.startswith(("STYLEDASH_", "V4Y_", "RAZORPAY_", "CASHFREE_", "SMTP_", "FIREBASE_", "NTFY_")):
        del os.environ[key]
sys.path[:0] = [str(tree), str(tree / "scripts")]
from server.tests import test_admin as T  # noqa: E402

case = T.AdminHttpTests("setUp")
noise = io.StringIO()
with contextlib.redirect_stdout(noise), contextlib.redirect_stderr(noise):
    case.setUp()
try:
    address = case.base.removeprefix("http://")
    T.ADMIN_SERVER.ALLOWED_HOSTS.add(address)
    T.ADMIN_SERVER.ALLOWED_ORIGINS.add(case.base)
    print("SANDBOX:" + address.rsplit(":", 1)[1], flush=True)
    sys.stdin.readline()
finally:
    with contextlib.redirect_stdout(noise), contextlib.redirect_stderr(noise):
        case.tearDown()
