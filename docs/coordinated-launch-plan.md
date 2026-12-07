# Plan: launches that span build machines

**Goal:** one launch plan that starts a multiplayer session across machines,
for example *Quest + Android phone on the Mac, host + 1 client on the PC*. It
should run with one tap, and every device's log and video should land on one
run card and in one Playback.

**Status:** phase 1 built (peer devices in the overview, `time` in
`/api/node/info`, proxy endpoints for a peer's runs, logs and videos); phases
2–4 planned. The single-machine pieces it builds on exist:
launch plans and runs (`app/launchruns.py`), Windows clients on the PC
(`app/winlocal.py`), pairing and forwarding between machines (`app/peers.py`).

---

## How it would work

### 1. Plan entries say which machine they're on

A plan entry gets an optional `node` (a paired machine's `node_id`; empty means
this machine). Device and target ids belong to one machine, so an entry
for another machine uses *that* machine's device id and target id:

```json
{"node": "",          "device": "1WMHH8…",  "project_id": "a1…", "args": "-client"}
{"node": "pc-7f3e…",  "device": "win:1",    "project_id": "c9…", "args": "-host"}
{"node": "pc-7f3e…",  "device": "win:2",    "project_id": "c9…", "args": "-client"}
```

The plan is saved on the machine where it was made (the **coordinator**). The
other machine sees each run as an ordinary run on its own Launch tab, marked
"started by <Mac>".

### 2. Picking devices on another machine

**+ Add devices** gets a machine selector: *This Mac* or a paired machine.

- The overview the server already fetches (`PeerHub._fetch_overview`) gains the
  peer's devices: one more `GET /api/devices` in the same `gather`.
- Targets are listed from the peer's projects. The repo's own targets come
  first, matched by `repo_url`, the same way the project picker already shows a
  game's Windows target next to its iOS one.
- Validation runs on the peer: `POST /api/launch-plans/resolve` there, through
  `PEERS.call`, so offline devices and missing builds are flagged by the
  machine that knows.

### 3. Starting a run

The coordinator splits the plan by `node`:

1. It starts its own entries with `LAUNCH_RUNS.start` as today.
2. For each peer it sends `POST /api/launch-runs {plan: <that machine's
   entries + the run settings>, parent: {node_id, run_id}}` through
   `PEERS.call`. The peer starts a normal run (`origin: "peer"`) and replies
   with its run id.
3. The coordinator's `run.json` keeps `remote: [{node, run_id}]`, so the link
   survives a restart on either side.

If a peer is unreachable, its entries are recorded as `skipped` ("PC
unreachable"). Each machine's run keeps its own timeout, so nothing logs
forever even if the machines lose each other mid-run.

### 4. Stop / +15 min / Relaunch

The coordinator forwards these to each peer run (`/stop`, `/extend`, and the
per-entry stop). A peer run that ends on its own (all apps exited) shows as
ended on the coordinator's card, because the card polls the peer run.

### 5. One run card, one Playback

- **Run card:** the coordinator merges the peer run's entries into its own
  card, grouped by machine. Log viewing goes through new proxy endpoints,
  `GET /api/peers/{id}/launch-runs/{run}[/logs/{n}/raw]`. That keeps the
  browser talking only to its own server, as it does for builds now.
- **Playback:** videos and log markers carry wall-clock times. Two machines'
  clocks differ a little, so at start the coordinator measures the offset
  (`/api/node/info` gains `time`; offset = their time − mid-point of the
  request) and saves it in the run. The timeline shifts the peer's entries by
  that amount. Videos stream through a proxy with HTTP range support.

### 6. Starting together (phase 3)

Install times differ a lot: Android takes about 30 s, Windows nothing. So the
host may come up long after the clients. That's harmless for some games and
breaks others. Two settings would cover this:

- **Start together:** each entry deploys, then waits in a new state, `ready`.
  When every machine reports all its entries `ready`, or after 120 s, the
  coordinator sends `POST /api/launch-runs/{id}/go` to each one. Android
  needs its install and launch split into two steps, which it already
  supports: deploy with `UBS_SKIP_LAUNCH=1`, then `build.py android launch
  <serial>` on `go`.
- **Delay after start, per entry:** e.g. host at 0 s, clients at +5 s. This
  is just a sleep before an entry's launch, and it works with or without
  *Start together*.

---

## Phases

| # | What | Size | Depends on |
|---|------|------|------------|
| 1 | Peer devices in the overview; proxy endpoints for a peer's runs, logs and videos (**done**) | S | — |
| 2 | `node` on plan entries, machine selector in the picker, split start, stop / extend forwarding, merged run card | M–L | 1 |
| 3 | *Start together* (ready → go barrier) and a per-entry start delay | M | 2 |
| 4 | Cross-machine Playback (clock offset, proxied video) | M | 2 |

Phases 1 and 2 already give "one tap starts Android on the Mac and two
clients on the PC". Phases 3 and 4 make the session start in step and play
back as one.

## Questions to settle before phase 2

1. **Where plans live.** Should a cross-machine plan be editable from either
   machine (plans synced between peers), or only on the machine that made
   it? The proposal above: only there, which is simpler and has no merge
   conflicts.
2. **Start order.** Is "host first, clients a few seconds later" enough
   (phase 3's delay alone), or do the clients need to wait until the host is
   actually up? The second needs a readiness signal from the game, e.g. a
   log line such as `[UBS] ready` that the runner watches for.
3. **Builds.** Should *Build* on one machine be able to trigger the matching
   build on the other, so both sides launch the same commit? Today each
   machine builds its own targets, and a launch uses each target's latest
   successful build.
