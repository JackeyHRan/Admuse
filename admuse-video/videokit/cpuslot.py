"""同 NUMA 的 8 核槽：每次独立随机选择，不维护占用或轮换状态。"""
import logging
import os
import random
from pathlib import Path


def load_slots(system: Path = Path('/sys/devices/system')) -> list[str]:
    """读 /sys 拓扑生成槽表：每个 NUMA 节点的物理核按 8 个一组。"""
    slots: list[str] = []
    try:
        online = _parse((system / 'cpu/online').read_text().strip())
        nodes = sorted((system / 'node').glob("node[0-9]*"),
                       key=lambda p: int(p.name[4:]))
        for nd in nodes:
            cpus = _parse((nd / 'cpulist').read_text().strip())
            phys = []
            seen: set[int] = set()
            for c in sorted(set(cpus) & online):
                sib = _parse((system / f'cpu/cpu{c}/topology/thread_siblings_list').read_text().strip())
                core = min(sib)
                if core not in seen:  # 每个物理核只取一个在线线程
                    seen.add(core)
                    phys.append(c)
            for j in range(0, len(phys) - 7, 8):  # 不满 8 核的余数丢弃
                grp = phys[j:j + 8]
                slots.append(f"{grp[0]}-{grp[-1]}" if grp[-1] - grp[0] == 7 else ",".join(map(str, grp)))
    except Exception:
        return []
    return slots


def _parse(cores: str) -> set[int]:
    out: set[int] = set()
    for rng in cores.split(","):
        if "-" in rng:
            a, b = rng.split("-")
            out.update(range(int(a), int(b) + 1))
        elif rng:
            out.add(int(rng))
    return out


def choose(slots: list[str] | None = None) -> str | None:
    """在宿主选择槽；不按父进程亲和性过滤，taskset 可扩展继承的 0–7。"""
    if slots is None:
        slots = load_slots()
    if not slots:
        logging.getLogger(__name__).warning('无法读取同 NUMA 的八核拓扑，本次执行将继承父进程绑核范围；请检查宿主 CPU 拓扑。')
        return None
    return random.choice(slots)


def bind(tag: str) -> str | None:
    """本地渲染随机绑核；Studio 隔离 worker 直接继承服务端选择。"""
    if os.environ.get("VK_CPU_SLOT") == "0" or os.environ.get('VK_ISOLATED') == '1':
        return None
    slots = load_slots()
    if not slots:
        logging.getLogger(__name__).warning('无法读取同 NUMA 的八核拓扑，渲染将继承父进程绑核范围；请检查宿主 CPU 拓扑。')
        return None
    for cores in random.sample(slots, len(slots)):
        try:
            os.sched_setaffinity(0, _parse(cores))
            return cores
        except Exception:
            continue  # 这个槽绑不上（如槽外核不在容器 cpuset）→ 换一个
    logging.getLogger(__name__).warning('八核绑核失败，渲染将继承父进程绑核范围；请检查容器 CPU 范围。')
    return None


def unbind(cores: str | None) -> None:
    """兼容旧 API：随机槽方案无可归还（亲和性随进程退出自动释放）。"""
    return None
