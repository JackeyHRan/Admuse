#!/usr/bin/env python3
"""可选视频：读 song_build 的产物（song.mp3 / lines.json / break-plan.json），只在已排好的空档叠口播，不重新量、不改歌。

  python3 finish.py <工单目录>

校验 recipe → 拍点 → 原片擦字幕（desub）→ 自动排镜头（画面不够按档位补位/回镜）→ 剪片与公共检查 → 画面轨 → 页面 <工单号>.html。
"""
import itertools,json,math,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))  # 生产宿主开了 PYTHONSAFEPATH，脚本目录不进 sys.path
from clock import run,stage
import build as B
import desub
import track as T
from recipe import load,save,validate

def pieces_all(job):
    """这次真正要剪进成片的每一刀（含口播画面），用来挡住没擦干净的字幕。"""
    c=load(Path(job)/'assets/compiled.json') if (Path(job)/'assets/compiled.json').exists() else None
    return (c or {}).get('pieces') or []


def duration(path):return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(path)],text=True))

def windows(pool,shots,used,tier=0):
    """镜头池里还能用的干净窗口（首尾各让0.12s，扣掉已用区间）。"""
    out=[]
    for sid in pool:
        s=shots[sid];ranges=[(s['start']+.12,s['end']-.12)]
        for q0,q1 in used.get(s['src'],[]):
            nxt=[]
            for x,y in ranges:
                if q1<=x or q0>=y:nxt.append((x,y));continue
                if q0-x>=.45:nxt.append((x,q0))
                if y-q1>=.45:nxt.append((q1,y))
            ranges=nxt
        out+=[(sid,x,y,tier) for x,y in ranges if y-x>=.45]
    return out

def fit(a,b,candidates,shots,beats):
    """从候选窗口里挑几刀铺满[a,b)；优先低档位（同事实新镜头），每刀≥0.45s。挑不出返回None。"""
    candidates=sorted(candidates,key=lambda c:(c[3],-(c[2]-c[1])))[:24]
    d=b-a;goal=max(1,round(d/1.7));chosen=None
    for n in sorted(range(1,min(6,len(candidates),math.floor(d/.45+1e-6))+1),key=lambda n:(abs(n-goal),n)):
        for combo in itertools.combinations(candidates,n):
            if len({c[0] for c in combo})<n:continue
            if sum(y-x for _,x,y,_ in combo)<d-.001:continue
            chosen=combo;break
        if chosen:break
    if not chosen:return None
    caps=[y-x for _,x,y,_ in chosen];n=len(caps);lengths=[.45]*n;left=d-sum(lengths)
    for _ in range(n+1):
        slack=[max(0,c-x) for c,x in zip(caps,lengths)];total=sum(slack)
        if left<1e-7:break
        if total<left-1e-6:return None
        add=[left*s/total for s in slack];lengths=[x+v for x,v in zip(lengths,add)];left=d-sum(lengths)
    points=[a]
    for k in range(n-1):
        ideal=a+sum(lengths[:k+1]);lo=max(points[-1]+.45,b-sum(caps[k+1:]));hi=min(points[-1]+caps[k],b-.45*(n-k-1))
        near=[t for t in beats if lo-1e-6<=t<=hi+1e-6 and abs(t-ideal)<=.35]
        points.append(min(near,key=lambda t:abs(t-ideal)) if near else min(max(ideal,lo),hi))
    points.append(b);out=[]
    for (t0,t1),(sid,x,y,tier) in zip(zip(points,points[1:]),chosen):
        d=t1-t0;assert .45-.002<=d and x+d<=y+.002,'镜头时长或最短一刀不满足'
        out.append(dict(kind='clip',src=shots[sid]['src'],shot=sid,t0=round(t0,3),t1=round(t1,3),v=[round(x,3),round(x+d,3)],tier=tier))
    return out

