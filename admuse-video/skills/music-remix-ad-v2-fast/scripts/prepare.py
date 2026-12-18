#!/usr/bin/env python3
"""prepare.py JOB：本单原片盘点 + 已验证边界的口播候选。Agent 不手填秒数。"""
import argparse,json,math,os,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from clock import run,stage
import check_flash as CF
from videokit.fonts import font_file
from videokit.host import workspace_root

def clean_ranges(path,shots,total):
    f,fps=CF.frames(str(path));bad=set()
    for i in CF.hard_cuts(f,1,len(f)):bad.update((i-1,i))
    for a,b in CF.blend_ranges(f,fps,0,len(f)):bad.update(range(a,b+1))
    out=[]
    for k,s in enumerate(shots,1):
        a,b=round(s['start']*fps),round(min(s['end'],total)*fps);runs=[];start=None
        for i in range(a,b):
            if i in bad:
                if start is not None:runs.append((start,i));start=None
            elif start is None:start=i
        if start is not None:runs.append((start,b))
        runs=[r for r in runs if (r[1]-r[0])/fps>=0.65]
        for j,(a,b) in enumerate(runs):
            sub='' if len(runs)==1 else chr(97+j)
            out.append(dict(id=f'{path.stem}#{k:02d}{sub}',src=path.stem,start=round(a/fps,3),end=round(b/fps,3),dur=round((b-a)/fps,3)))
    return out

def candidate_windows(asr,path):
    clauses=CF.clauses_of(str(path));out=[];seen=set()
    groups=[(s['start'],s['end'],s['text']) for s in asr['sentences']]
    for i in range(len(clauses)):
        for n in (1,2,3):
            cs=clauses[i:i+n]
            if len(cs)==n:groups.append((cs[0][0],cs[-1][1],'，'.join(c[2] for c in cs)))
    f,fps=CF.frames(str(path));cuts=CF.hard_cuts(f,1,len(f));blends=CF.blend_ranges(f,fps,0,len(f))
    for a,b,text in groups:
        a,b=round(a,3),round(b,3)
        if (a,b) in seen or not 1.5<=b-a<=6.0:continue
        seen.add((a,b));i0,i1=math.ceil(a*fps-1e-6),math.ceil(b*fps-1e-6);edge=round(CF.EDGE*fps)
        if any(i0<i<=i0+edge or i1-edge<=i<i1 for i in cuts):continue
        if any(x<=i0+edge and y>=i0 or x<i1 and y>=i1-edge for x,y in blends):continue
        if any(s+CF.WORD_TOL<a<e-CF.WORD_TOL or s+CF.WORD_TOL<b<e-CF.WORD_TOL for s,e,_ in clauses):continue
        out.append(dict(src=path.stem,a=[a,b],dur=round(b-a,3),text=text.strip('，。 '),boundary_verified=True))
    return out

def shot_bounds(f,fps):
    """镜头切点取公共闪帧工具的硬切检测，不依赖 OmniShotCut 模型（生产没有那份权重，也没有 GPU 推理）。"""
    marks=[0]+sorted(set(CF.hard_cuts(f,1,len(f))))+[len(f)]
    return [dict(start=round(a/fps,3),end=round(b/fps,3)) for a,b in zip(marks,marks[1:])]

