"""服务自由调度，计算库使用统一线程预算；任务进程独立绑核。"""
from __future__ import annotations

import os
import sys

from videokit.process import child_env


def main(args: list[str] | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    if not args:
        raise SystemExit('缺少服务启动命令')
    if hasattr(os, 'sched_setaffinity'):
        count = os.cpu_count()
        if not count:
            raise RuntimeError('无法读取 CPU 数量，不能清除服务继承的绑核范围')
        # 内核自动取在线 CPU 与 cpuset 的交集，不按当前继承的 affinity 缩窄。
        os.sched_setaffinity(0, range(count))
    os.execve(sys.executable, [sys.executable, *args], child_env())


if __name__ == '__main__':
    main()
