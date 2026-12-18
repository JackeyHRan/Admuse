"""生产子进程环境与计算线程预算。"""
from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Mapping


MAX_COMPUTE_THREADS = 8
_THREAD_VARIABLES = (
    'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'GOTO_NUM_THREADS', 'MKL_NUM_THREADS',
    'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'BLIS_NUM_THREADS', 'RAYON_NUM_THREADS',
)


def cpu_threads(limit: int = MAX_COMPUTE_THREADS) -> int:
    """计算并行度不超过八核预算及当前进程的实际 CPU 范围。"""
    try:
        available = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        available = os.cpu_count() or 1
    return max(1, min(limit, MAX_COMPUTE_THREADS, available))


def child_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """数值库默认串行、显式并行最多八线程；不修改父环境或辅助线程额度。"""
    env = dict(os.environ if base is None else base)
    budget = cpu_threads()
    for key in _THREAD_VARIABLES:
        try:
            threads = int(env.get(key, '1'))
        except (TypeError, ValueError):
            threads = 1
        env[key] = str(max(1, min(threads, budget)))
    env.update({'OMP_THREAD_LIMIT': str(budget), 'OMP_MAX_ACTIVE_LEVELS': '1',
                'OMP_WAIT_POLICY': 'PASSIVE', 'KMP_BLOCKTIME': '0',
                'NUMEXPR_MAX_THREADS': str(budget)})
    # OpenCV 导入可再次追加空项，必须在每次启动子进程时清理。
    value = env.get('LD_LIBRARY_PATH')
    if value is not None:
        paths = [part for part in value.split(':') if part]
        if paths:
            env['LD_LIBRARY_PATH'] = ':'.join(paths)
        else:
            env.pop('LD_LIBRARY_PATH', None)
    return env


def ffmpeg_args(args: list[str], *, threads: int | None = None) -> list[str]:
    """解码、滤镜与编码默认用本进程的计算线程预算（与图形层 worker 同一份预算）。

    成批并发调用（每路一个 ffmpeg）由调用方传 threads=1，并行度交给外层任务池：
    单个进程再各开满线程只会互相抢核。显式线程参数一律夹到预算内。
    """
    if not any(flag in args for flag in ('-i', '-filter_complex', '-lavfi')):
        return list(args)  # 版本、能力和帮助查询不创建媒体计算线程池。
    budget = cpu_threads() if threads is None else max(1, min(threads, cpu_threads()))
    value = str(budget)
    out = ['-filter_threads', value, '-filter_complex_threads', value, '-threads', value]
    i = 0
    while i < len(args):
        arg = str(args[i])
        out.append(arg)
        if arg == '-i' and i + 1 < len(args):
            out += [str(args[i + 1]), '-threads', value]
            i += 2
        elif (arg in ('-threads', '-filter_threads', '-filter_complex_threads')
              or arg.startswith('-threads:')) and i + 1 < len(args):
            try:
                threads = int(args[i + 1])
            except (TypeError, ValueError):
                # 非数字参数交由 FFmpeg 报错，不替调用方修正语法。
                out.append(str(args[i + 1]))
            else:
                out.append(str(max(1, min(threads, budget))))
            i += 2
        else:
            i += 1
    return out


def main() -> None:
    """Studio 的 FFmpeg 薄入口；排除包装目录后执行原生程序。"""
    wrapper = os.path.realpath(sys.argv[1])
    paths = (p for p in os.get_exec_path() if os.path.realpath(p) != wrapper)
    binary = shutil.which('ffmpeg', path=os.pathsep.join(paths))
    if not binary:
        raise SystemExit('FFmpeg 原生程序未安装，无法处理媒体。')
    os.execve(binary, [binary, *ffmpeg_args(sys.argv[2:])], child_env())


if __name__ == '__main__':
    main()