def choose_windows(a,b,pool,shots,used,beats):
    out=fit(a,b,windows(pool,shots,used),shots,beats)
    if out is None:raise ValueError(f'镜头池容量不足 {a:.2f}–{b:.2f}s')
    for p in out:used.setdefault(p['src'],[]).append(tuple(p['v']))
    return out

TIER_NAME=['同事实新镜头','同事实回镜','通用商品镜头','通用商品回镜']
def fill(a,b,pool,backup,shots,used,beats,pieces):
    """画面不够不报错，按档位逐级放宽：同事实新镜头→同事实回镜（每镜最多2次、不挨着）→通用镜头→通用回镜。"""
    near=set(p.get('shot') for p in pieces if abs(p['t1']-a)<.003 or abs(p['t0']-b)<.003)
    count=lambda s:sum(p.get('shot')==s for p in pieces)
    reuse=lambda ps:[s for s in ps if s not in near and count(s)<2]
    backup=[s for s in backup if s not in pool]
    fresh=lambda ps:[s for s in ps if s not in near]
    tiers=[windows(fresh(pool),shots,used,0),windows(reuse(pool),shots,{},1),windows(fresh(backup),shots,used,2),windows(reuse(backup),shots,{},3)]
    for k in range(1,5):
        out=fit(a,b,sum(tiers[:k],[]),shots,beats)
        if out:
            for p in out:
                if p['tier'] in (0,2):used.setdefault(p['src'],[]).append(tuple(p['v']))
            if k>1:print(f'画面补位 {a:.2f}–{b:.2f}s：用到「{TIER_NAME[max(p["tier"] for p in out)]}」')
            return out
    raise ValueError(f'{a:.2f}–{b:.2f}s 全部已核验镜头都排不下：recipe里多批准几个干净商品镜头')

