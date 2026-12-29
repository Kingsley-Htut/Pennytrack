"""Ask the running website whether it is alive, from inside its container.

``python -m pennytrack_hosted.healthcheck`` ends with 0 if it answers and with
1 if it does not. Docker uses this on a developer's computer. The host online
asks the same address itself.
"""

import os
import sys
import urllib.request

from pennytrack_hosted.app import LIVE_PATH
from pennytrack_hosted.settings import read_port


def main() -> int:
    """Return 0 when the website answers."""
    url = f"http://127.0.0.1:{read_port(os.environ)}{LIVE_PATH}"
    try:
        with urllib.request.urlopen(url, timeout=4) as reply:
            return 0 if reply.status == 200 else 1
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
