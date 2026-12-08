# Plan: launches that span build machines

**Goal:** one launch plan that starts a multiplayer session across machines,
for example *Quest + Android phone on the Mac, host + 1 client on the PC*. It
should run with one tap, and every device's log and video should land on one
run card and in one Playback.

**Status:** phases 1 and 2 built: a plan can include a paired machine's
devices, one tap starts every machine's part, Stop and +15 min reach them all,
and the Launch tab lists both machines' plans and runs, with one card per
session grouped by machine. Phase 4 is built too: one Playback covers every
machine's devices. Phase 3 is planned. The single-machine pieces it builds on exist:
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
| 2 | `node` on plan entries, machine selector in the picker, split start, stop / extend forwarding, merged run card (**done**) | M–L | 1 |
| 3 | *Start together* (ready → go barrier) and a per-entry start delay | M | 2 |
| 4 | Cross-machine Playback (clock offset, proxied video) (**done**) | M | 2 |

Phases 1 and 2 already give "one tap starts Android on the Mac and two
clients on the PC". Phases 3 and 4 make the session start in step and play
back as one.

## Decisions (settled before phase 2)

1. **Where plans live:** on the machine that made them. Each machine's
   Launch tab lists its own plans and the paired machines' plans together;
   another machine's plan runs there (it coordinates) and is edited on that
   machine's page.
2. **Start order:** host first, clients a few seconds later is enough. Launch
   arguments handle any finer timing, so phase 3 is the per-entry delay
   without a readiness signal from the game.
3. **Builds:** not coordinated. Each repo's webhooks build each machine's
   targets, and a launch uses each target's latest successful build. A
   "build the latest on the other machine too" button can come later.

## As built (phase 2)

- An entry on another machine carries launch arguments, not a launch profile
  name: profiles belong to the machine that saved them, so the picker turns a
  chosen profile into its arguments.
- The picker also lists the paired machines' launch profiles (from the
  overview). Choosing one copies it here first (`POST
  /api/launch-profiles/import`, with a `source` record of where it came from),
  so a plan never depends on the other machine's profile list at launch time.
- Entries on another machine launch that target's latest successful build there
  (the picker doesn't list the other machine's individual builds).
- The coordinator's run waits, up to 60 s after stopping, for the other parts
  to finish stopping, so its card shows how they ended.
- A run started by another machine can't itself include a third machine's
  devices.

## As built (phase 4)

- `_start_on_peer` measures the clock offset (`PeerHub.clock_offset`: three
  `/api/node/info` round trips, the quickest kept) and saves it on the run's
  `remote[]` record as `clock: {offset, rtt, measured_at}`. Runs without one
  are measured when Playback opens (`clock_late`).
- `GET /api/launch-runs/{id}/timeline` merges each peer part's timeline:
  times shifted by −offset, entries renumbered (`idx` unique on the timeline)
  with `node`, `node_name`, `run_id`, `src_idx` saying where the logs and
  videos are. `machines[]` lists the offsets; `remote_problems[]` any machine
  that couldn't be read.
- The page reads a peer entry's videos, log ranges and live screen through
  `/api/peers/{node}/…` (new: `/api/peers/{node}/devices/{id}/screenshot`).
  A run listed from another machine opens that machine's merged timeline
  (`#play=<run>@<node>`).
