import json

import pilot
import score
from test_e2e import make_setup


def test_pilot_reuses_fake_pipeline_without_locking_or_pruning(repo, tmp_path):
    abl, p = make_setup(repo, tmp_path)
    p.with_suffix('.json.lock').unlink()
    before = p.read_bytes()
    out = tmp_path / 'pilot.json'
    assert pilot.main([str(p), str(repo), 'HEAD', 'B', '--reps', '3', '--out', str(out)]) == 0
    result = json.loads(out.read_text())
    assert len(result['runs']) == 3
    assert [r['score'] for r in result['runs']] == [9.5, 9.5, 9.5]
    assert result['suggested_margin'] == max(result['spread'], result['judge_noise']) == 0
    assert p.read_bytes() == before and not p.with_suffix('.json.lock').exists()
    assert not (abl / 'report').exists()


def test_pilot_refuses_locked_or_stale_lock_before_any_calls(repo, tmp_path, monkeypatch):
    abl, p = make_setup(repo, tmp_path)
    monkeypatch.setattr(pilot.run, 'execute', lambda *a: (_ for _ in ()).throw(AssertionError('called')))
    assert pilot.main([str(p), str(repo), 'HEAD', 'B']) == 1
    p.with_suffix('.json.lock').write_text('stale')
    assert pilot.main([str(p), str(repo), 'HEAD', 'B']) == 1


def test_pilot_requires_replicates_noise_and_budget_before_calls(repo, tmp_path, monkeypatch):
    abl, p = make_setup(repo, tmp_path); p.with_suffix('.json.lock').unlink()
    monkeypatch.setattr(pilot.run, 'execute', lambda *a: (_ for _ in ()).throw(AssertionError('called')))
    assert pilot.main([str(p), str(repo), 'HEAD', 'B', '--reps', '2']) == 1
    assert pilot.main([str(p), str(repo), 'HEAD', 'B', '--out', str(p)]) == 1
    data = json.loads(p.read_text()); data['budget']['max_agent_runs'] = 2; p.write_text(json.dumps(data))
    assert pilot.main([str(p), str(repo), 'HEAD', 'B']) == 1
    data['budget']['max_agent_runs'] = 9; data['scoring']['judge_repeat_frac'] = 0; p.write_text(json.dumps(data))
    assert pilot.main([str(p), str(repo), 'HEAD', 'B']) == 1


def test_pilot_uses_same_nonzero_weighted_noise_formula():
    assert score.run_score({'scale':10,'judge_weight':0.25,'probe_weight':0.75}, 8, 0.5) == 5.75
    assert score.weighted_judge_noise({'judge_weight':0.25}, {'x':{'score':8}}, {'x':{'score':4}}) == 1
