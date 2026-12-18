"""本地人设库：data/personas_v2/<编号>/ 一人一档（persona.json + 两张图 + 可选参考音色）。"""
from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Callable

from .gen.defaults import DEFAULT_IMAGE_MODEL
from .model import VOICE_LANGS

LIBRARY = Path('data/personas_v2')
IMAGE_KEYS = ('ref_sheet', 'full_scene')
# 参考音色：一段独立人声（TTS 音色复刻用），与逐字稿必须对应同一个文件
VOICE_REF_FILE = 'voice_ref.wav'
VOICE_REF_MIN_S, VOICE_REF_MAX_S = 3.0, 20.0
SHEET_LAYOUT = ('Three equal white-separated panels: left extreme frontal facial close-up, '
                'the complete face fills about 90 percent of that panel; center frontal '
                'full-body standing portrait including shoes; right rear three-quarter '
                'full-body view showing the back of the hair and clothing. ')
ID_RE = re.compile(r'NP\d{6}')
MAX_IMAGE = 20 * 1024 * 1024
TAG_FIELDS = ('archetype', 'age_band', 'ethnicity', 'occupation', 'outfit')
AGE_BANDS = ('少年', '青年', '中年', '老年')
ETHNICITIES = ('东亚', '东南亚', '南亚', '中东', '欧美', '非裔', '拉美', '混血')
NON_OCCUPATIONS = {'男性', '女性', '主讲', '用户', '街头', '短剧', '同龄消费者'}
# 人设只有两种可用性：可用与停用。新入库即可用，不再有生成后的待检查档位。
STATUSES = ('active', 'retired')


def age_band_for_age(age: int) -> str:
    """统一年龄段：0–17少年、18–35青年、36–59中年、60–110老年。"""
    if type(age) is not int or not 0 <= age <= 110:
        raise ValueError('age须为0–110的整数；未知可留空')
    return '少年' if age < 18 else '青年' if age < 36 else '中年' if age < 60 else '老年'


def metadata_hash(d: dict) -> str:
    record = {key: value for key, value in d.items()
              if not key.startswith('_local_') and key not in ('metadata_hash', 'file', 'canvas_binding', 'match_count')}
    return hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.webp')
AUDIO_SUFFIXES = ('.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg')


def safe_file(root: Path, value: str, allowed: Path,
              suffixes: tuple[str, ...] = IMAGE_SUFFIXES) -> Path:
    """只允许指定可信目录内真实普通文件；不接受 ..、URL、或内部软链逃逸。"""
    raw = Path(value)
    if not value or '..' in raw.parts:
        raise ValueError('图片路径无效：只使用本工单里的文件')
    p = raw if raw.is_absolute() else root / raw
    base = allowed.resolve()
    p = p.resolve(strict=True)
    if not p.is_relative_to(base) or p == base or not p.is_file():
        raise PermissionError('文件不在授权来源目录内')
    if p.suffix.lower() not in suffixes:
        raise ValueError('只支持这些文件类型：' + ' / '.join(x.lstrip('.').upper() for x in suffixes))
    return p


def image_info(p: Path) -> dict:
    from PIL import Image
    if p.stat().st_size > MAX_IMAGE:
        raise ValueError('单张人设图不能超过20MB')
    data = p.read_bytes()
    try:
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
            if w < 128 or h < 128 or w * h > 20_000_000:
                raise ValueError('人设图尺寸须至少128×128，且不超过2000万像素')
            im.verify()
    except (OSError, SyntaxError) as e:
        raise ValueError('图片无法解码，请换用真实图片文件') from e
    return {'sha256': hashlib.sha256(data).hexdigest(), 'width': w, 'height': h}


