from test_tool_pool import tool_contract, critic_contract
"""A12 critic binding/function checks using published snapshots, without any simulator."""
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
import numpy as np

from test_tool_pool import work, PYTHON, diagnostic_runtime
from policies.ours.runtime import encode, restore_public
from policies.ours.pose_api import Pose
from policies.ours.privileged.types import Reading, Stamp
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.validation import io_contract
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.reference_bindings import resolve, reference_catalog
from policies.ours.tool_pool.storage import identity, encode as json_bytes
from policies.ours.tool_pool.views import snapshot
from robolab.benchmark.workspace_tools import execute_workspace_tool

CLASSIFY = 'def classify_case(case,api):\n    return {"evaluation_status":"quality","reason":"public input is usable; references are diagnostic"}\n'

CRITIC = 'def evaluate(output,case,api):\n    assert not any(hasattr(case,k) for k in ("case_ref","snapshot_file","inputs_ref","context_ref","references_ref"))\n    if output.get("raise"): raise ValueError("explicit fixture error")\n    if output.get("nan"): return {"score":float("nan")}\n    if output.get("bad"): return {"score":True}\n    return {"score":output["score"],"ready":False,"measurements":{}}\ndef check_effect(event,api):\n    if event.public_context.get("bad"): return {"status":"invalid"}\n    return {"status":"pass","measurements":{}}\n'


def fixture(root):
    data = root/"captured";data.mkdir()
    stamp = Stamp(0,0,0,0.)
    prim = "/World/envs/env_0/scene/item"
    joint = prim+"/slide"
    frame0=np.eye(4);frame1=np.eye(4);frame1[0,3]=.2
    sample = dict(stamp=asdict(stamp), camera_frames={"cam":7}, queries=[], catalog=dict(entities={"item":prim,"hinged":"/hinged"},
            joints={"slide":joint},robots=["robot"]))
    reads=[
      ("get_pose",["item"],{},dict(Pose.world([1.,2.,3.],[0.,0.,0.,1.],reference_point="origin"),prim_path=prim)),
      ("get_body_velocity",["item"],{},dict(linear_world_m_s=np.ones(3),angular_world_rad_s=np.ones(3)*2)),
      ("get_surface_geometry",["item"],{},dict(meshes=[dict(vertices_world=np.zeros((3,3)),bounds_world=np.array([[0.,0.,0.],[1.,1.,1.]]))])),
      ("get_collision_geometry",[None],{"detail":"bounds"},dict(shapes=[dict(prim_path=prim+"/shape",bounds_world=np.array([[0.,0.,0.],[1.,2.,3.]]))])),
      ("get_joint_axis",["slide"],{},dict(prim_path=joint,body0=[prim],body1=["/fixed"],point_world=np.zeros(3),
            direction_world=np.array([1.,0.,0.]),axis_local=np.array([1.,0.,0.]),frame0_world=frame0,frame1_world=frame1,kind="prismatic")),
      ("get_joint_position",["slide"],{},dict(position=.2,unit="m")),
      ("get_joint_limits",["slide"],{},dict(lower=0.,upper=.5,unit="m")),
      ("get_camera_state",["cam"],{},dict(camera_id="cam",camera_frame=7,pose_world=np.eye(4))),
      ("get_visible_mask",["item","cam"],{},dict(mask=np.ones((2,3),dtype=bool),camera_id="cam",camera_frame=7)),
      ("get_part_structure",["item"],{},dict(parts=[dict(prim_path=prim)])),
      ("get_robot_state",["robot"],{},dict(joints=np.zeros(2))),
      ("get_contact",["finger","item"],{"detail":"forces"},dict(normal_forces_world=np.ones((2,3)))),
      ("get_contact",["finger","item"],{"detail":"points"},dict(contacts=[dict(point_world=np.zeros(3))])),
    ]
    files={}
    for i,(method,args,kwargs,value) in enumerate(reads):
        saved=Reading(value,stamp,"fixture").save(data/f"q{i:02}")
        manifest=Path(saved["output"]["artifact"]["manifest_path"]);folder=manifest.parent
        digests={name:hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in ("reading.json","arrays.npz")}
        sample["queries"].append(dict(method=method,args=args,kwargs=kwargs,status="ok",
            manifest=str(manifest.relative_to(data)),files_sha256=digests))
        files.update({str(folder/name):sha for name,sha in digests.items()})
    sample.update(visible_geometry={"item":dict(center=[1.,2.,3.],camera="cam",frame=7)},
      native_held_object={"0":"item"},
      joint_openings={"item":dict(value=.2,residual=.01,transverse=.001,unit="m",joint="slide",closed_side="lower"),
                      "hinged":dict(value=60.,residual=1.,transverse=0.,unit="deg",joint="hinge",closed_side="lower")})
    index=data/"index.json";index.write_bytes(json_bytes(dict(calls={identity("capture_1"):dict(after=sample)},
                                                             entity_aliases={"public item":"item"})))
    files[str(index)]=hashlib.sha256(index.read_bytes()).hexdigest()
    source=dict(private_fact_index=str(index),files=files)
    return source,sample


