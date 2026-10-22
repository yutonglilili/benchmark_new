import ast
import numpy as np
import pytest

from scripts.manual.build_combo27_nearer_candidate import NEARER_PLACEMENT_HELPER, patch_program


def cloud(width, depth):
    return np.array([[x,y,z] for x in np.linspace(-width/2,width/2,8)
        for y in np.linspace(-depth/2,depth/2,8) for z in (0.,.03)])


def helpers(**extra):
    ns=dict(np=np,combo27_bin_release_target=lambda s,d:(np.zeros(2),.8))
    ns.update(extra)
    exec(NEARER_PLACEMENT_HELPER,ns)
    return ns


@pytest.mark.parametrize('yaw',[0.,.63,-1.1])
def test_nearer_target_keeps_full_observed_shape_inside_with_margin(yaw):
    c,s=np.cos(yaw),np.sin(yaw);rotation=np.array([[c,-s],[s,c]])
    box=cloud(.4,.3);box[:,:2]=box[:,:2]@rotation.T
    item=cloud(.1,.04);item[:,:2]=item[:,:2]@rotation.T
    grasp=np.array([2.,3.,.5]);source=dict(points=item+grasp,_placement_grasp_position=grasp)
    current=np.r_[rotation@np.array([-.5,0.]),1.]
    ns=helpers();target=ns['combo27_nearer_bin_target'](source,{'points':box},current)
    assert target is not None
    centre,floor=target
    tcp_xy=centre-np.median(item[:,:2],axis=0)
    projected=(item[:,:2]+tcp_xy)@rotation
    bounds=np.percentile(box[:,:2]@rotation,[2,98],axis=0)
    assert np.all(projected.min(0)>=bounds[0]+.025-1e-10)
    assert np.all(projected.max(0)<=bounds[1]-.025+1e-10)
    assert np.linalg.norm(tcp_xy-current[:2])<np.linalg.norm(current[:2])
    assert floor==.8


def test_no_candidate_when_observed_object_does_not_fit():
    ns=helpers();source=dict(points=cloud(.4,.4),_placement_grasp_position=np.zeros(3))
    assert ns['combo27_nearer_bin_target'](source,{'points':cloud(.1,.1)},[-.5,0.,1.])is None


