"""Lossless known usage and explicit settlement state; never estimate billing."""

def harness_usage(requests):
    known = {'input_tokens': 0, 'output_tokens': 0}
    unsettled = []
    reported = 0
    for request in requests:
        if 'model_admitted_at' not in request:
            continue
        # A measured context overflow returns locally without calling the model.
        if request.get('terminal_status') == 'context_preflight_overflow':
            continue
        wire = request.get('wire_usage') or {}
        complete = all(isinstance(wire.get(k), (int, float)) for k in
                       ('prompt_tokens', 'completion_tokens'))
        for source, target in [('prompt_tokens', 'input_tokens'), ('completion_tokens', 'output_tokens')]:
            if isinstance(wire.get(source), (int, float)):
                known[target] += wire[source]
        if complete:
            reported += 1
        else:
            unsettled.append(request['request_id'])
    return {'known_usage': known, 'complete': not unsettled,
            'reported_requests': reported, 'unsettled_request_ids': unsettled,
            'source': 'provider_wire_usage', 'estimated': False}
