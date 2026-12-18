#!/usr/bin/env python3
"""将用户有权使用的本地口播参考清单整理为 JSON 和逐句 Markdown。"""
import argparse
import json
import re
from pathlib import Path


def sentences(text):
    return [s.strip() for s in re.findall(r'[^。！？!?；;，,]+[。！？!?；;，,]?', text) if s.strip()]


def import_candidates(path, out):
    data = json.loads(path.read_text(encoding='utf-8'))
    rows = data.get('candidates') if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        raise ValueError('清单应为非空数组，或含 candidates 数组的对象')
    candidates = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('每条候选必须是对象')
        text = row.get('asr_text')
        key = row.get('md5')
        if not isinstance(text, str) or not sentences(text) or not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError('每条候选需要非空 asr_text 与唯一 md5（也可填本地参考 ID）')
        seen.add(key)
        candidates.append(dict(md5=key, asr_text=text, sentences=sentences(text),
                               asset_name=row.get('asset_name') or '', advertiser_name=row.get('advertiser_name') or ''))
    out.mkdir(parents=True, exist_ok=True)
    (out / 'candidates.json').write_text(json.dumps({'candidates': candidates}, ensure_ascii=False, indent=2), encoding='utf-8')
    md = ['# 授权口播参考']
    for c in candidates:
        md.extend(['', f'## {c["md5"]} · {c["asset_name"]}', *[f'{i}. {s}' for i, s in enumerate(c['sentences'], 1)]])
    (out / 'candidates.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    return candidates


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('job', type=Path)
    ap.add_argument('--candidates-json', type=Path, required=True)
    args = ap.parse_args()
    out = args.job / 'assets/ref'
    try:
        rows = import_candidates(args.candidates_json, out)
    except (OSError, ValueError) as err:
        ap.error(str(err))
    print(f'{len(rows)} 条参考 → {out}')


if __name__ == '__main__':
    main()