def validate_spec(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise ValueError('人设输入必须为对象')
    allowed = {'name', 'desc', 'scene', 'voice_desc', 'age', 'gender', 'type',
               'source_alias', 'generation', 'notes', 'reference_voice', *TAG_FIELDS}
    if set(spec) - allowed:
        raise ValueError('不支持的档案字段：' + ', '.join(sorted(set(spec) - allowed)))
    out = {}
    for k in ('name', 'desc', 'scene', 'archetype', 'age_band', 'outfit'):
        value = spec.get(k)
        if not isinstance(value, str) or not value.strip() or len(value) > 4000:
            raise ValueError(f'{k} 必填且须为短文本（最多4000字）')
        out[k] = value.strip()
    for k in ('voice_desc', 'gender', 'source_alias', 'notes', 'ethnicity', 'occupation'):
        value = spec.get(k, '')
        if not isinstance(value, str) or len(value) > 4000:
            raise ValueError(f'{k} 必须为短文本')
        out[k] = value.strip()
    out['type'] = spec.get('type', 'human')
    if not isinstance(out['type'], str) or not out['type'] or len(out['type']) > 50:
        raise ValueError('type 必须为物种名或human')
    if out['age_band'] not in AGE_BANDS:
        raise ValueError('age_band只支持少年/青年/中年/老年')
    if out['type'] == 'human':
        if out['ethnicity'] not in ETHNICITIES:
            raise ValueError('人设ethnicity必填，须使用受控人种设定标签')
        if not out['occupation'] or out['occupation'] in NON_OCCUPATIONS:
            raise ValueError('人设occupation必填；未知填未设定，不能用性别/镜头槽位/场景冒充职业')
    elif out['ethnicity'] or out['occupation']:
        raise ValueError('动物/植物等非人设定的ethnicity与occupation须留空')
    age = spec.get('age')
    if age is not None:
        band = age_band_for_age(age)
        if out['type'] == 'human' and band != out['age_band']:
            raise ValueError('age与age_band不一致')
    out['age'] = age
    ref = spec.get('reference_voice')
    if ref:
        # 音频字节在 set_reference_voice 里落盘；档案里只存可复核的元数据。
        if not isinstance(ref, dict):
            raise ValueError('reference_voice 须为对象')
        text = ref.get('text')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('参考音色必须同时给出这段音频逐字对应的文本（TTS 需要它）')
        if len(text) > 2000:
            raise ValueError('参考音色文本过长（最多2000字）')
        file = ref.get('file')
        if not isinstance(file, str) or not file.strip():
            raise ValueError('参考音色缺少音频文件')
        language = ref.get('language') or 'Chinese'
        if language not in VOICE_LANGS:
            raise ValueError('参考音色 language 只支持 ' + '/'.join(VOICE_LANGS))
        out['reference_voice'] = {'file': file.strip(), 'text': text.strip(),
                                  'seconds': round(float(ref.get('seconds') or 0), 3),
                                  'sample_rate': int(ref.get('sample_rate') or 24000),
                                  'language': language}
    generation = spec.get('generation', {})
    if not isinstance(generation, dict) or len(json.dumps(generation)) > 30000:
        raise ValueError('生成记录过长或格式错误')
    out['generation'] = generation
    return out


# 新建前查重：同类型、同性别人种年龄段、年龄差不超过 SIMILAR_AGE_GAP 的已有角色里，
# 气质设定（archetype）字面重合度 + 同一具体职业加分达到 SIMILAR_SCORE 即视为可复用。
SIMILAR_AGE_GAP = 5
SIMILAR_SCORE = 0.35
SIMILAR_OCCUPATION_BONUS = 0.3


def _bigrams(text: str) -> set[str]:
    text = re.sub(r'[\W_]+', '', text or '')
    return {text[i:i + 2] for i in range(len(text) - 1)}


def similar_personas(spec: dict, candidates, *, limit=3) -> list[dict]:
    """返回与待建设定最像的已有可用角色（附 similarity 与 similar_reason），按相似度降序。"""
    mine = _bigrams(spec['archetype'])
    hits = []
    for d in candidates:
        if d.get('id') == spec.get('id') or d.get('status') != 'active':
            continue
        if (d.get('type') or 'human') != spec['type'] or d.get('age_band') != spec['age_band']:
            continue
        if (d.get('ethnicity') or '') != spec['ethnicity']:
            continue
        if spec['gender'] and d.get('gender') and d['gender'] != spec['gender']:
            continue
        gap = None
        if spec.get('age') is not None and d.get('age') is not None:
            gap = abs(spec['age'] - d['age'])
            if gap > SIMILAR_AGE_GAP:
                continue
        theirs = _bigrams(d.get('archetype', ''))
        # 按较短一方计重合：短设定（如“热心的街坊大姐”）被长设定包含也算像
        overlap = len(mine & theirs) / min(len(mine), len(theirs)) if mine and theirs else 0.0
        same_job = spec['occupation'] not in ('', '未设定') and d.get('occupation') == spec['occupation']
        score = overlap + (SIMILAR_OCCUPATION_BONUS if same_job else 0)
        if score < SIMILAR_SCORE:
            continue
        reason = [f"同为{spec['ethnicity'] or spec['type']}{spec['gender'] or ''}{spec['age_band']}"]
        if gap is not None:
            reason.append('年龄相同' if gap == 0 else f'年龄差 {gap} 岁')
        if same_job:
            reason.append(f"职业都是{spec['occupation']}")
        reason.append(f'气质设定重合约 {round(overlap * 100)}%')
        hits.append({**d, 'similarity': round(score, 2), 'similar_reason': '、'.join(reason)})
    hits.sort(key=lambda d: -d['similarity'])
    return hits[:limit]


def is_library_mirror(base: Path) -> bool:
    """媒体缓存只允许部署同名镜像，拒绝任意外部目录链接。"""
    if not base.is_symlink():
        return False
    try:
        target = base.resolve(strict=True)
    except OSError:
        return False
    return target.is_dir() and target.parts[-len(LIBRARY.parts):] == LIBRARY.parts


class PersonaLibrary:
    """档案与图片都在工作区 data/personas_v2/ 下（一人一个目录），精确取用时实时校验摘要。"""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.base = self.root / LIBRARY
        # 媒体缓存允许部署同名镜像，不接受任意外部写路径。
        if self.base.is_symlink() or not self.base.resolve().is_relative_to(self.root):
            if not is_library_mirror(self.base):
                raise PermissionError(
                    '新人设库必须在当前工作区内（data/personas_v2 只允许镜像到另一工作区的同名库）')

        from .persona_store import PersonaMedia, PersonaStore
        self.store = PersonaStore(self.base)
        self.media = PersonaMedia(self.base, root=self.root)

    def _read(self, identifier: str, *, for_update=False) -> dict | None:
        if not ID_RE.fullmatch(identifier):
            raise ValueError('人设编号格式为NP加六位数字')
        d = self.store.get(identifier, for_update=for_update)
        if d:
            self._verify(identifier, d)
        return d

    def _verify(self, identifier: str, d: dict) -> None:
        """精确取用实时校验媒体，不缓存档案或图片校验结果。"""
        folder = self.base / identifier
        if folder.is_symlink():
            raise PermissionError('人设目录不能使用软链')
        local_images = {}
        for key in IMAGE_KEYS:
            f = self.media.resolve(identifier, key, d['images'][key], d['image_info'][key]['sha256'])
            f = safe_file(self.root, str(f), folder)
            if image_info(f)['sha256'] != d['image_info'][key]['sha256']:
                raise ValueError(f'{identifier} 的 {key} 内容与入库摘要不符')
            local_images[key] = str(LIBRARY / identifier / f.name)
        d['_local_images'] = local_images
        ref = d.get('reference_voice')
        if ref:
            if not isinstance(ref, dict) or not ref.get('text'):
                raise ValueError(f'{identifier} 的参考音色缺少逐字文本')
            f = self.media.resolve(identifier, 'voice', ref.get('file') or '', ref.get('sha256') or '')
            safe_file(self.root, str(f), folder, suffixes=('.wav',))
            d['_local_voice'] = str(LIBRARY / identifier / f.name)

    def records(self) -> list[dict]:
        return self.store.records()

    def count(self) -> int:
        return self.store.count()

    def _save(self, d: dict) -> None:
        self.store.save({key: value for key, value in d.items() if not key.startswith('_local_')})

    def get(self, identifier: str) -> dict | None:
        return self._read(identifier) if ID_RE.fullmatch(identifier) else None

    def search(self, *, terms=(), occupation='', age_band='', ethnicity='', gender='',
               age_min=None, age_max=None, status='active', limit=12, offset=0) -> list[dict]:
        if status not in (*STATUSES, 'all'):
            raise ValueError('status只支持active/retired/all')
        if not 1 <= limit <= 200:
            raise ValueError('limit须在1–200')
        if type(offset) is not int or offset < 0:
            raise ValueError('offset须为不小于0的整数')
        if age_band and age_band not in AGE_BANDS or ethnicity and ethnicity not in ETHNICITIES:
            raise ValueError('年龄段或人种设定标签不在受控枚举中')
        conditions = dict(filters=dict(occupation=occupation, age_band=age_band, ethnicity=ethnicity, gender=gender),
                          age_min=age_min, age_max=age_max, status=status)
        terms = [t for t in terms if t and t.strip()]
        if not terms:
            return self.store.search(**conditions, limit=limit, offset=offset)
        from .persona_search import RANK_FIELDS, rank
        ranked = rank(terms, self.store.search_fields(RANK_FIELDS, **conditions))[offset:offset + limit]
        docs = {d['id']: d for d in self.store.get_many([row['id'] for _, _, row in ranked])}
        return [{**docs[row['id']], 'match_count': hits} for _, hits, row in ranked if row['id'] in docs]

    def import_pair(self, spec: dict, images: dict, *, source: Path, actor: str = '', origin: Path | None = None) -> dict:
        spec = validate_spec(spec)
        source = source.resolve(strict=True)
        if not source.is_dir():
            raise ValueError('来源须为目录')
        if not isinstance(images, dict) or set(images) != set(IMAGE_KEYS):
            raise ValueError('必须提供ref_sheet和full_scene两张图')
        if spec.get('reference_voice'):
            raise ValueError('入库后用参考音色入口提交音频，不接受任意声源 URL')
        paths = {k: safe_file(self.root, str(v), source) for k, v in images.items()}
        infos = {k: image_info(p) for k, p in paths.items()}
        if infos['ref_sheet']['sha256'] == infos['full_scene']['sha256']:
            raise ValueError('两张图不能是同一个文件内容')
        # 幂等指纹按来源、档案和图片内容；不同工单不能冒用同一幂等键。
        # 保存可信的实际来源；workspace 允许是部署已有的仓库根软链。
        source_text = str(origin.resolve() if origin is not None else source)
        fingerprint = hashlib.sha256(json.dumps([source_text, spec, infos], sort_keys=True).encode()).hexdigest()
        with self.store.transaction(allocation=True):
            old = self.store.find('content_hash', fingerprint)
            if old:
                self._verify(old['id'], old)
                return old
            if spec['source_alias'] and self.store.find('source_alias', spec['source_alias']):
                raise ValueError('迁移别名已绑定其他内容；不能覆盖已锁定身份')
            identifier = f'NP{self.store.next_number():06d}'
            if not ID_RE.fullmatch(identifier):
                raise ValueError('人设编号空间已用完')
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc).isoformat()
            urls = {key: self.media.upload(identifier, key, path, infos[key]['sha256'])
                    for key, path in paths.items()}
            d = {'schema_version': 1, 'id': identifier, **spec, 'status': 'active',
                 'images': urls, 'image_info': infos, 'source': source_text,
                 'owner': actor, 'created_at': now, 'updated_at': now,
                 'content_hash': fingerprint}
            self.store.save(d, insert=True)
            self._verify(identifier, d)
            return d

    def update_tags(self, identifier: str, tags: dict, note: str, *, actor='',
                    source: Path | None = None, expected_hash='') -> dict:
        """共用元数据写入口：只改五个标签，保留图/编号/状态/声源/原始生成记录。"""
        if not isinstance(tags, dict) or set(tags) != set(TAG_FIELDS):
            raise ValueError('标签更新须且只能提供五个规范字段')
        if not isinstance(note, str) or not note.strip() or len(note) > 2000:
            raise ValueError('须给出真实打标依据（最多2000字）')
        with self.store.transaction():
            d = self._read(identifier, for_update=True)
            if not d:
                raise ValueError('人设不存在')
            if source is not None and (d['source'] != str(source.resolve()) or d.get('owner') != actor):
                raise PermissionError('只能更新本执行创建的人设标签')
            if expected_hash and metadata_hash(d) != expected_hash:
                raise ValueError('档案在打标期间已改变，请重新核对，不能覆盖并发修改')
            spec = {k: d[k] for k in ('name', 'desc', 'scene', 'voice_desc', 'age', 'gender',
                                      'type', 'source_alias', 'generation', 'notes',
                                      'reference_voice') if k in d}
            normalized = validate_spec({**spec, **tags})
            if 'role' not in d and all(d.get(k) == normalized[k] for k in TAG_FIELDS):
                return d  # 相同标签重试不改变时间和幂等记录
            from datetime import datetime, timezone
            d.pop('role', None)
            d.update({k: normalized[k] for k in TAG_FIELDS})
            d.update(updated_at=datetime.now(timezone.utc).isoformat(),
                     tagging={'method': 'reviewed_metadata', 'note': note.strip(), 'actor': actor})
            self._save(d)
            return d

    def set_reference_voice(self, identifier: str, audio: Path | str, text: str, *,
                            language: str = 'Chinese', actor: str = '', source: Path | None = None,
                            convert=None) -> dict:
        """写入参考音色：一段人声 + 与它逐字对应的文本（TTS 复刻的必需输入）。

        音频统一转成 24kHz 单声道 WAV 存入人设目录；文本不能为空、不能是转写的
        前几句——音画不对齐时 声音复刻会复读参考音尾巴。
        """
        if not isinstance(text, str) or not text.strip():
            raise ValueError('参考音色必须给出与音频逐字对应的文本')
        if len(text) > 2000:
            raise ValueError('参考音色文本过长（最多2000字）')
        if language not in VOICE_LANGS:
            raise ValueError('参考音色 language 只支持 ' + '/'.join(VOICE_LANGS))
        audio_path = Path(audio)
        if not audio_path.is_file() or audio_path.stat().st_size > MAX_IMAGE:
            raise ValueError('参考音色音频不存在或超过20MB')
        from .media import probe
        with self.store.transaction():
            d = self._read(identifier, for_update=True)
            if not d:
                raise ValueError('人设不存在')
            if source is not None and (d['source'] != str(source.resolve()) or d.get('owner') != actor):
                raise PermissionError('只能修改本执行创建的人设音色')
            stage = Path(tempfile.mkdtemp(prefix='persona-voice-'))
            try:
                target = stage / VOICE_REF_FILE
                if convert:
                    content, seconds = convert(audio_path)
                    target.write_bytes(content)
                else:
                    from .media import run
                    run(['ffmpeg', '-v', 'error', '-y', '-i', str(audio_path), '-t', '21',
                         '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(target)], timeout=60)
                    seconds = round(probe(target).duration, 3)
                if not VOICE_REF_MIN_S <= seconds <= VOICE_REF_MAX_S:
                    raise ValueError(f'参考音色须 {VOICE_REF_MIN_S:g}–{VOICE_REF_MAX_S:g}s（当前 {seconds:g}s）')
                from datetime import datetime, timezone
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                url = self.media.upload(identifier, 'voice', target, digest)
                d.update(reference_voice={'file': url, 'sha256': digest, 'text': text.strip(),
                                          'seconds': seconds, 'sample_rate': 24000,
                                          'language': language},
                         updated_at=datetime.now(timezone.utc).isoformat())
                # 新音色还没落到本地缓存，别把上一版的缓存路径当成它的
                d.pop('_local_voice', None)
                if actor:
                    d['reference_voice']['added_by'] = actor
                self._save(d)
            finally:
                import shutil
                if stage.exists():
                    shutil.rmtree(stage)
            return d

    def clear_reference_voice(self, identifier: str, *, actor: str = '', source: Path | None = None) -> dict:
        from datetime import datetime, timezone
        with self.store.transaction():
            d = self._read(identifier, for_update=True)
            if not d:
                raise ValueError('人设不存在')
            if source is not None and (d['source'] != str(source.resolve()) or d.get('owner') != actor):
                raise PermissionError('只能修改本执行创建的人设音色')
            d.pop('reference_voice', None)
            d.pop('_local_voice', None)
            d['updated_at'] = datetime.now(timezone.utc).isoformat()
            if actor:
                d['reference_voice_removed_by'] = actor
            self._save(d)
            return d

    def set_status(self, identifier: str, status: str, note: str, *, actor='', source: Path | None = None) -> dict:
        if status not in STATUSES or not note.strip() or len(note) > 2000:
            raise ValueError('状态须为active/retired，并给出说明（最多2000字）')
        with self.store.transaction():
            d = self._read(identifier, for_update=True)
            if not d:
                raise ValueError('人设不存在')
            if source is not None and (d['source'] != str(source.resolve()) or d.get('owner') != actor):
                raise PermissionError('只能修改本执行创建的人设状态')
            from datetime import datetime, timezone
            d.update(status=status, review_note=note.strip(), reviewed_by=actor,
                     updated_at=datetime.now(timezone.utc).isoformat())
            self._save(d)
            return d


def result_view(d: dict, view='ref_sheet') -> dict:
    if view not in IMAGE_KEYS:
        raise ValueError('view只支持ref_sheet/full_scene')
    ref = d.get('reference_voice') or {}
    file = (d.get('_local_images') or {}).get(view)
    if file is None and d.get('canvas_binding', {}).get('file') == d.get('file'):
        # 既有画布绑定的本地缓存路径：早期的内容寻址名与现在的固定名都认
        name = Path(d.get('file') or '').name
        file = d.get('file') if name.startswith((view + '-', view + '.')) else None
    file = file or d['images'][view]
    binding = {'file': file, 'identity': d['desc'],
               'scene': d['scene'], 'timbre': d['voice_desc'], 'persona_id': d['id']}
    if ref:
        binding['timbre_ref_audio'] = (d.get('_local_voice')
                                      or d.get('canvas_binding', {}).get('timbre_ref_audio') or ref['file'])
        binding['timbre_ref_text'] = ref['text']
    record = {key: value for key, value in d.items() if not key.startswith('_local_')}
    return {**record, 'metadata_hash': metadata_hash(d), 'file': file, 'canvas_binding': binding}


def _create_pair(root: Path, job: Path, spec: dict, *, ref_sheet='', full_scene='',
                reference='', generate: Callable | None = None, publish: Callable | None = None) -> dict:
    """现成两图不抽卡；只补缺图。供应商/等待复用rawgen，最终由统一库入库。"""
    spec = validate_spec(spec)
    if spec['type'] == 'human' and spec['age_band'] == '少年':
        raise ValueError('当前人物生成仅支持成年人；少年仅供存量图片归档，不生成未成年带货人设')
    job = job.resolve(strict=True)
    if not job.is_relative_to((root / 'production/jobs').resolve()) or job == (root / 'production/jobs').resolve():
        raise PermissionError('创建人设必须绑定当前工单目录')
    supplied = {}
    for key, value in [('ref_sheet', ref_sheet), ('full_scene', full_scene), ('reference', reference)]:
        if value:
            p = safe_file(root, value, job)
            image_info(p)
            supplied[key] = p
    digest = hashlib.sha256(json.dumps([spec, {k: image_info(v)['sha256'] for k, v in supplied.items()}], sort_keys=True).encode()).hexdigest()[:20]
    work = job / 'assets' / ('persona-' + digest)
    if work.is_symlink() or not work.resolve().is_relative_to(job):
        raise PermissionError('人设生成工作目录不允许软链')
    work.mkdir(parents=True, exist_ok=True)
    if generate is None:
        from .gen.rawgen import gen_image
        generate = gen_image
    paths = {}
    generation = {}
    # 设定标签明确进入提示词；职业是虚构角色设定，不是资质证明。
    subject = ('adult human' if spec['type'] == 'human' else spec['type'])
    identity = spec['desc'] + '. Character archetype: ' + spec['archetype'] + '. Default outfit: ' + spec['outfit']
    if spec['type'] == 'human':
        identity += '. Age band: ' + spec['age_band'] + '; ethnicity setting: ' + spec['ethnicity']
        if spec['occupation'] != '未设定':
            identity += '; fictional occupation setting: ' + spec['occupation'] + ', not a verified credential'
    # 原图不可见的鞋/背面为设计候选，不靠全局字段猜测旧身份。
    prompts = {
        'ref_sheet': ('Photorealistic casting reference sheet of the exact same ' + subject + ', ' + identity + '. ' + SHEET_LAYOUT +
                      'Preserve the same facial proportions, apparent age, hair and outfit in all panels; relaxed closed-mouth baseline, real skin pores and fabric texture, soft even light, plain unprinted white background.'),
        'full_scene': ('Photorealistic everyday portrait of the exact same ' + subject + ' from the reference, ' + identity + '. In ' + spec['scene'] +
                       '. One chest-up speaker, shoulders visible, comfortable headroom, relaxed closed-mouth expression, realistic skin and everyday color; preserve face, hair and outfit from the reference and match the room lighting.')}
    for key in IMAGE_KEYS:
        if key in supplied:
            paths[key] = supplied[key]
            generation[key] = {'operation': 'reuse', **image_info(supplied[key]), 'original_prompt': None}
            continue
        output = work / (key + '.png')
        if output.is_symlink():
            raise PermissionError('生成输出不能使用软链')
        if output.exists():
            try:
                image_info(output)
            except ValueError:
                output.unlink()  # 仅清理本请求的损坏输出，重试只补这一张
        if not output.exists():
            # 有带景旧图先用旧图锁身份；口播合成以已完成身份板为参考。
            refs = [str(supplied['full_scene'])] if key == 'ref_sheet' and 'full_scene' in supplied else []
            if not refs and 'reference' in supplied:
                refs = [str(supplied['reference'])]
            if key == 'full_scene':
                refs = [str(paths['ref_sheet'])]
            generated = generate(prompt=prompts[key], refs=refs, size='1568x672' if key == 'ref_sheet' else '768x1376',
                                 quality='high', model=DEFAULT_IMAGE_MODEL, out=str(output), repo_root=root)
            if not generated.get('ok'):
                raise ValueError('人设图片生成未完成；保留已有图，重跑同一命令只补缺图')
            image_info(output)
        paths[key] = output
        generation[key] = {'operation': 'generate', 'prompt': prompts[key], 'model': DEFAULT_IMAGE_MODEL}
    spec['generation'] = generation
    if publish:
        return publish(spec, {k: str(p) for k, p in paths.items()})
    return PersonaLibrary(root).import_pair(spec, {k: str(p) for k, p in paths.items()}, source=job)


def create_pair(root: Path, job: Path, spec: dict, **kwargs) -> dict:
    # 同一工单的重复创建串行，避免相同输出路径同时下单；锁不是等待轮询器。
    job = job.resolve(strict=True)
    base = (root / 'production/jobs').resolve()
    if job == base or not job.is_relative_to(base):
        raise PermissionError('创建人设必须绑定当前工单目录')
    assets = job / 'assets'
    if assets.is_symlink() or not assets.resolve().is_relative_to(job):
        raise PermissionError('工单assets不能逃出当前工单')
    assets.mkdir(exist_ok=True)
    key = hashlib.sha256(json.dumps(validate_spec(spec), sort_keys=True).encode()).hexdigest()[:20]
    fd = os.open(assets / ('.persona-create-' + key + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return _create_pair(root, job, spec, **kwargs)
    finally:
        os.close(fd)
