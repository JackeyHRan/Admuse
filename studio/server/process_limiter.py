"""在执行用户代码前加入独立资源组。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main():
    directory = Path(sys.argv[1])
    fd = os.open(directory / 'cgroup.procs', os.O_WRONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'w') as stream:
        stream.write(str(os.getpid()))
    os.execvpe(sys.argv[2], sys.argv[2:], os.environ)


if __name__ == '__main__':
    main()
