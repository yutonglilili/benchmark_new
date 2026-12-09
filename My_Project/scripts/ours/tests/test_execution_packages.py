"""Local execution-content/selection regressions; no model, GPU or simulator."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import unittest
from unittest.mock import patch

from policies.ours.tool_pool.delivery import program_folders, program_order
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, execution_key
from policies.ours.tool_pool.monitor import call_index
from policies.ours.tool_pool.packet_reader import Reader
from policies.ours.tool_pool.rebuffer import get_packet, public_trace, snapshot_identity, externalize
from policies.ours.tool_pool.records import development_scores, select_evolution
from policies.ours.tool_pool.storage import encode, identity, publish, read_json
from robolab.benchmark.evaluation_selection import evaluate_frozen_policies, select_validation_winner


def rows(pid, successes, progress):
    return [dict(program_id=pid, seed=n, task_outcome="success" if n <= successes else "failure", progress=progress)
            for n in range(1, 13)]


def order(*pids):
    return [dict(index=n, name=f"program_{n:02d}", program_id=pid) for n,pid in enumerate(pids, 1)]


def recorded_wave(root, number=0):
    event = dict(checkpoint="effect_1", uses=["tool1", "tool2"], completed=True,
        operations=[dict(name="move", capture_id="capture_2", invocation_id="public1")])
    calls = [dict(invocation_id="tool1", call_no=1, tool_call_no=1, version="v1", call_site="a",
        scope="1", context=dict(capture_id="capture_1"), parent_invocation=None, consumers=[event],
        inputs=dict(zero=0, flag=False, null=None), output=dict(value=0), status="returned"),
        dict(invocation_id="tool2", call_no=2, tool_call_no=1, version="v2", call_site="b", scope="1",
        context=dict(capture_id="capture_1"), parent_invocation="tool1", consumers=[event], inputs={},
        error="example", status="raised"),
        dict(invocation_id="public1", call_no=3, tool_call_no=1, version="move-v1", call_site="move",
        parent_invocation=None, inputs={}, output=False, consumers=[], status="returned", capture_id="capture_2")]
    contexts = [dict(capture_id="capture_1", operation="initial_observation", observation=dict(zero=0)),
                dict(capture_id="capture_2", operation="move", observation=False)]
    monitor = root / "native/monitor.json"
    publish(monitor, dict(calls=calls, contexts=contexts))
    trace = root / "native/trace.json"
    index = call_index(calls)
    publish(trace, dict(complete=True, files={str(monitor):hashlib.sha256(monitor.read_bytes()).hexdigest()},
                        monitor_ref=str(monitor), tool_call_index=index))
    physical = dict.fromkeys(EXECUTION_FIELDS, "fixed") | dict(task_id="task", seed=1)
    original = dict(execution_id="exec1", task_id="task", seed_id=1, source_program_hash="physical-program",
        phase="development", execution_key=execution_key(physical), original_execution_manifest=physical,
        tool_call_index=index, trace_ref=str(trace), trace_checksum=hashlib.sha256(trace.read_bytes()).hexdigest())
    effect = dict(effect_id="effect-v1", subjects=["tool1", "tool2"], scope_id="1", consumer_event_ids=["effect_1"],
        checkpoint_ref="effect_1", goal_id="g", checker_id="g", epoch_id="epoch", contract_hash="contract",
        Q="manipulation", goal_kind="execution_effect", status="unknown", reason="incomplete", reason_code="not_recorded",
        measurements=dict(distance=0), joint_goal=True)
    row = dict(execution_id="exec1", task_id="task", program_id="view-program", seed=1, calls=index,
        effects=[effect], task_outcome="failure", progress=0.25, trace_ref=str(trace),
        trace_checksum=original["trace_checksum"], execution_record=original, classification_ref="class1",
        registry_id="registry", interpretation_revision="revision")
    return dict(wave_id=f"wave{number}", interpretation_revision="revision", rows=[row], fresh=[row]), dict(calls=calls, contexts=contexts)


class Selection(unittest.TestCase):
    def test_two_comparisons_and_exact_decimal_progress(self):
        for best_success, best_progress, new_success, new_progress, expected in (
                (3,.4,2,.9,"old"), (3,.4,3,.5,"new"), (3,.5,3,.4,"old"), (3,.5,3,.5,"new"),
                (3,"0.5000000000001",3,"0.5000000000002","new")):
            result = select_evolution(rows("old",best_success,best_progress)+rows("new",new_success,new_progress),
                                      order("new"), "old", range(1,13))
            self.assertEqual(result["best_after"],expected)
        first = select_evolution(rows("fix",2,.5)+rows("new",0,.1), order("new"), None, range(1,13))
        self.assertEqual(first["best_after"],"new")
        self.assertEqual(development_scores(rows("p",1,"0.1234567890123"),range(1,13))["p"][1],
                         Fraction("0.1234567890123"))

    def test_candidate_order_survives_json_sorting_and_execution_completion_order(self):
        deployment = dict(programs={"z":{},"a":{}},program_order=[
            dict(index=1,name="program_01",program_id="z"), dict(index=3,name="program_03",program_id="a")])
        restored = program_order(json.loads(encode(deployment)))
        result = select_evolution(list(reversed(rows("a",0,.1)+rows("z",0,.1))), restored, None, range(1,13))
        self.assertEqual(result["round_best"],"z")
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("program_03","program_01","program_02"):(root/name).mkdir()
            self.assertEqual([(i,p.name) for i,p in program_folders(root)],[(1,"program_01"),(2,"program_02"),(3,"program_03")])
        with self.assertRaises(KeyError):program_order(dict(programs={"z":{}}))

    def test_build_rejections_preserve_index_without_changing_program_identity(self):
        from test_problem_evolution import service_fixture
        from test_tool_pool import write_program, work
        svc,_,_=service_fixture()
        draft=work()
        for name in ("program_01","program_02","program_03"):(draft/name).mkdir()
        write_program(draft/"program_01", "def broken(:", aliases=[])
        write_program(draft/"program_02", "def run_task(public,tools): return 2", aliases=[])
        write_program(draft/"program_03", "def run_task(public,tools): return 3", aliases=[])
        programs,errors=svc._build_programs(draft,{}, {})
        self.assertEqual([b["candidate_index"] for b in programs.values()],[2,3])
        self.assertEqual(list(errors),["program_01"])
        other=work();(other/"program_01").mkdir();write_program(other/"program_01", "def run_task(public,tools): return 2", aliases=[])
        rebuilt,_=svc._build_programs(other,{}, {})
        self.assertEqual(next(iter(rebuilt)),next(iter(programs)))

    def test_empty_incomplete_and_invalid_progress_fail(self):
        for data in ([],rows("p",1,.1)[:-1],rows("p",1,None),rows("p",1,"NaN"),rows("p",1,True)):
            with self.assertRaises(ValueError):development_scores(data,range(1,13))

    def test_validation_mode_is_explicit_and_heldout_follows_saved_selection(self):
        def candidate(pid, progress, success, seeds):
            return dict(candidate=pid,complete=True,missing_seeds=[],mean_progress_score=progress,
                success_rate=success,requested_instance_ids=list(seeds),
                trials=[dict(instance_id=n,status="complete") for n in seeds])
        validation=dict(candidates=[candidate("fix",.9,.5,[13]),candidate("best",.1,.5,[13])])
        self.assertEqual(select_validation_winner(validation,"fix","best")["winner"],"fix")
        self.assertEqual(select_validation_winner(validation,"fix","best",selection_mode="success_only")["winner"],"best")
        for entry in validation['candidates']:
            entry['mean_progress_score']=None
        self.assertEqual(select_validation_winner(validation,"fix","best",selection_mode="success_only")["winner"],"best")
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            def evaluate(codes,seeds,output,phase):
                if phase=="validation":return validation
                self.assertEqual(json.loads((path/"selection.json").read_text())["winner"],"best")
                self.assertEqual(list(codes),["best"])
                return dict(candidates=[candidate("best",0,0,seeds)])
            result=evaluate_frozen_policies(evaluate,{"fix":"fix.py","best":"best.py"},initial="fix",final="best",
                validation_seeds=[13],evaluation_seeds=range(25,49),validation_path=path/"validation",
                heldout_path=path/"heldout",validation_phase="validation",heldout_phase="heldout",selection_mode="success_only")
            self.assertEqual(len(result["selected_result"]["trials"]),24)


class FormalFeedback(unittest.TestCase):
    def test_group_rollback_leaves_no_phantom_scored_candidate(self):
        from types import SimpleNamespace
        from policies.ours.tool_pool.agent import DeliveryError
        from policies.ours.tool_pool.search import ProblemSearch
        with TemporaryDirectory() as tmp:
            root=Path(tmp);draft=root/"submission"
            publish(draft/"submit.json",dict(candidates=["one","two","bad"]))
            for name in ("one","two","bad"):
                publish(draft/name/"card.json",{})
                (draft/name/"tool.py").write_text("def run(inputs): return inputs")
            search=ProblemSearch.__new__(ProblemSearch)
            search.versions={};search.summaries=[];search.result_rows={};search.result_records={}
            search.case_plan=[];search.epoch="epoch";search.stage="stage";search.champion=None
            search.s=SimpleNamespace(seed=0,shared=root/"library")
            def new_tool(folder,inner,index):
                if folder.name=="bad":raise DeliveryError("invalid third implementation")
                search.versions[folder.name]=(inner,index)
            search.new_tool=new_tool;search.ranked=lambda:[]
            with self.assertRaisesRegex(DeliveryError,"exactly three"):
                search.propose(draft,1)
            self.assertEqual(search.versions,{})
            search.score_all()
            self.assertEqual(search.feedback["candidate_summaries"],[])
            self.assertEqual(len(search.feedback["delivery_attempts"]),1)
            self.assertEqual(search.feedback["epoch_id"],"epoch")


class ControllerSelection(unittest.TestCase):
    def test_retained_best_and_both_resume_entries(self):
        from types import SimpleNamespace
        from policies.ours.tool_pool.controller import run_task
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundles={pid:dict(program_id=pid,registry=dict(aliases={})) for pid in ("fix","b","c","d","e")}
            scores={"fix":(2,.3),"b":(0,.1),"c":(3,.5),"d":(2,.9),"e":(3,.5)}
            svc=SimpleNamespace(root=root,shared=root/"library",manifest={},seeds=list(range(1,13)),
                method=dict(max_outer_rounds=4),builder=SimpleNamespace(initial=lambda:bundles["fix"]),
                pool=SimpleNamespace(load=lambda ref:dict(tools={})),program=lambda pid:bundles[pid],cache=None,
                offered_tools=lambda:{},matrix_scores=lambda waves:[],stats=lambda *args,**kwargs:{},
                describe=lambda *args,**kwargs:{},maintenance_evidence=lambda *args:[],
                tool_choices=lambda *args:{},stage_capability=lambda *args:{},
                program_tools=lambda allowed,candidates,reference:({},{}),
                lightweight_packet=lambda *args:({},{}),packet=lambda *args:({},{}),
                evaluate_frozen=lambda initial,final,state:state)
            stage_calls=[]
            def stage(name,role,*args,**kwargs):
                stage_calls.append((svc.outer,role))
                if role=="A5":return "pool"
                pid="bcde"[svc.outer-1]
                publish(root/f"outer_{svc.outer:02d}/deployment_manifest.json",
                        dict(programs={pid:{}},program_order=order(pid)))
                return {pid:bundles[pid]}
            svc.stages=SimpleNamespace(run=stage)
            def execute(programs,reference,*args,**kwargs):
                pids=dict.fromkeys([b["program_id"] for b in programs]+([reference["program_id"]] if reference else []))
                data=[dict(r,execution_id=pid+str(r["seed"]),calls=[]) for pid in pids for r in rows(pid,*scores[pid])]
                return dict(complete=True,rows=data)
            svc.wave=lambda matrix,programs,reference,outer,**kwargs:dict(wave_id=f"w{outer}",rows=matrix["rows"],fresh=matrix["rows"])
            def search_problems(*args):
                publish(root/f"outer_{svc.outer:02d}/analysis_summary.json",dict(problem_count=1,problem_ids=["p01"],
                    integration_note=None,kind="agent_judgment",manifest_identity="fixture-sealed-manifest",
                    source_stage=f"outer_{svc.outer:02d}/analysis"))
                return {"candidate":dict(epoch_id="epoch",problem_id="p01",use_plan="use")}
            with patch("policies.ours.tool_pool.interpretation.check_waves"), \
                    patch("policies.ours.tool_pool.controller.execute_wave",side_effect=execute), \
                    patch("policies.ours.tool_pool.controller.read_analysis_summary",side_effect=lambda root,outer:read_json(root/f"outer_{outer:02d}/analysis_summary.json")), \
                    patch("policies.ours.tool_pool.controller._search_problems",side_effect=search_problems):
                final,_=run_task(svc,"pool")
                self.assertEqual(final["final"],"e")
                self.assertEqual([json.loads((root/f"outer_{n:02d}/wave.json").read_text())["best_after"]
                                  for n in range(1,5)],["b","c","c","e"])
                count=len(stage_calls)
                self.assertEqual(run_task(svc,"pool")[0],final)
                self.assertEqual(len(stage_calls),count)
                # A published wave with an unfinished outer restores best_after.
                (root/"outer_04/outer_receipt.json").unlink()
                self.assertEqual(run_task(svc,"pool")[0],final)
                end=root/"outer_03/outer_receipt.json"
                value=json.loads(end.read_text());value["best_after"]="d"
                end.chmod(0o644);end.write_text(json.dumps(value))
                with self.assertRaisesRegex(RuntimeError,"inconsistent"):
                    run_task(svc,"pool")


class ExecutionPackages(unittest.TestCase):
    def test_native_publishes_content_before_trace_seal(self):
        from types import SimpleNamespace
        from policies.ours.tool_pool.native import NativeTrials, sha_file
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            native=NativeTrials.__new__(NativeTrials)
            native.root=root/"campaign/tasks/task"; native.config=dict(deployment=dict(python="unused")); native.task={}; native.gpus=[0]; native.cancelled=None
            native.jobs=SimpleNamespace(directory=lambda job:root/job)
            finish=dict(reusable=True,process_tree_stopped=True)
            bundle=dict(program_hash="p",program_id="p",hashes={"code.py":"code-sha"})
            def dispatch(request_path, spec):
                request=json.loads(request_path.read_bytes());directory=request_path.parent
                publish(directory/"monitor.json",dict(calls=[],contexts=[dict(capture_id="initial",operation="initial_observation",observation={})]))
                result=directory/"native.json"
                publish(result,dict(architectures=dict(ours=dict(protocols=dict(ours_development=dict(tasks=dict(task=dict(trials=[
                    dict(instance_id=1,executed_code_sha256="code-sha")]))))))))
                trial=dict(status="complete",native_result=str(result),task_completed=False,
                           artifact_dir=str(directory/"artifacts"),progress=dict(score=.25),started_at="recorded",execution_wall_seconds=.01)
                publish(directory/"native-response.json",dict(trial=trial,trial_finish=finish,task_tmp=request["policy_tmp"]))
                return dict(state="terminal",result=dict(process_stop_cause="returned",process_tree_stopped=True))
            native.residents=SimpleNamespace(dispatch=dispatch)
            manifest=dict.fromkeys(EXECUTION_FIELDS,"fixed")|dict(task_id="task",seed=1)
            with patch("policies.ours.tool_pool.native.Builder.verify",side_effect=lambda b:b), \
                    patch("policies.ours.tool_pool.monitor.load_trial_finish",return_value=finish):
                result=native.run(bundle,manifest,root/"execution",1)
            trace=json.loads(Path(result["trace_ref"]).read_bytes())
            content_path=Path(trace["public_trace_ref"])
            self.assertEqual(trace["files"][str(content_path)],sha_file(content_path))
            content=json.loads(content_path.read_bytes())
            self.assertEqual(content["source_binding"]["monitor_sha256"],trace["files"][trace["monitor_ref"]])
            self.assertNotIn("trace_sha256",content["source_binding"])
            self.assertEqual(content["execution"]["progress"],.25)

    def test_stage_resources_change_without_changing_bound_records(self):
        from policies.ours.tool_pool.services import TaskServices
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=recorded_wave(root)
            svc=TaskServices.__new__(TaskServices)
            svc.root=root;svc.shared=root/"library";svc.seed=1;svc.task=dict(task_id="task")
            svc.manifest=dict(task_instruction="first stage task")
            svc.formal=dict(tools={"v1":dict(card=dict(experience="Observed maintenance note"))})
            svc.offered_tools=lambda:{};svc.stats=lambda *args:{};svc.describe=lambda *args:{}
            svc.program=lambda pid:dict(program_id=pid)
            svc.mount_current_program=lambda b,files:dict(program_id=b["program_id"])
            first,files=svc.packet([wave],None,"A5",dict(program_id="first-best"))
            self.assertEqual(first["pool_notes"],{"v1":"Observed maintenance note"})
            svc.manifest["task_instruction"]="changed stage task";svc.outer=99
            for role in ("A12","A4","A5"):
                stage,mounted=svc.packet([wave],None,role,dict(program_id="new-best"))
                self.assertEqual(first["record_binding"],stage["record_binding"])
                self.assertEqual(first["record_summary"],stage["record_summary"])
                self.assertEqual({k:v for k,v in files.items() if k.startswith('rebuffer/')},
                                 {k:v for k,v in mounted.items() if k.startswith('rebuffer/')})
                self.assertNotEqual(first["current_program"],stage["current_program"])
                self.assertNotEqual(first["task_instruction"],stage["task_instruction"])

    def test_sampled_sources_actual_usage_and_incumbent_coverage(self):
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.builder import Builder
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.views import task_packet,render_brief
        from test_record_audit import seal
        from test_tool_pool import packet_material
        with TemporaryDirectory() as tmp:
            root=Path(tmp);pool=Pool(root/'library',[])
            builder=Builder(root,pool,dict(dependency_lock_hash='fixture'))
            def program(label):
                return builder.seal({'code.py':'pass\n','policy.py':f'def run_task(public,tools): return {label!r}\n',
                    'helpers/extra.py':f'def marker(): return {label!r}\n','tool_requirements.json':'{"aliases":[]}'},
                    dict(tools={},aliases={},api={},sites=[]))
            a,b,c=[program(label) for label in ('source-A','source-B','unselected-C')]
            wa,ma=recorded_wave(root/'a');wb,mb=recorded_wave(root/'b')
            ma['calls']=[];ma['contexts']=ma['contexts'][:1];wa['rows'][0]['effects']=[]
            seal(root/'a',wa,ma);wb['rows'][0]['effects']=[]
            for wave,bundle,eid in ((wa,a,'A'),(wb,b,'B')):
                row=wave['rows'][0];row['execution_id']=eid;row['program_id']='view-'+eid
                row['execution_record'].update(execution_id=eid,source_program_hash=bundle['program_id'])
            wave=dict(wave_id='combined',interpretation_revision='revision',rows=wa['rows']+wb['rows'],fresh=wa['fresh']+wb['fresh'])
            svc=TaskServices.__new__(TaskServices)
            svc.root=root;svc.shared=pool.root;svc.pool=pool;svc.seed=0;svc.task=dict(task_id='task')
            svc.manifest=dict(task_instruction='fixture',public_api=[]);svc.formal=pool.load(pool.initial);svc.prior_waves=[]
            for role in ('A12','A4'):
                packet,files=svc.packet([wave],None,role,a)
                previous=dict(kind='agent_judgment',source_stage='outer_00/analysis',integration_note='No tool calls were observed in the previous sample.')
                packet['previous_analysis']=previous
                summary=packet['record_summary'];stats={p['source_program_hash']:p for p in summary['sampled_program_statistics']}
                self.assertEqual(stats[a['program_id']]['generated_tool_calls'],0)
                self.assertEqual(stats[b['program_id']]['generated_tool_calls'],2)
                self.assertEqual(stats[b['program_id']]['view_program_ids'],['view-B'])
                self.assertTrue(all(t['execution_effect']['status']=='not_requested' for t in stats[b['program_id']]['tools']))
                inputs=root/role/'inputs';inputs.mkdir(parents=True)
                view=task_packet('stage',role,packet,{},packet_material(role,files))
                self.assertEqual(view['facts']['previous_analysis']['value'],previous)
                self.assertEqual(view['facts']['incumbent_sample_coverage']['value']['status'],'sampled')
                for name,data in files.items():
                    target=inputs/name;target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes(data.read_bytes() if isinstance(data,Path) else data)
                publish(inputs/'task_packet.json',view)
                reader=Reader(inputs);group='sample:'+b['program_id']
                source=reader.source(group)
                self.assertEqual(len(source['files']),2)
                self.assertIn('source-B',source['files'][group+':policy.py']['source'])
                self.assertEqual(view['sources']['program:policy.py']['file'],'inputs/'+packet['current_program']['file'])
                self.assertEqual(len(view['facts']['trace_sources']['value']),2)
                with self.assertRaisesRegex(ValueError,'not registered'):reader.source('sample:'+c['program_id'])
                with self.assertRaisesRegex(ValueError,'exact source-group file'):reader.source(group,functions=['run_task'])
                self.assertIn('run_task',reader.source(group+':policy.py',functions=['run_task'])['functions'])
                brief=render_brief(view)
                self.assertLess(brief.index('## record_summary'),brief.index('## previous_analysis'))
                self.assertIn('agent_judgment',brief)
                self.assertNotIn(group+':helpers/extra.py',brief)
                if role=='A4':
                    self.assertLess(brief.index('## record_summary'),brief.index('## program_source'))
                    self.assertIn('source-A',brief)
                target=inputs/view['sources'][group+':policy.py']['file'].removeprefix('inputs/')
                target.write_text('changed sampled source')
                with self.assertRaisesRegex(ValueError,'source changed'):reader.source(group)
            packet,_=svc.packet([wave],None,'A4',c)
            view=task_packet('stage','A4',packet,{},packet_material('A4',_))
            self.assertEqual(view['facts']['incumbent_sample_coverage']['value']['status'],'outside_sample')
            file=Path(b['files']['policy.py']);file.chmod(0o644);file.write_text('corrupted sealed source')
            with self.assertRaisesRegex(RuntimeError,'frozen program changed'):svc.packet([wave],None,'A12',a)

    def test_snapshot_reuse_and_stage_state_independence(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); shared=root/"library"
            wave,_=recorded_wave(root)
            first=get_packet(root,shared,[wave],None,7,"task")
            for _role in ("A12","A4","A5"):
                self.assertEqual(first,get_packet(root,shared,[wave],None,7,"task"))
            manifest,summary,files=first
            self.assertEqual(summary["sampled_records"]["denominator"],1)
            self.assertEqual(json.loads(files["statistics.json"].read_bytes())["tool_statistics"]["v1"]["runtime"]["attempted"],1)
            self.assertEqual(json.loads(files["statistics.json"].read_bytes())["tool_statistics"]["v1"]["execution_effect"]["joint_outcomes"],{"unknown":1})
            for name in files:
                self.assertFalse(any(term in name for term in ("brief","prompt","cases","results","fixture")))
            empty_fresh=dict(wave,wave_id="wave1",fresh=[])
            self.assertNotEqual(snapshot_identity([wave]),snapshot_identity([wave,empty_fresh]))
            newer=get_packet(root,shared,[wave,empty_fresh],None,7,"task")
            self.assertNotEqual(manifest["snapshot_id"],newer[0]["snapshot_id"])
            changed=deepcopy(wave);changed["interpretation_revision"]="changed"
            self.assertNotEqual(snapshot_identity([wave]),snapshot_identity([changed]))
            for field in ("classification_ref", "registry_id"):
                changed=deepcopy(wave);changed["rows"][0][field]="new-binding"
                self.assertNotEqual(snapshot_identity([wave]),snapshot_identity([changed]))

    def test_trace_fragments_keep_joint_scope_errors_and_zero_values(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,monitor=recorded_wave(root)
            content=public_trace(monitor,dict(execution_id="exec1"),"monitor-sha")
            fragment=content["fragments"][0]
            self.assertEqual([c["invocation_id"] for c in fragment["calls"]],["tool1","tool2","public1"])
            self.assertEqual(fragment["calls"][0]["inputs"],dict(zero=0,flag=False,null=None))
            self.assertEqual(fragment["calls"][1]["error"],"example")
            manifest,_,files=get_packet(root,root/"library",[wave],"manipulation",0,"task")
            body=json.loads(files["traces/T01.json"].read_bytes())
            self.assertEqual(body["fragments"][0]["effects"][0]["subjects"],["tool1","tool2"])
            self.assertEqual(body["execution"]["source_program_hash"],"physical-program")
            self.assertEqual(body["execution"]["view_program_id"],"view-program")
            self.assertFalse(any("results/" in name for name in files))
            self.assertEqual(manifest,get_packet(root,root/"library",[wave],"manipulation",0,"task")[0])

    def test_public_asset_resolution_does_not_interpret_application_attachment_keys(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,monitor=recorded_wave(root);row=wave["rows"][0]
            # An application field is data, never a Host file grant.
            content=public_trace(monitor,dict(execution_id="exec1"),"monitor")
            content["fragments"][0]["calls"][0]["output"]={"attachment":{"file":"facts/private.json"}}
            from policies.ours.tool_pool.rebuffer import trace_body
            class Source(dict):
                def read(self,file):
                    if file=="content.json":return encode(content)
                    raise AssertionError("application attachment field was treated as a file grant")
            source=Source(public_trace_ref="content.json",files={},monitor_ref="monitor.json")
            body,_=trace_body(row,source,monitor,None,{},root/"objects")
            self.assertEqual(body["fragments"][0]["calls"][0]["output"],{"attachment":{"file":"facts/private.json"}})
            content["fragments"][0]["calls"][0]["output"]={"__ours_record_asset__":True,"file":"facts/private.json","sha256":"fake"}
            with self.assertRaisesRegex(RuntimeError,"invalid public content asset"):
                trace_body(row,source,monitor,None,{},root/"objects")

    def test_physical_statistics_deduplicate_cached_program_views(self):
        from policies.ours.tool_pool.records import statistics
        with TemporaryDirectory() as tmp:
            wave,_=recorded_wave(Path(tmp));reused=deepcopy(wave["rows"][0])
            reused["program_id"]="another-legal-view"
            reused["classification_ref"]="another-classification"
            report=statistics([wave,dict(rows=[reused])],[])
            self.assertEqual(report["v1"]["runtime"]["attempted"],1)
            self.assertEqual(report["v1"]["execution_effect"]["joint_outcomes"],{"unknown":1})

    def test_reader_batches_direct_fragments_and_rejects_scope_or_content_changes(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);wave,_=recorded_wave(root)
            manifest,_,files=get_packet(root,root/"library",[wave],None,0,"task")
            inputs=root/"workspace/inputs";mount=inputs/"rebuffer/global"
            for name,src in files.items():
                dst=mount/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(src.read_bytes())
            binding={k:manifest[k] for k in ("packet_id","snapshot_id","scope","records","files")}
            binding["root"]="inputs/rebuffer/global/"
            publish(inputs/"task_packet.json",dict(role="A4",stage="stage",source_version="stage1",facts={},
                record_binding=binding,tool_definitions={}))
            reader=Reader(inputs)
            result=reader.query(dict(records=["global:T01","global:T01:F01"]))
            self.assertTrue(result["complete"])
            for names in (["direction:manipulation:T01"],["global:../../foo"],["global:T01:F99"]):
                with self.assertRaises(ValueError):reader.read_records(names)
            (mount/"traces/T01.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"changed"):reader.read_records(["global:T01"])

    def test_structural_lists_stay_in_trace_and_large_payload_lists_are_attachments(self):
        with TemporaryDirectory() as tmp:
            original=dict(timeline=[dict(invocation_id=f"call_{n}",status="returned") for n in range(2050)],
                          output=list(range(10000)))
            assets={};projected=externalize(original,assets,Path(tmp))
            self.assertIsInstance(projected["timeline"],list)
            self.assertEqual(len(projected["timeline"]),2050)
            self.assertEqual(json.loads(assets[projected["output"]["file"]].read_bytes()),original["output"])

    def test_large_codec_values_are_external_without_numpy_restore(self):
        import numpy as np
        from policies.ours.runtime import encode as codec, restore_public
        with TemporaryDirectory() as tmp:
            original=dict(points=np.zeros((10000,3),dtype=np.float32),scalar=0,flag=False,empty=None,
                          pair=(1,float("nan")))
            coded=codec(original);assets={}
            with patch("numpy.load",side_effect=AssertionError("no array restoration during assembly")):
                projected=externalize(coded,assets,Path(tmp))
            self.assertEqual(len(assets),1)
            ref=projected["points"]
            self.assertEqual(ref["dtype"],"float32");self.assertEqual(ref["shape"],[10000,3])
            self.assertEqual(json.loads(assets[ref["file"]].read_bytes()),coded["items"]["points"])
            self.assertEqual(projected["pair"]["__ours_tuple__"][0],1)


if __name__=="__main__":unittest.main()