def write_samples(workspace, rows=()):
    """Explicit new-protocol unit fixtures, independent of generated estimates."""
    samples=[]
    for i,row in enumerate(rows):
        samples.append(dict(id=f"sample_{i}",role="example",answer_source={"kind":"analytic_literal","explanation":"Independent literal CPU answer supplied by this test."},expected={"ready":False} if "output" in row else {"status":"unknown"}) | row)
    for role,value in (("better",2),("worse",0),("boundary",1)):
        samples.append(dict(id=role,role=role,pair_id="scalar_pair",answer_source={"kind":"analytic_literal","explanation":"Analytic CPU identity: score equals the supplied scalar."},case_ref="case_01",output=dict(score=value),
            expected=dict(score_min=value,score_max=value,ready=False)))
    config=normalize_critic(json.loads((workspace/'outputs/submission/problems/p01/critic.json').read_text()),reference_catalog(),'perception')
    references={r['id']:dict(available=False,value=None,reason='Explicit unavailable synthetic evidence',
                 **{k:r[k] for k in ('semantic','frame','unit')}) for r in config['references']}
    samples.append(dict(id='preparation_quality',prepare_from_context=True,
        case=dict(inputs=dict(value=7),context=dict(value=7)),references=references,
        expected=dict(evaluation_status='quality'),answer_source=dict(kind='analytic_literal',
            explanation='Independent literal extraction: identity preparer preserves the supplied integer.')))
    if not any('event' in row for row in rows):
        for checker in config['effect_checkers']:
            refs={r['id']:dict(available=True,value=[1.,2.,3.],
                 **{k:r[k] for k in ('semantic','frame','unit')}) for r in config['references'] if r['id'] in checker['reference_ids']}
            samples.append(dict(id='effect_'+checker['checker_id'],references=refs,
                event=dict(checker_id=checker['checker_id'],goal_kind=checker['goal_kind'],public_context={},
                    checkpoint=dict(reached=True,event=checker['checkpoint']),
                    subjects=[dict(subject_role=role,inputs={},output={}) for role in checker.get('subject_roles',[checker.get('subject_role')])]),
                expected=dict(status='pass'),answer_source=dict(kind='analytic_literal',explanation='Explicit normal checker fixture answer.')))
    path=workspace/"outputs/submission/problems/p01/critic_fixtures.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in samples)+"\n")
    return str(path.relative_to(workspace))


