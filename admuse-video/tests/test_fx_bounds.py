"""Regression: out-of-bounds FX must fail `vk check` with shot + field."""
from __future__ import annotations

from videokit.guards.static import check_fx_bounds
from videokit.model import Fx, Project, Seconds, Shot, Voice, word


def _project(top: float) -> Project:
    return Project(
        title='bounds',
        voices=[Voice(key='n', voice_type='female-shaonv')],
        shots=[Shot(id='S01', source='x.mp4', voice='tts_broll', speaker='n',
                    text='第二拍')],
        fx=[Fx(id='OOB', kind='floatcard', start=word('S01', '第二拍'),
               duration=Seconds(2.0),
               data={'title': '越界浮卡', 'top': top})],
    )


def test_floatcard_above_canvas_reports_shot_and_field():
    findings = check_fx_bounds(_project(1900))
    assert len(findings) == 1
    finding = findings[0]
    assert finding.code == 'FX.bounds'
    assert '镜头 S01' in finding.msg
    assert 'data.top=1900' in finding.msg


def test_floatcard_inside_canvas_is_clean():
    assert check_fx_bounds(_project(1000)) == []


def test_floatcard_negative_top_reports_shot_and_field():
    findings = check_fx_bounds(_project(-2))
    assert len(findings) == 1
    assert '镜头 S01' in findings[0].msg
    assert 'data.top=-2' in findings[0].msg
