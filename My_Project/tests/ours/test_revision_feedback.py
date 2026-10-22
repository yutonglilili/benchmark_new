from policies.ours import feedback as f


def row(name,**kw):
    return {'case_id':name,'status':'replayed','baseline_reproducible':True,'output_changed':True,'candidate':{'status':'pass'},'metric_deltas':{'finite':0.},**kw}


def test_geometry_change_with_only_validity_checks_requests_revision():
    report={'rows':[row('training')],'calibrated':False}
    assert 'no responsive' in f.critic_revision_reason(report,{'metrics':{'finite':{'direction':'constraint'}}},{'training'},.5)
    report['rows'][0]['metric_deltas']['distance']=.01
    assert f.critic_revision_reason(report,{'metrics':{'distance':{'direction':'min'}}},{'training'},.5) is None


def test_private_rows_cannot_trigger_or_suppress_training_revision():
    report={'rows':[row('training'),row('calibration',metric_deltas={'distance':1.})],'calibrated':False}
    spec={'metrics':{'distance':{'direction':'min'}}}
    assert f.critic_revision_reason(report,spec,{'training'},.5)
    report['rows'][0]['output_changed']=False
    report['rows'][1]['candidate']={'error':'private failing case'}
    assert f.critic_revision_reason(report,spec,{'training'},.5) is None


def test_supported_predictor_and_unchanged_output_need_no_sensitivity_retry():
    report={'rows':[row('training')],'calibrated':True}
    assert f.critic_revision_reason(report,{'metrics':{}},{'training'},.5) is None
    report['calibrated']=False;report['rows'][0]['output_changed']=False
    assert f.critic_revision_reason(report,{'metrics':{}},{'training'},.5) is None
    report['rows'][0]['candidate']={'error':'runtime failure'}
    assert 'execution failed' in f.critic_revision_reason(report,{'metrics':{}},{'training'},.5)
