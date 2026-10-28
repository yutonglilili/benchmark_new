from __future__ import annotations

import json
from pathlib import Path

from scripts.reporting.summarize_manual_solvability import summarize
from scripts.manual.run_manual_single_skill_suite import is_startup_crash


TASK = 'task_03_banana_plate'


def test_original_episode_timeout_cannot_be_swallowed_by_motion_recovery():
    from types import SimpleNamespace
    from scripts.manual.run_manual_single_skill import ManualEpisodeTruncated, require_active_episode
    backend = SimpleNamespace(task_completed=lambda:False, _last_truncated=True)
    recovered = stopped = False
    try:
        try:
            require_active_episode(backend)
        except Exception:
            recovered = True
    except ManualEpisodeTruncated:
        stopped = True
    assert stopped and not recovered


def test_real_success_has_precedence_at_the_final_episode_step():
    import pytest
    from types import SimpleNamespace
    from scripts.manual.run_manual_single_skill import ManualTaskCompleted, require_active_episode
    backend = SimpleNamespace(task_completed=lambda:True, _last_truncated=True)
    with pytest.raises(ManualTaskCompleted):
        require_active_episode(backend)


def test_native_crash_after_task_started_is_not_replayed_as_startup():
    assert is_startup_crash({},-11)
    assert not is_startup_crash({'startup_seconds':80},-11)
    assert not is_startup_crash({'tool_calls':[{'tool':'move_lift'}]},-11)
    assert not is_startup_crash({'execution_seconds':0,'task_success':False},-11)
    assert not is_startup_crash({},0)


def _run(root: Path, name: str, verdicts: dict[int, bool], *, source='fixed', startup=()):
    run = root/name
    run.mkdir()
    (run/'invocation.json').write_text(json.dumps(dict(tasks=[TASK], seeds=list(range(1,17)))))
    if source is not None:
        manual = run/'manual_source'
        manual.mkdir()
        for filename in ('oracle.py', 'runner.py'):
            (manual/filename).write_text(source)
    for seed, success in verdicts.items():
        case = run/f'{TASK}_seed{seed:02d}'
        case.mkdir()
        (case/'report.json').write_text(json.dumps(dict(execution_seconds=1, task_success=success)))
    for seed in startup:
        case = run/f'{TASK}_seed{seed:02d}'
        case.mkdir()
        (case/'report.json').write_text(json.dumps(dict(task_success=False, failure_phase='startup_or_fixture')))
    return run


def test_fifteen_of_sixteen_fixed_trials_prove_the_target(tmp_path):
    run = _run(tmp_path, 'fixed', {s:s!=6 for s in range(1,17)})
    result = summarize([run], tmp_path/'report')
    assert result['tasks_proven_at_90_percent'] == 1
    assert result['executed_unique_seeds'] == 16
    proof = next(t for t in result['tasks'] if t['task']==TASK)['fixed_candidates_proving_90_percent'][0]
    assert proof['successes'] == 15
    assert proof['failed_seeds'] == [6]


def test_partial_perfect_run_and_startup_crash_do_not_prove_sixteen_seeds(tmp_path):
    run = _run(tmp_path, 'partial', {s:True for s in range(1,17) if s!=6}, startup=[6])
    result = summarize([run], tmp_path/'report')
    assert result['witnessed_success_seeds'] == 15
    assert result['executed_unique_seeds'] == 15
    assert result['tasks_proven_at_90_percent'] == 0
    assert result['candidates'][0]['tasks'][0]['verdicts'] == 15


def test_success_witnesses_across_versions_are_not_a_fixed_program_rate(tmp_path):
    from scripts.reporting.export_manual_review import export
    a = _run(tmp_path, 'a', {s:s<=8 for s in range(1,17)}, source='a')
    b = _run(tmp_path, 'b', {s:s>=9 for s in range(1,17)}, source='b')
    result = summarize([a,b], tmp_path/'report')
    assert result['witnessed_success_seeds'] == 16
    assert result['tasks_proven_at_90_percent'] == 0
    review = export(tmp_path/'report'/'solvability_summary.json')
    assert review['aggregate_fixed_cohorts']['successes'] == 8
    assert review['aggregate_fixed_cohorts']['trials'] == 16
    assert review['aggregate_fixed_cohorts']['success_rate'] == .5


