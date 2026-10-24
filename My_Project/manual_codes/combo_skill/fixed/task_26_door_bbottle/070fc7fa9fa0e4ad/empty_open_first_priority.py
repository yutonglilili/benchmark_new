"""One legal normal empty-door attempt, preserving all retry counts."""
def prioritize(pending,preferred,done,attempted,has_payload):
    if has_payload or attempted or done.get('open_door',False):return preferred
    first=[item for item in pending if item[0]=='open_door']
    return first+[item for item in preferred if item not in first]
