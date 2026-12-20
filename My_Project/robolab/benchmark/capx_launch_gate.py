"""Campaign-local launch barrier used to drain running seeds without resets."""
import json
import os
from pathlib import Path
import time


def wait_for_launch(output, status_path, *, interval=5):
    output = Path(output).resolve()
    if output.parent.parent.name != 'capx':
        raise ValueError('Expected campaign/capx/task/seed output directory')
    marker = output.parents[2] / 'pause-new-seeds.json'
    # An isolated infrastructure replacement needs only one worker slot.
    # Atomically claim the reservation so other workers can keep dispatching.
    reservation = output.parents[2] / 'reserve-one-worker.json'
    if reservation.exists():
        claimed = output / reservation.name
        try:
            reservation.rename(claimed)
        except FileNotFoundError:
            pass
        else:
            marker = claimed
    while marker.exists():
        now = time.time()
        record = {'phase': 'scheduled_pause', 'status': 'running',
                  'deadline': now + 900, 'updated_at': now,
                  'pid': os.getpid(), 'marker': str(marker),
                  'simulator_started': False}
        output.mkdir(parents=True, exist_ok=True)
        for path in (output/'launch-deferred.json', Path(status_path)):
            temporary = path.with_name(path.name + f'.gate-{os.getpid()}.tmp')
            temporary.write_text(json.dumps(record))
            temporary.replace(path)
        time.sleep(interval)


if __name__ == '__main__':
    wait_for_launch(os.environ['OUTPUT_DIR'], os.environ['CAPX_STAGE_STATUS'])