def test_unfrozen_baseline_can_witness_success_but_cannot_prove_fixed_rate(tmp_path):
    run = _run(tmp_path, 'baseline', {s:True for s in range(1,17)}, source=None)
    result = summarize([run], tmp_path/'report')
    assert result['witnessed_success_seeds'] == 16
    assert result['tasks_proven_at_90_percent'] == 0


def test_failure_export_preserves_peak_travel_before_regrasp_regression(tmp_path):
    import csv
    from scripts.reporting.export_manual_failure_evidence import export

    run = _run(tmp_path, 'failed', {2:False})
    report_path = run/f'{TASK}_seed02'/'report.json'
    report = json.loads(report_path.read_text())
    report['oracle_events'] = [
        dict(label='oracle_fixed_wrist_hinge_translation', value=dict(travelled_after_deg=77.6)),
        dict(label='oracle_joint_resume', value=dict(travelled_deg=74.1)),
    ]
    report['tool_calls'] = [dict(tool='grasp_object', start_seconds=2,
        result=dict(success=False, failure_phase='postgrasp_lift',
                    contact_at_grasp=True, contact_after_lift=False))]
    report_path.write_text(json.dumps(report))
    summarize([run], tmp_path/'report')
    export(tmp_path/'report'/'solvability_summary.json')
    with (tmp_path/'report'/'failure_records.csv').open() as stream:
        row = next(csv.DictReader(stream))
    assert float(row['greatest_absolute_joint_travel']) == 77.6
    assert float(row['last_observed_joint_travel']) == 74.1
    assert 'not the task predicate' in row['joint_progress_scope']
    assert 'grasp_object' in row['failed_public_tools']
    evidence = json.loads((tmp_path/'report'/'failure_evidence.json').read_text())[0]
    assert evidence['failed_public_tool_details'][0]['result']['failure_phase'] == 'postgrasp_lift'


def test_combo_catalog_default_does_not_load_single_skill_seed_manifests(tmp_path):
    from scripts.reporting.summarize_manual_seed_audit import summarize as seed_audit
    root=tmp_path/'combo';root.mkdir()
    (root/'invocation.json').write_text(json.dumps(dict(task_family='combo',tasks=None,seeds=[1],
        gpus=[5,1,4,3],workers_per_gpu=4,code_budget=3000)))
    result=seed_audit(root)
    assert result['planned']==10
    assert result['successes']==0


def test_interrupted_trials_are_excluded_even_if_shutdown_writes_a_verdict(tmp_path):
    run=_run(tmp_path,'interrupted',{s:True for s in range(1,17)})
    (run/'superseded_by_code_fix.json').write_text(json.dumps({'interrupted_cases':[TASK+'_seed16']}))
    result=summarize([run],tmp_path/'report')
    assert result['executed_unique_seeds']==15
    assert result['tasks_proven_at_90_percent']==0


def test_reuse_rejects_added_or_removed_manual_dependency(tmp_path):
    import pytest
    from scripts.manual.run_manual_single_skill_suite import verify_identical_manual_sources
    old=tmp_path/'old';new=tmp_path/'new';old.mkdir();new.mkdir()
    for directory in (old,new):
        (directory/'oracle.py').write_text('same policy\n')
        (directory/'runner.py').write_text('same runner\n')
    verify_identical_manual_sources(old,new)
    (new/'cooperative.py').write_text('additional dependency\n')
    with pytest.raises(ValueError,match='cooperative.py'):
        verify_identical_manual_sources(old,new)
    with pytest.raises(ValueError,match='cooperative.py'):
        verify_identical_manual_sources(new,old)


