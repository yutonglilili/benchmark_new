import json
from scripts.ours.audit_fix_continuation import query_results, query_audit_gaps, audit


def test_queries_count_only_executed_bash_stdout_and_deduplicate(tmp_path):
    query = {'method':'get_pose','call_id':'nonce/1','phase':'before','status':'ok'}
    text = 'OURS_PRIVILEGED_QUERY='+json.dumps(query)
    def call(identity, name):
        return {'event':{'type':'tool/call','data':{'callId':identity,'name':name}}}
    def result(identity, payload):
        return {'event':{'type':'tool/result','data':{'message':{'source':{'callId':identity},
            'content':[{'type':'tool_result','content':[{'type':'text','text':payload}]}]}}}}
    executed = result('real', json.dumps({'stdout':text+'\n'}))
    values = [call('read','read_file'), result('read', json.dumps({'stdout':text})),
              call('real','bash'), executed, executed,
              call('failed','bash'), result('failed','not json'),
              {'event':{'type':'agent/inbox/spliced','data':{'text':text}}}]
    path = tmp_path/'events.jsonl'
    path.write_text('\n'.join(json.dumps(e) for e in values)+'\npartial')
    readings = list(query_results(path))
    assert len(readings) == 1
    assert readings[0]['agent_tool_call'] == 'real'
    assert readings[0]['method'] == 'get_pose'


def test_unavailable_query_stdout_is_retained_when_bash_fails(tmp_path):
    reading = {'method':'get_joint_position','status':'unavailable','call_id':'nonce/1','phase':'before'}
    values = [{'event':{'type':'tool/call','data':{'callId':'query','name':'bash'}}},
        {'event':{'type':'tool/result','data':{'message':{'source':{'callId':'query'},'content':[
            {'isError':True,'content':[{'type':'text','text':'Error: '+json.dumps({
                'stdout':'OURS_PRIVILEGED_QUERY='+json.dumps(reading)+'\n','returncode':1})}]}]}}}}]
    path = tmp_path/'events.jsonl'; path.write_text('\n'.join(json.dumps(v) for v in values))
    assert list(query_results(path))[0]['status'] == 'unavailable'


def test_replaced_bash_result_counts_latest_stdout_once(tmp_path):
    q = 'OURS_PRIVILEGED_QUERY='+json.dumps({'method':'get_pose','status':'ok'})+'\n'
    events = [{'event':{'type':'tool/call','data':{'callId':'query','name':'bash'}}}]
    for stdout in (q, q+q):
        events.append({'event':{'type':'tool/result','data':{'message':{
            'source':{'callId':'query'},'content':[{'content':[{'type':'text',
            'text':json.dumps({'stdout':stdout})}]}]}}}})
    path = tmp_path/'events.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in events))
    assert len(list(query_results(path))) == 2


def test_public_api_counts_are_from_real_trial_trace_only(tmp_path):
    (tmp_path/'import_manifest.json').write_text(json.dumps({'task_ids':['task']}))
    trace = tmp_path/'ours/tasks/task/executions/initial/fix/seed_03/attempts/001/oracle/run/trial_01/trace.json'
    trace.parent.mkdir(parents=True)
    trace.write_text(json.dumps([{'function':'get_object_pose'}, {'function':'move_hand'}, {'function':'move_hand'}]))
    row = audit(tmp_path)['tasks']['task']
    assert row['public_api_counts_by_stage'] == {'initial':{'get_object_pose':1,'move_hand':2}}
    assert row['public_api_traces'][0]['seed'] == 3
    assert row['status'] == 'not_started' and not row['skill_library_updated']


def test_filtered_teacher_markers_are_flagged_without_counting_source_as_api_calls(tmp_path):
    command="from privileged_api import SnapshotScene; sc.get_pose('bowl')\npython /tmp/a.py 2>&1 | grep -v OURS_PRIVILEGED_QUERY"
    values=[{'event':{'type':'tool/call','data':{'callId':'real','name':'bash','arguments':json.dumps({'command':command})}}},
        {'event':{'type':'tool/result','data':{'message':{'source':{'callId':'real'},'content':[
            {'content':[{'type':'text','text':json.dumps({'stdout':'bowl position=(1,2,3)','returncode':0})}]}]}}}}]
    path=tmp_path/'events.jsonl';path.write_text('\n'.join(json.dumps(v) for v in values))
    assert list(query_results(path))==[]  # Never fabricate counts from source text.
    gaps=list(query_audit_gaps(path))
    assert len(gaps)==1 and gaps[0]['agent_tool_call']=='real'
    assert 'filters query audit markers' in gaps[0]['reasons'][0]
    (tmp_path/'import_manifest.json').write_text(json.dumps({'task_ids':['task']}))
    destination=tmp_path/'ours/tasks/task/actors/tool_t001/turn_001/response.events.jsonl'
    destination.parent.mkdir(parents=True);destination.write_text(path.read_text())
    row=audit(tmp_path)['tasks']['task']
    assert not row['privileged_marker_counts_complete'] and row['query_counts']=={}
    assert len(row['privileged_query_audit_gaps'])==1
