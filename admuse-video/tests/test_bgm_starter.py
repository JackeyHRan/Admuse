from contextlib import closing
import sqlite3

from videokit.lookup import connect_bgm, resolve_bgm_id, search_bgm


def test_clean_workspace_has_starter_bgm(tmp_path, monkeypatch):
    monkeypatch.delenv('VK_LIBRARY_ROOT', raising=False)
    with closing(connect_bgm(tmp_path)) as db:
        tracks = search_bgm(db, tmp_path, [], limit=150)
        results = search_bgm(db, tmp_path, ['情感纠葛'], limit=150)
    assert len({track['bgm_id'] for track in tracks}) == 150
    assert results and all('情感纠葛' in track['db']['tags'] for track in results)
    first = tracks[0]
    assert resolve_bgm_id(first['bgm_id'], tmp_path) == first['path']
    assert not (tmp_path / 'data').exists()


def test_existing_bgm_library_takes_precedence(tmp_path, monkeypatch):
    library = tmp_path / 'custom'
    db_path = library / 'data' / 'library.db'
    db_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute('CREATE TABLE sfx_files (sfx_id TEXT PRIMARY KEY)')
        db.execute('CREATE TABLE bgm_files (bgm_id TEXT PRIMARY KEY, source_url TEXT)')
    monkeypatch.setenv('VK_LIBRARY_ROOT', str(library))

    with closing(connect_bgm(tmp_path)) as db:
        assert db.execute('SELECT COUNT(*) FROM bgm_files').fetchone()[0] == 150
    with closing(sqlite3.connect(db_path)) as db, db:
        assert db.execute('SELECT COUNT(*) FROM bgm_files').fetchone()[0] == 0
        db.execute('INSERT INTO bgm_files VALUES (?, ?)', ('bgm_custom', 'https://example.com/custom.mp3'))

    with closing(connect_bgm(tmp_path)) as db:
        assert db.execute('SELECT COUNT(*) FROM bgm_files').fetchone()[0] == 1
    assert resolve_bgm_id('bgm_custom', tmp_path) == 'https://example.com/custom.mp3'
