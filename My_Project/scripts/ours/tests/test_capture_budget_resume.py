"""Physical evidence sharing and maintenance resume preserve existing inputs."""
import json
from pathlib import Path
from unittest.mock import patch
import unittest
import numpy as np
from test_tool_pool import work
from policies.ours.inner.evidence import FactRecorder
from policies.ours.privileged.types import Reading, Stamp
from policies.ours.privileged.output import load
from policies.ours.tool_pool.agent import Stages

class CaptureBudgetResume(unittest.TestCase):
    def finalize_fixture(self, rows, *, budget, serial=False, delayed=False):
        import time
        from concurrent.futures import ThreadPoolExecutor
        root=work();rec=FactRecorder.__new__(FactRecorder)
        rec.directory=root;rec.max_bytes=budget;rec.saved_bytes=0;rec._saved_inodes=set()
        rec._pending=[];rec._pending_bytes=0;rec._array_cache={};rec._finalized=False
        rec.capture_seconds=0.;rec.index={'calls':{}}
        for n,(data,source,geometry) in enumerate(rows):
            entry={'status':'pending'};rec.index['calls'][str(n)]=entry
            rec._pending.append((entry,str(n),'after',Reading(data,Stamp(0,n,n,float(n)),source),geometry,0))
        class Serial:
            def __init__(self,**kwargs):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def map(self,fn,values):return map(fn,values)
        original=Reading.save
        def save(reading,*args,**kwargs):
            if delayed and reading.source=='slow':time.sleep(.05)
            return original(reading,*args,**kwargs)
        with patch.object(Reading,'save',save),patch('concurrent.futures.ThreadPoolExecutor',Serial if serial else ThreadPoolExecutor):
            rec.finalize()
        self.assertEqual(rec._array_cache,{})
        return rec

    def test_parallel_archive_order_keeps_serial_byte_budget_and_accepted_links(self):
        array=np.random.default_rng(7).normal(size=4000);array.flags.writeable=False
        rows=[({'values':array},'slow',False),({'values':array,'padding':'x'*8192},'fast',False)]
        rows += [({'values':array},'slow' if i%2 else 'fast',False) for i in range(6)]
        serial=self.finalize_fixture(rows,budget=35000,serial=True)
        parallel=self.finalize_fixture(rows,budget=35000,delayed=True)
        self.assertEqual(serial.saved_bytes,parallel.saved_bytes)
        def statuses(rec):return [(e['status'],e.get('code')) for e in rec.index['calls'].values()]
        self.assertEqual(statuses(serial),statuses(parallel))
        self.assertEqual(statuses(parallel)[1],('unavailable','evidence_budget'))
        arrays=[]
        for n,e in parallel.index['calls'].items():
            if e['status']!='ok':continue
            path=parallel.directory/e['manifest'];reading=load(path)
            np.testing.assert_array_equal(reading.data['values'],array)
            self.assertEqual(reading.stamp,Stamp(0,int(n),int(n),float(n)))
            arrays.append(path.with_name('arrays.npz').stat().st_ino)
        self.assertGreater(len(arrays),4)
        self.assertEqual(len(set(arrays)),1)

    def test_parallel_serialization_keeps_independent_errors_and_joins_workers(self):
        rows=[({'x':np.arange(6).reshape(2,3)},'good',False),
              ({'x':np.array([object()],dtype=object)},'bad!',False),
              ({'x':np.arange(6,dtype=np.float32)},'good',False)]
        rec=self.finalize_fixture(rows,budget=100000)
        self.assertEqual([e['status'] for e in rec.index['calls'].values()],['ok','unavailable','ok'])
        self.assertEqual(rec.index['calls']['1']['code'],'unsupported_snapshot_array')
        self.assertTrue(rec._finalized)
        self.assertEqual(rec._pending,[])
        value=load(rec.directory/rec.index['calls']['2']['manifest']).data['x']
        self.assertEqual(value.dtype,np.dtype('float32'))

    def test_parallel_geometry_materializes_only_frozen_sampled_values(self):
        captured={'meshes':[dict(transform_world=np.eye(4),_snapshot_points=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]]),
                _snapshot_normals=None,_snapshot_holes=[],face_vertex_indices=np.array([0,1,2]))]}
        rows=[(captured,'mesh',True) for _ in range(5)]
        serial=self.finalize_fixture(rows,budget=100000,serial=True)
        parallel=self.finalize_fixture(rows,budget=100000)
        self.assertEqual(serial.saved_bytes,parallel.saved_bytes)
        for e in parallel.index['calls'].values():
            self.assertEqual(e['status'],'ok')
            mesh=load(parallel.directory/e['manifest']).data['meshes'][0]
            np.testing.assert_array_equal(mesh['vertices_world'],captured['meshes'][0]['_snapshot_points'])
            np.testing.assert_array_equal(mesh['bounds_world'],[[0,0,0],[1,1,0]])

    def record(self, shared):
        root=work();rec=FactRecorder.__new__(FactRecorder)
        rec.directory=root;rec.max_bytes=42000;rec.saved_bytes=0;rec._saved_inodes=set()
        rec._pending=[];rec._pending_bytes=64000;rec._array_cache={};rec._finalized=False
        rec.capture_seconds=0.;rec.index={'calls':{}}
        arrays=[np.random.default_rng(2).normal(size=4000)]
        arrays.append(arrays[0] if shared else np.random.default_rng(3).normal(size=4000))
        for i, array in enumerate(arrays):
            entry={'method':'get_robot_state','args':['robot'],'kwargs':{},'status':'pending'}
            rec.index['calls'][str(i)]={'after':{'queries':[entry]}}
            reading=Reading({'values':array},Stamp(0,i,i,float(i)),{'kind':'fixture'})
            rec._pending.append((entry,str(i),'after',reading,False,array.nbytes))
        rec.finalize()
        entries=[v['after']['queries'][0] for v in rec.index['calls'].values()]
        return rec,entries,arrays

    def test_shared_arrays_preserve_both_readings_inside_unique_byte_budget(self):
        rec,entries,arrays=self.record(True)
        self.assertEqual([e['status'] for e in entries],['ok','ok'])
        files=[]
        for entry,array in zip(entries,arrays):
            p=rec.directory/entry['manifest']
            np.testing.assert_array_equal(load(p).data['values'],array)
            files.extend([p,p.parent/'arrays.npz'])
        unique={(p.stat().st_dev,p.stat().st_ino):p.stat().st_size for p in files}
        self.assertEqual(rec.saved_bytes,sum(unique.values()))
        self.assertLess(rec.saved_bytes,rec.max_bytes)
        self.assertGreater(sum(p.stat().st_size for p in files),rec.max_bytes)

    def test_distinct_arrays_still_respect_storage_budget(self):
        rec,entries,_=self.record(False)
        self.assertEqual([e['status'] for e in entries],['ok','unavailable'])
        self.assertEqual(entries[1]['code'],'evidence_budget')
        self.assertLessEqual(rec.saved_bytes,rec.max_bytes)

    def stages(self):
        stage=Stages(work()/'ours/tasks/task',{},30,None)
        def run(job,*,workspace,**kwargs):
            (workspace/'outputs/submission/tool.py').write_text('pass\n')
            return {'process_stop_cause':'returned','process_tree_stopped':True}
        return stage,run

    def test_resume_reuses_issued_package_without_another_agent_turn(self):
        stage,run=self.stages()
        with patch.object(stage.backend,'run',side_effect=run) as backend:
            stage.run('outer_01/problems/p01/inner_01','A3',{'primary_Q':'motion','note':'issued'},{'note.txt':b'issued'})
            stage.run('outer_01/problems/p01/inner_01','A3',{'primary_Q':'motion','note':'later helper revision'},{'note.txt':b'later'})
        workspace=stage.root/'stages/outer_01/problems/p01/inner_01/workspace'
        self.assertEqual(json.loads((workspace/'inputs/stage_context.json').read_text())['note'],'issued')
        self.assertEqual((workspace/'inputs/note.txt').read_bytes(),b'issued')
        self.assertEqual(backend.call_count,1)

    def test_resume_keeps_rejection_without_revalidating_ended_delivery(self):
        stage,run=self.stages();seen=[]
        def reject(path):
            seen.append('validated');raise ValueError('original rejection')
        with patch.object(stage.backend,'run',side_effect=run) as backend:
            for accept in (reject,lambda p:seen.append('revalidated')):
                with self.assertRaisesRegex(ValueError,'original rejection'):
                    stage.run('outer_01/problems/p01/inner_01','A3',{'primary_Q':'motion'},accept=accept)
        self.assertEqual(seen,['validated'])
        self.assertEqual(backend.call_count,1)

    def test_admission_connection_refused_continues_known_thread_once(self):
        stage,_=self.stages();calls=[]
        def run(job,*,workspace,budget,purpose,conversation,**kwargs):
            calls.append((purpose,str(budget.path),budget.snapshot()['limit_seconds'],conversation))
            if purpose=='business':
                (workspace/'outputs/submission/tool.py').write_text('# partial\n')
                return {'process_stop_cause':'worker_error','process_tree_stopped':True,
                        'model_response':{'payload':{'terminal_reason':'adapter_error',
                        'result':'<urlopen error [Errno 111] Connection refused>','session_id':'known-native'}}}
            self.assertEqual((workspace/'outputs/submission/tool.py').read_text(),'# partial\n')
            (workspace/'outputs/submission/tool.py').write_text('pass\n')
            return {'process_stop_cause':'returned','process_tree_stopped':True}
        with patch.object(stage.backend,'run',side_effect=run):
            result=stage.run('outer_01/problems/p01/inner_01','A3',{'primary_Q':'motion'})
        self.assertEqual((result/'tool.py').read_text(),'pass\n')
        self.assertEqual([x[0] for x in calls],['business','infrastructure_recovery'])
        self.assertEqual(calls[0][1:],calls[1][1:])

    def test_other_adapter_error_does_not_retry_agent(self):
        stage,_=self.stages()
        error={'process_stop_cause':'worker_error','process_tree_stopped':True,
               'model_response':{'payload':{'terminal_reason':'adapter_error',
               'result':'invalid adapter configuration','session_id':'known-native'}}}
        with patch.object(stage.backend,'run',return_value=error) as backend:
            with self.assertRaisesRegex(RuntimeError,'adapter_error'):
                stage.run('outer_01/problems/p01/inner_01','A3',{'primary_Q':'motion'})
        self.assertEqual(backend.call_count,1)

    def test_reference_subject_selector_is_checked_before_binding(self):
        from policies.ours.tool_pool.delivery import critic_config
        with self.assertRaisesRegex(ValueError,'camera_state requires entity_id or entity_binding'):
            critic_config({'references':[{'profile':'camera_state','time_binding':'context.input_frame'}]})
        critic_config({'references':[{'profile':'camera_state','entity_binding':'context.input_camera',
                                     'time_binding':'context.input_frame'}]})
        critic_config({'references':[{'profile':'historical_ik','robot_id':'robot'}]})
        with self.assertRaisesRegex(ValueError,'joint_axis requires entity_id or entity_binding'):
            critic_config({'references':[{'profile':'joint_axis','joint_id':'exact_joint'}]})
