import json
import re
import shutil
from pathlib import Path

import pytest

from videokit import samples
from videokit.cli import main
from videokit.gen.vault import Vault
from videokit.pipeline.compile import CompileError


SAMPLE_ID = 'vk-261201-1652-35b6'
LIBRARY = Path(__file__).resolve().parents[1]


def _register_sample(root, sample_id):
    folder = root / 'samples' / 'canvas' / sample_id
    folder.mkdir(parents=True)
    code = folder / f'{sample_id}.py'
    index = root / 'samples' / 'index'
    index.mkdir(parents=True, exist_ok=True)
    (index / f'{sample_id}.json').write_text(json.dumps({
        'id': sample_id, 'code': code.relative_to(root).as_posix(),
    }), encoding='utf-8')
    return code


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(samples, 'skill_root', lambda: tmp_path)
    monkeypatch.setenv('VK_WORKSPACE_ROOT', str(tmp_path))
    monkeypatch.delenv('VK_WORK', raising=False)
    return tmp_path


def test_handheld_lookup_distinguishes_source_paths_from_missing_shots(library, capsys):
    code = _register_sample(library, SAMPLE_ID)
    shutil.copyfile(LIBRARY / code.relative_to(library), code)

    assert main(['lookup', 'sample', '--get', SAMPLE_ID]) == 0
    out = capsys.readouterr().out
    assert '未发现缺失的固定素材路径' in out
    assert '尚无素材：S01、S02' in out
    assert '可直接渲染' not in out
    assert not (code.parent / '.vk').exists()

    assert main(['lookup', 'sample', '--get', SAMPLE_ID, '--json']) == 0
    row = json.loads(capsys.readouterr().out)
    assert row['missing'] == []
    assert row['shot_media'] == {'pending': ['S01', 'S02'], 'missing': {}, 'remote': []}

    with pytest.raises(CompileError, match='镜头 S01 还没有视频素材'):
        main(['compile', str(code)])


def test_lookup_checks_only_selected_takes_and_explicit_sources(library, capsys):
    sample_id = 'mixed'
    code = _register_sample(library, sample_id)
    code.write_text('''from videokit.model import Project, Seconds, Shot
PROJECT = Project(title='Mixed', shots=[
    Shot(id='S01', kind='broll', action='Show a landscape.', duration=Seconds(5)),
    Shot(id='S02', kind='broll', source='clips/empty.mp4'),
    Shot(id='S03', kind='broll', source='https://example.invalid/clip.mp4'),
    Shot(id='S04', kind='blank', duration_hint=Seconds(1)),
    Shot(id='S05', kind='broll', source='clips/on-disk.mp4'),
])
''', encoding='utf-8')
    # A directory named like a file cannot be used as a shot source.
    (code.parent / 'clips' / 'empty.mp4').mkdir(parents=True)
    (code.parent / 'clips' / 'on-disk.mp4').write_bytes(b'local media')
    take_input = library / 'take.mp4'
    take_input.write_bytes(b'generated media')
    slot = Vault(code.parent / '.vk' / sample_id / 'vault').slot('S01')
    take = slot.add(take_input)
    manifest = slot.root / 'slot.json'
    metadata = json.loads(manifest.read_text(encoding='utf-8'))
    metadata['active'] = None
    manifest.write_text(json.dumps(metadata), encoding='utf-8')
    args = ['lookup', 'sample', '--get', sample_id, '--json']

    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)['shot_media'] == {
        'pending': ['S01'], 'missing': {'S02': 'clips/empty.mp4'}, 'remote': ['S03'],
    }

    slot.activate(take.tid)
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)['shot_media']['pending'] == []

    Path(take.file).unlink()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)['shot_media']['pending'] == ['S01']


def test_sample_list_does_not_load_canvas_and_broken_detail_is_unverified(library, capsys):
    code = _register_sample(library, 'broken')
    code.write_text('raise RuntimeError("broken canvas")', encoding='utf-8')
    assert main(['lookup', 'sample', '--json']) == 0
    row, = json.loads(capsys.readouterr().out)
    assert 'shot_media' not in row
    assert main(['lookup', 'sample', '--get', 'broken']) == 0
    out = capsys.readouterr().out
    assert '未确认镜头素材' in out
    assert '可直接渲染' not in out


