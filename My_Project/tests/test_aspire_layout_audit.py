from scripts.audit_aspire_layout_results import summarize_turns


def test_admission_error_is_not_classified_as_http_error():
    report = summarize_turns([{
        'api_calls': [
            {'status': 'completed', 'duration_ms': 150000, 'usage': {'input_tokens': 12000}},
            {'status': 'error', 'duration_ms': 130000,
             'error': 'Compaction insufficient: 130375 -> 92205; target 70000'},
            {'status': 'error', 'duration_ms': 200100, 'error': 'Read timed out'},
        ],
        'context_compaction_calls': [{'duration_seconds': 128}],
        'context_compactions': [{'status': 'failed'}],
        'terminal_reason': 'api_error',
    }])
    assert report['cycle_status'] == {
        'completed': 1, 'compaction_admission_error': 1, 'unclassified_request_error': 1}
    assert report['cycles_over_200_seconds'] == 1
    assert report['max_summary_request_seconds'] == 128
    assert report['max_recorded_input_tokens'] == 12000


def test_empty_artifacts_are_not_inferred_successes():
    report = summarize_turns([])
    assert report['recorded_request_cycles'] == 0
    assert report['cycle_status'] == {}
