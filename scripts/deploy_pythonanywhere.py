#!/usr/bin/env python3
"""Deploy to PythonAnywhere: git pull in an existing bash console, then reload the web app.

Required env: PA_API_TOKEN
Optional env: PA_USERNAME (jisifu), PA_DOMAIN (<user>.pythonanywhere.com),
              PA_PROJECT_DIR (/home/<user>/pythonanywhere), PA_HOST (www.pythonanywhere.com),
              PA_WAIT_SECONDS (60)

Needs at least one open bash console on the account (free accounts cannot run
scheduled/always-on tasks and have no SSH). Fails clearly if none exists.
"""
import os
import re
import sys
import time
import uuid

import requests

USER = os.environ.get("PA_USERNAME", "jisifu")
HOST = os.environ.get("PA_HOST", "www.pythonanywhere.com")
DOMAIN = os.environ.get("PA_DOMAIN", f"{USER}.pythonanywhere.com")
PROJECT_DIR = os.environ.get("PA_PROJECT_DIR", f"/home/{USER}/pythonanywhere")
WAIT = int(os.environ.get("PA_WAIT_SECONDS", "60"))
BASE = f"https://{HOST}/api/v0/user/{USER}"


def die(msg):
    print(f"deploy failed: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    token = os.environ.get("PA_API_TOKEN")
    if not token:
        die("PA_API_TOKEN is not set")
    s = requests.Session()
    s.headers["Authorization"] = f"Token {token}"

    r = s.get(f"{BASE}/consoles/", timeout=30)
    if r.status_code != 200:
        die(f"listing consoles returned HTTP {r.status_code}")
    bash = [c for c in r.json() if c.get("executable") == "bash"]
    if not bash:
        die("no open bash console; open one at https://www.pythonanywhere.com/consoles/ and retry")
    console_id = bash[0]["id"]

    nonce = uuid.uuid4().hex[:8]
    cmd = f"git -C {PROJECT_DIR} pull --ff-only; echo DEPLOY_{nonce}_EXIT_$?\n"
    r = s.post(f"{BASE}/consoles/{console_id}/send_input/", data={"input": cmd}, timeout=30)
    if r.status_code != 200:
        die(f"send_input returned HTTP {r.status_code}")

    pattern = re.compile(rf"DEPLOY_{nonce}_EXIT_(\d+)")
    deadline = time.time() + WAIT
    output, match = "", None
    while time.time() < deadline:
        time.sleep(3)
        r = s.get(f"{BASE}/consoles/{console_id}/get_latest_output/", timeout=30)
        if r.status_code == 200:
            output = r.json().get("output", "")
            match = pattern.search(output)
            if match:
                break
    print(output[-2000:])
    if not match:
        die(f"git pull did not finish within {WAIT}s")
    if match.group(1) != "0":
        die(f"git pull exited with {match.group(1)}")

    r = s.post(f"{BASE}/webapps/{DOMAIN}/reload/", timeout=30)
    if r.status_code != 200:
        die(f"reload returned HTTP {r.status_code}")
    print(f"deployed and reloaded {DOMAIN}")


if __name__ == "__main__":
    main()