@pytest.mark.parametrize('prefer_nearer',[False,True])
def test_keep_centre_check_preserves_original_public_recovery_gate(prefer_nearer):
    baseline="""
def combo27_place(target,held,geometry,destination):
    placement={}
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**placement)
    if not result and target=='pink storage box':
        result=combo27_release_inside_bin(held,geometry,destination)
    if not combo27_bin_centred(current_item,current_bin):return False
    return bool(result)

def run_combo27(namespace):pass
"""
    patched=patch_program(baseline,prefer_nearer=prefer_nearer,keep_centre_check=True)
    fn=next(n for n in ast.parse(patched).body if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    checks=[n for n in ast.walk(fn)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='combo27_bin_centred']
    # A successful near-edge release must still reach the original public
    # recovery gate; helper success alone cannot bypass it.
    assert not checks[0].keywords
    ns=dict(place_held=lambda *a,**kw:False,combo27_try_nearer_bin=lambda *a:True,
        combo27_release_inside_bin=lambda *a:True,check_object_in_hand=lambda **kw:True,
        combo27_bin_centred=lambda *a:False,current_item=None,current_bin=None)
    exec(compile(ast.Module([fn],[]),'original-public-recovery-gate','exec'),ns)
    assert ns['combo27_place']('pink storage box',{'arm':0},{},{'points':[]})is False


@pytest.mark.parametrize('retained,other',[(False,False),(True,True)])
def test_candidate_requires_retention_and_empty_other_hand(retained,other):
    ns=helpers(check_object_in_hand=lambda arm:retained if arm==0 else other)
    assert ns['combo27_try_nearer_bin']({'arm':0},{'name':'banana'}, {})is False


def test_candidate_uses_normal_placement_with_original_clearance_and_height():
    calls=[]
    def place(*args,**kwargs):calls.append((args,kwargs));return True
    ns=helpers(check_object_in_hand=lambda arm:arm==0,
        get_current_eef_pose=lambda **kw:(np.array([-.5,0.,1.]),[0.,0.,0.,1.]),place_held=place)
    source={'name':'banana','points':cloud(.1,.04)}
    held={'arm':0,'grasp':(np.zeros(3),np.array([1.,0.,0.,0.]))}
    assert ns['combo27_try_nearer_bin'](held,source,{'points':cloud(.4,.3)})
    _,kw=calls[0]
    assert kw['strict_orientation']is True and kw['top_down']is True
    assert kw['clearance']==.10 and kw['support_height']==pytest.approx(.825)
    assert '_placement_grasp_position'not in source


@pytest.mark.parametrize('normal,nearer,expected_calls,centred',[
    (True,False,['normal'],True),
    (False,True,['normal','nearer'],False),
    (False,False,['normal','nearer','inside'],True)])
def test_original_success_path_stays_first_and_fallback_is_once(normal,nearer,expected_calls,centred):
    baseline="""
def combo27_place(target,held,geometry,destination):
    placement={}
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**placement)
    if not result and target=='pink storage box':
        result=combo27_release_inside_bin(held,geometry,destination)
    if not combo27_bin_centred(current_item,current_bin):return False
    return bool(result)

def run_combo27(namespace):pass
"""
    tree=ast.parse(patch_program(baseline));fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    calls=[];checks=[]
    def first(*a,**kw):calls.append('normal');return normal
    def second(*a,**kw):calls.append('nearer');return nearer
    def inside(*a,**kw):calls.append('inside');return True
    def witness(*a,**kw):checks.append(kw['require_centre']);return True
    ns=dict(place_held=first,combo27_try_nearer_bin=second,combo27_release_inside_bin=inside,
        combo27_bin_centred=witness,current_item=None,current_bin=None)
    exec(compile(ast.Module([fn],[]),'candidate-actual-fallback-order','exec'),ns)
    assert ns['combo27_place']('pink storage box',{}, {},{'points':[]})is True
    assert calls==expected_calls and checks==[centred]


@pytest.mark.parametrize('nearer,normal,retained,expected,expected_calls,centred',[
    (True,False,True,True,['nearer'],False),
    (False,True,True,True,['nearer','normal'],True),
    (False,False,True,True,['nearer','normal','inside'],True),
    (False,True,False,False,['nearer'],None)])
def test_nearer_first_variant_keeps_central_backup_and_stops_after_loss(nearer,normal,retained,expected,expected_calls,centred):
    baseline="""
def combo27_place(target,held,geometry,destination):
    placement={}
    result=place_held(held,held.get('source_geometry') or geometry,
        destination['points'],top_down=True,clearance=.10,**placement)
    if not result and target=='pink storage box':
        result=combo27_release_inside_bin(held,geometry,destination)
    if not combo27_bin_centred(current_item,current_bin):return False
    return bool(result)

def run_combo27(namespace):pass
"""
    fn=next(n for n in ast.parse(patch_program(baseline,prefer_nearer=True)).body if isinstance(n,ast.FunctionDef)and n.name=='combo27_place')
    calls=[];checks=[]
    def first(*a,**kw):calls.append('normal');return normal
    def second(*a,**kw):calls.append('nearer');return nearer
    def inside(*a,**kw):calls.append('inside');return True
    def witness(*a,**kw):checks.append(kw['require_centre']);return True
    ns=dict(place_held=first,combo27_try_nearer_bin=second,combo27_release_inside_bin=inside,
        check_object_in_hand=lambda **kw:retained,combo27_bin_centred=witness,
        current_item=None,current_bin=None)
    exec(compile(ast.Module([fn],[]),'nearest-first-placement-order','exec'),ns)
    assert ns['combo27_place']('pink storage box',{'arm':0},{},{'points':[]})is expected
    assert calls==expected_calls and checks==([]if centred is None else[centred])
