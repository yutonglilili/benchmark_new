from scripts.manual.build_combo29_direct_view_candidate import patch_program


def test_usable_contact_view_does_not_require_legacy_full_view_or_extra_dock():
    code='''
def combo_fixture(opening=True):
    if True:
        if opening and not combo29_full_front_view():return False
    return guidance29_prepare_view()
def guidance29_prepare_view():
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    needs_heading=True
    return geometry_of('microwave')
'''
    scene=object();observations=[]
    def forbidden(*args):raise AssertionError('redundant readiness/dock path')
    scope=dict(combo29_full_front_view=forbidden,geometry_of=forbidden,
        check_object_in_hand=lambda **kw:False,
        guidance29_current_scene=lambda:scene,save_current_observation=observations.append)
    exec(patch_program(code),scope)
    assert scope['combo_fixture']()is scene
    assert observations==['combo29_delegate_public_contact_view']


def test_unqualified_contact_view_still_runs_existing_recovery():
    code='''
def combo_fixture(opening=True):
    if True:
        if opening and not combo29_full_front_view():return False
    return guidance29_prepare_view()
def guidance29_prepare_view():
    needs_heading=True
    return 'recovery'
'''
    scope=dict(guidance29_current_scene=lambda:None,save_current_observation=lambda name:None)
    exec(patch_program(code),scope)
    assert scope['combo_fixture']()=='recovery'
