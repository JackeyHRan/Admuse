"""会话素材聚合的文件边界、去重与分页回归。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import common, media_access, sandbox, session_media, store


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for module in (common, sandbox, media_access):
        monkeypatch.setattr(module, 'ROOT', tmp_path)
    monkeypatch.setattr(common, '_ROOT_S', str(tmp_path) + '/')
    monkeypatch.setattr(common, '_ROOT_ALIASES', [])
    monkeypatch.setattr(common, '_ROOT_LINKS', [])
    monkeypatch.setattr(common, '_ROOT_LINK_TARGETS', {})
    monkeypatch.setattr(store, 'JOBS_DIR', tmp_path / 'production/jobs')
    monkeypatch.setattr(store, '_JOB_DIR_INDEX', {})
    monkeypatch.setattr(common, 'UPLOADS_DIR', tmp_path / 'production/studio/uploads')
    sd = tmp_path / 'production/studio/sessions/261127-1407-7258'
    sd.mkdir(parents=True)
    monkeypatch.setattr(common, 'session_dir', lambda sid: sd if sid == sd.name else None)
    job = 'vk-261127-1407-7258'
    d = store.JOBS_DIR / job
    d.mkdir(parents=True)
    return tmp_path, d, sd, {'id': sd.name, 'job_tag': job, 'jobs': [job]}


def put(path, data=b'media'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def names(result):
    return {r['name'] for r in result['items']}


def test_collects_three_media_types_without_deliveries_or_caches(workspace):
    root, d, sd, meta = workspace
    put(d / 'assets/reference/source.mp4')
    put(d / 'rea/shots/frame.jpg')
    put(d / 'rea/audio/original.wav')
    put(sd / 'work/analysis/plot.png')
    put(root / f'production/studio/uploads/{sd.name}/upload.png')
    for name in ['output/final.mp4', 'clips/shot.mp4', '.vk/cache.mp4',
                 '.trash/old.mp4', 'rea/report.json', 'assets/credentials/private.png']:
        put(d / name)
    put(sd / 'work/previews/frame-copy.jpg')
    assert names(session_media.list_media(d.name, [meta], 'video')) == {'source.mp4'}
    assert names(session_media.list_media(d.name, [meta], 'audio')) == {'original.wav'}
    assert names(session_media.list_media(d.name, [meta], 'image')) == {'frame.jpg', 'plot.png', 'upload.png'}


def test_explicit_shared_reference_is_included_but_library_is_not_scanned(workspace):
    root, d, sd, meta = workspace
    reference = put(root / 'assets/scenes/used.png')
    put(root / 'assets/scenes/not-used.png')
    e = {'type': 'tool', 'name': 'read', 'args': {'path': str(reference.relative_to(root))}}
    (sd / 'events.jsonl').write_text(json.dumps(e) + '\n')
    assert names(session_media.list_media(d.name, [meta], 'image')) == {'used.png'}


def test_excludes_current_timeline_sources_and_registered_deliveries(workspace, monkeypatch):
    root, d, sd, meta = workspace
    used = put(d / 'assets/code/used.mp4')
    put(d / 'assets/code/trial.mp4')
    put(d / 'custom-final.mp4')
    (d / 'manifest.json').write_text(json.dumps({'master': 'custom-final.mp4', 'versions': [{'key': 'v1', 'run': 'run1'}]}))
    monkeypatch.setattr(common, 'find_data_file', lambda d: None)
    monkeypatch.setattr(store, '_job_timeline', lambda *args: {'shots': [{'src': str(used.relative_to(root))}]})
    assert names(session_media.list_media(d.name, [meta], 'video')) == {'trial.mp4'}


def test_symlinks_cannot_expand_scan_to_other_directories(workspace):
    root, d, sd, meta = workspace
    secret = put(root / 'private/secret.jpg')
    (d / 'leak').symlink_to(secret.parent, target_is_directory=True)
    (d / 'leak.jpg').symlink_to(secret)
    assert session_media.list_media(d.name, [meta], 'image')['total'] == 0
    (store.JOBS_DIR / 'J212').symlink_to(d, target_is_directory=True)
    with pytest.raises(FileNotFoundError):
        session_media.list_media('J212', [], 'image')


def test_linked_session_jobs_pagination_and_hardlink_dedup(workspace):
    root, d, sd, meta = workspace
    a = put(d / 'assets/a.jpg')
    (d / 'assets/copy.jpg').hardlink_to(a)
    put(d / 'assets/b.jpg')
    other = store.JOBS_DIR / 'J210'
    put(other / 'assets/c.jpg')
    meta['jobs'].append('J210')
    first = session_media.list_media(d.name, [meta], 'image', limit=2)
    second = session_media.list_media(d.name, [meta], 'image', offset=2, limit=2)
    assert first['total'] == 3
    assert first['has_more'] is True
    assert second['has_more'] is False
    assert len(first['items']) == 2 and len(second['items']) == 1
    assert not {r['path'] for r in first['items']} & {r['path'] for r in second['items']}


def test_invalid_scope_and_bounded_scan(workspace, monkeypatch):
    root, d, sd, meta = workspace
    with pytest.raises(FileNotFoundError):
        session_media.list_media('../outside', [meta], 'image')
    with pytest.raises(ValueError):
        session_media.list_media(d.name, [meta], 'document')
    for n in range(5):
        put(d / f'{n}.jpg')
    monkeypatch.setattr(session_media, '_MAX_ENTRIES', 2)
    assert session_media.list_media(d.name, [meta], 'image')['truncated'] is True


def test_grouped_paths_and_incomplete_event_history(workspace, monkeypatch):
    root, d, sd, meta = workspace
    grouped = store.JOBS_DIR / 'api/J220'
    put(grouped / 'assets/scene.png')
    meta['jobs'].append('J220')
    result = session_media.list_media(d.name, [meta], 'image')
    assert result['items'][0]['path'] == 'production/jobs/api/J220/assets/scene.png'
    (sd / 'events.jsonl').write_text(json.dumps({'type': 'user', 'text': 'a' * 200}) + '\n')
    monkeypatch.setattr(session_media, '_MAX_EVENTS_BYTES', 80)
    assert session_media.list_media(d.name, [meta], 'image')['truncated'] is True