def fetch_all(job,videos,src):
    """远端ASR、抽音轨→人声分离两条线并行；同一条线内按原片顺序。"""
    from concurrent.futures import ThreadPoolExecutor
    def asr(path):
        p=src/(path.stem+'.asr.json')
        if not p.exists() and CF.has_audio(path):run(job,'ASR-'+path.stem,['vk','asr',str(path),'-o',str(p)])
    def audio():
        wavs=[]
        for path in videos:
            n=path.stem
            if not CF.has_audio(path):continue
            if not (src/'stems/htdemucs'/n/'vocals.wav').exists():
                wav=src/(n+'.wav');run(job,'抽音轨-'+n,['ffmpeg','-v','error','-y','-i',str(path),'-vn','-ac','2','-ar','44100',str(wav)]);wavs.append(str(wav))
        if wavs:run(job,'去BGM-人声分离',['demucs','-n','htdemucs','--two-stems=vocals','-o',str(src/'stems'),*wavs])
    with ThreadPoolExecutor(max_workers=min(4,len(videos)+1)) as ex:
        fs=[ex.submit(asr,v) for v in videos]
        fs.append(ex.submit(audio))
        for f in fs:f.result()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job',type=Path)
    ap.add_argument('--no-voice',action='store_true',help='不转写原片、不分离人声，只盘点画面')
    args=ap.parse_args();job=args.job.resolve();assets=job/'assets';src=assets/'src';inv=assets/'inv';probe=assets/'probe'
    videos=sorted(p for p in src.glob('o[0-9]*.mp4') if p.stem[1:].isdigit())
    if not videos:ap.error('请先把授权原片放到 assets/src/o1.mp4、o2.mp4…')
    for p in (inv,probe):p.mkdir(parents=True,exist_ok=True)
    allshots=[];candidates=[]
    font=ImageFont.truetype(str(font_file('SourceHanSansSC-Heavy.otf',workspace_root() or Path.cwd())),20)
    if not args.no_voice:
        with stage(job,'原片并行分析'):fetch_all(job,videos,src)
    for path in videos:
        n=path.stem;asrp=src/(n+'.asr.json')
        asr=json.loads(asrp.read_text()) if asrp.exists() and not args.no_voice else {'sentences':[]}
        import track
        with stage(job,'检测帧解码-'+n):
            f,fps=track.frames_cached(job,n,CF);CF._cache[str(path)]=(f,fps)
        with stage(job,'干净窗口与口播候选-'+n):
            shots=clean_ranges(path,shot_bounds(f,fps),len(f)/fps)
            cs=candidate_windows(asr,path) if asr['sentences'] else []
            if not shots:
                print(f'{path.name} 没有足够长的干净镜头，换一条原片')
                continue
            for c in cs:
                c['id']=f'{n}-Q{len(candidates)+1:03d}';candidates.append(c)
            for s in shots:s['speech']=[x['text'] for x in asr['sentences'] if x['start']<s['end']-.1 and x['end']>s['start']+.1]
            allshots.extend(shots)
        # 单次解码，选择镜头中点帧；避免逐镜头启动 FFmpeg。
        td=inv/('thumbs_'+n);td.mkdir(exist_ok=True)
        fps=CF.frames(str(path))[1];ids=[math.floor((s['start']+s['end'])/2*fps) for s in shots]
        expr='+'.join(f'eq(n\\,{i})' for i in ids)
        if not (td/f'{len(ids):04d}.jpg').exists():
            run(job,'批量缩略图-'+n,['ffmpeg','-v','error','-y','-i',str(path),'-vf',f'fps={fps},select={expr},scale=180:320','-vsync','vfr',str(td/'%04d.jpg')])
        with stage(job,'拼板与登记表-'+n):
            sheet=Image.new('RGB',(1800,math.ceil(len(shots)/10)*320),(20,20,20))
            for i,s in enumerate(shots):
                im=Image.open(td/f'{i+1:04d}.jpg').convert('RGB');d=ImageDraw.Draw(im)
                d.rectangle((0,0,180,28),fill=(0,0,0));d.text((4,2),f'{s["id"]} {s["dur"]:.1f}s',font=font,fill=(255,230,0))
                sheet.paste(im,((i%10)*180,(i//10)*320))
            sheet.save(probe/f'inv_{n}.jpg',quality=85)
    (inv/'shots.json').write_text(json.dumps(allshots,ensure_ascii=False,indent=1))
    (inv/'voice-candidates.json').write_text(json.dumps(candidates,ensure_ascii=False,indent=1))
    (inv/'voice-candidates.md').write_text('\n'.join(f'{c["id"]} | {c["dur"]:.2f}s | {c["text"]}' for c in candidates))
    print(f'完成：{len(videos)} 原片，{len(allshots)} 镜头，{len(candidates)} 已验证口播候选。')
if __name__=='__main__':main()