def compile_timeline(job,r,lines,placements):
    a=job/'assets';shots={s['id']:s for s in load(a/'inv/shots.json')};pieces=[];voices=[];used={}
    txt=(a/'beats.js').read_text();beats=json.loads(txt[txt.index('{'):txt.rindex('}')+1])['beats']
    events=[(max(0,x['t0']-.06),dict(line=i)) for i,x in enumerate(lines)]+[(v['at'],dict(voice=v)) for v in placements]
    events.sort(key=lambda x:x[0]);events[0]=(0,events[0][1])
    song_end=duration(a/'music/song.mp3')
    until=round(min(lines[-1]['t1']+2.4,song_end-.02),3)
    assert song_end-lines[-1]['t1']>=1.2,f'歌曲尾巴只剩{song_end-lines[-1]["t1"]:.2f}s，收不住，换一版歌'
    # 口播占用的原片窗口也不再给歌词重复使用。
    for v in placements:used.setdefault(v['src'],[]).append(tuple(v['a']))
    tasks=[]
    for k,(at,event) in enumerate(events):
        end=events[k+1][0] if k+1<len(events) else until
        if 'voice' in event:
            v=event['voice'];vid=f'V{len(voices)+1}';finish=at+v['dur']
            assert finish<=end+.002,'口播压到演唱'
            voices.append(dict(id=vid,src=v['src'],a=v['a'],at=at,dur=v['dur'],text=v['text']))
            pieces.append(dict(id=vid,kind='voice',src=v['src'],t0=at,t1=round(finish,3),v=v['a']))
            if end-finish>=.02:
                out=fill(finish,end,r['filler_shots'],[],shots,used,beats,pieces) if end-finish>=.45 else []
                if not out:
                    # 余下不足一刀，连续延长口播画面；必须处于同一干净镜头内。
                    tail=[s for s in shots.values() if s['src']==v['src'] and s['start']<=v['a'][1]<s['end']]
                    assert tail and v['a'][1]+end-finish<=tail[0]['end']-.05,'口播尾部画面不足，增加同事实补镜池'
                    out=[dict(kind='clip',src=v['src'],shot=tail[0]['id'],t0=finish,t1=end,v=[v['a'][1],round(v['a'][1]+end-finish,3)])]
                pieces.extend(out)
        else:
            i=event['line'];pool=r['facts'][r['lyrics'][i]['fact']]['shots']
            tasks.append((at,end,pool,i))
    # 全局分配：先保留稳定片尾，再分配供需最紧的事实池，最后安排宽泛品名/价格镜头。
    # 避免顺序贪心把所有长镜头用在开头，最后只剩不足一刀的碎片。
    demand={}
    for at,end,pool,i in tasks:
        key=tuple(sorted(pool));demand[key]=demand.get(key,0)+end-at
    def tight(t):
        at,end,pool,i=t;key=tuple(sorted(pool))
        cap=sum(shots[s]['end']-shots[s]['start']-.24 for s in pool)
        repeat_core=i>0 and r['lyrics'][i]['text'].replace(' ','')==r['core']
        return (0 if end==until else 2 if repeat_core else 1,cap/max(demand[key],.001),-(end-at))
    approved=r['approved']
    for at,end,pool,i in sorted(tasks,key=tight):
        # 痛点句只能退到pain/neutral镜头，不退到商品画面。
        pain=r['lyrics'][i]['section']=='Verse 1 - Female Vocal'
        backup=[s for s,m in approved.items() if m['tag'] in B.PAIN_TAGS] if pain else r['filler_shots']
        pieces.extend(fill(at,end,pool,backup,shots,used,beats,pieces))
    pieces.sort(key=lambda p:p['t0'])
    for x,y in zip(pieces,pieces[1:]):
        assert not (x['kind']==y['kind']=='clip' and x.get('shot')==y.get('shot')),'不允许相邻两刀同一镜头'
    for i,p in enumerate(pieces):
        if p['kind']=='clip':p['id']=f'S{i+1:02d}'
    for x,y in zip(pieces,pieces[1:]):assert abs(x['t1']-y['t0'])<.003,'时间轴空洞'
    assert pieces[0]['t0']==0 and abs(pieces[-1]['t1']-until)<.003
    plan=dict(product=r['product'],size=r.get('size'),band=r.get('band',[.68,.84]),until=until,cover=[dict(line=i,hl=x.get('hl',[])) for i,x in enumerate(r['lyrics'])])
    save(a/'plan.json',plan);save(a/'compiled.json',dict(pieces=pieces,voices=voices,until=until))
    return dict(first_voice=voices[0]['at'] if voices else None,voice_count=len(voices),voice_seconds=round(sum(v['dur'] for v in voices),3),duration=until,cuts=len(pieces))

def main():
    import argparse
    ap=argparse.ArgumentParser(description='用已出好的歌排片、生成页面');ap.add_argument('job')
    job=Path(ap.parse_args().job);m=job/'assets/music'
    assert (m/'break-plan.json').exists(),'还没出歌：先跑 song_build.py'
    bp=load(m/'break-plan.json');lines=load(m/'lines.json')
    placements=[{k:x[k] for k in ('id','src','a','dur','text','at')} for s in bp['slots'] for x in s['voices']]
    with stage(job,'歌词与事实校验'):r=validate(job,only={x['id'] for x in placements} or None)
    run(job,'歌曲拍点',['vk','beats',str(m/'song.mp3'),'--fps','30','--js',str(job/'assets/beats.js')])
    with stage(job,'自动镜头编排'):summary=compile_timeline(job,r,lines,placements)
    pieces=pieces_all(job)
    with stage(job,'字幕净版核对'):dirty=desub.review(job,[p['src'] for p in pieces])
    for p in pieces:
        for a,b in dirty.get(p['src'],[]):
            assert not(p['v'][0]<b and p['v'][1]>a),f'{p["id"]}（{p["src"]} {p["v"][0]:.1f}–{p["v"][1]:.1f}s）踩到没擦干净的字幕：换镜头或从批准镜头里去掉这一段'
    c=load(job/'assets/compiled.json');T.build(job,c['pieces'],c['voices']);save(job/'assets/compiled.json',c)
    with stage(job,'页面生成'):B.cmd_page(str(job))
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