def test_reset_audit_uses_task_class_object_catalog_without_extra_steps():
    import numpy as np
    from types import SimpleNamespace
    from scripts.manual.run_manual_single_skill import install_reset_audit
    # The loader returns a Task class, whose public catalog is object_prim_paths;
    # MOVABLE is a module constant and is deliberately absent from this fixture.
    task=SimpleNamespace(object_prim_paths={'potato':'/root/potato','microwave':'/root/microwave'})
    calls=[];writes=[];report={'task':'task_29_potato_plate_microwave'}
    def step(action):calls.append(action);return ('unchanged',len(calls))
    backend=SimpleNamespace(env=SimpleNamespace(step=step),_camera_warmup_steps=3,get_sim_step_dt=lambda:.0666667)
    def warmup():
        for i in range(3):assert backend.env.step(i)==('unchanged',i+1)
        return 'original warmup result'
    backend._warm_up_cameras=warmup
    world=SimpleNamespace(get_pose=lambda *a,**kw:(np.array([len(calls),0.,0.]),np.array([1.,0.,0.,0.])),
                          get_velocity=lambda *a,**kw:np.zeros(6))
    install_reset_audit(backend,task.object_prim_paths,world,report,lambda:writes.append(True))
    assert backend._warm_up_cameras()=='original warmup result'
    assert calls==[0,1,2]
    assert backend.env.step is step
    assert len(writes)==1
    trace=report['reset_physics_audit']['trace']
    assert len(trace)==4
    assert set(trace[0]['objects'])=={'potato','microwave'}
    assert trace[-1]['objects']['potato']['position']==[3.,0.,0.]
    # A missing optional collision-query backend records its error without
    # adding/removing original physics steps or failing reset/startup.
    assert all('error' in frame['potato_collision_query'] for frame in trace[:3])


def test_fixture_failure_with_elapsed_startup_time_is_not_a_task_execution(tmp_path):
    run=_run(tmp_path,'bad_observer',{},startup=(1,))
    case=run/f'{TASK}_seed01'
    report=dict(task_success=False,failure_phase='startup_or_fixture',startup_seconds=46.,tool_calls=[],error='AttributeError in reset observer')
    (case/'report.json').write_text(json.dumps(report))
    (run/'gpu1_worker0_results.json').write_text(json.dumps([dict(task=TASK,seed=1,report=str(case/'report.json'),returncode=1)]))
    result=summarize([run],tmp_path/'report')
    assert result['candidates'][0]['tasks'][0]['verdicts']==0
    # Classification comes from the actual execution phase, not elapsed startup time.
    import csv
    rows=list(csv.DictReader((tmp_path/'report/infrastructure_records.csv').open()))
    assert rows[0]['category']=='before_task_execution'


def test_reset_collision_rays_exclude_own_body_and_separate_nearby_from_overlap():
    from types import SimpleNamespace
    import numpy as np
    from scripts.manual.reset_collision_probe import foreign_surface_hits
    class Query:
        def raycast_all(self,point,direction,length,callback,both_sides):
            callback(SimpleNamespace(collision='/potato/mesh',rigid_body='/potato',distance=0.))
            callback(SimpleNamespace(collision='/counter/mesh',rigid_body='/counter',distance=0.))
            callback(SimpleNamespace(collision='/plate/mesh',rigid_body='/plate',distance=.02))
    result=foreign_surface_hits(Query(),np.array([[1.,2.,3.]]),'/potato')
    assert result['rays']==6
    assert result['foreign_near_zero_hits']=={'/counter/mesh':6}
    assert result['nearest_foreign_surfaces_m']=={'/counter/mesh':0.,'/plate/mesh':.02}


def test_robot_frame_audit_compares_physics_link_tensors_to_fk_in_world_frame():
    from types import SimpleNamespace
    import numpy as np
    import torch
    from scripts.manual.run_manual_single_skill import robot_frame_audit
    transform=np.eye(4);transform[:3,3]=[.1,.2,.3]
    robot=SimpleNamespace(body_names=['left_link16','right_link26'],joint_names=[],data=SimpleNamespace(
        body_link_pos_w=torch.tensor([[[1.1,2.2,.534],[1.12,2.2,.534]]]),
        body_link_quat_w=torch.tensor([[[1.,0.,0.,0.],[1.,0.,0.,0.]]])))
    backend=SimpleNamespace(env=SimpleNamespace(scene={'robot':robot}),
        get_base_pose_world=lambda:(np.array([1.,2.,.234]),np.array([1.,0.,0.,0.]),0.),
        _robot_joint_configuration=lambda:{},
        _kinematics=SimpleNamespace(has_link=lambda _:True,link_transform=lambda *a:transform))
    result=robot_frame_audit(backend)
    assert result['links'][0]['position_error_m']<1e-6
    assert abs(result['links'][1]['position_error_m']-.02)<1e-6
    assert abs(result['max_position_error_m']-.02)<1e-6
