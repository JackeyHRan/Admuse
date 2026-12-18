"""左右对比播放器的统一进度和短视频末帧回归。"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / 'frontend'


@pytest.mark.skipif(
    shutil.which('node') is None or not (FRONTEND / 'node_modules/typescript/package.json').is_file(),
    reason='needs node + frontend deps (cd frontend && npm ci)')
def test_comparison_timing_and_choices():
    script = r'''
const fs = require('node:fs');
const ts = require(process.argv[1]);
const source = fs.readFileSync(process.argv[2], 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const module = { exports: {} };
new Function('exports', 'module', code)(module.exports, module);
const { comparisonTime, finiteDuration, seekComparison } = module.exports;
const assert = require('node:assert/strict');
assert.equal(finiteDuration(Infinity), 0);
assert.equal(finiteDuration(21.25), 21.25);
assert.equal(finiteDuration(-1), 0);
assert.equal(comparisonTime(15, 5), 5);
assert.equal(comparisonTime(-3, 20), 0);
assert.equal(comparisonTime(NaN, 20), 0);
const nodes = [5, 20, 100].map(duration => ({ duration, currentTime: 0, seeking: false, pauseCount: 0, pause() { this.pauseCount++; } }));
seekComparison(nodes, 12, true);
assert.deepEqual(nodes.map(v => v.currentTime), [5, 12, 12]);
assert.equal(nodes[0].pauseCount, 1);
seekComparison(nodes, 2, true);
assert.deepEqual(nodes.map(v => v.currentTime), [2, 2, 2]);
nodes[1].seeking = true;
seekComparison(nodes, 15);
assert.equal(nodes[1].currentTime, 2);
seekComparison(nodes, 15, true);
assert.equal(nodes[1].currentTime, 15);
seekComparison(nodes, 100, true);
assert.deepEqual(nodes.map(v => v.currentTime), [5, 20, 100]);
console.log(JSON.stringify({ passed: true }));
'''
    result = subprocess.run([
        'node', '-e', script,
        str(FRONTEND / 'node_modules/typescript'),
        str(FRONTEND / 'src/lib/videoCompare.ts'),
    ], capture_output=True, text=True, timeout=30, check=True)
    assert json.loads(result.stdout)['passed'] is True
