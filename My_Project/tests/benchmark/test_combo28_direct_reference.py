from pathlib import Path

HELPER=Path(__file__).resolve().parents[2]/'scripts/manual/combo28_direct_reference_public.py'


def policy(visible,contact=lambda:True,entered=True):
    calls=[]
    def query(name):
        calls.append(('query',name))
        return visible.get(name)
    def enter(*args,**kwargs):
        calls.append(('enter',args));return entered
    def dock(*args,**kwargs):
        calls.append(('dock',args));return True
    def retreat(**kwargs):
        calls.append(('retreat',kwargs));return {'success':True}
    ns={'combo_query':query,'check_object_in_hand':lambda **kw:contact(),
        'enter_room':enter,'combo_dock':dock,'navigate_relative':retreat,
        'save_current_observation':lambda name:calls.append(('save',name)),
        'combo_receiving_cabinet_local_view':lambda held:'fallback_reference'}
    exec(compile(HELPER.read_text(),str(HELPER),'exec'),ns)
    return ns['combo28_receiving_reference'],calls


def test_visible_pair_skips_neighbour_contact_dock():
    reference={'points':'qualified_public_cloud'}
    f,calls=policy({'microwave':{},'open cabinet next to microwave':reference})
    assert f({'arm':0},'kitchen','kitchen counter')is reference
    assert not any(c[0]in ('dock','enter','retreat')for c in calls)


def test_missing_cabinet_keeps_close_view_fallback():
    f,calls=policy({'microwave':{}})
    assert f({'arm':0},'kitchen','kitchen counter')=='fallback_reference'
    assert [c[0]for c in calls if c[0]in ('dock','retreat')]==['dock','retreat']


def test_contact_loss_after_query_stops_before_navigation():
    states=iter([True,False])
    f,calls=policy({'microwave':{},'open cabinet next to microwave':{}},contact=lambda:next(states))
    assert f({'arm':1},'kitchen','kitchen counter')is None
    assert not any(c[0]in ('dock','retreat')for c in calls)


def test_failed_room_route_does_not_start_local_docking():
    f,calls=policy({},entered=False)
    assert f({'arm':0},'kitchen','kitchen counter')is None
    assert not any(c[0]in ('dock','retreat')for c in calls)
