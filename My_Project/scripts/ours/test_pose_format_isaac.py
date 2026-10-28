#!/usr/bin/env python3
"""Four native workers verifying Ours pose v1 on actual public/privileged data."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

POLICY = '''import json
import numpy as np
from pose_api import Pose, PublicPoseAPI
assert not __import__('pathlib').Path('inputs/privileged_api.py').exists()
assert not __import__('pathlib').Path('inputs/teacher_secret.txt').exists()
raw = {}
def robot_callback():
    raw['robot'] = get_robot_position()
    return raw['robot']
def object_callback(*args, **kwargs):
    raw['object'] = get_object_pose(*args, **kwargs)
    return raw['object']
get_env_observation()
observations = PublicPoseAPI(get_robot_position=robot_callback, get_object_pose=object_callback)
base = observations.get_robot_pose()
assert base['pose_format'] == 'ours.pose/v1'
np.testing.assert_array_equal(base['quaternion_xyzw'], raw['robot'][1])
assert abs(Pose.heading(base)-float(raw['robot'][2])) < 1e-6
checks = {'robot': True, 'objects': []}
for label in ('air fryer', 'air fryer handle', 'basket'):
    try:
        geometry = observations.get_object_geometry(label, return_bbox_extent=True)
        pose = geometry['pose']
        if pose is None:
            checks['objects'].append({'label':label,'available':False})
            continue
        np.testing.assert_array_equal(pose['position'], raw['object'][0])
        np.testing.assert_array_equal(pose['quaternion_xyzw'], np.asarray(raw['object'][1])[[1,2,3,0]])
        np.testing.assert_allclose(Pose.rotation(pose), np.asarray(raw['object'][4].R), atol=1e-6)
        np.testing.assert_array_equal(Pose.move_hand_argument(pose)[1], pose['quaternion_xyzw'])
        checks['objects'].append({'label':label,'available':True,'pose_format':pose['pose_format']})
    except ValueError as error:
        if 'No sam3 detections' not in str(error):
            raise
        checks['objects'].append({'label':label,'available':False,'reason':str(error)})
print('OURS_POSE_FORMAT_NATIVE_CHECK='+json.dumps(checks))
RESULT=False
'''


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--gpu',type=int,required=True)
    parser.add_argument('--source-snapshot',type=Path,required=True)
    args=parser.parse_args()
    from robolab.benchmark.unified import resolve, environment
    from robolab.benchmark.cuda_mps import MpsPool
    from robolab.benchmark.readonly_evidence import bind_task_tmp
    from scripts.ours.run_fix_continuation import check_gpus
    import policies.ours
    policies.ours.__path__=[str(args.source_snapshot.resolve())]
    from policies.ours.artifacts import seal_bundle, write_json
    from policies.ours.simulation import OursTrialExecutor
    from policies.ours.registry import fingerprint
    from policies.ours.inner.snapshot import SnapshotScene
    from policies.ours.pose_api import Pose
    from policies.ours.evidence import publish_pose_records
    config=resolve(args.config,'ours',tasks=['task_17_open_airfryerA'],gpus=[[args.gpu]])
    config['runtime'].update(workers_per_task=4, evaluation_mode='diagnostic',record_video=False)
    from robolab.benchmark.storage import output_path, prepare_storage
    output=output_path(args.output);output.mkdir(parents=True,exist_ok=False)
    write_json(output/'gpu_preflight.json',check_gpus(config))
    os.environ.update(prepare_storage(environment(config,output)))
    os.environ['LYT_NAVIGATION_MAP_CACHE_DIR']=str(output/'navigation_cache')
    task=config['selected_tasks'][0];workspace=output/'tasks'/task['task_id']/'actors/actor/workspace'
    for name in ('inputs','outputs','evidence'):(workspace/name).mkdir(parents=True)
    (workspace/'inputs/teacher_secret.txt').write_text('NOT_DEPLOYED')
    scratch=output/'tasks'/task['task_id']/'tmp';bind_task_tmp(workspace,scratch)
    package=workspace/'outputs/pose_check';package.mkdir()
    (package/'policy.py').write_text(POLICY)
    write_json(package/'registry.json',{'tools':{}})
    bundle=seal_bundle(package,output/'tasks'/task['task_id']/'bundles/pose_check',config['ours'])
    report={'status':'running','gpu':args.gpu,'workers':4,'pose_format':Pose.FORMAT,
            'scope':'Actual pose format correctness and isolation; not task success or candidate gain.',
            'pid':os.getpid(),'started_at':time.time()}
    write_json(output/'run.json',report)
    executor=None
    try:
        with ExitStack() as resources:
            mps=MpsPool([args.gpu],output/'mps')
            resources.callback(mps.close)
            executor=OursTrialExecutor(config,task,[args.gpu],task_tmp=scratch,
                workspace=workspace,source_snapshot=args.source_snapshot)
            resources.callback(executor.close)
            result=executor.evaluate({'pose_check':Path(bundle['code'])},[1,2,3,4],
                output/'tasks'/task['task_id']/'executions','ours_development',media=False)
            trials=result['candidates'][0]['trials']
            assert len(trials)==4 and all(t['execution_success'] for t in trials)
            poses=[]; public_records=[]
            for trial in trials:
                artifact=Path(trial['artifact_dir']);roots=[p for p in
                    (artifact/'ours_privileged',artifact.parent/'ours_privileged') if (p/'index.json').exists()]
                assert len(roots)==1
                apis=[p for p in (artifact/'agent_evidence', artifact.parent/'agent_evidence')
                      if (p/'evidence-index.jsonl').exists()]
                assert len(apis)==1
                pose_file=publish_pose_records(artifact,apis[0])
                public_records.extend(json.loads(pose_file.read_text())['records'])
                terminal=json.loads((roots[0]/'index.json').read_text())['calls'][fingerprint('__terminal__')]
                facts={'root':str(roots[0]),**terminal}
                scene=SnapshotScene(facts,phase='after',audit=False)
                for query in terminal['after']['queries']:
                    if query['method']=='get_pose' and query['status']=='ok':
                        pose=scene.get_pose(query['args'][0]).data
                        Pose.validate(pose)
                        assert 'quaternion_wxyz' not in pose
                        poses.append({'entity':query['args'][0],'pose_format':pose['pose_format']})
            assert poses
            robot_records=[p for p in public_records if p['public_name']=='get_robot_position' and p['status']=='ok']
            assert len(robot_records)==4
            report.update(status='passed',native_trials=4,public_robot_checks=4,
                          public_object_checks=sum(p['public_name']=='get_object_pose' and p['status']=='ok' for p in public_records),
                          privileged_pose_checks=len(poses),poses=poses)
    except BaseException as error:
        report.update(status='failed',error=f'{type(error).__name__}: {error}')
        raise
    finally:
        report['finished_at']=time.time();write_json(output/'run.json',report)
    return 0


if __name__=='__main__':raise SystemExit(main())
