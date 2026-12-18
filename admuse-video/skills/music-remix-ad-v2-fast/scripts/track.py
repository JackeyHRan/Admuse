"""画面轨：时间线 → 按内容缓存的片段（并行剪）→ 一条 1080×1920 无声视频；口播音频直接从人声分离结果截取。
片段按「原片+起点+帧数」命名，时间线怎么挪，同一段画面都只剪一次。公共闪帧/分句检查在本进程内跑，每条原片只解码一次。
只剪已核验的无口播字幕原片或同时间轴净版。"""
import hashlib,json,os,subprocess,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from clock import run,stage
import check_flash as CF

W,H,FPS=1080,1920,30
VERSION='track-v1'

def frame(t):return round(t*FPS)

def seg_key(src,v0,n):
    st=src.stat()
    return hashlib.sha1(f'{VERSION}|{src.name}|{st.st_size}|{st.st_mtime_ns}|{v0:.3f}|{n}'.encode()).hexdigest()[:16]

def cut(src,v0,n,out):
    if out.exists():return
    # 临时文件按进程/线程区分：同一窗口被多刀引用（回镜、补位）时并行剪会撞同名 part 文件。
    tmp=out.with_name(f'{out.stem}.{os.getpid()}-{threading.get_ident()}.part.mp4')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',f'{v0:.3f}','-i',str(src),'-an',
                    '-vf',f'fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1',
                    '-frames:v',str(n),'-r',str(FPS),'-c:v','libx264','-crf','16','-preset','veryfast','-pix_fmt','yuv420p',
                    '-video_track_timescale','15360',str(tmp)],check=True)
    if out.exists():tmp.unlink()   # 另一刀先剪完同一窗口，用它的结果
    else:tmp.rename(out)

def source(a,name):
    """按已人工复核的清单选择画面源。"""
    entry=json.loads((a/'src/desub/index.json').read_text())[name]
    return a/'src/desub'/f'{name}.mp4' if entry['status']=='cleaned' else a/'src'/f'{name}.mp4'

def frames_cached(job,n,cf):
    """原片检测帧缓存到磁盘：盘点时解码一次，后面每次排片检查直接读。"""
    import numpy as np
    src=Path(job)/f'assets/src/{n}.mp4';st=src.stat()
    c=Path(job)/f'assets/cache/frames_{n}_{st.st_size}_{st.st_mtime_ns}.npz'
    if c.exists():
        d=np.load(c);return d['f'].astype(np.float32)/255,float(d['fps'])
    f,fps=cf.frames(str(src));c.parent.mkdir(parents=True,exist_ok=True)
    np.savez(c.with_suffix('.part.npz'),f=(f*255).round().astype(np.uint8),fps=fps);c.with_suffix('.part.npz').rename(c)
    return f,fps

def public_check(job,pieces):
    """公共检查（硬切、溶解残帧、口播分句完整）不跳过：整单清单一次查完。"""
    clips=[dict(id=p['id'],src=f'assets/src/{p["src"]}.mp4',v=p['v'],
                audio_replaced=p['kind']!='voice') for p in pieces]
    for n in {p['src'] for p in pieces}:
        CF._cache[str((Path(job)/f'assets/src/{n}.mp4').resolve())]=frames_cached(job,n,CF)
    manifest=Path(job)/'assets/track-check.json'
    manifest.write_text(json.dumps(dict(variants={},clips=clips),ensure_ascii=False,indent=1))
    if CF.check_manifest(str(manifest)):
        raise ValueError('公共检查未通过：按上面的提示调整镜头池后重跑')

def build(job,pieces,voices):
    job=Path(job);a=job/'assets';cache=a/'cache/seg';cache.mkdir(parents=True,exist_ok=True);(a/'track').mkdir(exist_ok=True)
    # 帧号对齐：每段帧数=成片帧边界之差，拼接后不累积漂移；清单画面窗口按实际帧数回写。
    jobs=[]
    for p in pieces:
        n=frame(p['t1'])-frame(p['t0']);assert n>=1,f'{p["id"]} 不足一帧'
        src=source(a,p['src']);v0=float(p['v'][0])
        p['v']=[round(v0,3),round(v0+n/FPS,3)]
        out=cache/f'{seg_key(src,v0,n)}.mp4';jobs.append((src,v0,n,out))
    with stage(job,'公共检查'):public_check(job,pieces)
    todo=list({j[3]:j for j in jobs if not j[3].exists()}.values())   # 已剪过的复用；同一窗口被多刀引用时只剪一次
    with stage(job,f'并行剪片-{len(todo)}新{len(jobs)-len(todo)}复用'):
        with ThreadPoolExecutor(max(2,min(8,(os.cpu_count() or 4)//2))) as ex:
            list(ex.map(lambda j:cut(*j),todo))
    lst=a/'track/list.txt';lst.write_text(''.join(f"file '{j[3].resolve()}'\n" for j in jobs))
    out=a/'track/video.mp4'
    run(job,'画面轨拼接',['ffmpeg','-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(lst),'-c','copy','-movflags','+faststart',str(out)])
    total=sum(j[2] for j in jobs)
    got=int(subprocess.check_output(['ffprobe','-v','error','-count_packets','-select_streams','v','-show_entries','stream=nb_read_packets','-of','csv=p=0',str(out)],text=True).strip())
    assert got==total,f'画面轨帧数 {got}≠{total}'
    vox=a/'mr_vox';vox.mkdir(exist_ok=True)
    for v in voices:
        stem=a/'src/stems/htdemucs'/v['src']/'vocals.wav';o=vox/f'{v["id"]}.wav'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',f'{v["a"][0]:.3f}','-to',f'{v["a"][1]:.3f}','-i',str(stem),'-ar','48000','-ac','2',str(o)],check=True)
    return out
