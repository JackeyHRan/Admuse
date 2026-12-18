"""recipe.json 校验：出歌前（song_build）和排片前（finish）共用，付费出歌之前把事实、画面、口播边界都查完。"""
import hashlib,json
from pathlib import Path
from clock import stage
import build as B
import lyrics as L
import style as S
import track as T
from style import BY_ID


def load(path):return json.loads(Path(path).read_text())
def save(path,data):Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=1))


# 成片 60–90 秒：留 0–2 秒裁前奏的余量，歌曲目标写 62–90（默认 78）。
MUSIC_MIN,MUSIC_MAX,MUSIC_DEFAULT=62,90,78


def pool_capacity(r,shots):
    """批准镜头可用秒数（新镜头+一次回镜）是否盖得住整首歌；不够就在写 recipe 时补，而不是剪完才发现。"""
    ids=set(r['approved']);one=sum(max(0,shots[s]['end']-shots[s]['start']-.24) for s in ids)
    need=float(r.get('music_duration',MUSIC_DEFAULT))
    assert MUSIC_MIN<=need<=MUSIC_MAX,f'music_duration 写成 {need:g}s：成片要 60–90 秒，歌曲目标写 {MUSIC_MIN}–{MUSIC_MAX}（默认 {MUSIC_DEFAULT}）'
    assert one*2>=need,f'批准镜头总共只有{one:.1f}s，回镜一次也盖不满{need:.0f}s歌曲：多批准干净镜头'
    for f,x in r['facts'].items():
        if not any(shots[s]['end']-shots[s]['start']-.24>=.45 for s in x['shots']):raise AssertionError(f'事实{f}没有一个≥0.69s的镜头')
    return round(one,1)


def validate(job,only=None):
    """only=已选中的口播 id 集合（排片时只查真正用到的句子）；None=整个 voice_pool。"""
    job=Path(job);a=job/'assets';r=load(a/'recipe.json')
    shots={s['id']:s for s in load(a/'inv/shots.json')};cs={c['id']:c for c in load(a/'inv/voice-candidates.json')}
    mode=(r.get('voice_mode') or 'auto').strip()
    assert mode in ('auto','on','off'),'voice_mode 只能写 auto / on / off'
    if mode!='off':
        assert 5<=len(r.get('voice_pool') or [])<=8,'voice_pool 给5–8句已核验完整口播（60–90 秒里最多挑5句），脚本按真实空档挑'
    assert 4<=len(r['core'])<=8,'核心句4–8字'
    assert 2<=sum(x['text'].replace(' ','')==r['core'] for x in r['lyrics'])<=3,'核心句原文回唱2–3次'
    assert L.is_cta(r['lyrics'][-1]['text']),'末行要是行动号召：带点击/链接/冲/囤/下单这类导流动作词'
    assert r['style_id'] in BY_ID,f'style_id {r["style_id"]} 不在曲风池：python3 style.py list 查'
    aud_err=S.check_audience(r)
    assert not aud_err,aud_err
    bt=r.get('break_targets')
    if mode!='off':
        assert bt is None or 2<=len(bt)<=4,'break_targets 给 2–4 处间奏：写 3 处（如 [5.0,5.5,5.0]）最稳，60–90 秒歌里放得下 3–5 句原片口播'
    tags={}
    for sid,m in r['approved'].items():
        assert sid in shots and m['current_packaging'] and not m['promo'] and not m.get('interaction',False),f'镜头未获许可 {sid}'
        tags[sid]=m['tag']
    for fact,f in r['facts'].items():
        assert f.get('evidence') and f.get('shots'),f'事实缺证据或画面 {fact}'
        assert all(s in r['approved'] for s in f['shots']),f'事实引用未许可镜头 {fact}'
    assert all(s in r['approved'] for s in r.get('filler_shots',[])),'filler_shots 只能放已批准镜头'
    for x in r['lyrics']:
        assert x['fact'] in r['facts'],f'歌词缺事实 {x}'
        if x['section']=='Verse 1 - Female Vocal':
            assert all(tags[s] in B.PAIN_TAGS for s in r['facts'][x['fact']]['shots']),'负面歌词不能配商品'
        if 'Ask' in x['section']:
            hits=B.neg_hits(x['text'])
            assert not hits,f'正面开头含负面词 {hits}：{x["text"]}'
    for w in L.check(job):
        print(f'歌词提示：{w}')
    pool=[] if mode=='off' else [v for v in r['voice_pool'] if only is None or v['id'] in only]
    assert mode=='off' or pool,'这次选的句子不在 voice_pool 里'
    for v in pool:
        assert v['id'] in cs and cs[v['id']]['boundary_verified'] and v.get('reason') and v.get('claims_verified'),f'口播 {v["id"]} 缺语义确认'
        c=cs[v['id']]
        covered=[s['id'] for s in shots.values() if s['src']==c['src'] and s['start']<c['a'][1] and s['end']>c['a'][0]]
        assert covered and all(s in r['approved'] for s in covered),f'口播覆盖了未许可画面 {v["id"]} {covered}'
    save(a/'inv/tags.json',tags)
    print(f'批准镜头可用 {pool_capacity(r,shots)}s（画面容量预估通过）')
    # 口播分句完整的公共检查：原片或候选没变就不重查；纯音乐版没有口播，不用查。
    if not pool:
        return r
    manifest=dict(variants={},clips=[dict(id=v['id'],src=f'assets/src/{cs[v["id"]]["src"]}.mp4',v=cs[v['id']]['a']) for v in pool])
    stamp=a/'benchmark/voice-preflight.sha256';stamp.parent.mkdir(parents=True,exist_ok=True)
    sources=[a/'src'/f'{cs[v["id"]]["src"]}{ext}' for v in pool for ext in ('.mp4','.asr.json')]
    key=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()+str([(p.stat().st_size,p.stat().st_mtime_ns) for p in sources]).encode()).hexdigest()
    if not stamp.exists() or stamp.read_text()!=key:
        with stage(job,'口播边界预检'):
            T.public_check(job,[dict(id=c['id'],kind='voice',src=cs[c['id']]['src'],v=c['v']) for c in manifest['clips']])
        stamp.write_text(key)
    return r