class A12CriticSelfTest(unittest.TestCase):
    def test_independent_rotation_degeneracy_and_confidence_fixtures(self):
        code='''from critic_math import rotate_vector_xyzw, direction_error
import numpy as np
def evaluate(output,case,api):
    direction=np.asarray(output['direction'],dtype=float)
    if not np.linalg.norm(direction):
        return {'score':0.,'ready':False,'measurements':{}}
    expected=rotate_vector_xyzw(case.inputs['q'],case.inputs['vector'])
    score=1.-direction_error(direction,expected)/np.pi
    return {'score':score,'ready':bool(score>.999),'measurements':{}}
def check_effect(event,api):
    return {'status':'unknown','measurements':{},'reason':'no physical evidence'}
'''
        variants={'correct':code,
            'transpose':code.replace("case.inputs['q'],case.inputs['vector']", "[-x for x in case.inputs['q'][:3]]+[case.inputs['q'][3]],case.inputs['vector']"),
            'degenerate':code.replace("'score':0.,'ready':False", "'score':1.,'ready':True"),
            'confidence':code.replace("'score':score,", "'score':score+output.get('confidence',0)*.1,")}
        for name,source in variants.items():
            with self.subTest(variant=name):
                w,_,_,_=self.package(config={},code=source,
                    inputs=dict(q=[0.,0.,2**-.5,2**-.5],vector=[1.,0.,0.]))
                fixtures=[]
                for role,direction,score in [('better',[0,1,0],1.),('worse',[0,-1,0],0.),('boundary',[1,0,0],.5)]:
                    fixtures.append(dict(id=role,role=role,pair_id='rotation',case_ref='case_01',output=dict(direction=direction),
                        expected=dict(score_min=score,score_max=score,ready=score==1.),atol=1e-12,
                        answer_source=dict(kind='analytic_literal',explanation='Active +90 degrees around Z maps X to Y; opposite Y is pi away and X is pi/2 away.')))
                for ident,output,score in [('zero',dict(direction=[0,0,0]),0.),
                        ('confidence_low',dict(direction=[0,1,0],confidence=0.),1.),
                        ('confidence_high',dict(direction=[0,1,0],confidence=1.),1.)]:
                    fixtures.append(dict(id=ident,role='example',case_ref='case_01',output=output,
                        expected=dict(score_min=score,score_max=score,ready=score==1.),atol=1e-12,
                        answer_source=dict(kind='analytic_literal',explanation='Zero direction cannot be used. Confidence alone changes no vector or independent functional property.')))
                fixtures.append(dict(id='mixed',role='example',case=dict(inputs=dict(q=[.5,.5,.5,.5],vector=[1,2,3]),context={}),
                    output=dict(direction=[3,1,2]),expected=dict(score_min=1.,score_max=1.,ready=True),atol=1e-12,
                    answer_source=dict(kind='analytic_literal',explanation='The 120-degree active rotation around (1,1,1) cycles X->Y->Z->X, so components (1,2,3) become (3,1,2).')))
                fixtures.extend([
                    dict(id='preparation',prepare_from_context=True,case=dict(inputs={'value':7},context={'value':7}),
                        expected=dict(evaluation_status='quality'),answer_source=dict(kind='analytic_literal',explanation='Independent identity extraction.')),
                    dict(id='quality_event',event=dict(checker_id='goal_1',goal_kind='output_quality',public_context={},
                        checkpoint=dict(reached=True,event='subject_output_available'),subjects=[dict(inputs={},output={},subject_role='output')]),
                        references={},expected=dict(status='unknown'),answer_source=dict(kind='analytic_literal',explanation='This declared checker explicitly makes no physical claim.'))])
                path=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
                path.write_text('\n'.join(json.dumps(f) for f in fixtures)+'\n')
                result,summary=self.run_cli(w,['--cases','all'])
                self.assertEqual(result.returncode==0,name=='correct',json.dumps(summary))

    def package(self, config=None, context=None, code=CRITIC, historical=False, inputs=None, formal_tools=None, prepare_source=None, target_overrides=None):
        root=work();source,sample=fixture(root)
        if historical:
            from policies.ours.tool_pool.facts import capture_ik, seal_ik_model
            from robolab.core.motion.lift2_model import Lift2Kinematics
            backend=SimpleNamespace(_kinematics=Lift2Kinematics(),get_joint_positions=lambda:np.zeros(20),
                get_base_pose_world=lambda:(np.zeros(3),np.array([1.,0.,0.,0.]),0.))
            data=Path(source["private_fact_index"]).parent
            sample["historical_ik"]=capture_ik(backend,seal_ik_model(backend,data))
            index=Path(source["private_fact_index"])
            index.write_bytes(json_bytes(dict(calls={identity("capture_1"):dict(after=sample)},entity_aliases={})))
            source["files"].update({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (data/"ik").iterdir()})
            source["files"][str(index)]=hashlib.sha256(index.read_bytes()).hexdigest()
        context=context or dict(operation="get_object_pose",target_entity="item",input_camera="cam",input_frame=7,arm=0)
        config=config if config is not None else dict(references=[dict(profile="entity_origin",name="origin",entity_binding="context.target_entity")])
        config = critic_contract(config)
        for ref in config.get("references",[]):ref.setdefault("required",False)
        code=CLASSIFY+code if "def classify_case(" not in code else code
        packet=dict(primary_Q="perception",formal_tools={} if formal_tools is None else formal_tools,reference_profiles=reference_catalog(),
                    preview=[dict(case_ref="case_01",case_id="one",file="preview/case_01.json")])
        material=snapshot(source,"capture_1","exec")
        material.update({"preview/case_01.json":json_bytes(dict(seed=1,canonical_seed_id=1,source_context_ref=["exec","capture_1"],
            execution_id="exec",capture_id="capture_1",case_id="one",outcome="failure",program="program",
            inputs_ref=dict(file="values/input.json"),context_ref=dict(file="values/context.json"),
            snapshot_file="snapshots/exec/capture_1/facts.json")),
            "values/input.json":json_bytes(encode(inputs if inputs is not None else dict(points=np.ones((2,3))))),
            "values/context.json":json_bytes(encode(context))})
        prepare_source=prepare_source or 'def prepare_inputs(context): return context\n'
        target=tool_contract(dict(output_schema={"normal":{},"rejection":None},objective="fixture",context_operations=[context.get("operation","get_object_pose")]))
        target.update(target_overrides or {})
        problem=dict(id="p01",Q="perception",problem="Measure the observed item",use_plan="Consume its recorded position")
        material["prepared/p01/bundle.json"]=json_bytes(dict(target=dict(target,primary_Q="perception"),
            preparation_contract=io_contract(target),version="fixture_preparation",material_files=list(material),problem=problem,prepare_sha256=hashlib.sha256(prepare_source.encode()).hexdigest(),preview=packet["preview"],input_schemas={}))
        stages=Stages(root/"ours/tasks/fixture",{},30,threading.Event());saved={}
        def backend(job,*,workspace,**kwargs):
            saved["workspace"]=workspace
            (workspace/"outputs/submission/problems.json").write_text(json.dumps(dict(problems=[problem])))
            folder=workspace/"outputs/submission/problems/p01";folder.mkdir(parents=True)
            (folder/"target.json").write_text(json.dumps(target))
            (folder/"prepare_inputs.py").write_text(prepare_source)
            (folder/"critic.json").write_text(json.dumps(config))
            (folder/"critic.py").write_text(code)
            write_samples(workspace)
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        with patch.object(stages.backend,"run",side_effect=backend):
            stages.run("outer_01/analysis","A12",packet,material)
        return saved["workspace"],source,sample,context

    def run_cli(self,w,args):
        diagnostic_runtime(w)
        result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A12","outputs/submission","--problem-id","p01",*args],
            cwd=w,capture_output=True,text=True,timeout=20,env={"PATH":"/usr/bin:/bin","HOME":str(w/".tmp"),
              "TMPDIR":str(w/".tmp"),"PYTHONDONTWRITEBYTECODE":"1","OPENBLAS_NUM_THREADS":"1"})
        return result,json.loads(result.stdout) if result.stdout else {}

    def test_self_test_rejects_problem_metadata_changed_after_preparation(self):
        w,_,_,_=self.package()
        path=w/"outputs/submission/problems.json"
        original=json.loads(path.read_text())
        for field,value in (("problem","Reworded bottleneck"),("use_plan","Reworded use"),("Q","motion")):
            with self.subTest(field=field):
                changed=json.loads(json.dumps(original));changed["problems"][0][field]=value
                path.write_text(json.dumps(changed))
                result,summary=self.run_cli(w,["--cases","all"])
                self.assertEqual(result.returncode,1,result.stderr)
                self.assertIn("ValueError",summary["error_types"])
                self.assertIn("problem metadata differs",json.dumps(summary))
        path.write_text(json.dumps(original))
        result,summary=self.run_cli(w,["--cases","all"])
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(summary["counts"]["error"],0)

    def test_shared_normalization_and_all_published_profile_values(self):
        specs=[]
        for name in reference_catalog():
            if name=="historical_ik":continue  # Existing historical IK fixture covers host solver; missing local assets tested separately.
            spec=dict(name=name,profile=name,entity_id="item")
            if name in ("joint_axis","joint_anchor","joint_position","joint_limits","joint_geometric_position"):
                spec.update(joint_id="slide",unit="m")
            if name in ("opening_angle_from_closed","closed_angle_residual"):spec["entity_id"]="hinged"
            if name in ("visible_geometry","visible_mask"):spec.update(camera_binding="context.input_camera",time_binding="context.input_frame")
            if name=="camera_state":spec.update(entity_id="cam",time_binding="context.input_frame")
            if name=="robot_state":spec.update(robot_id="robot");spec.pop("entity_id")
            if name in ("contact_points","contact_forces"):spec.update(sensor_id="finger")
            specs.append(spec)
        w,source,sample,context=self.package(dict(references=specs))
        formal=normalize_critic(critic_contract(dict(references=specs)),reference_catalog(),"perception")
        expected={s["id"]:resolve(s,context,source,"capture_1","after") for s in formal["references"]}
        self.assertTrue(all(value["available"] for value in expected.values()), expected)
        expected_file=w/"outputs/expected.json";expected_file.write_bytes(json_bytes(expected))
        program='''import sys,json
sys.path.insert(0,"inputs")
from case_data import load_prepared_case
from public_codec import restore_public
case,api,diagnostics=load_prepared_case("p01","case_01")
assert diagnostics["config"] == json.load(open("outputs/config.json"))
assert diagnostics["references"] == json.load(open("outputs/expected.json")), diagnostics
assert set(vars(case)) == set(json.load(open("outputs/case_keys.json")))
assert case.inputs["points"].shape==(2,3)
assert len(diagnostics["references"])==25
print("consistent")
'''
        (w/"outputs/config.json").write_bytes(json_bytes(formal))
        (w/"outputs/case_keys.json").write_text(json.dumps(["seed","canonical_seed_id","source_context_ref","execution_id","capture_id",
            "case_id","outcome","program","inputs","context"]))
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(program)))))
        self.assertEqual(result.get("returncode"),0,result)
        self.assertIn("consistent",result["stdout"])

    def test_binding_and_explicit_functions_keep_low_scores_and_missing_effect_unknown(self):
        w,*_=self.package(context=dict(target_entity="missing",operation="observe"))
        event=dict(checker_id="goal_1",goal_kind="output_quality",public_context={},
            checkpoint=dict(reached=True,event="subject_output_available"),subjects=[dict(subject_role="output",inputs={},output={})])
        write_samples(w,[dict(case_ref="case_01",output=dict(score=0)),dict(case_ref="case_01",event=event)])
        r,summary=self.run_cli(w,["--out","outputs/self_test/functions"])
        self.assertEqual(r.returncode,1,r.stderr+str(summary));self.assertFalse(summary["passed"])
        self.assertIn("lacks an executed independent fixture",json.dumps(summary))
        self.assertEqual(summary["scores"],dict(min=0,max=2))
        self.assertEqual(summary["effect_statuses"],{"unknown":1})
        self.assertTrue(summary["reference_unavailable"])
        self.assertFalse(list(w.parents[3].glob("**/epochs/*.json")))

    def test_host_unknown_preconditions_do_not_validate_unexecuted_checker_metrics(self):
        metric=dict(name="distance_m",role="ranking",semantic="analytic distance",unit="m",
            reference="same-case input",applicability="available checkpoint",missing="error",scopes=["output_quality"])
        code=CRITIC.split("def check_effect",1)[0]+'def check_effect(event,api):\n    raise AssertionError("blocked checker must not run")\n'
        for missing_reference in (True,False):
            with self.subTest(missing_reference=missing_reference):
                context=dict(target_entity="missing" if missing_reference else "item",operation="observe")
                w,*_=self.package(dict(references=[dict(profile="entity_origin",name="origin",entity_binding="context.target_entity")],metrics=[metric]),context=context,code=code)
                event=dict(checker_id="goal_1",goal_kind="output_quality",public_context={},
                    checkpoint=dict(reached=missing_reference,event="subject_output_available"),
                    subjects=[dict(subject_role="output",inputs={},output={})])
                write_samples(w,[dict(case_ref="case_01",event=event)])
                result,summary=self.run_cli(w,["--out","outputs/self_test/host_unknown"])
                self.assertEqual(result.returncode,1,result.stderr+json.dumps(summary))
                self.assertIn("lacks an executed independent fixture",json.dumps(summary))
                self.assertEqual(summary["effect_statuses"],{"unknown":1})
                self.assertTrue(any(row.get("reason_code")=="fixture_precondition_unavailable" for row in summary["not_tested"]))
                write_samples(w,[dict(case_ref="case_01",event=event,expected={"status":"pass"})])
                result,summary=self.run_cli(w,["--out","outputs/self_test/wrong_expected"])
                self.assertNotEqual(result.returncode,0)
                self.assertIn("FixtureError",summary["error_types"])
                message=json.dumps(summary)
                self.assertIn("unknown",message)
                self.assertIn("origin" if missing_reference else "checkpoint",message)

    def test_executed_checker_unknown_still_enforces_declared_missing_metric_policy(self):
        metric=dict(name="distance_m",role="ranking",semantic="analytic distance",unit="m",
            reference="same-case input",applicability="available checkpoint",missing="error",scopes=["output_quality"])
        code=CRITIC.split("def check_effect",1)[0]+'def check_effect(event,api):\n    return {"status":"unknown","measurements":{},"reason":"checker could not measure"}\n'
        w,*_=self.package(dict(references=[],metrics=[metric]),code=code)
        event=dict(checker_id="goal_1",goal_kind="output_quality",public_context={},
            checkpoint=dict(reached=True,event="subject_output_available"),subjects=[dict(subject_role="output",inputs={},output={})])
        write_samples(w,[dict(case_ref="case_01",event=event)])
        result,summary=self.run_cli(w,["--out","outputs/self_test/checker_unknown"])
        self.assertNotEqual(result.returncode,0)
        self.assertIn("missing declared metric/output field: distance_m",json.dumps(summary))

    def test_invalid_returns_exceptions_and_unexecuted_functions_are_distinct(self):
        for i,output in enumerate((dict(nan=True),dict(bad=True),{"raise":True})):
            w,*_=self.package();write_samples(w,[dict(case_ref="case_01",output=output)])
            result,summary=self.run_cli(w,["--out",f"outputs/self_test/invalid{i}"])
            self.assertNotEqual(result.returncode,0);self.assertFalse(summary["passed"])
            self.assertEqual(summary["counts"]["error"],1)
            self.assertTrue(any("traceback" in p.read_text() for p in (w/f"outputs/self_test/invalid{i}").glob("check_*.json")))
        w,*_=self.package()
        result,summary=self.run_cli(w,["--cases","case_01"])
        self.assertNotEqual(result.returncode,0)
        self.assertIn("complete prepared case plan",json.dumps(summary))

    def test_camera_phase_units_missing_query_and_integrity(self):
        spec=dict(profile="visible_geometry",name="v",entity_id="item",camera_binding="context.input_camera",time_binding="context.input_frame")
        w,*_=self.package(dict(references=[spec]),context=dict(input_camera="cam",observation=dict(input_frame=8)))
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/frame"])
        self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(s["reference_unavailable"])
        spec.update(profile="joint_position",entity_id="slide",unit="deg");spec.pop("camera_binding");spec.pop("time_binding")
        (w/"outputs/submission/problems/p01/critic.json").write_text(json.dumps(critic_contract(dict(references=[dict(spec,required=False)]))))
        write_samples(w)
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/unit"])
        self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(any("unit mismatch" in k for k in s["reference_unavailable"]))
        spec.update(profile="entity_origin",entity_id="item",sample_phase="terminal");spec.pop("unit")
        (w/"outputs/submission/problems/p01/critic.json").write_text(json.dumps(critic_contract(dict(references=[dict(spec,required=False)]))))
        write_samples(w)
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/phase"])
        self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(any("phase" in k for k in s["reference_unavailable"]))
        spec.pop("sample_phase");(w/"outputs/submission/problems/p01/critic.json").write_text(json.dumps(critic_contract(dict(references=[dict(spec,required=False)]))))
        # Replace a workspace link only; the host's original immutable evidence is untouched.
        facts_file=w/"inputs/snapshots/exec/capture_1/facts.json"
        facts=json.loads(facts_file.read_text())
        q=w/facts["root"]/Path(facts["after"]["queries"][0]["manifest"]).parent/"arrays.npz"
        q.unlink();q.write_bytes(b"corrupt")
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/integrity"])
        self.assertEqual(r.returncode,1,r.stderr);self.assertIn("DependencyError",s["error_types"])

    def test_timeout_reports_partial_and_keeps_completed_results(self):
        code=CRITIC.replace('    if output.get("raise"):', '    if output.get("sleep"): __import__("time").sleep(10)\n    if output.get("raise"):')
        w,*_=self.package(code=code)
        write_samples(w,[dict(case_ref="case_01",output=dict(score=0)),dict(case_ref="case_01",output=dict(sleep=True))])
        r,summary=self.run_cli(w,["--out","outputs/self_test/timeout","--timeout-seconds","3"])
        self.assertNotEqual(r.returncode,0);self.assertEqual(summary["state"],"timeout")
        self.assertFalse(summary["passed"]);self.assertEqual(summary["counts"]["timeout"],1)
        self.assertGreaterEqual(summary["counts"]["completed"],2)
        self.assertTrue((w/"outputs/self_test/timeout/index.json").is_file())

    def test_historical_reference_assets_bind_inside_real_workspace(self):
        w,source,_,context=self.package(dict(references=[dict(profile="historical_ik",name="ik",robot_id="robot")]),historical=True)
        config=normalize_critic(critic_contract(dict(references=[dict(profile="historical_ik",name="ik",robot_id="robot")])),reference_catalog(),"perception")
        formal=resolve(config["references"][0],context,source,"capture_1","after")
        (w/"outputs/expected_state.json").write_bytes(json_bytes(formal["value"]))
        code='''import sys,json
sys.path.insert(0,"inputs")
from case_data import load_prepared_case
case,api,diagnostics=load_prepared_case("p01","case_01")
ref=api.resolve("ik")
assert ref.available and ref.unit=="snapshot"
assert ref.value==json.load(open("outputs/expected_state.json"))
assert set(diagnostics["assets"])=={"historical_ik.py","ik_model.py","lift2.urdf"}
import historical_ik
print("historical assets bound")
'''
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(code)))))
        self.assertEqual(result.get("returncode"),0,result)

    def test_current_draft_is_reloaded_and_function_tests_run_inside_os_jail(self):
        w,*_=self.package()
        code="import sys;sys.path.insert(0,'inputs');from case_data import load_prepared_case; r=load_prepared_case('p01','case_01');assert r.case.inputs['points'].shape==(2,3);assert not hasattr(r.case,'snapshot_file')"
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(code)))))
        self.assertEqual(result["returncode"],0,result)
        config=w/"outputs/submission/problems/p01/critic.json";value=json.loads(config.read_text());value["parameters"]={"current":7};config.write_text(json.dumps(value))
        code="import sys;sys.path.insert(0,'inputs');from case_data import load_prepared_case;assert load_prepared_case('p01','case_01').api.parameters=={'current':7}"
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(code)))))
        self.assertEqual(result["returncode"],0,result)
        diagnostic_runtime(w)
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B inputs/self_test.py A12 outputs/submission --problem-id p01 --out outputs/self_test/jailed"))))
        self.assertEqual(result["returncode"],0,result)
        self.assertTrue(json.loads(result["stdout"])["passed"])

    def test_undeclared_reference_and_invalid_effect_do_not_pass(self):
        for config,code in (({},CRITIC.replace('    if output.get("raise"):', '    api.resolve("undeclared")\n    if output.get("raise"):')),
                            ({},CRITIC.replace('"status":"pass"','"status":"invalid"'))):
            w,*_=self.package(config=config,code=code)
            event=dict(checker_id="goal_1",goal_kind="output_quality",public_context={},checkpoint=dict(reached=True,event="subject_output_available"),subjects=[dict(subject_role="output",inputs={},output={})])
            write_samples(w,[dict(case_ref="case_01",event=event,expected={"status":"pass"})])
            r,summary=self.run_cli(w,["--out","outputs/self_test/invalid"])
            self.assertNotEqual(r.returncode,0);self.assertFalse(summary["passed"])

    def test_missing_name_validation_and_reset_anchor_are_explicitly_unavailable(self):
        w,*_=self.package(dict(references=[dict(profile="rotation_since_reset",entity_id="item",name="reset")]))
        facts_file=w/"inputs/snapshots/exec/capture_1/facts.json"
        facts=json.loads(facts_file.read_text())
        # A non-reset call cannot use its own pose as reset truth.
        facts["call_id"]="capture_2";facts_file.unlink();facts_file.write_text(json.dumps(facts))
        case_file=w/"inputs/preview/case_01.json"
        case=json.loads(case_file.read_text());case["capture_id"]="capture_2"
        case_file.unlink();case_file.write_text(json.dumps(case))
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/reset"])
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertTrue(any("reset anchor" in msg for msg in s["reference_unavailable"]))
        idx=w/"inputs/stage_context.json";packet=json.loads(idx.read_text());packet["scene_entity_binding"]=["fixture","fixture"]
        idx.unlink();idx.write_text(json.dumps(packet))
        config={"references":[dict(profile="entity_origin",name="alias",required=False,entity_binding="context.unknown_name")]}
        (w/"outputs/submission/problems/p01/critic.json").write_text(json.dumps(critic_contract(config)))
        write_samples(w)
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/names"])
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertTrue(s["reference_unavailable"])

    def test_long_function_stdout_is_saved_once_not_returned_to_terminal(self):
        code=CRITIC.replace('    if output.get("raise"):', '    print("local-test-log:"+"x"*30000)\n    if output.get("raise"):')
        w,*_=self.package(code=code)
        r,summary=self.run_cli(w,["--out","outputs/self_test/long"])
        self.assertEqual(r.returncode,0,r.stderr+str(summary))
        self.assertLess(len(r.stdout),5000)
        logs=list((w/"outputs/self_test/long/calls").glob("*/stdout.log"))
        self.assertEqual(sum("x"*30000 in p.read_text() for p in logs),9)  # determinism plus optional-reference control
        self.assertNotIn("x"*100,r.stdout)

    def test_index_integrity_is_checked_even_when_capture_is_missing(self):
        root=work();source,_=fixture(root)
        Path(source["private_fact_index"]).write_text('{"calls":{}}')
        with self.assertRaisesRegex(RuntimeError,"evidence payload changed"):
            snapshot(source,"not-recorded","exec")

    def test_stamp_integrity_errors_propagate_in_both_readers(self):
        w,source,sample,context=self.package()
        query=sample["queries"][0]
        manifest=Path(source["private_fact_index"]).parent/query["manifest"]
        value=json.loads(manifest.read_text());value["stamp"]["sim_step"]=123
        bad=json_bytes(value);manifest.write_bytes(bad)
        digest=hashlib.sha256(bad).hexdigest()
        query["files_sha256"]["reading.json"]=digest;source["files"][str(manifest)]=digest
        index=Path(source["private_fact_index"]);data=json.loads(index.read_text())
        data["calls"][identity("capture_1")]["after"]=sample
        index.write_bytes(json_bytes(data));source["files"][str(index)]=hashlib.sha256(index.read_bytes()).hexdigest()
        spec=normalize_critic(critic_contract(dict(references=[dict(profile="entity_origin",entity_id="item")])),reference_catalog(),"perception")["references"][0]
        with self.assertRaisesRegex(RuntimeError,"stamp changed"):
            resolve(spec,context,source,"capture_1","after")
        facts_path=w/"inputs/snapshots/exec/capture_1/facts.json"
        facts=json.loads(facts_path.read_text());facts["after"]["queries"][0]["files_sha256"]["reading.json"]=digest
        local_manifest=w/facts["root"]/query["manifest"];local_manifest.unlink();local_manifest.write_bytes(bad)
        facts_path.unlink();facts_path.write_bytes(json_bytes(facts))
        r,s=self.run_cli(w,["--cases","all","--out","outputs/self_test/stamp"])
        self.assertEqual(r.returncode,1,r.stderr)
        self.assertIn("DependencyError",s["error_types"])

    def test_verified_name_mapping_matches_formal_without_host_catalog_in_workspace(self):
        w,source,_,context=self.package(context=dict(target_entity="free query",operation="observe"))
        index=w/"inputs/stage_context.json";packet=json.loads(index.read_text())
        packet.update(scene_entity_binding=["fixture","fixture"],scene_entity_validation={"free query":["item","item"]})
        index.unlink();index.write_bytes(json_bytes(packet))
        normalized=normalize_critic(critic_contract(dict(references=[dict(profile="entity_origin",name="origin",entity_binding="context.target_entity")])),
            reference_catalog(),"perception",["fixture","fixture"])
        with patch("policies.ours.tool_pool.reference_bindings.registered_names",return_value={"free query":("item","item")}):
            ref=resolve(normalized["references"][0],context,source,"capture_1","after")
        self.assertTrue(ref["available"])
        (w/"outputs/expected.json").write_bytes(json_bytes(ref))
        script='''import sys,json
sys.path.insert(0,"inputs")
from case_data import load_prepared_case
c,a,d=load_prepared_case("p01","case_01")
assert d["references"]["origin"]==json.load(open("outputs/expected.json"))
assert not __import__("pathlib").Path("inputs/scene_entity_names.json").exists()
print("verified")
'''
        result=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(script)))))
        self.assertEqual(result.get("returncode"),0,result)

    def test_effect_cannot_read_reference_outside_its_formal_subset(self):
        config=dict(references=[dict(profile="entity_origin",name=name,entity_binding="context.target_entity")
                                for name in ("origin","extra")],
                    effects=[dict(name="only_origin",references=["origin"])])
        code=CRITIC.replace('    if event.public_context.get("bad"):', '    api.resolve("extra")\n    if event.public_context.get("bad"):')
        w,source,_,context=self.package(config=config,code=code)
        event=dict(checker_id="only_origin",goal_kind="output_quality",public_context={},
            checkpoint=dict(reached=True,event="subject_output_available"),subjects=[dict(subject_role="output",inputs={},output={})])
        write_samples(w,[dict(case_ref="case_01",event=event,expected={"status":"pass"})])
        r,s=self.run_cli(w,["--out","outputs/self_test/subset"])
        self.assertEqual(r.returncode,1,r.stderr)
        self.assertIn("ReferenceUnavailable",s["error_types"])
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        normalized=normalize_critic(critic_contract(config),reference_catalog(),"perception")
        ref=resolve(normalized["references"][0],context,source,"capture_1","after")
        result=IsolatedCalls(work()/"offline_comparison",python=PYTHON).execute("effect",code,
            dict(inputs=event,references={"origin":ref},parameters={}))
        self.assertEqual(result["status"],"reference_error",result)

    def test_import_failure_reports_unfinished_selected_checks(self):
        w,*_=self.package(code='raise RuntimeError("explicit import failure")\n'+CRITIC)
        r,summary=self.run_cli(w,["--out","outputs/self_test/import_failure"])
        self.assertNotEqual(r.returncode,0);self.assertEqual(summary["state"],"incomplete")
        self.assertFalse(summary["passed"])
        self.assertIn("explicit import failure",json.dumps(summary))


class CriticReturnContract(unittest.TestCase):
    def test_exact_evaluate_contract_and_goal_ordering(self):
        from policies.ours.tool_pool.ours_critic_api import assessment
        from policies.ours.tool_pool.critic_math import score_result
        good=score_result(2,True,{'error':0})
        self.assertEqual(assessment({'status':'ok','assessment':good}),good)
        invalid=[{k:v for k,v in good.items() if k!=field} for field in good]
        invalid += [dict(good,ready=v) for v in ('true',1,None)]
        invalid += [dict(good,score=v) for v in (float('nan'),float('inf'),-1,True,'2')]
        invalid += [dict(good,measurements=v) for v in ([],None,'x')]
        for value in invalid:
            with self.subTest(value=value):self.assertIsNone(assessment({'status':'ok','assessment':value}))
        def evaluate(error):return score_result(1/(1+error),error<=.1,{'distance':error})
        self.assertGreater(evaluate(0)['score'],evaluate(2)['score'])
        self.assertTrue(evaluate(0)['ready']);self.assertFalse(evaluate(2)['ready'])
