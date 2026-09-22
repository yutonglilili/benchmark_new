import importlib.util
from pathlib import Path


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1]/'scripts'/filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_capacity_replay_restores_native_roles(tmp_path):
    module = load('research_capacity', 'benchmark_capx_ensemble_capacity.py')
    messages = [{'role':'system','content':'Only Python'},
                {'role':'user','content':[{'type':'text','text':'Navigate'}]}]
    path = tmp_path/'initial_prompt.txt'; path.write_text(repr(messages))
    assert module._load_prompt(path) == messages


def test_distributed_layout_has_exactly_32_physical_slots():
    module = load('research_layout', 'run_capx_qwen_layout.py')
    slots = module.layout_slots('0:3,1:5,2:5,3:5,4:5,5:5,7:4')
    assert len(slots) == 32
    assert slots.count(0) == 3
    assert slots.count(7) == 4
    assert all(sum(i%4 == endpoint for i in range(len(slots))) == 8 for endpoint in range(4))


def test_uniform_budget_keeps_full_output_budget_and_explicit_lower_budget():
    module = load('research_thinking', 'serve_qwen_uniform_thinking_budget.py')
    class Params:
        @classmethod
        def from_optional(cls, **kwargs):return kwargs
    module.install_budget(Params,2048)
    assert Params.from_optional(max_tokens=20480) == {'max_tokens':20480,'thinking_token_budget':2048}
    assert Params.from_optional(thinking_token_budget=128)['thinking_token_budget'] == 128
    assert Params.from_optional(thinking_token_budget=5000)['thinking_token_budget'] == 2048


def test_aspire_gpu_mapping_changes_only_worker_affinity():
    module=load('research_aspire_gpu','run_aspire_gpu_mapped_child.py')
    environment={'CUDA_VISIBLE_DEVICES':'0,1','ASPIRE_WORKER_POOL_ID':'private',
                 'ASPIRE_CAMPAIGN_ID':'same-campaign','OTHER_SETTING':'unchanged'}
    result=module.worker_environment(environment,[0,0,0,1,1,1,1,1],7)
    assert result == {**environment,'CUDA_VISIBLE_DEVICES':'1'}
    assert environment['CUDA_VISIBLE_DEVICES']=='0,1'
