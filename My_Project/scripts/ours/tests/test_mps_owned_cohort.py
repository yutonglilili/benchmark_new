"""CPU-only real subreaper tests; fake MPS executable, no GPU/model usage."""
from pathlib import Path
import importlib.util,json,os,signal,subprocess,sys,tempfile,time,unittest
from robolab.benchmark import cuda_mps as m
from test_tool_pool import work, PYTHON
BASE=work()
from robolab.benchmark.process_job import _process_identity
class Cohort(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=BASE);self.root=Path(self.tmp.name);self.bin=self.root/'bin';self.bin.mkdir();self.record=dict(gpu='0',uuid='GPU-fixture',pipe=str(self.root/'pipe'),log=str(self.root/'log'));Path(self.record['log']).mkdir();Path(self.record['pipe']).mkdir();self.old=os.environ.copy();os.environ['PATH']=str(self.bin)+':'+os.environ['PATH'];os.environ['TMPDIR']=str(self.root);self.children=[]
  script=self.bin/'nvidia-cuda-mps-control';script.write_text('#!'+PYTHON+'\n'+'''import os,sys,time,signal,ctypes
from pathlib import Path
root=Path(os.environ['CUDA_MPS_LOG_DIRECTORY'])
def publish_pid(name):
 temp=root/(name+'.'+str(os.getpid())+'.tmp')
 temp.write_text(str(os.getpid()));temp.replace(root/name)
if '-f' in sys.argv:
 publish_pid('fake_daemon.pid')
 child=os.fork()
 if child==0:
  os.setsid();ctypes.CDLL(None).prctl(4,0);signal.signal(signal.SIGTERM,signal.SIG_IGN)
  publish_pid('fake_server.pid')
  while True:time.sleep(.1)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 while True:time.sleep(.1)
else:
 command=sys.stdin.read().strip()
 if command=='get_server_list':print('123')
 elif command=='quit':print('')
''');script.chmod(0o755)
 def tearDown(self):
  if (Path(self.record['log'])/'service-job.json').exists():
   with m._service_lock(self.record,'test_final_cleanup'):m._stop_service(self.record,broken=True)
  for p in self.children:
   if p.poll() is None:p.kill()
   p.wait()
  # A terminal result proves the owned descendants stopped. The original
  # supervisor and its waiter still publish their final status/reap receipt.
  # Keep the fixture until those writers, too, have actually finished.
  until=time.monotonic()+10
  for dispatched in self.root.rglob('dispatched.json'):
   reaped=dispatched.with_name('supervisor_reaped.json')
   while not reaped.exists():
    if time.monotonic()>until:self.fail('fixture supervisor not reaped: '+str(dispatched.parent))
    time.sleep(.01)
  os.environ.clear();os.environ.update(self.old);self.tmp.cleanup()
 def start(self):
  for name in ('fake_daemon.pid','fake_server.pid'):
   (Path(self.record['log'])/name).unlink(missing_ok=True)
  m._start_service(self.record);until=time.monotonic()+10
  while not (Path(self.record['log'])/'fake_server.pid').exists():
   if time.monotonic()>until:self.fail('fake daemon did not start')
   time.sleep(.01)
  return [int((Path(self.record['log'])/name).read_text()) for name in ('fake_daemon.pid','fake_server.pid')]
 def test_owned_foreground_cohort_stops_undumpable_orphan_without_touching_foreign_process(self):
  p=subprocess.Popen([PYTHON,'-c','import ctypes,time;ctypes.CDLL(None).prctl(4,0);time.sleep(120)'],start_new_session=True);self.children.append(p);time.sleep(.05)
  pids=self.start();self.assertTrue(all(_process_identity(pid) for pid in pids))
  with m._service_lock(self.record,'test_stop'):m._stop_service(self.record,broken=True)
  self.assertTrue(m.mps_service_stopped(self.record));self.assertTrue(all(_process_identity(pid) is None for pid in pids));self.assertIsNone(p.poll())
 def test_registered_client_stops_after_cuda_cohort_and_original_receipts_remain_bound(self):
  self.start();p=subprocess.Popen([PYTHON,'-c','import time;time.sleep(120)'],start_new_session=True);self.children.append(p);m.register_mps_client(p.pid,self.record)
  with m._service_lock(self.record,'test_stop'):selected=m._stop_service(self.record,broken=True)
  self.assertIn(p.pid,selected);p.wait(timeout=3);receipt=json.loads((m._service_job(self.record)[0].directory(m._service_job(self.record)[1])/'cohort_stop.json').read_text());self.assertTrue(receipt['terminal']['process_tree_stopped']);self.assertEqual(receipt['terminal']['stop_scope'],'subreaper_owned_descendants_v2')
 def test_tampered_service_binding_is_rejected_before_cancellation(self):
  self.start();handle=Path(self.record['log'])/'service-job.json';good=handle.read_text();bad=json.loads(good);bad['uuid']='foreign';handle.write_text(json.dumps(bad))
  try:
   with self.assertRaisesRegex(m.MpsClientTerminationError,'identity mismatch'):m._stop_service(self.record,broken=True)
  finally:
   handle.write_text(good)
   with m._service_lock(self.record,'test_stop'):m._stop_service(self.record,broken=True)
 def test_old_stop_receipt_cannot_prove_a_new_service_generation_stopped(self):
  self.start()
  with m._service_lock(self.record,'test_stop'):m._stop_service(self.record,broken=True)
  self.assertTrue(m.mps_service_stopped(self.record));self.start();self.assertFalse(m.mps_service_stopped(self.record))
  with m._service_lock(self.record,'test_stop'):m._stop_service(self.record,broken=True)
 def test_original_native_subreaper_can_stop_remaining_writers_after_cuda_cohort(self):
  from robolab.benchmark.process_job import ProcessJobs
  self.start()
  with m._service_lock(self.record,'test_stop'):m._stop_service(self.record,broken=True)
  worker=self.root/'native.py'
  worker.write_text('import os,signal,time\nchild=os.fork()\nif child==0:\n os.setsid();signal.signal(signal.SIGTERM,signal.SIG_IGN)\n while True:time.sleep(.1)\ntime.sleep(.05)\nos._exit(1)\n')
  jobs=ProcessJobs(self.root/'native-jobs');job='original-native-owner'
  jobs.submit(job,dict(argv=[PYTHON,'-B',str(worker)],cwd=str(self.root),budget_owner='native_executor',mps_record=self.record))
  state=jobs.wait(job,observe_seconds=10)
  self.assertEqual(state['state'],'terminal',state)
  self.assertTrue(state['result']['process_tree_stopped'],state)
  self.assertEqual(state['result']['stop_scope'],'subreaper_owned_descendants_v2')
 def test_lost_worker_keeps_original_subreaper_until_its_cuda_cohort_and_child_stop(self):
  from robolab.benchmark.process_job import ProcessJobs
  self.start();worker=self.root/'lost_worker.py';ready=self.root/'orphan.pid';release=self.root/'release'
  worker.write_text('import os,signal,time\nfrom pathlib import Path\nchild=os.fork()\nif child==0:\n os.setsid();signal.signal(signal.SIGTERM,signal.SIG_IGN);signal.signal(signal.SIGINT,signal.SIG_IGN)\n p=Path('+repr(str(ready))+');t=p.with_suffix(".tmp");t.write_text(str(os.getpid()));t.replace(p)\n while True:time.sleep(.1)\nwhile not Path('+repr(str(release))+').exists():time.sleep(.01)\nos._exit(1)\n')
  jobs=ProcessJobs(self.root/'native-jobs');job='lost-original-worker'
  jobs.submit(job,dict(argv=[PYTHON,'-B',str(worker)],cwd=str(self.root),budget_owner='native_executor',mps_record=self.record))
  until=time.monotonic()+10
  while not ready.exists():
   if time.monotonic()>until:self.fail('original child did not start')
   time.sleep(.01)
  pid=int(ready.read_text());m.register_mps_client(pid,self.record);release.touch()
  state=jobs.wait(job,observe_seconds=25)
  self.assertEqual(state['state'],'terminal',state)
  self.assertTrue(state['result']['process_tree_stopped'],state)
  self.assertIsNone(_process_identity(pid))
  self.assertTrue(m.mps_service_stopped(self.record))
 def test_live_unresponsive_worker_retires_its_cuda_cohort_before_owner_exits(self):
  self.start()
  code='''import ctypes,json,subprocess,sys
from robolab.benchmark import cuda_mps as m
from robolab.benchmark.process_job import _stop_tree,_process_identity
assert ctypes.CDLL(None).prctl(36,1,0,0,0)==0
record=json.loads(sys.argv[1])
p=subprocess.Popen([sys.executable,'-B','-c','import signal,time;signal.signal(signal.SIGINT,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(120)'],start_new_session=True)
import time;time.sleep(.1)
m.register_mps_client(p.pid,record)
m.coordination_seconds=lambda record:.2
try:
 stopped=_stop_tree(mps_record=record,worker_pid=p.pid,worker_owner=_process_identity(p.pid))
 print(json.dumps(dict(original_owner_tree_stopped=stopped)),flush=True)
finally:
 with m._service_lock(record,'fixture_cleanup'):m._stop_service(record,broken=True)
 p.wait(timeout=5)
'''
  result=subprocess.run([PYTHON,'-B','-c',code,json.dumps(self.record)],capture_output=True,text=True,timeout=20)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertTrue(json.loads(result.stdout.splitlines()[-1])['original_owner_tree_stopped'],result.stdout)
if __name__=='__main__':unittest.main(verbosity=2)
