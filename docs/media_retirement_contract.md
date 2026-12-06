# Media Producer Retirement Contract

Audio capture/playback, session recording, LAN discovery/advertising, and WebRTC media peers strictly separate **requesting stop** from **confirmed resource retirement**.

## Core model

Every producer exposes an immutable `retirement_status` snapshot with two independent `Completion` fields (`resources` and `finalization`) plus a `retryable` flag:

| State | Meaning |
|---|---|
| `CONFIRMED` | The underlying library acknowledged teardown/finalization. *(Does not prove OS/hardware driver behavior beyond the library boundary.)* |
| `PENDING` | Already-admitted callbacks or tasks are still finishing; retry `stop()` on the same owner after they exit. |
| `UNCERTAIN` | Cleanup failed without a reliable completion observation. Stays visible on repeated `stop()` calls and never turns into success. |

When retirement is `PENDING` or `UNCERTAIN`, `stop()` raises **`MediaRetirementError`** (subclass of `AutoControlException` and `RuntimeError`), carrying `.owner` and `.status`. Retain `.owner` outside any short-lived GUI page or callback:

```python
from je_auto_control.utils.remote_desktop.media_retirement import MediaRetirementError

try:
    producer.stop()
except MediaRetirementError as error:
    original_owner = error.owner
    status = error.status
    # Keep original_owner in the application's stop-custody store for explicit retry/audit.
```

For cancellation or hard control signals, call `interrupted_retirement_owners(error)` to retrieve any attached cleanup owners before discarding the exception.

---

## Per-subsystem rules

### Audio (`sounddevice`)
- Each stream generation owns an admission gate: callbacks/writes are admitted only after native start succeeds; late callbacks are dropped.
- An admitted callback keeps retirement `PENDING` until it returns (calling `stop()` never deadlocks on a callback asking to stop itself).
- Teardown calls `stop` and `close` with `ignore_errors=False` (never reloading the backend). If `stop` fails, `finalization` stays `UNCERTAIN` even if `close` succeeds. Failed `close` retains the stream wrapper without auto-retrying because `sounddevice` clears its native pointer on close error.
- Only cleanly retired instances may start a new generation.

### Recording (`PyAV`)
- Stopping closes frame admission under the encoder lock, flushes once, and closes the container independently.
- Failed `PyAV` container close is terminal `UNCERTAIN` (re-closing could succeed without repairing a broken trailer).
- **`has_output` does not mean saved:** `has_output` only confirms initialization succeeded. Only a fully `CONFIRMED` `retirement_status` certifies a finalized recording. Create a new recorder instance for subsequent recordings.

### LAN advertisement & browsing (`Zeroconf`)
- **Advertisement:** Unregister runs once; `Zeroconf.close()` runs even if unregister fails and may be retried explicitly on the same owner (documented idempotent). Successful close never masks a failed unregister.
- **Browsing (`HostBrowser`):** Closes publication admission before cleanup, waits for admitted callbacks and the original browser thread to exit, and retries only idempotent `Zeroconf.close()`. Constructor failures retain cleanup ownership via `MediaRetirementError`.

### WebRTC peers, audio wrappers & `MultiViewerHost`
- **Owned session receipts:** `MultiViewerHost.create_owned_session_offer()` returns `(session_id, sdp, retirement)` (and `session_retirement(session_id)` captures an existing session). Calling `retirement.stop()` targets only that original generation without disturbing a replacement peer or shared screen source.
- **WebRTC `stop()`:** Waits up to 3 seconds for software teardown. `PeerStopPending` keeps the active teardown attempt for explicit retry; `PeerStopFailed` retains failed resources and blocks restart until cleanup succeeds.
- **Failure isolation & deferred renegotiation:** Constructor cleanup owners are adopted before logging optional init errors; `media_failures` exposes cached slot outcomes without taking device locks. Peer fields clear only after confirmed cleanup, unrelated slots continue tearing down while one slot is `PENDING`, Opus receivers retain cancelled tasks until exit, and deferred renegotiation can never apply an old SDP to a replacement peer.
- **Direct TCP host:** Continues socket/client teardown after an audio failure while retaining the failed capture owner.

---

## Current integration boundaries

- Backend ownership contracts alone do not complete application-wide shutdown: remaining caretaker/GUI adoption (such as `MultiViewerHost` receipts on GUI disconnect/discarded offers, `HostBrowser` dialog ownership, and full native media/network acceptance) is tracked in [Progress.md](../Progress.md).
- GUI views must never report a recording as saved solely because `has_output` is `True`.
- Validation for this contract currently uses injected resources and event-loop tasks.
