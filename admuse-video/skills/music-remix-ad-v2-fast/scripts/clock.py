"""工单内追加阶段记录；不轮询后台任务，不读秘密配置。"""
import contextlib,json,os,subprocess,time
from pathlib import Path

def record(job,name,start,end,category='machine',status='ok',**extra):
    p=Path(job)/'assets/benchmark/stages.jsonl';p.parent.mkdir(parents=True,exist_ok=True)
    row=dict(stage=name,start=start,end=end,seconds=round(end-start,3),category=category,status=status,**extra)
    with p.open('a') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(f'[耗时] {name}: {row["seconds"]:.2f}s',flush=True)

@contextlib.contextmanager
def stage(job,name,category='machine'):
    start=time.time();status='ok'
    try:yield
    except BaseException:
        status='failed';raise
    finally:record(job,name,start,time.time(),category,status)

def run(job,name,cmd,category='machine',allow=()):
    logs=Path(job)/'assets/benchmark';logs.mkdir(parents=True,exist_ok=True)
    with stage(job,name,category):
        with (logs/(name.replace('/','-')+'.log')).open('w') as f:
            r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,text=True)
        if r.returncode and r.returncode not in allow:
            tail=(logs/(name.replace('/','-')+'.log')).read_text()[-3500:]
            raise RuntimeError(f'{name} 失败：\n{tail}')
    return r
