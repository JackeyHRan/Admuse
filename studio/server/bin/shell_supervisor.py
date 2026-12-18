"""Keep native Bash process groups tied to the Studio process on Linux and macOS."""

import os
import select
import signal
import subprocess
import sys


def main() -> int:
    parent_fd = int(sys.argv[1])
    with subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL) as command:
        while (code := command.poll()) is None:
            if select.select([parent_fd], [], [], .1)[0] and not os.read(parent_fd, 1):
                os.killpg(os.getpgrp(), signal.SIGKILL)
        if code < 0:
            signum = -code
            if signum not in (signal.SIGKILL, signal.SIGSTOP):
                signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)
        return code


if __name__ == "__main__":
    sys.exit(main())
