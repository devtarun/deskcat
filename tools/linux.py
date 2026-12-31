"""Builds dist/deskcat-linux in an old Ubuntu, with Docker: python tools/linux.py

The first time takes some minutes, as linux.Dockerfile builds Python there. After that Docker remembers it.
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "deskcat-build"

if __name__ == "__main__":
    (ROOT / "dist").mkdir(exist_ok=True)
    subprocess.run(["docker", "build", "--quiet", "--tag", IMAGE, "--file", str(ROOT / "tools" / "linux.Dockerfile"), str(ROOT / "tools")], check=True)
    # From a copy, so that nothing is left in this folder but what it is for, and without the network, which it doesn't need.
    subprocess.run(["docker", "run", "--rm", "--network", "none", "--volume", f"{ROOT}:/from:ro", "--volume", f"{ROOT / 'dist'}:/to", IMAGE, "sh", "-ec",
                    "mkdir /work && cd /work && cp -r /from/deskcat /from/tools /from/run.pyw . && /opt/python/bin/python3 tools/exe.py && cp dist/* /to/"], check=True)
