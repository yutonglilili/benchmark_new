from test_tool_pool import tool_contract, critic_contract
"""Current-packet directories keep authorized material and frozen stages unchanged."""
from pathlib import Path
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch
import numpy as np

from test_tool_pool import work
from policies.ours.runtime import encode
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.config import DEFAULTS
from policies.ours.tool_pool.reference_bindings import reference_catalog
from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.storage import read_json
from policies.ours.tool_pool.views import value_schema, stage_overview


class StageOverview(unittest.TestCase):
    def test_schema_reads_only_array_header_and_contains_no_values(self):
        value={"points":np.full((130,3),98765.4321,dtype=np.float32),"flag":True}
        coded=encode(value)
        with patch("numpy.load",side_effect=AssertionError("must not load array payload")):
            layout=value_schema(coded)
        self.assertEqual(layout,value_schema(value))
        self.assertEqual(layout["fields"]["points"],dict(type="ndarray",shape=[130,3],dtype="float32"))
        self.assertNotIn("98765",json.dumps(layout))
        self.assertNotIn("npy",json.dumps(layout))
        self.assertIn("layout_unavailable",value_schema({"__ours_type__":"ndarray","npy":"invalid"}))

    def test_global_overview_cannot_add_offline_cases_or_infer_units(self):
        packet=dict(task_instruction="A generic instruction",formal_tools_file="details/formal_tools.json",
            preview=[dict(case_id="not-authorized",file="preview/no.json")],cases=[dict(file="cases/no.json")])
        docs={"formal_tools":{"v":dict(selection_name="pool_tool_01",card={"name":"Estimator"},
            implementation=dict(code_file="dependencies/tool_v.py",contract=tool_contract(dict(input_description="world units"))))}}
        for role in ("A4","A5"):
            view=stage_overview("outer_01/programs",role,packet,docs)
            self.assertEqual(view["cases"],[]);self.assertEqual(view["input_schemas"],{})
            self.assertNotIn("preview/no",json.dumps(view));self.assertNotIn("cases/no",json.dumps(view))
            self.assertNotIn("unit",view["tools"][0]);self.assertNotIn("frame",view["tools"][0])
            self.assertEqual(view["tools"][0]["details_file"],"details/formal_tools.json")

    def test_real_direction_packet_deduplicates_schema_preserves_cases_and_excludes_reports(self):
        root=work();task=root/"ours/tasks/task";shared=root/"ours/library"
        stages=Stages(task,{},30,None);seen=[]
        def backend(job,*,workspace,**kwargs):
            index=read_json(workspace/"inputs/stage_context.json")
            view=read_json(workspace/"inputs/overview.json")
            self.assertEqual(len(view["cases"]),2)
            self.assertEqual(len(read_json(workspace/"inputs"/view["input_schemas_file"])),1)
            self.assertEqual([r["seed"] for r in view["cases"]],[1,2])
            self.assertEqual(view["cases"][0]["input_schema"],view["cases"][1]["input_schema"])
            self.assertEqual((workspace/"inputs/base.txt").read_bytes(),b"original evidence")
            for row in index.get("preview",index.get("cases",[])):
                record=read_json(workspace/"inputs"/row["file"])
                self.assertNotIn("case_ref",record)
                self.assertEqual(record["seed"],row["seed"])
            self.assertFalse(list((workspace/"inputs").rglob("should_stay.json")))
            if not seen:
                report=workspace/"outputs/self_test";report.mkdir()
                (report/"should_stay.json").write_text('{"local_only":true}')
            else:
                self.assertIn("previous_tools",index);self.assertIn("current_feedback",index)
            (workspace/"outputs/submission/file.py").write_text("pass")
            seen.append(workspace)
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        service=SimpleNamespace(root=task,shared=shared,stages=stages,method=dict(DEFAULTS),manifest=dict(public_api=[],dependency_lock_hash="fixture"),calls=SimpleNamespace(python=__import__("sys").executable))
        direction=ProblemSearch(service,1,dict(id="p01",Q="perception",use_plan="consume value"),dict(formal_tools={},task_instruction="generic"),
            {"base.txt":b"original evidence"},[],{})
        direction.preview=[dict(case_id=f"case{seed}",seed=seed,canonical_seed_id=seed,
            source_context_ref=[f"exec{seed}","capture_1"],execution_id=f"exec{seed}",capture_id="capture_1",
            inputs=encode(dict(points=np.full((2,3),seed,dtype=np.float32))),
            context=dict(operation="get_object_pose"),source={},outcome="failure",program="p") for seed in (1,2)]
        with patch.object(stages.backend,"run",side_effect=backend):
            direction.cases=direction.preview
            direction.smoke={"smoke_case_ids":[r["case_id"] for r in direction.cases]}
            direction.case_plan=[dict(case_id=r["case_id"],seed=r["seed"],evaluation_status="quality",reason="fixture") for r in direction.cases]
            direction.stage_call("A3","inner_01",dict(current_feedback={}),None)
            direction.stage_call("A3","inner_02",dict(current_feedback={}),None)
        self.assertEqual(len(seen),2)
        self.assertFalse(list((shared/"epochs").glob("*")))

    def test_overview_is_frozen_on_resume_and_registered_in_capability(self):
        stages=Stages(work()/"ours/tasks/t",{},30,None)
        def backend(job,*,workspace,**kwargs):
            (workspace/"outputs/submission/file.py").write_text("pass")
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        key="outer_01/analysis"
        with patch.object(stages.backend,"run",side_effect=backend) as mock:
            stages.run(key,"A12",dict(task_instruction="original",formal_tools={}))
            p=stages.root/"stages"/key
            original=(p/"workspace/inputs/overview.json").read_bytes()
            self.assertIn("inputs/overview.json",read_json(p/"capability.json")["files"])
            stages.run(key,"A12",dict(task_instruction="changed",formal_tools={"new":{}}))
            self.assertEqual((p/"workspace/inputs/overview.json").read_bytes(),original)
            self.assertEqual(mock.call_count,1)
