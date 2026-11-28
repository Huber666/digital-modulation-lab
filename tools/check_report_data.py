"""重新计算报告案例，并用独立闭式公式复核二元理论曲线。"""
from pathlib import Path
import json
import math
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modlab.core import Config, simulate  # noqa: E402

data = json.loads((ROOT / 'docs/report-assets/data.json').read_text('utf8'))
count = 0
for name in ['standard', 'constellations', 'channel', 'noise_eyes', 'phase', 'pulse', 'sync', 'multipath']:
    cases = [data[name]] if name == 'standard' else data[name]
    for case in cases:
        result = simulate(Config(**case['config']))
        assert result.metrics == case['metrics'], name
        m = result.metrics
        assert m['ber'] == m['errors'] / m['bits']
        assert math.isclose(m['spectral_efficiency'], m['bit_rate'] / m['bandwidth_hz'])
        count += 1
theory_count = 0
for r in data['ber']:
    assert r['ber'] == r['errors'] / r['bits']
    assert r['ci_low'] - 1e-15 <= r['ber'] <= r['ci_high'] + 1e-15
    if r['name'] in ['2-ASK', '2-PSK', '4-PSK']:
        gamma = 10 ** (r['ebn0_db'] / 10)
        expected = .5 * math.erfc(math.sqrt(gamma / 2 if r['name'] == '2-ASK' else gamma))
        assert math.isclose(expected, r['theory'], rel_tol=3e-13)
        theory_count += 1
for r in data['efficiency']:
    assert math.isclose(r['spectral_efficiency'], r['bits_per_symbol'] / 1.35)
assert np.array_equal(
    simulate(Config(**data['sync'][0]['config'])).rx,
    simulate(Config(**data['sync'][1]['config'])).rx,
)
assert np.array_equal(
    simulate(Config(**data['multipath'][0]['config'])).rx,
    simulate(Config(**data['multipath'][1]['config'])).rx,
)
print(json.dumps({'cases_recomputed': count, 'ber_counts_and_intervals': len(data['ber']),
                  'independent_binary_theory_points': theory_count,
                  'efficiency_rows': len(data['efficiency']), 'paired_inputs_identical': True}))