def test_lookup_does_not_load_code_outside_bundled_sample_directory(library, capsys):
    code = _register_sample(library, 'external')
    other = library / 'other.py'
    other.write_text('raise SystemExit("should not run")', encoding='utf-8')
    code.symlink_to(other)
    assert main(['lookup', 'sample', '--get', 'external', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['shot_media'] is None


def test_blank_canvas_does_not_need_a_video_source(library, capsys):
    code = _register_sample(library, 'blank')
    code.write_text('''from videokit.model import Project, Seconds, Shot
PROJECT = Project(title='Blank', shots=[Shot(id='Blank', kind='blank', duration_hint=Seconds(2))])
''', encoding='utf-8')
    assert main(['lookup', 'sample', '--get', 'blank', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['shot_media'] == {
        'pending': [], 'missing': {}, 'remote': [],
    }


def test_bundled_sample_industries_match_documented_enum():
    doc = (LIBRARY / 'docs' / 'asset-search.md').read_text(encoding='utf-8')
    section = doc.split('## 按行业查样本', 1)[1].split('\n## ', 1)[0]
    industry_tags = set(re.findall(r'^\| `([^`]+)` \|', section, re.M))
    assert industry_tags
    used = set()
    for entry in samples.load_entries(LIBRARY):
        tags = entry['tags']
        assert [tag for tag in tags if tag in industry_tags] == tags[:1], entry['id']
        assert tags, entry['id']
        used.add(tags[0])
    assert used == industry_tags


def test_lookup_filters_bundled_samples_by_industry(capsys, monkeypatch):
    monkeypatch.setattr(samples, 'skill_root', lambda: LIBRARY)
    assert main(['lookup', 'sample', '--tag', '家居日用', '--json']) == 0
    rows = json.loads(capsys.readouterr().out)
    assert all('家居日用' in row['tags'] for row in rows)
    assert SAMPLE_ID in {row['id'] for row in rows}


def test_sample_lookup_public_keys(library, capsys):
    for sid, name in [('first', '手持商品演示'), ('second', '桌面特写')]:
        _register_sample(library, sid)
        path = library / 'samples' / 'index' / f'{sid}.json'
        entry = json.loads(path.read_text())
        entry.update(note=name, tags=['商品', '手持种草' if sid == 'first' else '桌拍'],
                     name_en='Handheld product demo' if sid == 'first' else 'Tabletop close-up',
                     tags_en=['Products', 'Handheld UGC' if sid == 'first' else 'Tabletop shot'])
        path.write_text(json.dumps(entry))

    assert main(['lookup', 'sample', '--tag', '手持种草']) == 0
    text = capsys.readouterr().out
    assert '手持商品演示' in text and 'first' not in text
    for term in ['手持种草', '手持商品演示']:
        assert main(['lookup', 'sample', '--get', term, '--json']) == 0
        assert json.loads(capsys.readouterr().out)['id'] == 'first'
    assert main(['lookup', 'sample', '--get', '手持种草']) == 0
    assert 'first' not in capsys.readouterr().out
    for term in ['商品', '手持', '不存在', 'Products', 'Handheld']:
        assert main(['lookup', 'sample', '--get', term]) == 1
    capsys.readouterr()

    for term in ['Handheld product demo', 'handheld ugc']:
        assert main(['lookup', 'sample', '--get', term, '--json']) == 0
        row = json.loads(capsys.readouterr().out)
        assert row['id'] == 'first' and row['name_en'] == 'Handheld product demo'
        assert 'Handheld UGC' in row['tags_en']
    for args in [['--tag', 'Handheld UGC'], ['Handheld product']]:
        assert main(['lookup', 'sample', *args, '--json']) == 0
        assert [row['id'] for row in json.loads(capsys.readouterr().out)] == ['first']


def test_bundled_catalog_english_tags_resolve_to_the_linked_sample(monkeypatch):
    from videokit.lookup import search_samples

    monkeypatch.setattr(samples, 'skill_root', lambda: LIBRARY)
    rows = search_samples()
    by_id = {row['id']: row for row in rows}
    catalog = (LIBRARY / 'samples' / 'CATALOG.md').read_text(encoding='utf-8')
    links = re.findall(r'^\| ([^|]+) \| `([^`]+)` / `([^`]+)` .*\(canvas/([^/]+)/', catalog, re.M)
    assert {sid for _, _, _, sid in links} == by_id.keys()
    for name, english, chinese, sid in links:
        row = by_id[sid]
        assert row['name_en'] == name
        assert english in row['tags_en'] and chinese in row['tags']
        matches = [r['id'] for r in rows if english.casefold() in {r['name_en'].casefold(), *(tag.casefold() for tag in r['tags_en'])}]
        assert matches == [sid], english
