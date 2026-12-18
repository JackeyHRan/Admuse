"""videokit.gen.rawgen —— 裸生成（vk raw）：不建画布文件，提示词原样直送生成后端"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path

from .backends import (BackendBusy, BackendError, Job, SeedanceBackend, _strip_media, data_url,
                       fl2va_keyframe_aspect)
from .defaults import DEFAULT_IMAGE_MODEL, DEFAULT_VIDEO_MODEL
from .redact import public_request
from ..model import VideoRef
from .videoref import (VIDEO_REF_MAX_S, VideoRefError,
                       materialize as materialize_video_ref, materialize_edit_source)

# 方舟视频编辑：提示词必须含编辑类动词，否则提交校验失败
EDIT_WORDS = ('编辑视频', '编辑', '增加', '加上', '添加', '删除', '去掉', '移除',
              '修改', '替换', '改成', '换成')


def check_edit_prompt(text: str) -> str | None:
    """编辑模式提示词预检：缺编辑动词 / 缺 @视频1 指代时返回原因。"""
    if not any(w in text for w in EDIT_WORDS):
        return ('编辑模式的提示词必须包含一个编辑类的词（编辑视频 / 增加 / 加上 / 删除 / 去掉 / '
                '修改 / 替换 / 改成），例：把 @视频1 中的黄色袋子替换为 @图片1 的酒瓶')
    if '@视频1' not in text:
        return '编辑模式的提示词要用 @视频1 指代原片（商品图用 @图片1…）'
    return None


def guide_paths(repo_root: str | Path | None = None) -> dict[str, Path]:
    """指南随技能分发，不依赖当前目录或兄弟工程。"""
    from ..host import resource_root
    docs = resource_root() / 'docs/h3'
    return {key: docs / f'VIDEO_PROMPT_WRITING_GUIDE_{key}_en.md' for key in ('base', 'ref')}


def _prompt_of(prompt: str | None, prompt_file: str | None) -> str:
    if prompt_file:
        p = Path(prompt_file)
        if not p.exists():
            raise BackendError(f'提示词文件不存在：{p}')
        return p.read_text(encoding='utf-8').rstrip('\n')
    if prompt:
        return prompt.rstrip('\n')
    raise BackendError('提示词必给：--prompt "…" 或 --prompt-file 文件')


def _resolve_media(paths: list[str] | tuple[str, ...] | None, label: str,
                   *, allow_urls: bool = False) -> list[Path | str]:
    # Native off-screen voice references need a direct URL on mixed H3 gateways.
    # Keep image/keyframe/video input behavior unchanged; audio opts in explicitly.
    out: list[Path | str] = []
    for p in paths or ():
        if allow_urls and isinstance(p, str) and p.startswith(('http://', 'https://')):
            from urllib.parse import urlsplit
            url = urlsplit(p)
            if not url.hostname or url.username is not None or url.password is not None:
                raise BackendError(f'{label} 必须是无嵌入凭据的有效 HTTP(S) URL')
            out.append(p)
            continue
        p = Path(p)
        if not p.is_absolute():
            p = Path.cwd() / p
        if not p.exists():
            raise BackendError(f'{label} 不存在：{p}')
        out.append(p)
    return out


def _default_out(kind: str, ext: str) -> Path:
    ts = _dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    return Path.cwd() / f'vk-raw-{kind}-{ts}.{ext}'


def _poll(bk, job: Job, *, max_wait: float, interval: float = 10.0, log=print) -> dict:
    """阻塞轮询到终态：completed → 返回状态 dict；failed/deleted → 抛；
    超时 → 抛（带 jid：任务还在后端跑，没丢，可事后手动拉）。"""
    t0 = time.monotonic()
    while True:
        d = bk.status(job)
        st = d.get('status')
        if st == 'completed':
            return d
        if st in ('failed', 'deleted'):
            raise BackendError(f'任务 {st}：{d.get("error")}')
        if time.monotonic() - t0 > max_wait:
            raise BackendError(
                f'生成超时：等了 {max_wait:.0f} 秒还没生成完（轮询超时，任务 {job.jid} 仍是 {st}，'
                f'还在生成服务上没丢）——稍后手动取：GET <endpoint>/v1/videos/{job.jid}/content'
                if job.endpoint else
                f'生成超时：等了 {max_wait:.0f} 秒还没生成完（轮询超时，任务还在生成服务上没丢）'
                f'——稍后重跑或人工处理')
        log(f'  [wait] 生成中（{st}），已等 {time.monotonic() - t0:.0f} / {max_wait:.0f} 秒')
        time.sleep(interval)


def _prompt_guide_warnings(text: str, task: str, log=print) -> None:
    """对 MiniMax 指南的软校验（**只提示不拦截**——裸模式的自由度口径：
    prompt 写什么是用户的；缺核心字段/否定式召唤都指回 vk raw guide）。"""
    from .prompts import check_negatives
    warns: list[str] = []
    if task == 'ref2va':
        for f in ('subject_definitions', 'summary', 'retention_analysis',
                  'detailed_description', 'overall_soundscape', 'non_diegetic_music'):
            if f not in text:
                warns.append(f'ref2va 六段缺 {f}（ref-en 指南 §1）')
    else:  # t2va / fl2va（含 i2va/l2va 的帧锚变体，base 指南三核心字段）
        for f in ('integrated_multimodal_description', 'overall_soundscape',
                  'non_diegetic_music'):
            if f not in text:
                warns.append(f'三核心字段缺 {f}（base 指南 §2.2）')
    warns += check_negatives(text, where='这条')
    for w in warns:
        log(f'  [guide] {w}（写法见 vk raw guide：官方 MiniMax H3 指南摘要；只是提示，不影响提交）')


def gen_video(*, prompt: str | None = None, prompt_file: str | None = None,
              refs: list[str] | None = None, first_frame: str | None = None,
              last_frame: str | None = None, audio_refs: list[str] | None = None,
              video_refs: list[str] | None = None, seconds: float = 10.0,
              aspect: str = '9:16', seed: int | None = None,
              backend: str = DEFAULT_VIDEO_MODEL, resolution: str = '720p',
              steps: int = 50, short_edge: int = 768, out: str | None = None,
              repo_root: str | Path | None = None, max_wait: float = 1800.0,
              poll_interval: float = 10.0, dry_run: bool = False,
              strip_video_ref_audio: bool = False,
              edit: bool = False, output_format: str | None = None,
              log=print) -> dict:
    """裸视频生成（同步：下单 → 轮询 → 下载），返回结果 dict

    `--video-ref` 与画布 `Shot.video_refs` 共用 gen/videoref.py 的归一化：
    裁窗（≤15s）→ 宽高吸 32 的倍数 → 24fps → H.264；默认保留原音轨
    （裸通道=原样直送；被复用现象与画布口径见 docs/video-reference.md）。
    """
    if backend not in ('h3', *SeedanceBackend.MODELS):
        raise BackendError(f'--backend 只能 h3 / {"/".join(SeedanceBackend.MODELS)}')
    text = _prompt_of(prompt, prompt_file)
    refs_p = _resolve_media(refs, '参考图')
    first_p = _resolve_media([first_frame], '--first-frame')[0] if first_frame else None
    last_p = _resolve_media([last_frame], '--last-frame')[0] if last_frame else None
    aud_p = _resolve_media(audio_refs, '参考音频', allow_urls=True)
    vid_raw = _resolve_media(video_refs, '参考视频')

    if backend == 'h3' and short_edge != 768:
        raise BackendError('h3 后端只接受 short_edge=768（后端硬约束，2K 被拒）')
    if edit:
        if backend != 'sd25':
            raise BackendError('--edit（视频编辑）只支持 --backend sd25（Seedance 2.5）')
        if len(vid_raw) != 1:
            raise BackendError(f'--edit 需要恰好 1 段原视频（--video-ref），实际 {len(vid_raw)} 段')
        if aud_p or first_frame or last_frame:
            raise BackendError('--edit 不接参考音频和首/末帧（时长、画幅、声音都跟原片）')
        why = check_edit_prompt(text)
        if why:
            raise BackendError(why)
    elif not 0 < seconds <= 15:
        raise BackendError(f'--seconds 要在 (0, 15]：实际 {seconds:g}')
    if output_format and backend == 'h3':
        raise BackendError('--output-format 只对 Seedance 有效')
    if seed is not None:
        log(f'  [note] {backend} 没有 seed：--seed {seed} 忽略（换运 = 改 prompt 措辞重跑）')
        seed = None

    keyframe = first_p is not None or last_p is not None
    reference = bool(refs_p or aud_p or vid_raw)
    if keyframe and reference:
        raise BackendError(
            '帧锚（--first-frame/--last-frame）不能混参考图/视频/音频'
            '（fl2va 后端 frame_index 签名不容 reference 混入，实测 400）——\n'
            '  修法：帧锚图改放 --refs（成 <Picture N>），prompt 里声明\n'
            '  <Picture N> is the first frame of [Shot 1]: match its composition, '
            'faces and outfits exactly（ref2va 六段模式，见 vk raw guide）')

    conds: list[dict] = []
    for p in refs_p:
        conds.append({'type': 'image', 'uri': data_url(p), 'role': 'reference'})
    # 参考视频：归一化（裁窗 ≤15s → 宽高吸 32 的倍数 → 24fps → H.264）
    vid_p: list[Path] = []
    edit_info: dict = {}
    if edit:
        root = Path(repo_root) if repo_root else Path.cwd()
        try:
            mp4, edit_info = materialize_edit_source(
                str(vid_raw[0]), repo_root=root, keep_audio=not strip_video_ref_audio, log=log)
        except VideoRefError as e:
            raise BackendError(f'原视频不可用：{e}') from e
        vid_p.append(mp4)
    elif vid_raw:
        root = Path(repo_root) if repo_root else Path.cwd()
        try:
            for v in vid_raw:
                mp4, _fp = materialize_video_ref(
                    VideoRef(asset=str(v), keep_audio=not strip_video_ref_audio),
                    repo_root=root, log=log)
                vid_p.append(mp4)
        except VideoRefError as e:
            raise BackendError(f'参考视频不可用：{e}') from e
        if len(vid_p) > 3:
            log(f'  [videoref] 传了 {len(vid_p)} 段参考视频（官方上限 3 段）——'
                f'引擎实测能收，但供应商线可能拒')
        if not strip_video_ref_audio:
            log('  [videoref] 保留原音轨：实测会被 1:1 复用进成片音轨'
                '（改模型自己出声请加 --strip-video-ref-audio）')
    for p in vid_p:
        conds.append({'type': 'video', 'uri': data_url(p), 'role': 'reference'})
    for p in aud_p:
        conds.append({'type': 'audio', 'uri': p if isinstance(p, str) else data_url(p),
                      'role': 'reference'})
    if first_p:
        conds.append({'type': 'image', 'uri': data_url(first_p),
                      'role': 'keyframe', 'frame_index': 0})
    if last_p:
        conds.append({'type': 'image', 'uri': data_url(last_p),
                      'role': 'keyframe', 'frame_index': -1})
    task = 'edit' if edit else ('fl2va' if keyframe else ('ref2va' if reference else 't2va'))
    # fl2va 画幅显式跟随首帧锚图（
    # fl2va_keyframe_aspect 读首帧尺寸；后端 'auto' 实为 16:9，竖屏图拉横）
    use_aspect = aspect
    if task == 'fl2va':
        use_aspect = fl2va_keyframe_aspect(conds) or 'auto'
        if use_aspect == 'auto':
            log('  [fl2va] 首帧锚图尺寸读不到 → aspect=auto 回退'
                '（后端按 16:9 渲染，竖屏首帧会被拉横）')
    if backend == 'h3':
        _prompt_guide_warnings(text, task, log)

    root = Path(repo_root) if repo_root else Path.cwd()
    out_p = Path(out) if out else _default_out('video', output_format or 'mp4')
    if not out_p.is_absolute():
        out_p = Path.cwd() / out_p
    all_media = [str(p) for p in (*refs_p, *vid_p, *aud_p,
                                  *( [first_p] if first_p else []),
                                  *( [last_p] if last_p else []))]

    from ..providers import video_backend
    if backend == 'h3':
        bk = video_backend('h3', repo_root=root, log=log)
    else:
        bk = video_backend(backend, resolution=resolution, repo_root=root, log=log)

    request_id = str(out_p)
    if dry_run:
        log(f'[dry-run] task={task} backend={backend} '
            f'seconds={seconds:g}s aspect={use_aspect} seed={seed} '
            f'media={len(conds)}（不下单）')
        if backend == 'h3':
            body = _strip_media(bk.request_body(text, conds, seconds=seconds, aspect=use_aspect,
                                                slot='raw'))
        else:
            body = bk.request_body([{'type': 'text', 'text': '…'}]
                                   + [{'role': f"reference_{c['type']}"} for c in conds],
                                   seconds=seconds, aspect=use_aspect, edit=edit,
                                   output_format=output_format, slot='raw')
            body.pop('content')
        log('[dry-run] 下单体（base64 已省略）：')
        log(json.dumps(body, ensure_ascii=False, indent=1))
        log('── prompt（原样透传后端）──')
        log(text)
        return {'ok': True, 'dry_run': True, 'task': task, 'backend': backend,
                'prompt': text, 'request': body}

    t0 = time.monotonic()
    try:
        if backend == 'h3':
            job = bk.submit(slot='raw', prompt=text, conditions=conds, seconds=seconds,
                            aspect=use_aspect, seed=seed, refs=all_media, request_id=request_id)
        else:
            job = bk.submit(slot='raw', prompt=text, conditions=conds, seconds=seconds,
                            aspect=use_aspect, seed=seed, refs=all_media, request_id=request_id,
                            edit=edit, output_format=output_format)
    except BackendBusy as e:
        # 裸命令没有台账排队：限流直接报错让用户稍后重跑（幂等）
        raise BackendError(f'生成服务限流或繁忙——稍后重跑本命令即可（幂等，不重复下单）：{e}') from e
    log(f'[raw] video backend={job.backend} task={task} seconds={seconds:g}s '
        f'aspect={use_aspect} seed={seed} media={len(conds)} → 轮询（≤{max_wait:.0f}s）')
    _poll(bk, job, max_wait=max_wait, interval=poll_interval, log=log)
    bk.fetch(job, out_p)
    request = public_request(job.request or {})
    metadata = out_p.with_suffix(out_p.suffix + '.json')
    metadata.write_text(json.dumps({'backend': job.backend, 'jid': job.jid,
                                   'request': request}, ensure_ascii=False, indent=2))
    kb = out_p.stat().st_size // 1024
    log(f'[ok] {out_p}（{kb}KB，{time.monotonic() - t0:.0f}s，jid={job.jid}）')
    if edit_info:
        log(f'[raw] 原片 {edit_info["frames"]} 帧（{edit_info["seconds"]:g} 秒）已送编辑')
    return {'ok': True, 'out': str(out_p), 'backend': job.backend, 'task': task,
            'jid': job.jid, 'seed': seed, 'seconds': seconds, 'request': request,
            'metadata': str(metadata), 'edit_source': edit_info or None,
            'elapsed': round(time.monotonic() - t0, 1)}


def gen_image(*, prompt: str | None = None, prompt_file: str | None = None,
              refs: list[str] | None = None, size: str = '768x1376',
              quality: str = 'high', model: str = DEFAULT_IMAGE_MODEL,
              out: str | None = None, repo_root: str | Path | None = None,
              timeout: float = 600.0, dry_run: bool = False, log=print) -> dict:
    """裸生图（同步；--refs = 参考图编辑；--model 选图片模型，见 vk capabilities）。"""
    text = _prompt_of(prompt, prompt_file)
    refs_p = _resolve_media(refs, '参考图')
    root = Path(repo_root) if repo_root else Path.cwd()
    out_p = Path(out) if out else _default_out('image', 'png')
    if not out_p.is_absolute():
        out_p = Path.cwd() / out_p
    from ..providers import image_backend
    bk = image_backend(model, repo_root=root, log=log)
    if dry_run:
        log(f'[dry-run] model={model} size={size} quality={quality} refs={len(refs_p)}'
            f'（不下单）')
        log('── prompt（原样透传后端）──')
        log(text)
        return {'ok': True, 'dry_run': True, 'model': model, 'prompt': text}
    t0 = time.monotonic()
    job = bk.submit(slot='raw', prompt=text, size=size, quality=quality, model=model,
                    images=[str(p) for p in refs_p], timeout=timeout, request_id=str(out_p))
    bk.fetch(job, out_p)
    kb = out_p.stat().st_size // 1024
    log(f'[ok] {out_p}（{kb}KB，{time.monotonic() - t0:.0f}s）')
    return {'ok': True, 'out': str(out_p), 'model': model, 'size': size,
            'elapsed': round(time.monotonic() - t0, 1)}


def guide_text(repo_root: str | Path | None = None) -> str:
    p = guide_paths(repo_root)
    base_ok, ref_ok = p['base'].exists(), p['ref'].exists()
    lines = [
        '═ vk raw · 视频提示词口径（官方 MiniMax H3 指南摘要；权威原文 = 文末路径）═',
        '',
        '■ 任务类型（vk raw video 按你给的媒体自动推断）：',
        '  无媒体                       → t2va  纯文本',
        '  仅 --first-frame/--last-frame → fl2va  首帧/首末帧（frame_index=0/-1；'
        '输出画幅显式跟随首帧锚图）',
        '  --refs/--video-ref/--audio-ref → ref2va 全参考（prompt 必须写六段）',
        '  keyframe 与 reference 不能混（后端硬约束）——帧锚图进 --refs，prompt 里',
        '  声明 <Picture N> is the first/last frame of [Shot N]（画布工单同款做法）',
        '',
        '■ 参考视频 --video-ref（<Video N>，官方限制 + 引擎实测，全文 vk doc video-reference）：',
        '  ≤3 段；每段 2-15s（1.08s 实测被拒）；总 ≤15s；MP4/MOV + H.264/H.265；',
        '  宽高 [256,5760] 且**必须是 32 的倍数**（720x1280 会 500 shape 错误，704/736 正常）；',
        '  帧率 [23.976,60]；单文件 ≤50MB。工具会自动裁窗/吸尺寸/转 24fps。',
        '  音轨：默认保留（实测会被 1:1 复用进成片，波形相关 0.98）；要模型自己出声',
        '  加 --strip-video-ref-audio。prompt 里用 <Video N> 描述它提供什么',
        '  （＜Video N＞ 与 <Picture N>/<Audio N> 三套编号各自独立、1 基）。',
        '■ t2va/fl2va prompt = 三核心字段（英文）：',
        '  integrated_multimodal_description: [Shot 1] ...',
        '  overall_soundscape: ...',
        '  non_diegetic_music: ...',
        '  i2va（只给首帧）首行固定：For the target video, at 0.00 seconds into the '
        'target video, <Picture 1> (from [Shot 1]) is fully referenced.',
        '  fl2va（首+末帧）首行固定：How the reference pictures align with the target '
        'video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target '
        'video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video.',
        '  （S.SS=总时长两位小数；末帧必须在最后一个 [Shot N] 处到达）',
        '■ ref2va prompt = 六段（英文，按序）：',
        '  subject_definitions:  每个 <Subject N> 一行（是什么 + 来自哪个 <Picture N>；'
        '同一人多图合并一行说明各图提供什么）；<Audio N> 每行一个（绑说话人写 '
        '<Subject N> (Sx)）',
        '  summary:              [task-type] 前缀开头的一段摘要：reference generation / '
        'keyframe completion / video editing / video continuation / audio reuse / '
        'audio reference（多种用 + 组合；只用已定义标签）',
        '  retention_analysis:   每个标签一行 + 固定标记：fully_preserved / '
        'partially_preserved / attribute_transfer / weak_reference；'
        '音频：fully_copy / partially_copy / reference / weak_reference',
        '  detailed_description: 主体（生成任务通常 350-500 词；[Shot 1] 前先一两句定'
        '风格；标签首次清晰出现处描述其特征，后续复用同一标签不重定义）',
        '  overall_soundscape:   ...    non_diegetic_music: ...',
        '',
        '■ 标签规则：<Subject N>=可见主体（人/物/场景/服装/风格/动作）｜<Picture N>=参考'
        '图（1 基=你传图片条件的顺序）｜<Video N>=整片来源视频/结构｜<Audio N>=音频信号；'
        '标签全段同一含义。人物/场景图在 <Subject N> 定义内引用、不建独立 <Picture N> 行'
        '（帧锚/道具/分镜规划图才独立成行：is the first frame of [Shot 1] / is a '
        'storyboard reference for [Shot 1] and [Shot 2]）',
        '■ 镜头：[Shot 1] 无时间戳；后续每镜首句 [Shot N] At 00:0X.XXX, ...（切点严格递增'
        '且在总时长内）；一次 cut 必须引入新信息（只改距离/角度就用运镜）',
        '■ 运镜 = 类型+幅度+速度，写成自然英文动作：Zoom/Push/Pan/Truck/Tilt/Pedestal/'
        'Arc/Tracking/Static/Shake/POV/Roll × (with small|large amplitude) × '
        '(at slow|fast speed)',
        '■ 对白：说话人 (S1)(S2) 按**首个出声顺序**编号、全段复用（合唱 (S1,S2)）；'
        '台词原词照抄进 <d>[Language] ...</d>（不翻译不改写，句末 .? ! 收尾）；'
        '有 <d> 时 <d> 外禁 CJK（0 容忍——<d> 外中文会被复述/烧字）；画外音 = '
        'says in an off-screen voiceover + while his lips remain completely closed；'
        '台词跨切 = <scenetrans> + continues across the cut；被片尾截断 = <cutoff>',
        '■ 画面可见文字（霓虹/招牌/字幕/包装）用英文双引号照抄原文：a red neon sign '
        'reading "营业中" glows above the doorway.',
        '■ overall_soundscape = 1-4 句环境声/物理动作声/非语言人声（对白/歌声不重复'
        '写这里）；non_diegetic_music = 1-3 句观众才听得见的 BGM（配器/速度/动态，'
        '不用抽象情绪词、不解释情绪功能；没有写 N/A）',
        '■ 纪律：正文英文（对白/画面文字保留原语言）；不写一段糊话，按镜头/时间线分段；'
        '2-3s 的镜头放不进去长对白；不要一边要 BGM 一边写「无音乐」；风格名不够具体要'
        '写可见画面质感；身份一致性关键而没有参考图时别要求保脸',
        '■ 否定式（no people / no text / without a product…）会**召唤**被排除物——'
        '正向写「画面是什么」：an unoccupied room / clean surfaces, unmarked packaging',
        '',
        '■ 权威全文（MiniMax H3 官方提示词指南英文原文；仓库注释里的 "ref-en.txt" '
        '= 下面 ref 文件）：',
        f'  base（t2va/i2va/fl2va/l2va）: {p["base"]}'
        + ("" if base_ok else "  ← 分发包缺件，请恢复本技能 docs/h3/ 文件"),
        f'  ref （ref2va 全参考）: {p["ref"]}'
        + ("" if ref_ok else "  ← 分发包缺件，请恢复本技能 docs/h3/ 文件"),
    ]
    return '\n'.join(lines)


__all__ = ['gen_video', 'gen_image', 'guide_text', 'guide_paths']
