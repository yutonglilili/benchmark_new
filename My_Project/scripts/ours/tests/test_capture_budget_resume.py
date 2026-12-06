from test_tool_pool import tool_contract, critic_contract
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
                _snapshot_normals=None,_snapshot_holes=np.empty(0,dtype=np.int64),face_vertex_indices=np.array([0,1,2]))]}
        rows=[(captured,'mesh',True) for _ in range(5)]
        serial=self.finalize_fixture(rows,budget=100000,serial=True)
        parallel=self.finalize_fixture(rows,budget=100000)
        self.assertEqual(serial.saved_bytes,parallel.saved_bytes)
        for e in parallel.index['calls'].values():
            self.assertEqual(e['status'],'ok')
            mesh=load(parallel.directory/e['manifest']).data['meshes'][0]
            np.testing.assert_array_equal(mesh['vertices_world'],captured['meshes'][0]['_snapshot_points'])
            np.testing.assert_array_equal(mesh['bounds_world'],[[0,0,0],[1,1,0]])

    def test_geometry_stays_on_owner_and_only_lossless_encoding_enters_workers(self):
        import threading
        from unittest.mock import patch
        from policies.ours.privileged.backend import IsaacBackend
        from policies.ours.privileged.types import Reading
        owner=threading.get_ident()
        captured=self.mesh_snapshot(None,None)
        materialize=IsaacBackend.materialize_surface
        save=Reading.save
        geometry_threads=[];encoding_threads=[]
        def geometry(*args,**kwargs):
            geometry_threads.append(threading.get_ident())
            if geometry_threads[-1]!=owner:
                raise RuntimeError('native geometry left original owner')
            return materialize(*args,**kwargs)
        def encode(*args,**kwargs):
            encoding_threads.append(threading.get_ident())
            return save(*args,**kwargs)
        with patch.object(IsaacBackend,'materialize_surface',staticmethod(geometry)),patch.object(Reading,'save',encode):
            rec=self.finalize_fixture([({'meshes':[captured]},'mesh',True)]*8,budget=100000)
        self.assertEqual(geometry_threads,[owner]*8)
        self.assertEqual(len(encoding_threads),8)
        self.assertTrue(all(t!=owner for t in encoding_threads))
        for entry in rec.index['calls'].values():
            self.assertEqual(entry['status'],'ok')
            mesh=load(rec.directory/entry['manifest']).data['meshes'][0]
            np.testing.assert_array_equal(mesh['vertices_world'],captured['_snapshot_points'])

    def mesh_snapshot(self, normals, holes):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from policies.ours.privileged.backend import IsaacBackend
        backend=IsaacBackend.__new__(IsaacBackend)
        points=np.eye(3);points.flags.writeable=False
        indices=np.arange(3,dtype=np.int64)
        backend._mesh_local=Mock(return_value=dict(points=points,triangles=indices.reshape(1,3),
            topology=(np.array([3],dtype=np.int64),indices)))
        mesh=Mock()
        mesh.GetNormalsAttr.return_value.Get.return_value=normals
        mesh.GetHoleIndicesAttr.return_value.Get.return_value=holes
        mesh.GetNormalsInterpolation.return_value='vertex'
        mesh.GetOrientationAttr.return_value.Get.return_value='rightHanded'
        mesh.GetSubdivisionSchemeAttr.return_value.Get.return_value='none'
        backend.Geom=Mock();backend.Geom.Mesh.return_value=mesh
        backend.Geom.Imageable.return_value.ComputePurpose.return_value='default'
        backend.Geom.Imageable.return_value.ComputeVisibility.return_value='inherited'
        return backend._mesh(SimpleNamespace(GetPath=lambda:'/fixture'),np.eye(4),snapshot=True)

    def test_usd_values_stay_shared_during_capture_and_detach_on_owner_before_encoders(self):
        import threading
        owner=threading.get_ident()
        class ThreadOwnedArray:
            def __init__(self,data):self.data=np.asarray(data);self.conversions=0
            def __array__(self,dtype=None):
                if threading.get_ident()!=owner:raise RuntimeError('USD conversion left sampling thread')
                self.conversions+=1
                return np.asarray(self.data,dtype=dtype)
        normals=ThreadOwnedArray([[0,0,1],[0,1,0],[1,0,0]])
        holes=ThreadOwnedArray([0,2])
        captured=self.mesh_snapshot(normals,holes)
        self.assertEqual((normals.conversions,holes.conversions),(0,0))
        self.assertIs(captured['_snapshot_normals'],normals)
        # A new world value must not replace an earlier sampled COW value.
        future_normals=ThreadOwnedArray(np.full((3,3),7));future_holes=ThreadOwnedArray([1])
        future=self.mesh_snapshot(future_normals,future_holes)
        rows=[({'meshes':[captured]},'mesh',True)]*4+[({'meshes':[future]},'mesh',True)]*4
        rec=self.finalize_fixture(rows,budget=100000)
        for entry in rec.index['calls'].values():
            self.assertEqual(entry['status'],'ok')
            data=load(rec.directory/entry['manifest']).data['meshes'][0]
            old=data['normals_local'][0,0]==0
            np.testing.assert_array_equal(data['normals_local'],normals.data if old else future_normals.data)
            np.testing.assert_array_equal(data['hole_indices'],[0,2] if old else [1])
        self.assertEqual((normals.conversions,holes.conversions),(1,1))
        self.assertEqual((future_normals.conversions,future_holes.conversions),(1,1))

    def test_frozen_usd_value_cache_uses_exact_equality_and_keeps_reader_errors_independent(self):
        from policies.ours.privileged.backend import IsaacBackend
        class Cow:
            def __init__(self,value):self.value=np.array(value,dtype=np.float32);self.conversions=0
            def __eq__(self,other):return np.array_equal(self.value,other.value)
            def __array__(self,dtype=None):
                self.conversions+=1
                return np.asarray(self.value,dtype=dtype)
        first=Cow([[0,0,1]]*3);same=Cow(first.value)
        changed=Cow(first.value);changed.value[0,0]=np.nextafter(np.float32(0),np.float32(1))
        cache={}
        def detach(value):return IsaacBackend.detach_surface({'meshes':[self.mesh_snapshot(value,None)]},array_cache=cache)['meshes'][0]['_snapshot_normals']
        a=detach(first);b=detach(same);c=detach(changed)
        self.assertIs(a,b);self.assertIsNot(b,c);self.assertNotEqual(c[0,0],b[0,0])
        self.assertEqual((first.conversions,same.conversions,changed.conversions),(1,0,1))
        self.assertFalse(a.flags.writeable);self.assertTrue(a.flags.owndata)
        class Broken(Cow):
            def __array__(self,dtype=None):raise ValueError('unreadable frozen value')
        rows=[({'meshes':[self.mesh_snapshot(value,None)]},'mesh',True) for value in (first,Broken(first.value),changed)]
        rec=self.finalize_fixture(rows,budget=100000)
        self.assertEqual([e['status'] for e in rec.index['calls'].values()],['ok','unavailable','ok'])
        self.assertEqual(rec.index['calls']['1']['code'],'serialization_error')

    def test_empty_and_missing_usd_normals_keep_original_snapshot_shapes(self):
        from policies.ours.privileged.backend import IsaacBackend
        for normals,holes in ((None,None),(np.empty((0,3),dtype=np.float32),np.empty(0,dtype=np.int32))):
            captured=self.mesh_snapshot(normals,holes)
            data=IsaacBackend.materialize_surface(IsaacBackend.detach_surface({'meshes':[captured]}))['meshes'][0]
            if normals is None:self.assertIsNone(data['normals_local'])
            else:self.assertEqual(data['normals_local'].shape,(0,3))
            self.assertEqual(data['hole_indices'].shape,(0,))
            self.assertEqual(data['hole_indices'].dtype,np.dtype(np.int64))

    def test_geometry_reuse_preserves_exact_values_and_all_boundary_metadata(self):
        from policies.ours.privileged.backend import IsaacBackend
        from concurrent.futures import ThreadPoolExecutor
        points=np.random.default_rng(12).normal(size=(4000,3));points.flags.writeable=False
        captured={'meshes':[dict(prim_path='/fixture',transform_world=np.eye(4),_snapshot_points=points,
            _snapshot_normals=None,_snapshot_holes=np.empty(0,dtype=np.int64))]}
        cache={}
        with ThreadPoolExecutor(max_workers=4) as executor:
            samples=list(executor.map(lambda _:IsaacBackend.materialize_surface(captured,array_cache=cache),range(12)))
        vertices=samples[0]['meshes'][0]['vertices_world']
        self.assertTrue(all(r['meshes'][0]['vertices_world'] is vertices for r in samples))
        np.testing.assert_array_equal(vertices,points @ np.eye(3).T)
        self.assertFalse(vertices.flags.writeable)
        captured['meshes'][0]['transform_world'][0,3]=.125
        changed=IsaacBackend.materialize_surface(captured,array_cache=cache)['meshes'][0]
        np.testing.assert_array_equal(changed['vertices_world'],points @ np.eye(3).T+[.125,0,0])
        self.assertIsNot(changed['vertices_world'],vertices)
        self.assertEqual(len(cache['surface_transforms']),1)
        rows=[(captured,'mesh',True) for _ in range(8)]
        serial=self.finalize_fixture(rows,budget=1000000,serial=True)
        parallel=self.finalize_fixture(rows,budget=1000000)
        self.assertEqual(serial.saved_bytes,parallel.saved_bytes)
        for n,e in parallel.index['calls'].items():
            reading=load(parallel.directory/e['manifest'])
            self.assertEqual(reading.stamp,Stamp(0,int(n),int(n),float(n)))
            np.testing.assert_array_equal(reading.data['meshes'][0]['vertices_world'],changed['vertices_world'])

    def test_mutable_or_borrowed_mesh_arrays_cannot_reuse_world_geometry(self):
        from policies.ours.privileged.backend import IsaacBackend
        owner=np.arange(12,dtype=float).reshape(4,3).copy()
        for points in (owner,owner.view()):
            cache={};points.flags.writeable=points is owner
            captured={'meshes':[dict(transform_world=np.eye(4),_snapshot_points=points,_snapshot_normals=None,_snapshot_holes=np.empty(0,dtype=np.int64))]}
            first=IsaacBackend.materialize_surface(captured,array_cache=cache)['meshes'][0]['vertices_world']
            owner[0,0]+=1
            second=IsaacBackend.materialize_surface(captured,array_cache=cache)['meshes'][0]['vertices_world']
            self.assertNotEqual(first[0,0],second[0,0]);self.assertNotIn('surface_transforms',cache)

    def test_array_digest_memo_does_not_retain_old_transformed_meshes(self):
        import gc,weakref
        root=work();cache={};array=np.arange(12000,dtype=float);array.flags.writeable=False
        owner=weakref.ref(array);Reading({'value':array},Stamp(0,0,0,0),'fixture').save(root,array_cache=cache)
        self.assertIsNotNone(owner());del array;gc.collect();self.assertIsNone(owner())
        replacement=np.arange(12000,dtype=float)+1;replacement.flags.writeable=False
        result=Reading({'value':replacement},Stamp(0,1,1,1),'fixture').save(root,array_cache=cache)
        np.testing.assert_array_equal(load(result['output']['artifact']['manifest_path']).data['value'],replacement)

    def test_array_member_reuse_keeps_numpy_npz_bytes_and_eliminates_static_deflate_work(self):
        import zipfile
        static=np.random.default_rng(8).normal(size=(20000,3)).astype('>f8');static.flags.writeable=False
        column=np.asfortranarray(np.arange(96,dtype=float).reshape(12,8));column.flags.writeable=False
        structured=np.zeros(64,dtype=[('位置','<f4'),('id','<u8')]);structured.flags.writeable=False
        moving=[np.arange(4096,dtype=float)+i for i in range(4)]
        root=work();expected=[];expected_deflate_bytes=0
        for i,array in enumerate(moving):
            p=root/f'expected_{i}.npz'
            np.savez_compressed(p,a000000=static,a000001=column,a000002=structured,a000003=array)
            expected.append(p.read_bytes())
            with zipfile.ZipFile(p) as archive:
                expected_deflate_bytes+=sum(q.file_size for q in archive.infolist() if i==0 or q.filename=='a000003.npy')
        original=zipfile.zlib.compressobj;processed=[]
        class Count:
            def __init__(self,*args,**kwargs):self.compressor=original(*args,**kwargs)
            def compress(self,data):
                processed.append(memoryview(data).nbytes)
                return self.compressor.compress(data)
            def flush(self,*args,**kwargs):return self.compressor.flush(*args,**kwargs)
        cache={}
        with patch.object(zipfile.zlib,'compressobj',Count):
            for i,array in enumerate(moving):
                result=Reading(dict(static=static,column=column,structured=structured,moving=array),Stamp(0,i,i,float(i)),'fixture').save(root/f'actual_{i}',array_cache=cache)
                path=Path(result['output']['artifact']['arrays_path'])
                self.assertEqual(path.read_bytes(),expected[i])
                np.testing.assert_array_equal(load(path.with_name('reading.json')).data['moving'],array)
        self.assertEqual(sum(processed),expected_deflate_bytes)

    def test_array_member_reuse_rehashes_borrowed_arrays_after_base_changes(self):
        owner=np.arange(4096,dtype=float).copy();view=owner.view();view.flags.writeable=False
        root=work();cache={}
        for i in range(3):
            owner[0]=float(i)
            result=Reading({'value':view},Stamp(0,i,i,float(i)),'fixture').save(root/f'actual_{i}',array_cache=cache)
            expected=root/f'expected_{i}.npz';np.savez_compressed(expected,a000000=view)
            path=Path(result['output']['artifact']['arrays_path'])
            self.assertEqual(path.read_bytes(),expected.read_bytes())
            self.assertEqual(load(path.with_name('reading.json')).data['value'][0],float(i))

    def test_array_member_cache_does_not_keep_dynamic_array_owners_or_dead_payloads(self):
        import gc,weakref
        root=work();cache={};array=np.arange(4000,dtype=float);array.flags.writeable=False
        reference=weakref.ref(array)
        Reading({'value':array},Stamp(0,0,0,0),'fixture').save(root/'first',array_cache=cache)
        self.assertTrue(cache['compressed_array_members'])
        del array;gc.collect();self.assertIsNone(reference())
        replacement=np.arange(4000,dtype=float)+1;replacement.flags.writeable=False
        Reading({'value':replacement},Stamp(0,1,1,1),'fixture').save(root/'second',array_cache=cache)
        self.assertTrue(all(entry[0]() is not None for entry in cache['compressed_array_members'].values()))
        self.assertEqual(len(cache['compressed_array_members']),1)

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
            critic_config(critic_contract({'references':[{'profile':'camera_state','time_binding':'context.input_frame'}]}))
        critic_config(critic_contract({'references':[{'profile':'camera_state','entity_binding':'context.input_camera',
                                     'time_binding':'context.input_frame'}]}))
        critic_config(critic_contract({'references':[{'profile':'historical_ik','robot_id':'robot'}]}))
        with self.assertRaisesRegex(ValueError,'joint_axis requires entity_id or entity_binding'):
            critic_config(critic_contract({'references':[{'profile':'joint_axis','joint_id':'exact_joint'}]}))
