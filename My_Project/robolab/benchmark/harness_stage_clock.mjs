// One logical deadline with permit waits excluded; no extra inference budget.
export function createStageClock(deadlineAt, cancel, { now = () => Date.now() / 1000,
  schedule = (fn, ms) => setTimeout(fn, ms), clear = id => clearTimeout(id) } = {}) {
  const waiting = new Set();
  let deadline = deadlineAt, timer, waitStarted;
  const arm = () => {
    clear(timer);
    if (!waiting.size && Number.isFinite(deadline)) {
      timer = schedule(() => cancel('stage_time_exhausted'), Math.max(0, Math.ceil((deadline-now())*1000)));
      timer?.unref?.();
    }
  };
  arm();
  return {
    observe(event) {
      const at = event.time ?? now();
      if (event.type === 'model_wait_start') {
        if (!waiting.size && deadline-at <= 0) { cancel('stage_time_exhausted'); return; }
        if (!waiting.size) waitStarted = at;
        waiting.add(event.request_id);
        arm();
      } else if (['model_admitted', 'model_request_end'].includes(event.type) && waiting.delete(event.request_id)) {
        if (!waiting.size) { deadline += Math.max(0, at-waitStarted); arm(); }
      }
    },
    remaining: () => Math.max(0, deadline-(waiting.size ? waitStarted : now())),
    deadline: () => waiting.size ? null : deadline,
    close: () => clear(timer),
  };
}
