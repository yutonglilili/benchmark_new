from pathlib import Path
import pytest


@pytest.mark.parametrize('source,first_success', [('Red Bull can',True),('Red Bull can',False),('banana',True),('banana',False)])
def test_can_uses_side_sampler_first_and_banana_keeps_top_first(source,first_success):
    calls=[];held={'arm':0}
    def call(kind,*args,**kwargs):
        calls.append((kind,kwargs));return held if first_success or len(calls)>1 else None
    scope={'_execute_grasp':lambda *a,**k:call('sample',*a,**k),'_open_top_grasp':lambda *a,**k:call('top',*a,**k)}
    p=Path(__file__).resolve().parents[2]/'scripts/manual/combo27_sampled_can_public.py';exec(p.read_text(),scope)
    assert scope['combo27_acquire_for_placement'](source,0)is held
    expected=[('sample',{'prefer_top_down':False}),('top',{'fixed_object':True})]if source=='Red Bull can'else[('top',{'fixed_object':True}),('sample',{'prefer_top_down':True})]
    assert calls == (expected[:1] if first_success else expected)
