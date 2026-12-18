"""图形层并发预算：worker 数与 ffmpeg 编码线程共用同一份计算线程预算。

沙箱内的 `sched_getaffinity()` 已被 taskset 绑到本会话的核（见 `videokit.cpuslot`），
所以 `videokit.process.cpu_threads()` 就是本进程实际能用的并行度；宿主核数不参与。
实测（3 核，WebGL 走 SwiftShader 的重页面，720×1280）开满核是拐点：

| workers | 吞吐 | cgroup 峰值 |
|---|---|---|
| 1 | 10.9 fps | 313 MB |
| 2 | 18.0 fps | 585 MB |
| **3** | **19.1 fps** | **838 MB** |
| 4 | 18.4 fps | 1109 MB |
| 6 | 12.6 fps | 1631 MB |
| 12 | 7.2 fps | 3135 MB |

故每 worker 按 1 核、约 320 MB 预算，worker 数就是预算本身（八核 8 个，三核 3 个），
不写死上限；只有内存不够时才降 worker。同时刻编码线程也是这个数：图形层产帧跟不上时
编码端要能吃满，反之合成管线会变成瓶颈（单线程编码把图形层拖到 1/4 吞吐）。
"""
from __future__ import annotations

from pathlib import Path

from ..process import cpu_threads

CPU_PER_WORKER = 1        # 每 worker 至少一个核才有收益（超过核数只会互相抢）
MEM_PER_WORKER_MB = 320   # 实测 WebGL 页约 265 MB/worker，留约 20% 波动余量
MEM_RESERVE_MB = 700      # 页面之外的开销：Python、ffmpeg 合成（含 x264）与系统余量

CGROUP_ROOT = Path('/sys/fs/cgroup')
_MEM_UNLIMITED = 'max'


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ''


def _cgroup_dirs() -> list[Path]:
    """cgroup 根在同一命名空间时就是 /sys/fs/cgroup；否则按 /proc/self/cgroup 拼出子路径。"""
    out = []
    try:
        for line in Path('/proc/self/cgroup').read_text().splitlines():
            _, _, rest = line.partition(':')
            hierarchy, _, path = rest.partition(':')
            if hierarchy.startswith('name='):      # cgroup v1 具名层级
                continue
            if path:
                out.append(CGROUP_ROOT / path.lstrip('/'))
    except OSError:
        pass
    out.append(CGROUP_ROOT)
    return [d for d in dict.fromkeys(out) if d.is_dir()]


def memory_limit_mb() -> float | None:
    """内存配额（MB）；无限制返回 None。读 cgroup v2 memory.max，回退 v1 limit_in_bytes。"""
    for name in ('memory.max', 'memory/memory.limit_in_bytes'):
        for d in _cgroup_dirs():
            raw = _read(d / name)
            if not raw or raw == _MEM_UNLIMITED:
                continue
            try:
                value = int(raw)
            except ValueError:
                continue
            if value > 0:
                return value / (1024 * 1024)
    return None


def memory_budget_mb() -> float | None:
    return memory_limit_mb()


def default_workers() -> int:
    """自动并发 = 本进程计算线程预算（与编码线程同数），内存不够再降。"""
    limit = max(1, cpu_threads() // CPU_PER_WORKER)
    mem = memory_budget_mb()
    if mem is not None:
        room = max(0.0, mem - MEM_RESERVE_MB)
        # 至少留一个 worker：内存再紧也得能出片，慢比不出片好
        limit = min(limit, max(1, int(room // MEM_PER_WORKER_MB)))
    return max(1, limit)


def resolve_workers(requested: int | None = None) -> int:
    """画布/命令行要的并发 → 实际并发。0 或 None 表示自动；显式值按本机预算夹紧。

    夹紧不是覆盖用户意图：画布写 12 而机器只有 3 核时，开 12 个 worker 实测比 3 个
    慢 2.6 倍且内存涨到 3 倍（上表），夹到 3 既快又不会 OOM。
    """
    budget = default_workers()
    if not requested or requested < 1:
        return budget
    return max(1, min(int(requested), budget))


def describe() -> str:
    """一行说明（日志/报错里带上，方便判断是不是配额导致的慢）。"""
    mem = memory_budget_mb()
    mem_text = f'{mem:.0f} MB' if mem is not None else '无配额'
    return f'计算 {cpu_threads()} 线程 / 内存 {mem_text} → 图形层 {default_workers()} workers'


__all__ = ['CPU_PER_WORKER', 'MEM_PER_WORKER_MB', 'MEM_RESERVE_MB',
           'memory_limit_mb', 'memory_budget_mb',
           'default_workers', 'resolve_workers', 'describe']
