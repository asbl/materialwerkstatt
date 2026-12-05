// Abtastrate des Revisionsabgleichs: Ein ruhiges Deck wird seltener gefragt.
const REVISION_POLL_MS = 5000;
const REVISION_IDLE_POLL_MS = 30000;
const QUIET_POLLS = 3;

export function startRevisionPoll(check) {
  const controller = new AbortController();
  let quiet = 0;
  let timer;
  const schedule = () => {
    timer = setTimeout(tick, quiet >= QUIET_POLLS ? REVISION_IDLE_POLL_MS : REVISION_POLL_MS);
  };
  async function tick() {
    timer = undefined;
    try {
      const unchanged = await check(controller.signal);
      if (unchanged !== undefined) quiet = unchanged ? quiet + 1 : 0;
    } finally {
      if (!controller.signal.aborted) schedule();
    }
  }
  schedule();
  return {
    resume() {
      if (quiet < QUIET_POLLS) { quiet = 0; return; }
      quiet = 0;
      if (timer !== undefined) {
        clearTimeout(timer);
        schedule();
      }
    },
    stop() {
      controller.abort();
      clearTimeout(timer);
    },
  };
}
