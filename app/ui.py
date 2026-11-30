"""The phone + config UI, kept in its own module so server.py stays readable."""

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>Unity Build</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; font:16px/1.4 -apple-system,system-ui,sans-serif;
         background:#0f1115; color:#e6e8eb; padding:16px; max-width:720px; margin:0 auto; }
  h1 { font-size:18px; margin:4px 0 14px; }
  h2 { font-size:15px; margin:18px 0 8px; opacity:.85; }
  .card { background:#1a1d24; border:1px solid #2a2f3a; border-radius:12px;
          padding:14px; margin-bottom:12px; }
  .proj-head { display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .proj-name { font-weight:600; font-size:16px; }
  .meta { font-size:12px; opacity:.7; margin-top:4px; word-break:break-all; }
  .badge { font-size:11px; padding:2px 7px; border-radius:20px; background:#2a2f3a; }
  .badge.warn { background:#7c2d12; color:#fed7aa; }
  .badge.ok { background:#14532d; color:#bbf7d0; }
  label { font-size:13px; opacity:.8; display:block; margin:8px 0 3px; }
  input[type=text], input[type=password], input[type=number], select, textarea {
      width:100%; background:#05070a; color:#e6e8eb; border:1px solid #2a2f3a;
      border-radius:8px; padding:10px 12px; font-size:15px; }
  .row { display:flex; gap:8px; flex-wrap:wrap; }
  .row > * { flex:1; min-width:120px; }
  .toggle { display:flex; align-items:center; gap:8px; margin-top:10px; }
  .toggle input { width:auto; }
  button { border:0; border-radius:10px; padding:12px 16px; font-size:15px;
           font-weight:600; background:#3b82f6; color:#fff; cursor:pointer; }
  button.sec { background:#2a2f3a; }
  button.danger { background:#7f1d1d; }
  button:disabled { opacity:.5; }
  button.full { width:100%; margin-top:10px; }
  .btn-row { display:flex; gap:8px; margin-top:10px; }
  .btn-row button { flex:1; }
  pre { background:#05070a; border:1px solid #1a1d24; border-radius:10px; padding:12px;
        font-size:12px; line-height:1.35; height:55vh; overflow-y:scroll;
        -webkit-overflow-scrolling:touch; overscroll-behavior:contain;
        white-space:pre-wrap; word-break:break-word; margin-top:12px; }
  .logbar { display:flex; justify-content:space-between; align-items:center;
            margin-top:10px; font-size:12px; opacity:.75; }
  .logbar button { padding:5px 10px; font-size:12px; }
  .progbar { height:8px; background:#2a2f3a; border-radius:6px; overflow:hidden; }
  .progfill { height:100%; width:0%; background:#3b82f6; border-radius:6px;
              transition:width .9s linear; }
  .progfill.over { background:#f59e0b; }   /* past the ETA */
  #state { font-weight:600; margin:10px 0; }
  .queued{color:#f59e0b} .running{color:#3b82f6} .success{color:#22c55e} .failed{color:#ef4444}
  .browse-item { display:flex; justify-content:space-between; align-items:center;
                 padding:10px; border-bottom:1px solid #2a2f3a; cursor:pointer; }
  .browse-item:hover { background:#222733; }
  .tabs { display:flex; gap:6px; margin-bottom:10px; }
  .tabs button { flex:1; background:#2a2f3a; }
  .tabs button.active { background:#3b82f6; }
  small.hint { opacity:.6; font-size:12px; }
  #timing { margin:8px 0; font-size:12px; }
  #timing summary { cursor:pointer; opacity:.85; padding:4px 0; }
  .trow { display:grid; grid-template-columns: 1fr 64px; gap:2px 8px; margin:5px 0 0; }
  .trow .tname { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .trow .tdur { text-align:right; opacity:.8; font-variant-numeric:tabular-nums; }
  .trow .tbar { grid-column:1 / span 2; height:5px; background:#2a2f3a; border-radius:4px; overflow:hidden; }
  .trow .tbar > div { height:100%; background:#3b82f6; }
  .trow.hot .tbar > div { background:#f59e0b; }
  .thead { margin:10px 0 2px; opacity:.6; text-transform:uppercase; letter-spacing:.04em; font-size:11px; }
  /* devices */
  .dev { display:flex; align-items:center; gap:10px; padding:9px 2px; border-bottom:1px solid #222733; }
  .dev:last-child { border-bottom:0; }
  .dev .grow { flex:1; min-width:0; }
  .dev button { padding:5px 9px; font-size:12px; }
  .dev.click { cursor:pointer; border-radius:8px; }
  .dev.click:hover { background:#20242d; }
  .dp-sec { font-weight:600; font-size:14px; margin:16px 0 2px; padding-top:12px; border-top:1px solid #2a2f3a; }
  .dp-power .row > * { min-width:0; }
  #devPanel .meta { word-break:normal; overflow-wrap:anywhere; }
  .dot { width:9px; height:9px; border-radius:50%; background:#4b5563; flex:0 0 auto; }
  .dot.on { background:#22c55e; box-shadow:0 0 6px #22c55e88; }
  .dot.warn { background:#f59e0b; }
  .chip { display:inline-flex; align-items:center; gap:5px; font-size:12px; padding:2px 8px;
          border-radius:20px; background:#222733; margin:4px 4px 0 0; }
  .modal { position:fixed; inset:0; background:#000a; display:flex; align-items:flex-end;
           justify-content:center; z-index:50; }
  .modal-box { background:#1a1d24; border:1px solid #2a2f3a; border-radius:14px 14px 0 0;
               width:100%; max-width:720px; max-height:80vh; overflow:auto; padding:14px; }
  @media (min-width:740px){ .modal { align-items:center; } .modal-box { border-radius:14px; } }
  .pick { display:flex; align-items:center; gap:10px; padding:11px 4px; border-bottom:1px solid #222733; cursor:pointer; }
  .pick input { width:20px; height:20px; }
  .pick.off { opacity:.5; cursor:default; }
  .kinds { display:flex; gap:14px; flex-wrap:wrap; }
  .kinds label { display:flex; align-items:center; gap:6px; margin:4px 0; }
  .kinds input { width:auto; }
  /* collapsible section header */
  button.collapser { background:transparent; padding:4px 2px; font-size:15px; font-weight:600; color:inherit; opacity:.9; }
  .collapser .caret { display:inline-block; width:1em; transition:transform .15s; }
  .collapser[aria-expanded="true"] .caret { transform:rotate(90deg); }
  .collapser .hint { font-weight:400; margin-left:4px; }
  .proj-toggle { flex:1; min-width:0; text-align:left; padding:2px 0; white-space:nowrap;
                 overflow:hidden; text-overflow:ellipsis; }
  .build-btn { padding:8px 16px; flex:0 0 auto; }
  .sum-badges { margin-top:6px; display:flex; flex-wrap:wrap; gap:4px; }
  .sum-badges [data-sumbadges] { display:contents; }
  /* repo status block on a project card */
  .st { margin-top:10px; border-top:1px solid #2a2f3a; padding-top:8px; font-size:13px; }
  .st-head { display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin-bottom:4px; }
  .st-row { display:grid; grid-template-columns: 96px 1fr; gap:2px 8px; padding:3px 0; align-items:baseline; }
  .st-row .k { opacity:.6; font-size:12px; white-space:nowrap; }
  .st-row .v { min-width:0; overflow-wrap:anywhere; }
  .st a { color:#93c5fd; text-decoration:none; }
  .st a:hover { text-decoration:underline; }
  .sha { font-family:ui-monospace,Menlo,monospace; font-size:12px; color:#93c5fd; }
  .subj { opacity:.75; }
  .badge.bad { background:#7f1d1d; color:#fecaca; }
  .badge.run { background:#1e3a8a; color:#bfdbfe; }
  .badge.amber { background:#78350f; color:#fde68a; }
  .st-alert { margin-top:6px; padding:7px 9px; border-radius:8px; font-size:12px;
              background:#3b2a0b; color:#fde68a; }
  .st-alert.red { background:#3f1212; color:#fecaca; }
  .st-alert button { padding:4px 9px; font-size:12px; margin-left:6px; }
  .st details summary { cursor:pointer; opacity:.7; font-size:12px; padding:2px 0; }
  .st ul { margin:4px 0 0 0; padding-left:18px; font-size:12px; }
  .st-foot { display:flex; justify-content:space-between; align-items:center; margin-top:4px;
             font-size:11px; opacity:.55; }
  .st-foot button { padding:2px 8px; font-size:11px; background:transparent; color:inherit; border:1px solid #2a2f3a; }
  /* host utilisation bar: sticks to the top while scrolling */
  .hostbar { position:sticky; top:0; z-index:40; margin:0 -16px 12px; padding:8px 16px 8px;
             background:rgba(15,17,21,.92); -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px);
             border-bottom:1px solid #2a2f3a; cursor:pointer; user-select:none; }
  .hb-row { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)) auto; gap:10px; align-items:end; }
  .hm-top { display:flex; justify-content:space-between; align-items:baseline; font-size:11px; }
  .hm-l { opacity:.6; letter-spacing:.05em; }
  .hm-v { font-weight:600; font-size:13px; font-variant-numeric:tabular-nums; }
  .hm-top { white-space:nowrap; gap:4px; }
  .hm-cap { font-size:10px; opacity:.55; margin-top:3px; white-space:nowrap; overflow:hidden;
            text-overflow:ellipsis; font-variant-numeric:tabular-nums; min-height:1.2em; }
  .hm svg { display:block; width:100%; height:18px; margin:2px 0 3px; }
  .hm svg polyline { fill:none; stroke-width:1.5; vector-effect:non-scaling-stroke; stroke-linejoin:round; }
  .hm svg polyline.b { stroke:#93c5fd; opacity:.55; stroke-dasharray:2 2; }
  .hm-bar { height:4px; background:#2a2f3a; border-radius:3px; overflow:hidden; }
  .hm-bar > div { height:100%; width:0; border-radius:3px; transition:width .6s ease, background .3s; }
  .lvl-ok { --c:#22c55e; } .lvl-mid { --c:#f59e0b; } .lvl-hi { --c:#ef4444; }
  .hm .hm-bar > div { background:var(--c,#3b82f6); }
  .hm svg polyline.m { stroke:var(--c,#3b82f6); }
  .hb-pill { font-size:11px; font-weight:600; padding:3px 8px; border-radius:20px; white-space:nowrap;
             background:#2a2f3a; }
  .hb-pill.lvl-ok { background:#14532d; color:#bbf7d0; }
  .hb-pill.lvl-mid { background:#78350f; color:#fde68a; }
  .hb-pill.lvl-hi { background:#7f1d1d; color:#fecaca; }
  .hb-side { display:flex; flex-direction:column; align-items:center; gap:4px; align-self:center; }
  .hb-more { font-size:10px; opacity:.55; white-space:nowrap; }
  .hb-more .caret { display:inline-block; transition:transform .15s; }
  .hostbar[aria-expanded="true"] .hb-more .caret { transform:rotate(180deg); }
  .hb-detail { display:none; margin-top:8px; font-size:12px; border-top:1px solid #2a2f3a; padding-top:6px; }
  .hostbar[aria-expanded="true"] .hb-detail { display:block; max-height:38vh; overflow-y:auto;
                                                overscroll-behavior:contain; }
  .hb-detail .st-row { grid-template-columns:78px 1fr; }
  .hostbar.stale { opacity:.55; }
  /* main tabs + Launch tab */
  .maintabs { margin:16px 0 12px; }
  .maintabs button { padding:10px 6px; white-space:nowrap; }
  .maintabs .badge { margin-left:4px; background:#1e3a8a; color:#bfdbfe; }
  .ln-entry { display:flex; gap:10px; align-items:flex-start; padding:10px 4px; border-bottom:1px solid #222733;
              cursor:pointer; border-radius:8px; }
  .ln-entry:last-child { border-bottom:0; }
  .ln-entry:hover { background:#20242d; }
  .ln-entry .dot { margin-top:6px; }
  .ln-entry .grow { flex:1; min-width:0; }
  .ln-entry select { padding:6px 8px; font-size:13px; margin-top:6px; }
  .ln-entry > button { padding:5px 9px; font-size:12px; }
  .ln-badges { display:flex; flex-wrap:wrap; gap:4px; margin-top:4px; }
  .badge.plat { background:#1f2937; color:#d1d5db; }
  .badge.proj { background:#312e81; color:#c7d2fe; }
  .badge.build { background:#172554; color:#bfdbfe; font-family:ui-monospace,Menlo,monospace; }
  .badge.awake { background:#78350f; color:#fde68a; }
  .ln-warn { font-size:12px; color:#fbbf24; margin-top:3px; }
  .ln-plan { display:flex; align-items:center; gap:10px; }
  .ln-plan .grow { flex:1; min-width:0; }
  .ln-plan button { padding:7px 12px; font-size:13px; }
  .ln-plan.current { outline:1px solid #3b82f6; }
  .ln-set .toggle { margin-top:6px; font-size:14px; }
  .run-dev { display:flex; gap:10px; align-items:flex-start; padding:8px 2px; border-top:1px solid #222733; }
  .run-dev .grow { flex:1; min-width:0; }
  .run-dev button { padding:4px 8px; font-size:12px; }
  .st-badge { font-size:11px; padding:2px 7px; border-radius:20px; background:#2a2f3a; white-space:nowrap; }
  .st-badge.running { background:#14532d; color:#bbf7d0; }
  .st-badge.deploying, .st-badge.pending, .st-badge.stopping { background:#1e3a8a; color:#bfdbfe; }
  .st-badge.failed { background:#7f1d1d; color:#fecaca; }
  .st-badge.exited { background:#78350f; color:#fde68a; }
  .st-badge.skipped, .st-badge.busy { background:#3f3f46; color:#e4e4e7; }
  .run-head { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
  .run-head button { padding:6px 10px; font-size:13px; }
  .run-recent { display:flex; align-items:center; gap:8px; padding:8px 2px; border-bottom:1px solid #222733; font-size:13px; }
  .run-recent .grow { flex:1; min-width:0; cursor:pointer; }
  .run-recent button { padding:4px 8px; font-size:12px; }
  #lnLog { height:45vh; }
  /* storage panel */
  .segbar { display:flex; height:12px; border-radius:6px; overflow:hidden; background:#2a2f3a; margin:8px 0 6px; }
  .segbar > div { height:100%; min-width:0; }
  .seg-legend { display:flex; flex-wrap:wrap; gap:4px 12px; font-size:12px; }
  .seg-legend span::before { content:""; display:inline-block; width:9px; height:9px; border-radius:2px;
                             margin-right:5px; background:var(--c); vertical-align:-1px; }
  .g-tool { --c:#3b82f6; } .g-cache { --c:#a78bfa; } .g-logs { --c:#f59e0b; }
  .g-proj { --c:#22c55e; } .g-other { --c:#6b7280; } .g-free { --c:#2a2f3a; }
  .segbar > .g-tool, .segbar > .g-cache, .segbar > .g-logs, .segbar > .g-proj, .segbar > .g-other { background:var(--c); }
  .cap { margin-top:10px; padding:9px 10px; border-radius:8px; background:#11151c; font-size:13px; }
  .cap b { font-variant-numeric:tabular-nums; }
  .sgrp { margin-top:10px; border-top:1px solid #2a2f3a; padding-top:6px; }
  .sgrp > summary { cursor:pointer; display:flex; justify-content:space-between; gap:8px; padding:4px 0;
                    font-size:14px; font-weight:600; list-style:none; }
  .sgrp > summary::-webkit-details-marker { display:none; }
  .sgrp > summary .hint { font-weight:400; font-size:12px; opacity:.65; }
  .sitem { display:grid; grid-template-columns:1fr auto; gap:2px 10px; padding:8px 0;
           border-bottom:1px solid #20242d; font-size:13px; align-items:start; }
  .sitem:last-child { border-bottom:0; }
  .sitem .sz { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .sitem .sub { grid-column:1 / span 2; font-size:12px; opacity:.7; overflow-wrap:anywhere; }
  .sitem .acts { grid-column:1 / span 2; display:flex; gap:6px; flex-wrap:wrap; margin-top:3px; }
  .sitem .acts button { padding:4px 10px; font-size:12px; }
  .sitem.child { padding-left:14px; }
  .sitem .chip { margin:2px 4px 0 0; }
</style>
</head>
<body>
  <h1>Unity build machine</h1>

  <div id="hostBar" class="hostbar" role="button" tabindex="0" aria-expanded="false"
       title="Build machine load — tap for details">
    <div class="hb-row">
      <div class="hm" id="hmCpu"><div class="hm-top"><span class="hm-l">CPU</span><span class="hm-v">–</span></div>
        <svg viewBox="0 0 100 20" preserveAspectRatio="none"><polyline class="b"/><polyline class="m"/></svg>
        <div class="hm-bar"><div></div></div><div class="hm-cap"></div></div>
      <div class="hm" id="hmMem"><div class="hm-top"><span class="hm-l">MEM</span><span class="hm-v">–</span></div>
        <svg viewBox="0 0 100 20" preserveAspectRatio="none"><polyline class="m"/></svg>
        <div class="hm-bar"><div></div></div><div class="hm-cap"></div></div>
      <div class="hm" id="hmDisk"><div class="hm-top"><span class="hm-l">DISK</span><span class="hm-v">–</span></div>
        <svg viewBox="0 0 100 20" preserveAspectRatio="none"><polyline class="m"/></svg>
        <div class="hm-bar"><div></div></div><div class="hm-cap"></div></div>
      <span class="hb-side"><span class="hb-pill" id="hbPill">…</span>
        <span class="hb-more" aria-hidden="true">details <span class="caret">▾</span></span></span>
    </div>
    <div class="hb-detail" id="hbDetail"></div>
  </div>

  <div id="diskWarn" style="display:none; background:#7c2d12; color:#fed7aa;
       border-radius:10px; padding:10px 12px; margin-bottom:12px; font-size:14px"></div>

  <div class="card">
    <label for="token">Build token <small class="hint">(stored on this device only)</small></label>
    <input id="token" type="password" placeholder="token" autocomplete="off">
  </div>

  <div class="logbar" style="margin-top:4px">
    <h2 style="margin:0"><button class="sec collapser" id="devToggle" aria-expanded="false" aria-controls="devSection">
      <span class="caret">▸</span> Devices <span class="hint" id="devSummary"></span></button></h2>
    <span>
      <button class="sec" id="toggleAddDev" title="Pair / connect a device over WiFi">+ WiFi device</button>
      <button class="sec" id="scanDevices">↻ Scan</button>
    </span>
  </div>
  <div id="devSection" style="display:none">
  <div class="card" id="devices" style="padding:4px 12px"><div class="meta">Scanning…</div></div>
  </div>
  <div class="card" id="addDevPanel" style="display:none">
    <b>Add a device over WiFi</b>
    <div class="meta" style="margin-top:6px">
      <b>Quest / Android 11+ (Wireless debugging):</b> on the device open Developer options →
      Wireless debugging → <i>Pair device with pairing code</i>. Enter the address and code it
      shows. Pair once; after that it's found automatically on every scan, even after reboots.<br>
      <b>Already in tcpip mode</b> (<code>adb tcpip 5555</code> over USB): enter <code>ip:5555</code>
      and tap Connect.
    </div>
    <div class="row" style="margin-top:6px">
      <div style="flex:2"><label>Address</label><input id="devAddr" type="text" placeholder="192.168.1.42:37123" autocomplete="off"></div>
      <div><label>Pairing code</label><input id="devCode" type="text" inputmode="numeric" placeholder="123456" autocomplete="off"></div>
    </div>
    <div class="btn-row">
      <button id="devPair">Pair</button>
      <button class="sec" id="devConnect">Connect</button>
    </div>
    <div class="meta" id="devOut" style="white-space:pre-wrap"></div>
  </div>

  <div class="logbar" style="margin-top:4px">
    <h2 style="margin:0"><button class="sec collapser" id="lpToggle" aria-expanded="false" aria-controls="lpSection">
      <span class="caret">▸</span> Launch profiles <span class="hint" id="lpSummary"></span></button></h2>
    <span><button class="sec" id="lpAdd">+ Profile</button></span>
  </div>
  <div id="lpSection" style="display:none">
    <div class="card" style="padding:8px 12px">
      <div class="meta">Named launch settings (args, keep awake), shared by every project. Each target (device) in
        Install / Build to… launches with one of these; projects pick defaults in their settings.</div>
      <div id="lpList"></div>
      <div class="btn-row"><button id="lpSave">Save profiles</button></div>
    </div>
  </div>

  <div class="tabs maintabs" id="mainTabs" role="tablist">
    <button id="mtBuilds" class="active" role="tab">🔨 Builds</button>
    <button id="mtLaunch" role="tab">▶ Launch<span class="badge" id="mtLaunchBadge" style="display:none"></span></button>
    <button id="mtStorage" role="tab">💾 Storage</button>
  </div>

  <div id="paneBuilds">
  <div id="projects"></div>

  <button class="full sec" id="toggleAdd">+ Onboard a project</button>

  <div class="card" id="addPanel" style="display:none">
    <h2>Onboard a new project</h2>
    <div class="tabs">
      <button id="tabClone" class="active">Clone from Gitea</button>
      <button id="tabBrowse">Browse the Mac</button>
    </div>

    <div id="clonePane">
      <label>Project name</label>
      <input id="cloneName" type="text" placeholder="My Game">
      <label>Repo URL</label>
      <input id="cloneUrl" type="text" placeholder="http://terronas:3000/etc/game.git">
      <label>Branch</label>
      <input id="cloneBranch" type="text" value="main">
      <label>Platform</label>
      <select id="clonePlatform"><option value="ios">iOS</option><option value="android">Android / Quest</option></select>
      <button class="full" id="cloneGo">Clone &amp; onboard</button>
      <small class="hint">The service clones it in the background, detects the Unity version, and installs the build script. Big repos can take a while — you can leave or reload the page; progress shows on the project card. If an earlier attempt left a clone of the same repo under this name, it's reused.</small>
    </div>

    <div id="browsePane" style="display:none">
      <label>Pick a project folder on the Mac</label>
      <div class="meta" id="browsePath"></div>
      <div class="card" id="browseList" style="padding:0; max-height:40vh; overflow:auto"></div>
      <label>Project name</label>
      <input id="browseName" type="text" placeholder="My Game">
      <label>Platform</label>
      <select id="browsePlatform"><option value="ios">iOS</option><option value="android">Android / Quest</option></select>
      <button class="full" id="browseGo" disabled>Onboard this folder</button>
      <small class="hint">Folders marked ● are Unity projects.</small>
    </div>
  </div>

  <div class="card" id="buildCard" style="display:none">
    <div class="proj-head">
      <div class="proj-name" id="buildTitle"></div>
      <span>
        <button class="danger" id="stopBuild" style="padding:6px 10px; display:none">■ Stop</button>
        <button class="sec" id="closeBuild" style="padding:6px 10px">✕</button>
      </span>
    </div>
    <div id="state">idle</div>
    <div id="progwrap" style="display:none; margin:8px 0">
      <div class="progbar"><div class="progfill" id="progfill"></div></div>
      <div class="logbar"><span id="progtext"></span><span id="progstart" class="hint"></span></div>
    </div>
    <div class="logbar" id="fulllogwrap" style="display:none">
      <span class="hint">showing recent lines only</span>
      <button class="sec" id="fullLog">View full log</button>
    </div>
    <details id="timing" style="display:none"><summary>⏱ Where the time went</summary><div id="timingBody"></div></details>
    <pre id="log"></pre>
    <div class="logbar">
      <span id="logfollow">following live output</span>
      <button class="sec" id="jumpLatest" style="display:none">↓ Jump to latest</button>
    </div>
  </div>

  <h2>Recent builds</h2>
  <div id="history"></div>

  <div class="logbar" style="margin-top:14px">
    <h2 style="margin:0">All builds</h2>
    <span>
      <button class="sec" id="selectMode">Select</button>
      <button class="sec" id="cleanupOld" title="Delete builds older than 7 days">Clean &gt;7d</button>
    </span>
  </div>
  <div id="batchBar" class="logbar" style="display:none; background:#1a1d24; border-radius:8px; padding:8px 10px">
    <span id="selCount">0 selected</span>
    <span>
      <button class="danger" id="batchDelete">Delete selected</button>
      <button class="sec" id="selectCancel">Cancel</button>
    </span>
  </div>
  <div class="row" id="buildFilters" style="margin-bottom:8px">
    <select id="fProject" aria-label="Filter by project"><option value="">All projects</option></select>
    <select id="fState" aria-label="Filter by result">
      <option value="">All results</option>
      <option value="success">✓ Successful</option>
      <option value="failed">✕ Failed / cancelled</option>
    </select>
  </div>
  <div id="allbuilds"></div>
  <button class="sec full" id="loadMore" style="display:none; margin-top:8px">Load more</button>
  </div><!-- /paneBuilds -->

  <div id="paneLaunch" style="display:none">
    <div class="logbar" style="margin-top:0">
      <h2 style="margin:0">Launch plans</h2>
      <span><button class="sec" id="lnNew">+ New plan</button></span>
    </div>
    <div id="lnPlans"></div>

    <div class="card" id="lnManifest">
      <div class="proj-head">
        <input id="lnName" type="text" placeholder="Plan name (needed to save it)" style="flex:1" autocomplete="off">
        <span class="badge" id="lnDirty" style="display:none"></span>
      </div>
      <div class="logbar" style="margin-top:12px">
        <b style="opacity:1">Manifest <span class="hint" id="lnCount"></span></b>
        <span><button class="sec" id="lnAdd">+ Add devices</button></span>
      </div>
      <div id="lnEntries"></div>
      <details class="ln-set" id="lnSettings" style="margin-top:10px">
        <summary style="cursor:pointer; font-size:13px; opacity:.85">Run settings · <span id="lnSetSum"></span></summary>
        <label for="lnTimeout">Auto-stop after (minutes)</label>
        <div class="row" style="align-items:center">
          <input id="lnTimeout" type="number" min="1" max="720" step="1" value="30" style="flex:0 0 110px">
          <small class="hint" style="flex:1">The run ends then: log tails stop and (below) the apps are stopped. Max 12 h; “+15 min” on a running run extends it.</small>
        </div>
        <label class="toggle"><input type="checkbox" id="lnInstall" checked> Install the build first <small class="hint">(replaces whatever is on the device — a newer version or a different signing key is uninstalled first, which wipes the app's data; untick: launch what's already on each device)</small></label>
        <label class="toggle"><input type="checkbox" id="lnCapture" checked> Capture each device's log <small class="hint">(logcat / iOS console, saved with the run)</small></label>
        <label class="toggle"><input type="checkbox" id="lnStopApps" checked> Stop the apps when the run ends</label>
      </details>
      <div class="btn-row">
        <button class="sec" id="lnSave">Save</button>
        <button class="sec" id="lnSaveAs">Save as new…</button>
        <button class="danger" id="lnDelete" style="flex:0 0 auto">Delete</button>
      </div>
      <button class="full" id="lnGo">▶ Launch</button>
      <div class="meta" id="lnErr" style="color:#fca5a5; white-space:pre-wrap"></div>
    </div>

    <div class="logbar" style="margin-top:14px">
      <h2 style="margin:0">Runs</h2>
      <span><button class="sec" id="lnRunsRefresh">↻</button></span>
    </div>
    <div id="lnRunsActive"></div>
    <div id="lnRunView"></div>
    <div class="card" id="lnLogCard" style="display:none">
      <div class="proj-head">
        <div class="proj-name" id="lnLogTitle" style="min-width:0; overflow:hidden; text-overflow:ellipsis"></div>
        <span style="flex:0 0 auto">
          <a class="sec" id="lnLogRaw" target="_blank" style="font-size:12px; color:#93c5fd; margin-right:8px">full log ↗</a>
          <button class="sec" id="lnLogClose" style="padding:6px 10px">✕</button>
        </span>
      </div>
      <div class="meta" id="lnLogState"></div>
      <pre id="lnLog"></pre>
    </div>
    <div class="card" id="lnRecent" style="padding:4px 12px"></div>
  </div><!-- /paneLaunch -->

  <div id="paneStorage" style="display:none">
  <div class="logbar" style="margin-top:0">
    <h2 style="margin:0">Storage</h2>
    <span style="display:flex; gap:6px; align-items:center">
      <select id="logAge" aria-label="Which logs to clear" style="width:auto; padding:5px 8px; font-size:12px">
        <option value="0">all old logs</option>
        <option value="7">older than 7 days</option>
        <option value="30">older than 30 days</option>
      </select>
      <button class="sec" id="clearLogs" title="Clear build, server, Unity, crash and simulator logs">Clear logs</button>
      <button class="sec" id="scanHostDisk">Scan</button>
    </span>
  </div>
  <div id="hdPanel" class="card" style="padding:10px 12px">
    <div class="meta">Tap “Scan” to see what fills the build machine's disk — Unity editors,
      Xcode, simulators, caches, logs — which projects need each, and how much room is left.</div>
  </div>
  <details class="card" style="padding:8px 12px">
    <summary style="cursor:pointer; font-size:13px; opacity:.85">Build output by build</summary>
    <button class="sec" id="loadDisk" style="padding:4px 10px; font-size:12px; margin-top:6px">Measure</button>
    <div id="diskPanel" class="meta" style="padding-top:6px">
      Tap “Measure” to see how much each project’s builds use on the output volume.
    </div>
  </details>
  </div><!-- /paneStorage -->

<div class="modal" id="picker" style="display:none">
  <div class="modal-box">
    <div class="proj-head">
      <b id="pickTitle">Pick devices</b>
      <button class="sec" id="pickClose" style="padding:6px 10px">✕</button>
    </div>
    <div class="meta" id="pickSub"></div>
    <div id="pickList" style="margin-top:6px"></div>
    <div class="btn-row">
      <button class="sec" id="pickRescan" style="flex:0 0 auto">↻</button>
      <button id="pickGo">Install</button>
    </div>
  </div>
</div>

<div class="modal" id="lnModal" style="display:none">
  <div class="modal-box">
    <div class="proj-head">
      <b id="lmTitle">Add devices</b>
      <button class="sec" id="lmClose" style="padding:6px 10px">✕</button>
    </div>
    <label id="lmDevLabel">Devices</label>
    <div id="lmDevices"></div>
    <label for="lmProject">Project</label>
    <select id="lmProject"></select>
    <div class="meta" id="lmProjNote"></div>
    <label for="lmBuild">Build</label>
    <select id="lmBuild"></select>
    <label>Launch</label>
    <div id="lmLaunch"></div>
    <div class="meta" id="lmAwakeNote"></div>
    <div class="meta" id="lmErr" style="color:#fca5a5"></div>
    <div class="btn-row">
      <button class="danger" id="lmRemove" style="flex:0 0 auto; display:none">Remove</button>
      <button id="lmGo">Add</button>
    </div>
  </div>
</div>

<div class="modal" id="devPanel" style="display:none">
  <div class="modal-box">
    <div class="proj-head">
      <b id="dpTitle">Device</b>
      <button class="sec" id="dpClose" style="padding:6px 10px">✕</button>
    </div>
    <div class="meta" id="dpSub"></div>
    <div class="meta" id="dpLive"></div>

    <div class="dp-sec">Power</div>
    <div id="dpPower" class="dp-power">
      <div class="row" style="margin-top:8px; align-items:center">
        <button class="sec" id="dpWake" title="Turn the screen on and dismiss a swipe lock screen">☀ Wake</button>
        <button class="sec" id="dpIdle" title="End any stay-awake hold and turn the screen off">☾ Idle</button>
      </div>
      <div class="row" style="margin-top:8px; align-items:center">
        <select id="dpMins" aria-label="Stay awake for" style="flex:1">
          <option value="15">for 15 min</option>
          <option value="30">for 30 min</option>
          <option value="60" selected>for 1 hour</option>
          <option value="120">for 2 hours</option>
          <option value="240">for 4 hours</option>
          <option value="480">for 8 hours</option>
          <option value="0">until Idle</option>
        </select>
        <button class="sec" id="dpStay" style="flex:1">Stay awake</button>
      </div>
      <div class="meta" id="dpHold"></div>
      <div class="meta" id="dpPowerNote"></div>
    </div>
    <div class="meta" id="dpIosNote" style="display:none"></div>
    <div class="meta" id="dpPowerErr" style="color:#fca5a5"></div>

    <div class="dp-sec">Install</div>
    <div class="meta" id="diBlocked"></div>
    <div id="diForm">
    <label for="diProject">Project</label>
    <select id="diProject"></select>
    <label for="diBuild">Build</label>
    <select id="diBuild"></select>
    <div class="meta" id="diBuildInfo"></div>
    <div id="diLaunchWrap">
      <label>Launch</label>
      <div id="diLaunch"></div>
    </div>
    <div class="meta" id="diErr" style="color:#fca5a5"></div>
    <div class="btn-row">
      <button id="diGo">Install</button>
    </div>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
const token = () => $("token").value;
$("token").value = localStorage.getItem("ubs_token") || "";
$("token").addEventListener("change", e => localStorage.setItem("ubs_token", e.target.value));

const hdr = () => ({ "x-build-token": token(), "content-type": "application/json" });

async function api(method, url, body) {
  const opt = { method, headers: hdr() };
  if (body !== undefined) opt.body = JSON.stringify(body);
  const r = await fetch(url, opt);
  if (!r.ok) throw new Error((await r.json().catch(()=>({}))).detail || r.status);
  return r.json();
}

// ---- devices ------------------------------------------------------------- //
// The inventory comes from /api/devices (adb + devicectl scan on the mini).
// Projects target device KINDS (quest / android / iphone / ipad) and keep a
// list of default device ids; Install / Build to… / logs pick per run.
let DEVS = [];
let KIND_LABEL = { quest:"Quest", android:"Android", iphone:"iPhone", ipad:"iPad" };
let PLATFORM_KINDS = { ios:["iphone","ipad"], android:["quest","android"] };
let PROJS = [];
let DEV_ERRORS = [];
let DEVS_LOADED = false;

const devById = id => DEVS.find(d => d.id === id);
const platOf = p => (p.platform || "ios");
function allowedKinds(p) {
  const every = PLATFORM_KINDS[platOf(p)] || [];
  const ks = (p.target_kinds || []).filter(k => every.includes(k));
  return ks.length ? ks : every;
}
const compatible = (p, d) => d.platform === platOf(p) && allowedKinds(p).includes(d.kind);
function defaultIds(p) {
  if ((p.deploy_devices || []).length) return p.deploy_devices;
  if (p.device_udid) {   // legacy single target
    const d = DEVS.find(d => [d.id, d.transport, d.wifi_address, d.udid].includes(p.device_udid));
    return [d ? d.id : p.device_udid];
  }
  return [];
}
function devState(d) {
  if (d.online) return `online · ${d.connection || "?"}`;
  if (d.state === "unauthorized") return "unauthorized — accept the debugging prompt on the device";
  if (d.last_seen) return `offline · seen ${ago(d.last_seen)}`;
  return d.state || "offline";
}
function ago(t) {
  const s = Date.now()/1000 - t;
  if (s < 90) return "just now";
  if (s < 3600) return Math.round(s/60) + " min ago";
  if (s < 86400) return Math.round(s/3600) + " h ago";
  return Math.round(s/86400) + " d ago";
}
const dotCls = d => d.online ? "dot on" : (d.state === "unauthorized" ? "dot warn" : "dot");

async function loadDevices(refresh) {
  try {
    const r = await (await fetch("/api/devices" + (refresh ? "?refresh=1" : ""))).json();
    DEVS = r.devices || []; KIND_LABEL = r.kinds || KIND_LABEL;
    PLATFORM_KINDS = r.platform_kinds || PLATFORM_KINDS;
    DEV_ERRORS = r.errors || []; DEVS_LOADED = true;
    renderDevices(); renderAllChips();
  } catch(e) { $("devices").innerHTML = `<div class="meta">Device scan failed: ${esc(e.message)}</div>`; }
}
function renderDevices() {
  if (!DEVS_LOADED) return;
  const on = DEVS.filter(d => d.online).length;
  $("devSummary").textContent = DEVS.length
    ? `· ${DEVS.length} known · ${on} online` + (DEV_ERRORS.length ? " · ⚠" : "") : "· none yet";
  const wrap = $("devices"); wrap.innerHTML = "";
  if (!DEVS.length) {
    wrap.innerHTML = `<div class="meta" style="padding:8px 0">No devices yet. Plug one in over USB
      (Quest: Developer Mode on, accept “Allow USB debugging”), or add one over WiFi.</div>`;
  }
  for (const d of DEVS) {
    const row = document.createElement("div"); row.className = "dev click";
    row.title = "Device panel: install, wake, stay awake";
    const users = PROJS.filter(p => defaultIds(p).includes(d.id)).map(p => p.name);
    row.innerHTML = `
      <span class="${dotCls(d)}"></span>
      <div class="grow">
        <div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind)}</span>${holdBadge(d)}</div>
        <div class="meta">${esc(devState(d))}${d.model && d.model !== d.name ? " · " + esc(d.model) : ""}
          · <span title="device id">${esc(d.id)}</span></div>
        ${users.length ? `<div class="meta">default for: ${users.map(esc).join(", ")}</div>` : ""}
      </div>
      <button class="sec" data-a="ren" title="Rename">✎</button>
      <button class="sec" data-a="forget" title="Forget">✕</button>`;
    // The row opens the device panel; its own buttons keep their actions.
    row.onclick = (e) => { if (!e.target.closest("button")) openDevicePanel(d.id); };
    row.querySelector('[data-a="ren"]').onclick = async () => {
      const n = prompt("Name for this device:", d.name); if (n === null) return;
      try { await api("PATCH", `/api/devices/${encodeURIComponent(d.id)}`, { name:n }); loadDevices(); }
      catch(e){ alert("Rename failed: " + e.message); }
    };
    row.querySelector('[data-a="forget"]').onclick = async () => {
      if (!confirm(`Forget ${d.name}? It's removed from project defaults; it reappears if scanned again.`)) return;
      try { await api("DELETE", `/api/devices/${encodeURIComponent(d.id)}`); await loadProjects(); loadDevices(); }
      catch(e){ alert("Forget failed: " + e.message); }
    };
    wrap.appendChild(row);
  }
  for (const e of DEV_ERRORS) {
    const m = document.createElement("div"); m.className = "meta"; m.style.color = "#fbbf24";
    m.textContent = e; wrap.appendChild(m);
  }
}
$("scanDevices").onclick = async () => {
  $("scanDevices").disabled = true; $("scanDevices").textContent = "Scanning…";
  try { await loadDevices(true); }
  finally { $("scanDevices").disabled = false; $("scanDevices").textContent = "↻ Scan"; }
};
$("toggleAddDev").onclick = () => {
  const p = $("addDevPanel"); p.style.display = p.style.display === "none" ? "block" : "none";
};
// Devices list is collapsible (it gets tall with a few headsets); the choice is
// remembered on this device. Collapsed by default — the header shows the counts.
function setDevOpen(open) {
  $("devSection").style.display = open ? "block" : "none";
  $("devToggle").setAttribute("aria-expanded", open ? "true" : "false");
  try { localStorage.setItem("ubs_devices_open", open ? "1" : "0"); } catch(e) {}
}
$("devToggle").onclick = () => setDevOpen($("devSection").style.display === "none");
setDevOpen((() => { try { return localStorage.getItem("ubs_devices_open") === "1"; } catch(e) { return false; } })());
async function devWifi(kind) {
  const body = { address: $("devAddr").value.trim() };
  if (kind === "pair") body.code = $("devCode").value.trim();
  $("devOut").textContent = kind === "pair" ? "Pairing…" : "Connecting…";
  try {
    const r = await api("POST", `/api/devices/${kind}`, body);
    $("devOut").textContent = (r.ok ? "✓ " : "✕ ") + (r.output || "")
      + (r.ok && kind === "pair" ? "\nPaired. It should appear above within a scan or two." : "");
    loadDevices(true);
  } catch(e) { $("devOut").textContent = "✕ " + e.message; }
}
$("devPair").onclick = () => devWifi("pair");
$("devConnect").onclick = () => devWifi("connect");

// ---- device picker (Install / Build to… / logs) -------------------------- //
// Resolves to an array of device ids, or null if cancelled. multi=false is a
// single choice (logs) and auto-picks when exactly one device is online.
function pickDevices(p, { title, go, multi = true, launch = false }) {
  // launch=true (Android Install / Build to…): each checked target also picks
  // what it launches with; resolves to { ids, launches: [{target, profile, args}] }
  // instead of the bare id array. One entry per target today; the same plan
  // shape is meant to hold simulators / local processes (several per kind) later.
  const withLaunch = launch && (p.platform || "ios") === "android";
  const plan = new Map();   // target id -> { choice: ""|name|CUSTOM, args }
  const planFor = (id) => {
    if (!plan.has(id)) plan.set(id, defaultLaunchEntry(p, id));
    return plan.get(id);
  };
  return new Promise(async resolve => {
    let list = [], incompatible = 0;
    const fetchList = async (refresh) => {
      $("pickList").innerHTML = '<div class="meta">Scanning…</div>';
      try {
        const r = await (await fetch(`/api/projects/${p.id}/devices${refresh ? "?refresh=1" : ""}`)).json();
        list = r.devices || []; incompatible = r.incompatible_count || 0;
        $("pickSub").textContent = `${p.name} deploys to `
          + (r.allowed_kinds || []).map(k => KIND_LABEL[k] || k).join(" / ")
          + (incompatible ? ` · ${incompatible} other device(s) hidden` : "");
      } catch(e) { list = []; $("pickSub").textContent = "Scan failed: " + e.message; }
    };
    await fetchList(false);
    if (!multi) {
      const on = list.filter(d => d.online);
      if (on.length === 1) { resolve([on[0].id]); return; }
    }
    const checked = new Set(list.filter(d => d.online && d.default).map(d => d.id));
    if (!checked.size && multi) {            // nothing defaulted: preselect if only one online
      const on = list.filter(d => d.online); if (on.length === 1) checked.add(on[0].id);
    }
    const render = () => {
      const wrap = $("pickList"); wrap.innerHTML = "";
      if (!list.length) wrap.innerHTML = '<div class="meta">No compatible devices known. Plug one in or add one over WiFi, then ↻.</div>';
      for (const d of list) {
        const row = document.createElement("label"); row.className = "pick" + (d.online ? "" : " off");
        row.innerHTML = `
          <input type="${multi ? "checkbox" : "radio"}" name="pickdev" ${checked.has(d.id) ? "checked" : ""} ${d.online ? "" : "disabled"}>
          <span class="${dotCls(d)}"></span>
          <div class="grow" style="flex:1"><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label)}</span>
            ${d.default ? '<span class="badge ok">default</span>' : ""}
            <div class="meta">${esc(devState(d))}</div></div>`;
        const inp = row.querySelector("input");
        // Launch controls sit OUTSIDE the <label> so clicking them never toggles the device.
        const lrow = withLaunch && d.online ? launchRow(planFor(d.id)) : null;   // display set by sync()
        inp.onchange = () => {
          if (!multi) checked.clear();
          inp.checked ? checked.add(d.id) : checked.delete(d.id);
          update();
        };
        wrap.appendChild(row);
        if (lrow) {
          const sync = () => { const on = checked.has(d.id); lrow.style.display = on ? "block" : "none";
                               row.style.borderBottom = on ? "none" : ""; };
          inp.addEventListener("change", sync); sync(); wrap.appendChild(lrow);
        }
      }
      update();
    };
    const update = () => {
      $("pickGo").disabled = !checked.size;
      $("pickGo").textContent = checked.size > 1 ? `${go} (${checked.size})` : go;
    };
    const close = (v) => { $("picker").style.display = "none"; resolve(v); };
    $("pickTitle").textContent = title;
    $("pickClose").onclick = () => close(null);
    $("picker").onclick = (e) => { if (e.target === $("picker")) close(null); };
    $("pickRescan").onclick = async () => { await fetchList(true);
      for (const id of [...checked]) if (!list.some(d => d.id === id && d.online)) checked.delete(id);
      render(); };
    $("pickGo").onclick = () => {
      const ids = [...checked];
      if (!withLaunch) return close(ids);
      close({ ids, launches: ids.map(id => launchPayload(id, planFor(id))) });
    };
    render();
    $("picker").style.display = "flex";
  });
}

// ---- launch profiles (shared library) ------------------------------------ //
let LAUNCH_PROFILES = [];
const LP_CUSTOM = "__ubs_custom__";
const lpByName = (n) => n ? LAUNCH_PROFILES.find(x => x.name === n) : null;
async function loadLaunchProfiles() {
  try { LAUNCH_PROFILES = (await (await fetch("/api/launch-profiles")).json()).profiles || []; }
  catch(e) { LAUNCH_PROFILES = []; }
  renderLaunchProfiles();
}
async function saveLaunchProfiles(list) {
  const r = await api("PUT", "/api/launch-profiles", { profiles: list });
  LAUNCH_PROFILES = r.profiles || [];
  renderLaunchProfiles();
  if (typeof lnRenderEntries === "function") { lnRenderEntries(); lnResolveSoon(); }
}
let lpDraft = null;   // edits in the Launch profiles section, until Save
function renderLaunchProfiles() {
  $("lpSummary").textContent = LAUNCH_PROFILES.length ? `(${LAUNCH_PROFILES.length})` : "";
  const list = lpDraft || (lpDraft = LAUNCH_PROFILES.map(x => ({ ...x })));
  const wrap = $("lpList"); wrap.innerHTML = "";
  if (!list.length) wrap.innerHTML = '<div class="meta" style="margin-top:6px">No profiles yet — + Profile, or “Save as…” on a custom launch in the Install dialog.</div>';
  list.forEach((lp, idx) => {
    const row = document.createElement("div");
    row.className = "card"; row.style.padding = "8px"; row.style.margin = "6px 0";
    row.innerHTML = `
      <div class="row">
        <input type="text" placeholder="name, e.g. smoke" value="${esc(lp.name)}" data-k="name" style="flex:1">
        <button class="danger" data-m="rm" style="flex:0 0 auto">✕</button>
      </div>
      <textarea rows="2" placeholder="launch args, e.g. -DFlag1 -DFlag2" data-k="args"
                style="margin-top:4px; font-family:ui-monospace,monospace; font-size:13px">${esc(lp.args)}</textarea>`;
    row.querySelectorAll("[data-k]").forEach(i => { i.oninput = () => { lp[i.dataset.k] = i.value; }; });
    row.appendChild(awakeControl(() => lp.keep_awake_minutes || 0, v => { lp.keep_awake_minutes = v; }));
    row.querySelector('[data-m="rm"]').onclick = () => { list.splice(idx, 1); renderLaunchProfiles(); };
    wrap.appendChild(row);
  });
}
function setLpOpen(open) {
  $("lpSection").style.display = open ? "block" : "none";
  $("lpToggle").setAttribute("aria-expanded", open ? "true" : "false");
}
$("lpToggle").onclick = () => setLpOpen($("lpSection").style.display === "none");
$("lpAdd").onclick = () => { setLpOpen(true); lpDraft = lpDraft || []; lpDraft.push({ name: "", args: "", keep_awake_minutes: 0 }); renderLaunchProfiles(); };
$("lpSave").onclick = async () => {
  const list = (lpDraft || []).map(x => ({ name: x.name.trim(), args: x.args, keep_awake_minutes: x.keep_awake_minutes || 0 }))
    .filter(x => x.name || x.args.trim() || x.keep_awake_minutes);
  try { lpDraft = null; await saveLaunchProfiles(list); await loadProjects(); }   // defaults may have been cleared
  catch(e) { lpDraft = list; renderLaunchProfiles(); alert("Save failed: " + e.message); }
};

// <option>s for a launch-profile <select>. extra = leading [value, text] pairs.
function lpOptions(selected, extra) {
  return extra.concat(LAUNCH_PROFILES.map(x => [x.name, x.name]))
    .map(([v, t]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(t)}</option>`).join("");
}

// One target's launch control in the picker: profile / no args / custom text.
// "Keep awake [N] min" control (0 = off). Effect varies by device: on Quest it
// overrides the proximity sensor so the app keeps running off-head.
function awakeControl(get, set) {
  const w = document.createElement("label");
  w.style.cssText = "display:flex; align-items:center; gap:6px; margin:4px 0 0; opacity:1; flex:0 0 auto";
  w.title = "Keep the device awake after launch (Quest: proximity override). Effect varies by device.";
  const draw = () => {
    const on = get() > 0;
    w.innerHTML = `<input type="checkbox" ${on ? "checked" : ""} style="width:18px;height:18px">
      <span>Keep awake</span>
      <input type="number" min="1" max="240" step="1" value="${on ? get() : 10}" ${on ? "" : "disabled"}
             style="width:80px; padding:6px 8px"> <span>min</span>`;
    const [cb, num] = w.querySelectorAll("input");
    cb.onchange = () => { set(cb.checked ? Math.max(1, parseInt(num.value) || 10) : 0); draw(); };
    num.oninput = () => { const v = parseInt(num.value); if (v > 0) set(Math.min(240, v)); };
  };
  draw();
  return w;
}

// One target's launch settings in the picker: a profile (or custom args) and
// keep-awake. Picking a profile loads its settings; keep-awake can be changed
// per target without leaving the profile.
function launchRow(entry) {
  const el = document.createElement("div");
  el.style.cssText = "padding:0 4px 10px 34px; border-bottom:1px solid #222733; flex-direction:column";
  const draw = () => {
    const custom = entry.choice === LP_CUSTOM;
    el.innerHTML = `<div class="row" style="align-items:center">
      <select data-l="choice" style="flex:1">${lpOptions(entry.choice,
        [["", "▶ launch with no arguments"]])}
        <option value="${LP_CUSTOM}" ${custom ? "selected" : ""}>Custom…</option></select>
      ${custom ? `<input type="text" data-l="args" value="${esc(entry.args)}" placeholder="-DFlag1 -DFlag2"
                   style="flex:2; font-family:ui-monospace,monospace; font-size:13px">` : ""}
      </div><div class="row" data-l="awakeRow" style="align-items:center; justify-content:space-between"></div>`;
    const ar = el.querySelector('[data-l="awakeRow"]');
    ar.appendChild(awakeControl(() => entry.awake, v => { entry.awake = v; }));
    if (custom) {
      const sb = document.createElement("button");
      sb.className = "sec"; sb.style.flex = "0 0 auto"; sb.textContent = "Save as profile…";
      sb.title = "Save these launch settings as a shared launch profile";
      sb.onclick = async () => {
        const name = (prompt("Save these launch settings as a shared launch profile named:") || "").trim();
        if (!name) return;
        if (lpByName(name) && !confirm(`Replace the existing profile "${name}"?`)) return;
        try {
          await saveLaunchProfiles(LAUNCH_PROFILES.filter(x => x.name !== name)
            .concat([{ name, args: entry.args, keep_awake_minutes: entry.awake }]));
          lpDraft = null; renderLaunchProfiles();
          entry.choice = name; draw();
        } catch(e) { alert("Save failed: " + e.message); }
      };
      ar.appendChild(sb);
    }
    const sel = el.querySelector('[data-l="choice"]');
    sel.onchange = () => {
      const prev = lpByName(entry.choice);
      if (sel.value === LP_CUSTOM) { if (prev) entry.args = prev.args; }   // start custom from the profile
      else { const lp = lpByName(sel.value); entry.awake = lp ? lp.keep_awake_minutes || 0 : 0; }
      entry.choice = sel.value; draw();
    };
    const ai = el.querySelector('[data-l="args"]'); if (ai) ai.oninput = () => { entry.args = ai.value; };
  };
  draw();
  return el;
}

// "· ▶ smoke ×2, custom ☀" on builds that launched with settings (☀ = kept
// awake; the tooltip lists each target's settings).
function launchLabel(b) {
  const ls = (b.launches || []).filter(e => e.args || e.keep_awake_minutes);
  if (!b.deploy || !ls.length) return "";
  const counts = new Map();
  for (const e of ls) { const k = e.profile || "custom"; counts.set(k, (counts.get(k) || 0) + 1); }
  const text = [...counts].map(([k, n]) => n > 1 ? `${k} ×${n}` : k).join(", ")
             + (ls.some(e => e.keep_awake_minutes) ? " ☀" : "");
  const title = ls.map(e => `${e.profile || "custom"}: ${[e.args, e.keep_awake_minutes ? `keep awake ${e.keep_awake_minutes} min` : ""]
                                                         .filter(Boolean).join(" · ")}`).join("\n");
  return ` · <span title="${esc(title)}">▶ ${esc(text)}</span>`;
}

async function installTo(projectId, buildId, btn) {
  const p = PROJS.find(x => x.id === projectId);
  if (!p) { alert("Project no longer exists"); return; }
  const pick = await pickDevices(p, { title: "Install to…", go: "Install", launch: true });
  const ids = pick && (Array.isArray(pick) ? pick : pick.ids);
  if (!ids || !ids.length) return;
  const body = Array.isArray(pick) ? { devices: ids } : { devices: ids, launches: pick.launches };
  if (btn) { btn.disabled = true; btn.textContent = "Installing…"; }
  try { await api("POST", `/build/${projectId}/install/${buildId}`, body); refreshStatus(); }
  catch(e){ alert("Install failed: " + e.message); }
  finally { if (btn) { btn.disabled = false; btn.textContent = "📲 Install"; } }
}

// A target's launch settings as the project would launch it by default: its
// per-target default, else the project's default profile, else a plain launch.
function defaultLaunchEntry(p, id) {
  const dl = p.default_launches || {};
  const name = id in dl ? dl[id] : (p.default_launch_profile || "");
  const lp = lpByName(name);
  return { choice: lp ? name : "", args: "", awake: lp ? lp.keep_awake_minutes || 0 : 0 };
}
// A launchRow entry as a launch-plan entry for the install / build API.
// keep_awake_minutes is always sent: the row shows it and may override the profile's.
function launchPayload(id, e) {
  return e.choice === LP_CUSTOM ? { target: id, profile: "", args: e.args, keep_awake_minutes: e.awake }
                                : { target: id, profile: e.choice, args: "", keep_awake_minutes: e.awake };
}

// ---- device panel: power controls + Install to… ------------------------- //
// Opened by clicking a device row. Power (Android / Quest): wake, stay awake
// for a while (a server-side hold that ends on its own), idle. Install: pick
// the project, one of its successful builds, and (Android) how it launches —
// same API as the build list's 📲 Install.
const devInstallProjects = (d) => PROJS.filter(p => !p.onboard_state && compatible(p, d));
function devInstallBlocker(d) {
  if (!d.online) return d.state === "unauthorized"
    ? "Accept the USB debugging prompt on the device first." : "The device is offline — it can be installed to once it's seen again.";
  if (!devInstallProjects(d).length) return `No project deploys to ${d.kind_label || d.kind} — allow that device kind in a project's settings.`;
  return "";
}
const isInstallable = (b) => b.has_artifact && !["install", "distribute"].includes(b.source);
const isAab = (b) => /\.aab$/i.test(b.artifact || "");
function buildOptionText(b) {
  const bits = [b.version_label || "build", b.commit_short, b.created_iso].filter(Boolean);
  return bits.join(" · ") + (b.label ? ` · 🏷 ${b.label}` : "") + (isAab(b) ? " (AAB — can't sideload)" : "");
}

// Stay-awake hold text: "awake · 42 min left (until 14:05)" / "awake until Idle".
function fmtClock(t) { return new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }
function holdText(h, long) {
  if (!h) return "";
  if (h.pending_release) return long ? "Hold ended — it's released as soon as the device is seen again." : "release pending";
  if (!h.until) return long ? `Staying awake until Idle (since ${fmtClock(h.since)}).` : "awake";
  const left = h.until - Date.now() / 1000;
  if (left <= 0) return long ? "Hold ended — releasing…" : "ending…";
  const l =left >= 3600 ? `${Math.floor(left / 3600)} h ${Math.round(left % 3600 / 60)} min` : `${Math.max(1, Math.round(left / 60))} min`;
  return long ? `Staying awake · ${l} left (until ${fmtClock(h.until)}).` : `awake ${l}`;
}
const holdBadge = (d) => d.hold ? ` <span class="badge amber" title="${esc(holdText(d.hold, true))}">☀ ${esc(holdText(d.hold, false))}</span>` : "";

function liveText(lv) {
  if (!lv || !Object.keys(lv).length) return "";
  const bits = [];
  if (lv.screen) bits.push(`screen ${lv.screen}${lv.locked === true ? " · locked" : lv.locked === false && lv.screen === "on" ? " · unlocked" : ""}`);
  if (lv.battery != null) bits.push(`battery ${lv.battery}%${lv.charging ? " charging" : ""}${lv.power_source ? ` (${lv.power_source})` : ""}`);
  if (lv.screen_timeout_s) bits.push(`sleeps after ${lv.screen_timeout_s >= 60 ? Math.round(lv.screen_timeout_s / 60) + " min" : lv.screen_timeout_s + " s"}`);
  if (lv.stay_on_while_charging) bits.push("stay-awake-while-charging on");
  return bits.join(" · ");
}

const DP = { id: null, seq: 0, timer: null, live: null };
function closeDevicePanel() {
  $("devPanel").style.display = "none";
  DP.id = null; DP.seq++; clearInterval(DP.timer); DP.timer = null;
}
$("dpClose").onclick = closeDevicePanel;
$("devPanel").onclick = (e) => { if (e.target === $("devPanel")) closeDevicePanel(); };

// Header, live status and power controls from the latest device record.
function renderPanelHead(d) {
  const android = d.platform === "android";
  $("dpTitle").textContent = d.name;
  $("dpSub").textContent = `${d.kind_label || d.kind}${d.model && d.model !== d.name ? " · " + d.model : ""} · ${devState(d)}`;
  $("dpLive").textContent = d.online && android ? (liveText(DP.live) || "") : "";
  $("dpPower").style.display = android ? "block" : "none";
  $("dpIosNote").style.display = android ? "none" : "block";
  $("dpIosNote").innerHTML = android ? "" : `iOS can't be woken, unlocked or held awake from the Mac — there's no
    devicectl / adb equivalent, and a passcode can only be entered on the device. For a device that lives on a
    cable: no passcode (or one it never asks for), and Settings → Display &amp; Brightness → Auto-Lock → Never
    (Low Power Mode forces 30 s, so keep that off). Apps launched while it's locked fail to open.`;
  if (!android) return;
  const h = d.hold;
  $("dpWake").disabled = !d.online;
  $("dpStay").disabled = !d.online;
  $("dpIdle").disabled = !d.online && !h;
  $("dpStay").textContent = h && !h.pending_release ? "Change hold" : "Stay awake";
  $("dpHold").textContent = holdText(h, true);
  $("dpPowerNote").textContent = d.kind === "quest"
    ? "Quest: stay awake makes it act as worn (proximity override), so the display stays on and the app keeps running on the desk."
    : "Stay awake uses Android's “Stay awake while charging” — it only holds while the device has power. Idle (or the hold ending) turns that setting off.";
}

async function refreshPanel() {
  if (!DP.id) return;
  const my = DP.seq;
  try {
    const r = await (await fetch(`/api/devices/${encodeURIComponent(DP.id)}/power`)).json();
    if (my !== DP.seq || !r.device) return;
    DP.live = r.live;
    const i = DEVS.findIndex(x => x.id === r.device.id);
    if (i >= 0) DEVS[i] = r.device;
    renderPanelHead(r.device);
  } catch(e) {}
}

async function powerAction(action, extra) {
  const id = DP.id; if (!id) return;
  const btns = ["dpWake", "dpStay", "dpIdle"].map($);
  btns.forEach(b => b.disabled = true); $("dpPowerErr").textContent = "";
  try {
    const r = await api("POST", `/api/devices/${encodeURIComponent(id)}/power`, { action, ...extra });
    if (DP.id !== id) return;
    DP.live = r.live;
    const i = DEVS.findIndex(x => x.id === r.device.id);
    if (i >= 0) DEVS[i] = r.device;
    renderPanelHead(r.device); renderDevices();
  } catch(e) {
    $("dpPowerErr").textContent = `${action.replace("_", " ")} failed: ${e.message}`;
    const d = devById(id); if (d) renderPanelHead(d);
  }
}
$("dpWake").onclick = () => powerAction("wake");
$("dpStay").onclick = () => powerAction("stay_awake", { minutes: parseInt($("dpMins").value) || 0 });
$("dpIdle").onclick = () => powerAction("idle");

function openDevicePanel(id) {
  const d = devById(id); if (!d) return;
  closeDevicePanel();
  DP.id = id; DP.live = null;
  $("dpPowerErr").textContent = "";
  renderPanelHead(d);
  setupInstall(d);
  $("devPanel").style.display = "flex";
  if (d.platform === "android") {
    refreshPanel();
    DP.timer = setInterval(refreshPanel, 10000);   // live screen state + hold countdown
  }
}

function setupInstall(d) {
  const why = devInstallBlocker(d);
  $("diBlocked").textContent = why;
  $("diForm").style.display = why ? "none" : "block";
  $("diErr").textContent = ""; $("diErr").style.color = "#fca5a5";
  if (why) return;
  const projs = devInstallProjects(d);
  const withLaunch = d.platform === "android";
  const lastKey = "ubs_devinstall_" + d.id;
  let last = ""; try { last = localStorage.getItem(lastKey) || ""; } catch(e) {}
  let proj = projs.find(p => p.id === last) || projs.find(p => defaultIds(p).includes(d.id)) || projs[0];
  let builds = [], entry = null, entryDefault = "";
  const panelSeq = DP.seq;
  let seq = 0;   // drops a stale build list if the project changes mid-fetch

  $("diLaunchWrap").style.display = withLaunch ? "block" : "none";
  $("diProject").innerHTML = projs.map(p =>
    `<option value="${esc(p.id)}" ${p.id === proj.id ? "selected" : ""}>${esc(p.name)}</option>`).join("");

  const picked = () => builds.find(b => b.id === $("diBuild").value);
  const update = () => {
    const b = picked();
    $("diGo").disabled = !b || isAab(b);
    $("diBuildInfo").textContent = !b ? "" : isAab(b)
      ? "This build is an AAB (Play Store bundle) — adb can't install it. Pick an APK build."
      : (b.deploy && (b.device_names || []).length ? `originally deployed to ${b.device_names.join(", ")}` : "");
  };
  const drawLaunch = () => {
    if (!withLaunch) return;
    // Switching project resets the launch to that project's default for this
    // device — unless it was changed by hand, in which case it's kept.
    const fresh = defaultLaunchEntry(proj, d.id);
    if (!entry || JSON.stringify(entry) === entryDefault) entry = fresh;
    entryDefault = JSON.stringify(fresh);
    $("diLaunch").innerHTML = "";
    const lr = launchRow(entry);
    lr.style.padding = "0"; lr.style.borderBottom = "none";   // no picker-row indent here
    $("diLaunch").appendChild(lr);
  };
  const loadBuilds = async () => {
    const my = ++seq;
    $("diBuild").innerHTML = "<option>Loading…</option>"; $("diBuild").disabled = true;
    $("diGo").disabled = true; $("diBuildInfo").textContent = "";
    let list = [];
    try {
      const r = await (await fetch(`/api/builds?project_id=${encodeURIComponent(proj.id)}&state=success&limit=200`)).json();
      list = (r.builds || []).filter(isInstallable);
    } catch(e) { $("diErr").textContent = "Couldn't load builds: " + e.message; }
    if (my !== seq || panelSeq !== DP.seq) return;
    builds = list;
    const first = builds.find(b => !isAab(b)) || builds[0];
    $("diBuild").innerHTML = builds.length
      ? builds.map(b => `<option value="${esc(b.id)}" ${b === first ? "selected" : ""} ${isAab(b) ? "disabled" : ""}>${esc(buildOptionText(b))}</option>`).join("")
      : "<option value=''>No successful builds with an artifact — build this project first</option>";
    $("diBuild").disabled = !builds.length;
    update();
  };

  $("diProject").onchange = () => {
    proj = projs.find(p => p.id === $("diProject").value) || projs[0];
    $("diErr").textContent = "";
    drawLaunch(); loadBuilds();
  };
  $("diBuild").onchange = update;
  $("diGo").onclick = async () => {
    const b = picked(); if (!b) return;
    const body = { devices: [d.id] };
    if (withLaunch) body.launches = [launchPayload(d.id, entry)];
    $("diGo").disabled = true; $("diGo").textContent = "Installing…";
    $("diErr").textContent = ""; $("diErr").style.color = "#fca5a5";
    try {
      await api("POST", `/build/${proj.id}/install/${b.id}`, body);
      try { localStorage.setItem(lastKey, proj.id); } catch(e) {}
      $("diErr").style.color = "#86efac";
      $("diErr").textContent = `✓ Install queued — ${proj.name} ${b.version_label || ""} → ${d.name}. Progress is in the build list.`;
      refreshStatus();
    } catch(e) { $("diErr").textContent = "Install failed: " + e.message; }
    finally { $("diGo").textContent = "Install"; update(); }
  };

  drawLaunch();
  loadBuilds();
}

// Chips on each project card: its default targets with live status.
function chipsHtml(p) {
  const ids = defaultIds(p);
  const kinds = allowedKinds(p).map(k => KIND_LABEL[k] || k).join(" / ");
  if (!ids.length) return `<span class="meta">Targets ${esc(kinds)} · no default — Build won't install; use “Build to…”</span>`;
  return `<span class="meta">Deploys to:</span> ` + ids.map(id => {
    const d = devById(id);
    return d ? `<span class="chip"><span class="${dotCls(d)}"></span>${esc(d.name)}</span>`
             : `<span class="chip"><span class="dot"></span>${esc(id)}</span>`;
  }).join("");
}
function renderAllChips() {
  document.querySelectorAll("[data-chips]").forEach(el => {
    const p = PROJS.find(x => x.id === el.dataset.chips); if (p) el.innerHTML = chipsHtml(p);
  });
}

// ---- project list -------------------------------------------------------- //
async function loadProjects() {
  let projs = [];
  try { projs = await (await fetch("/api/projects")).json(); } catch(e){}
  PROJS = projs;
  const wrap = $("projects"); wrap.innerHTML = "";
  if (!projs.length) { wrap.innerHTML = '<div class="card meta">No projects yet. Onboard one below.</div>'; return; }
  for (const p of projs) wrap.appendChild(p.onboard_state ? onboardingCard(p) : projectCard(p));
  renderDevices();   // refresh the "default for" lines
  fillProjectFilter();
  scheduleOnboardPoll();
}

// ---- onboarding in progress ---------------------------------------------- //
// Clones run on the server in the background and the project is registered
// before the download starts, so this card is all the page needs: reloading
// just shows it again with the current progress.
function onboardingCard(p) {
  const el = document.createElement("div"); el.className = "card";
  const failed = p.onboard_state === "failed";
  el.innerHTML = `
    <div class="proj-head">
      <div class="proj-name">${esc(p.name)}</div>
      <div><span class="badge">${PLATFORM_LABEL[p.platform||"ios"] || esc(p.platform)}</span>
        <span class="badge ${failed ? "warn" : ""}" data-onb-state>${failed ? "onboarding failed" : "cloning…"}</span></div>
    </div>
    <div class="meta">${esc(p.repo_url)} · ${esc(p.branch)}</div>
    <div class="meta">${esc(p.local_path)}</div>
    <div class="meta" data-onb-msg style="${failed ? "color:#fca5a5;white-space:pre-wrap" : ""}">${
      failed ? esc(p.onboard_error || "failed") : esc(onbProgressText(p))}</div>
    <small class="hint">${failed
      ? "Retry picks up from what's already downloaded."
      : "Safe to close or reload this page — the download continues on the server and resumes if it restarts."}</small>
    <div class="btn-row">
      ${failed ? `<button data-act="retry">Retry</button>` : ""}
      <button class="sec" data-act="log">Clone log</button>
      <button class="danger" data-act="cancel">${failed ? "Remove" : "Cancel"}</button>
    </div>
    <pre class="onbLog" style="display:none;max-height:240px;overflow:auto;font-size:11px;white-space:pre-wrap"></pre>`;
  el.dataset.onb = p.id;
  const retry = el.querySelector('[data-act="retry"]');
  if (retry) retry.onclick = async () => {
    try { await api("POST", `/api/projects/${p.id}/retry-onboard`); await loadProjects(); }
    catch(e){ alert("Retry failed: " + e.message); }
  };
  el.querySelector('[data-act="log"]').onclick = async () => {
    const pre = el.querySelector(".onbLog");
    if (pre.style.display === "block") { pre.style.display = "none"; return; }
    pre.style.display = "block"; pre.textContent = "loading…";
    try { pre.textContent = await (await fetch(`/api/projects/${p.id}/onboard-log`)).text() || "(empty)"; pre.scrollTop = pre.scrollHeight; }
    catch(e){ pre.textContent = e.message; }
  };
  el.querySelector('[data-act="cancel"]').onclick = async () => {
    if (!confirm(`Stop onboarding ${p.name} and remove it from the service?`)) return;
    const del = confirm("Also delete the downloaded files?\n\nOK = delete them\nCancel = keep them (onboarding again with the same name and URL reuses them)");
    try { await api("DELETE", `/api/projects/${p.id}?delete_files=${del}`); await loadProjects(); }
    catch(e){ alert("Remove failed: " + e.message); }
  };
  return el;
}
function onbProgressText(p) {
  const since = p.onboard_started_at ? ` · started ${ago(p.onboard_started_at)}` : "";
  return (p.onboard_progress || "starting…") + since;
}
let onbTimer = null;
function scheduleOnboardPoll() {
  clearTimeout(onbTimer);
  if (!PROJS.some(p => p.onboard_state === "cloning")) return;
  onbTimer = setTimeout(async () => {
    let projs;
    try { projs = await (await fetch("/api/projects")).json(); } catch(e) { scheduleOnboardPoll(); return; }
    const changed = projs.length !== PROJS.length || projs.some(p => {
      const old = PROJS.find(o => o.id === p.id);
      return !old || old.onboard_state !== p.onboard_state;
    });
    if (changed) { await loadProjects(); return; }   // finished / failed: redraw cards
    PROJS = projs;
    for (const p of projs) {
      if (p.onboard_state !== "cloning") continue;
      const msg = document.querySelector(`[data-onb="${p.id}"] [data-onb-msg]`);
      if (msg) msg.textContent = onbProgressText(p);
    }
    scheduleOnboardPoll();
  }, 3000);
}

const isAndroid = p => (p.platform || "ios") === "android";
const PLATFORM_LABEL = { ios: "iOS", android: "Android / Quest" };

function projectCard(p) {
  const el = document.createElement("div"); el.className = "card";
  const needs = [];
  // Android needs no Apple bits; signing falls back to the debug keystore.
  if (!isAndroid(p)) {
    if (!p.development_team) needs.push("Team ID");
    if (!p.bundle_id) needs.push("Bundle ID");
  }
  const platBadge = `<span class="badge">${PLATFORM_LABEL[p.platform||"ios"] || esc(p.platform)}</span>`;
  const versionBadge = p.unity_version
    ? `<span class="badge ok">${p.unity_version}</span>` : `<span class="badge warn">no version</span>`;
  const scriptBadge = p.build_script_installed
    ? `<span class="badge ok">build script ✓</span>` : `<span class="badge warn">no build script</span>`;
  el.innerHTML = `
    <div class="proj-head">
      <button class="sec collapser proj-toggle" data-act="toggle" aria-expanded="false" title="Show / hide details">
        <span class="caret">▸</span> <span class="proj-name">${esc(p.name)}</span></button>
      <button data-act="build" class="build-btn" ${needs.length?"disabled":""}>Build${needs.length?" (configure first)":""}</button>
    </div>
    <div class="sum-badges">${platBadge} <span data-sumbadges="${p.id}">${summaryBadges(p)}</span></div>
    <div class="proj-body" style="display:none">
    <div style="margin-top:8px">${versionBadge} ${scriptBadge}</div>
    <div class="meta">${esc(p.repo_url)} · ${esc(p.branch)}${
      isAndroid(p) ? " · " + (p.android_build_aab ? "AAB" : "APK")
                   + (p.keystore_path ? " · release-signed" : " · debug-signed") : ""}</div>
    <div class="meta">${esc(p.local_path)}</div>
    ${needs.length ? `<div class="meta" style="color:#fbbf24">Needs: ${needs.join(", ")} — tap Edit</div>` : ""}
    <div data-chips="${p.id}" style="margin-top:6px">${chipsHtml(p)}</div>
    <div class="st" data-status="${p.id}">${statusHtml(p)}</div>
    <div class="btn-row">
      <button class="sec" data-act="buildto" ${needs.length?"disabled":""} title="Build and install to devices you pick">Build to…</button>
      <button class="sec" data-act="edit">Edit</button>
    </div>
    <div class="btn-row">
      <button class="sec" data-act="devlogs">Device logs (relaunch)</button>
      <button class="sec" data-act="lastlogs">Last run logs</button>
      <button class="sec" data-act="logzip" title="Download all log sources as a zip">⤓ Logs zip</button>
    </div>
    <div class="editArea" style="display:none"></div>
    </div>`;
  const body = el.querySelector(".proj-body"), tog = el.querySelector('[data-act="toggle"]');
  const setOpen = open => {
    body.style.display = open ? "block" : "none";
    tog.setAttribute("aria-expanded", open ? "true" : "false");
    try { localStorage.setItem("ubs_open_" + p.id, open ? "1" : "0"); } catch(e) {}
  };
  tog.onclick = () => setOpen(body.style.display === "none");
  setOpen((() => { try { return localStorage.getItem("ubs_open_" + p.id) === "1"; } catch(e) { return false; } })());
  el.querySelector('[data-act="build"]').onclick = (ev) => { ev.stopPropagation(); startBuild(p); };
  el.querySelector('[data-act="buildto"]').onclick = async () => {
    const pick = await pickDevices(p, { title: "Build and install to…", go: "Build & install", launch: true });
    const ids = pick && (Array.isArray(pick) ? pick : pick.ids);
    if (ids && ids.length) startBuild(p, ids, Array.isArray(pick) ? null : pick);
  };
  el.querySelector('[data-act="edit"]').onclick = () => toggleEdit(el, p);
  wireStatus(el, p);
  // Logs read from ONE device: auto-picked when only one is online.
  const logDev = async () => {
    const ids = await pickDevices(p, { title: "Logs from which device?", go: "Show logs", multi: false });
    return ids && ids.length ? ids[0] : null;
  };
  el.querySelector('[data-act="devlogs"]').onclick = async () => { const d = await logDev(); if (d) streamDeviceLogs(p, d); };
  el.querySelector('[data-act="lastlogs"]').onclick = async () => { const d = await logDev(); if (d) streamLastRunLogs(p, d); };
  el.querySelector('[data-act="logzip"]').onclick = async () => {
    const d = await logDev(); if (d) location.href = `/device-logs-zip/${p.id}?device=${encodeURIComponent(d)}`;
  };
  return el;
}

function toggleEdit(el, p) {
  const area = el.querySelector(".editArea");
  if (area.style.display === "block") { area.style.display = "none"; return; }
  area.style.display = "block";
  const plat = p.platform || "ios";
  area.innerHTML = `
    <label>Platform <small class="hint">(one project per platform — add a second project on the same repo for the other)</small></label>
    <select data-f="platform">
      <option value="ios" ${plat==="ios"?"selected":""}>iOS</option>
      <option value="android" ${plat==="android"?"selected":""}>Android / Quest</option>
    </select>
    <div data-only="ios">
      <label>Apple Team ID</label><input type="text" data-f="development_team" value="${esc(p.development_team)}">
    </div>
    <label><span data-only="ios">Bundle ID</span><span data-only="android">Package name <small class="hint">(applicationId, e.g. com.terro.game — used to launch &amp; read logs)</small></span></label>
    <input type="text" data-f="bundle_id" value="${esc(p.bundle_id)}">
    <label>Device kinds <small class="hint">(what this project may install onto — e.g. only Quest, so it never lands on a phone)</small></label>
    <div class="kinds" data-kinds></div>
    <label>Default deploy targets <small class="hint">(Build and git-push deploys install to each one that's online; none = build only)</small></label>
    <div data-targets></div>
    <div data-only="android">
      <div class="toggle"><input type="checkbox" data-f="android_build_aab" ${p.android_build_aab?"checked":""}><label>Build AAB (Play Store) instead of APK — AABs can't be adb-installed</label></div>
      <div class="row">
        <div><label>Keystore path <small class="hint">(on the Mac; blank = debug key)</small></label>
          <input type="text" data-f="keystore_path" value="${esc(p.keystore_path)}" placeholder="~/keys/game.keystore"></div>
        <div><label>Key alias</label><input type="text" data-f="keystore_alias" value="${esc(p.keystore_alias)}"></div>
      </div>
      <small class="hint">Passwords are NOT stored here — put them in config.json under "android_keystores".</small>
      <div class="toggle"><input type="checkbox" data-f="bump_version_from_devices" ${p.bump_version_from_devices!==false?"checked":""}><label>Bump the build number past the versionCode already on the target devices (checked before building)</label></div>
      <div class="toggle"><input type="checkbox" data-f="uninstall_on_conflict" ${p.uninstall_on_conflict?"checked":""}><label>Uninstall &amp; reinstall if the device's copy still blocks the install (newer version / different key) — <b>wipes the app's data on the device</b></label></div>
      <label style="margin-top:14px">Default launch profile <small class="hint">(how each target starts the app — args, keep awake — after Build / git-push deploys; preselected in Install / Build to… — manage profiles under “Launch profiles”)</small></label>
      <select data-lp-default></select>
      <label>Per-target override <small class="hint">(a default target can launch something else)</small></label>
      <div data-lp-targets></div>
    </div>
    <label>Branch <small class="hint">(pushed platform deltas must live on this branch)</small></label>
    <div class="row">
      <select data-f="branch" id="branchSel-${p.id}"><option value="${esc(p.branch)}">${esc(p.branch)}</option></select>
      <button class="sec" data-s="loadbr" style="flex:0 0 auto">↻ branches</button>
    </div>
    <div class="toggle"><input type="checkbox" data-f="webhook_deploys" ${p.webhook_deploys?"checked":""}><label>Deploy to the default targets on git push</label></div>
    <div class="toggle"><input type="checkbox" data-f="reclaim_disk" ${p.reclaim_disk?"checked":""}><label>Uninstall other Unity versions to save space</label></div>
    <div class="toggle"><input type="checkbox" data-f="clean_ignored" ${p.clean_ignored?"checked":""}><label>git clean -fdx (nukes Library/, slower builds)</label></div>

    <label style="margin-top:14px">Content / CCD <small class="hint">(per-project; auth is shared on the host)</small></label>
    <div class="row">
      <div><label>CCD project id</label><input type="text" data-f="ccd_project_id" value="${esc(p.ccd_project_id)}"></div>
      <div><label>Environment</label><input type="text" data-f="ccd_environment" value="${esc(p.ccd_environment)}" placeholder="production"></div>
    </div>
    <div class="row">
      <div><label>CCD bucket</label><input type="text" data-f="ccd_bucket" value="${esc(p.ccd_bucket)}"></div>
      <div><label>Addressables profile</label><input type="text" data-f="addressables_profile" value="${esc(p.addressables_profile)}" placeholder="Development"></div>
    </div>
    <label>Remote build path <small class="hint">(where Addressables writes bundles, e.g. ServerData/iOS or ServerData/Android)</small></label>
    <input type="text" data-f="remote_build_path" value="${esc(p.remote_build_path)}" placeholder="${plat==="android"?"ServerData/Android":"ServerData/iOS"}">
    <label>Scripting defines <small class="hint">(semicolon-separated, e.g. TK_IOS_DEV / TK_ANDROID_DEV / TK_QUEST_DEV — needed for CCD auth)</small></label>
    <input type="text" data-f="scripting_defines" value="${esc(p.scripting_defines)}" placeholder="${plat==="android"?"TK_ANDROID_DEV":"TK_IOS_DEV"}">
    <label>Auto-merge from <small class="hint">(merge this branch into the build branch first; e.g. main → ios / android. Conflict aborts.)</small></label>
    <input type="text" data-f="merge_from" value="${esc(p.merge_from)}" placeholder="main">
    <div class="toggle" data-only="ios"><input type="checkbox" data-f="auto_distribute" ${p.auto_distribute?"checked":""}><label>Auto-upload successful webhook builds to TestFlight</label></div>

    <label>Pre-build steps <small class="hint">(run in order before the build; first failure aborts)</small></label>
    <div id="steps-${p.id}"></div>
    <button class="sec" data-s="addstep" style="margin-top:6px">+ Add step</button>

    <div class="btn-row" style="margin-top:12px">
      <button data-s="save">Save</button>
      <button class="sec" data-s="verify">Re-verify</button>
      <button class="danger" data-s="del">Remove</button>
    </div>`;

  // ---- platform-specific sections: show only the selected platform's fields.
  // Hidden fields still save (they keep their values), so switching back and
  // forth never loses e.g. the Team ID.
  const platSel = area.querySelector('[data-f="platform"]');
  const applyPlat = () => area.querySelectorAll("[data-only]").forEach(n => {
    n.style.display = n.dataset.only === platSel.value ? "" : "none";
  });
  // ---- device targeting: kinds for the selected platform, then the known
  // devices of those kinds as default-target checkboxes.
  let kinds = new Set((p.target_kinds || []).length ? p.target_kinds : (PLATFORM_KINDS[plat] || []));
  const targets = new Set(defaultIds(p).filter(id => devById(id)));
  const legacy = defaultIds(p).find(id => !devById(id));   // device_udid not seen by a scan yet
  const renderTargeting = () => {
    const pl = platSel.value, every = PLATFORM_KINDS[pl] || [];
    if (![...kinds].some(k => every.includes(k))) kinds = new Set(every);
    const kw = area.querySelector("[data-kinds]"); kw.innerHTML = "";
    for (const k of every) {
      const l = document.createElement("label");
      l.innerHTML = `<input type="checkbox" ${kinds.has(k) ? "checked" : ""}> ${esc(KIND_LABEL[k] || k)}`;
      l.querySelector("input").onchange = (e) => {
        e.target.checked ? kinds.add(k) : kinds.delete(k);
        if (![...kinds].some(x => every.includes(x))) { kinds.add(k); e.target.checked = true; }  // keep ≥1
        renderTargeting();
      };
      kw.appendChild(l);
    }
    const tw = area.querySelector("[data-targets]"); tw.innerHTML = "";
    const devs = DEVS.filter(d => d.platform === pl && kinds.has(d.kind));
    for (const id of [...targets]) if (!devs.some(d => d.id === id)) targets.delete(id);
    if (!devs.length) tw.innerHTML = '<div class="meta">No matching devices known yet — connect one and ↻ Scan.</div>';
    for (const d of devs) {
      const l = document.createElement("label"); l.className = "pick";
      l.innerHTML = `<input type="checkbox" ${targets.has(d.id) ? "checked" : ""}>
        <span class="${dotCls(d)}"></span><div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label)}</span>
        <div class="meta">${esc(devState(d))}</div></div>`;
      l.querySelector("input").onchange = (e) => { e.target.checked ? targets.add(d.id) : targets.delete(d.id); };
      tw.appendChild(l);
    }
    if (legacy && pl === plat) {
      const m = document.createElement("div"); m.className = "meta"; m.style.color = "#fbbf24";
      m.textContent = `Legacy target “${legacy}” hasn't shown up in a scan yet; it's kept until it does.`;
      tw.appendChild(m);
    }
  };
  platSel.onchange = () => { applyPlat(); renderTargeting(); }; applyPlat(); renderTargeting();
  area._getTargeting = () => {
    if (!DEVS_LOADED) return {};   // inventory not loaded yet: don't touch targets
    const every = PLATFORM_KINDS[platSel.value] || [];
    const tk = every.filter(k => kinds.has(k));
    return {
      target_kinds: tk.length === every.length ? [] : tk,   // all kinds = [] (follows the platform)
      deploy_devices: [...targets],
      // The picker replaces the legacy single field once its device is known.
      ...(legacy ? {} : { device_udid: "" }),
    };
  };

  // ---- pre-build steps editor ----
  const stepsWrap = area.querySelector(`#steps-${p.id}`);
  let steps = JSON.parse(JSON.stringify(p.pre_build_steps || []));
  function renderSteps() {
    stepsWrap.innerHTML = "";
    if (!steps.length) { stepsWrap.innerHTML = '<div class="meta">No pre-build steps.</div>'; }
    steps.forEach((s, idx) => {
      const row = document.createElement("div");
      row.className = "card"; row.style.padding = "8px"; row.style.margin = "6px 0";
      row.innerHTML = `
        <div class="row">
          <input type="text" placeholder="name" value="${esc(s.name)}" data-k="name" style="flex:2">
          <select data-k="type" style="flex:0 0 130px">
            <option value="executeMethod" ${s.type==="executeMethod"?"selected":""}>executeMethod</option>
            <option value="shell" ${s.type==="shell"?"selected":""}>shell</option>
          </select>
        </div>
        <input type="text" placeholder="${s.type==='shell'?'shell command':'Namespace.Class.Method'}" value="${esc(s.value)}" data-k="value" style="margin-top:4px">
        <div class="logbar">
          <label style="margin:0"><input type="checkbox" data-k="enabled" ${s.enabled?"checked":""}> enabled</label>
          <span>
            <button class="sec" data-m="up" ${idx===0?"disabled":""}>↑</button>
            <button class="sec" data-m="down" ${idx===steps.length-1?"disabled":""}>↓</button>
            <button class="danger" data-m="rm">✕</button>
          </span>
        </div>`;
      row.querySelectorAll("[data-k]").forEach(inp => {
        inp.onchange = () => {
          s[inp.dataset.k] = inp.type === "checkbox" ? inp.checked : inp.value;
          if (inp.dataset.k === "type") renderSteps();
        };
      });
      row.querySelector('[data-m="up"]').onclick = () => { [steps[idx-1],steps[idx]]=[steps[idx],steps[idx-1]]; renderSteps(); };
      row.querySelector('[data-m="down"]').onclick = () => { [steps[idx+1],steps[idx]]=[steps[idx],steps[idx+1]]; renderSteps(); };
      row.querySelector('[data-m="rm"]').onclick = () => { steps.splice(idx,1); renderSteps(); };
      stepsWrap.appendChild(row);
    });
  }
  renderSteps();
  area.querySelector('[data-s="addstep"]').onclick = () => {
    steps.push({name:"", type:"executeMethod", value:"", enabled:true}); renderSteps();
  };
  area._getSteps = () => steps;  // save handler reads this

  // ---- launch defaults (Android). Not data-f fields: read via _getLaunch.
  let lpDefault = lpByName(p.default_launch_profile) ? p.default_launch_profile : "";
  const lpOver = { ...(p.default_launches || {}) };      // target id -> profile ("" = no args)
  const LP_INHERIT = "__ubs_inherit__";
  const lpSel = area.querySelector("[data-lp-default]");
  lpSel.innerHTML = lpOptions(lpDefault, [["", "— none (plain launch) —"]]);
  lpSel.onchange = () => { lpDefault = lpSel.value; renderLpTargets(); };
  const curTargets = () => (area._getTargeting ? area._getTargeting().deploy_devices : null) || defaultIds(p);
  const renderLpTargets = () => {
    const w = area.querySelector("[data-lp-targets]"); w.innerHTML = "";
    const ids = curTargets();
    if (!ids.length) { w.innerHTML = '<div class="meta">No default targets.</div>'; return; }
    for (const id of ids) {
      const d = devById(id);
      const row = document.createElement("div"); row.className = "row"; row.style.alignItems = "center"; row.style.marginTop = "4px";
      const cur = id in lpOver ? lpOver[id] : LP_INHERIT;
      row.innerHTML = `<div class="meta" style="flex:1">${esc(d ? d.name : id)}</div>
        <select style="flex:2">${lpOptions(cur, [[LP_INHERIT, `same as default${lpDefault ? " (" + lpDefault + ")" : ""}`],
                                                ["", "no arguments"]])}</select>`;
      const sel = row.querySelector("select");
      sel.onchange = () => { if (sel.value === LP_INHERIT) delete lpOver[id]; else lpOver[id] = sel.value; };
      w.appendChild(row);
    }
  };
  // Re-render when default targets are ticked / unticked.
  area.querySelector("[data-targets]").addEventListener("change", () => setTimeout(renderLpTargets, 0));
  setTimeout(renderLpTargets, 0);   // after the targeting UI has wired _getTargeting
  area._getLaunch = () => {
    const ids = new Set(curTargets());
    return {
      default_launch_profile: lpDefault,
      // Keep overrides for current default targets only.
      default_launches: Object.fromEntries(Object.entries(lpOver).filter(([id]) => ids.has(id))),
    };
  };

  // ---- branch loader ----
  area.querySelector('[data-s="loadbr"]').onclick = async () => {
    const sel = area.querySelector(`#branchSel-${p.id}`);
    sel.innerHTML = '<option>loading…</option>';
    try {
      const r = await api("GET", `/api/projects/${p.id}/branches`);
      const cur = p.branch;
      const names = r.branches && r.branches.length ? r.branches : [cur];
      sel.innerHTML = "";
      names.forEach(n => { const o=document.createElement("option"); o.value=n; o.textContent=n; if(n===cur)o.selected=true; sel.appendChild(o); });
      if (!names.includes(cur)) { const o=document.createElement("option"); o.value=cur; o.textContent=cur+" (current)"; o.selected=true; sel.insertBefore(o, sel.firstChild); }
      if (r.error) { const o=document.createElement("option"); o.disabled=true; o.textContent="(ls-remote: "+r.error+")"; sel.appendChild(o); }
    } catch(e){ sel.innerHTML = `<option value="${esc(p.branch)}">${esc(p.branch)}</option>`; alert("Branch list failed: " + e.message); }
  };
  area.querySelector('[data-s="save"]').onclick = async () => {
    const fields = {};
    area.querySelectorAll("[data-f]").forEach(i => {
      fields[i.dataset.f] = i.type === "checkbox" ? i.checked : i.value;
    });
    fields.pre_build_steps = area._getSteps();  // from the steps editor
    Object.assign(fields, area._getTargeting());
    Object.assign(fields, area._getLaunch());
    try { await api("PATCH", `/api/projects/${p.id}`, fields); await loadProjects(); }
    catch(e){ alert("Save failed: " + e.message); }
  };
  area.querySelector('[data-s="verify"]').onclick = async () => {
    try { await api("POST", `/api/projects/${p.id}/verify`); await loadProjects(); }
    catch(e){ alert("Verify failed: " + e.message); }
  };
  area.querySelector('[data-s="del"]').onclick = async () => {
    if (!confirm("Remove this project from the service? (clone files are kept)")) return;
    try { await api("DELETE", `/api/projects/${p.id}`); await loadProjects(); }
    catch(e){ alert("Remove failed: " + e.message); }
  };
}

// ---- onboarding ---------------------------------------------------------- //
$("toggleAdd").onclick = () => {
  const p = $("addPanel");
  p.style.display = p.style.display === "none" ? "block" : "none";
};
$("tabClone").onclick = () => switchTab(true);
$("tabBrowse").onclick = () => { switchTab(false); browse(""); };
function switchTab(clone) {
  $("tabClone").classList.toggle("active", clone);
  $("tabBrowse").classList.toggle("active", !clone);
  $("clonePane").style.display = clone ? "block" : "none";
  $("browsePane").style.display = clone ? "none" : "block";
}

$("cloneGo").onclick = async () => {
  const body = { name:$("cloneName").value, repo_url:$("cloneUrl").value, branch:$("cloneBranch").value || "main", platform:$("clonePlatform").value };
  if (!body.name || !body.repo_url) { alert("Name and repo URL required"); return; }
  $("cloneGo").disabled = true; $("cloneGo").textContent = "Starting clone…";
  // Returns within a few seconds: bad URLs / auth / branches fail here, a real
  // download continues in the background and shows up as a "cloning…" card.
  try {
    await api("POST","/api/projects/clone", body);
    $("addPanel").style.display="none";
    $("cloneName").value = ""; $("cloneUrl").value = "";
    await loadProjects();
  }
  catch(e){ alert("Onboard failed: " + e.message); }
  finally { $("cloneGo").disabled=false; $("cloneGo").textContent="Clone & onboard"; }
};

let browseSelected = null;
async function browse(path) {
  let data;
  try { data = await api("GET", `/api/browse?path=${encodeURIComponent(path)}`); }
  catch(e){ $("browseList").innerHTML = `<div class="browse-item">${e.message}</div>`; return; }
  $("browsePath").textContent = data.path;
  const list = $("browseList"); list.innerHTML = "";
  if (data.parent !== null) {
    const up = document.createElement("div"); up.className="browse-item";
    up.innerHTML = "<span>⬆ ..</span>"; up.onclick = () => browse(data.parent);
    list.appendChild(up);
  }
  for (const e of data.entries) {
    const item = document.createElement("div"); item.className="browse-item";
    item.innerHTML = `<span>${e.is_unity_project?"● ":"📁 "}${esc(e.name)}</span>`;
    const pick = document.createElement("button"); pick.className="sec"; pick.textContent="Select";
    pick.onclick = (ev) => { ev.stopPropagation(); browseSelected = e.path;
      $("browseName").value = $("browseName").value || e.name;
      $("browseGo").disabled = false; $("browsePath").textContent = "Selected: " + e.path; };
    const open = document.createElement("span"); open.textContent = e.is_unity_project ? "" : "›";
    item.appendChild(pick);
    item.onclick = () => browse(e.path);
    list.appendChild(item);
  }
}
$("browseGo").onclick = async () => {
  if (!browseSelected) return;
  const body = { name: $("browseName").value, local_path: browseSelected, platform: $("browsePlatform").value };
  if (!body.name) { alert("Project name required"); return; }
  try { await api("POST","/api/projects/adopt", body); $("addPanel").style.display="none"; await loadProjects(); }
  catch(e){ alert("Onboard failed: " + e.message); }
};

// ---- build + logs -------------------------------------------------------- //
let es = null;
let currentBuildId = null;   // the build currently shown/streaming, for Stop
function setState(s){ const el=$("state"); el.textContent=s; el.className=s.split(" ")[0]; }
function showStop(on){ $("stopBuild").style.display = on ? "inline-block" : "none"; }
async function startBuild(p, deviceIds, launch) {
  $("buildCard").style.display="block";
  $("buildTitle").textContent = "Building: " + p.name;
  $("log").textContent=""; setState("submitting");
  $("buildCard").scrollIntoView({behavior:"smooth"});
  try {
    const body = deviceIds ? { devices: deviceIds } : undefined;
    if (body && launch) body.launches = launch.launches;
    const b = await api("POST", `/build/${p.id}`, body);
    setState(b.state); stream(b.id);
  } catch(e){ setState("failed: " + e.message); }
}
// Live view keeps only the most recent lines so the DOM text node never grows
// unbounded (a huge node renders as blank gaps when you scroll a backgrounded
// tab). The COMPLETE log is always on disk; "View full log" loads it verbatim.
const LIVE_MAX_LINES = 1200;
let liveLines = [];     // ring of recent lines for the current stream
let pending = [];       // lines arrived since the last paint
let flushScheduled = false;
let truncatedCount = 0; // how many older lines we dropped from the live view

function scheduleFlush() {
  if (flushScheduled) return;
  flushScheduled = true;
  // requestAnimationFrame coalesces bursts; a backgrounded tab fires it on
  // return, so we catch up in one paint instead of thousands of appends.
  requestAnimationFrame(flushLog);
}
function flushLog() {
  flushScheduled = false;
  if (!pending.length) return;
  const log = $("log");
  const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  liveLines.push(...pending); pending = [];
  if (liveLines.length > LIVE_MAX_LINES) {
    truncatedCount += liveLines.length - LIVE_MAX_LINES;
    liveLines = liveLines.slice(-LIVE_MAX_LINES);
  }
  const header = truncatedCount
    ? `… ${truncatedCount} earlier lines not shown — tap “View full log” below …\n\n` : "";
  log.textContent = header + liveLines.join("\n") + "\n";
  $("fulllogwrap").style.display = truncatedCount ? "block" : "none";
  if (userFollowing && nearBottom) log.scrollTop = log.scrollHeight;
}

function stream(id) {
  if (es) es.close();
  currentBuildId = id; showStop(true);
  liveLines = []; pending = []; truncatedCount = 0;
  $("log").textContent = ""; $("fulllogwrap").style.display = "none";
  $("timing").style.display = "none"; timingFor = id;
  es = new EventSource(`/logs/${id}`);
  setState("running");
  es.onmessage = e => { pending.push(e.data); scheduleFlush(); };
  es.addEventListener("done", e => {
    flushLog(); setState(e.data); es.close(); showStop(false); stopProgress(); refreshStatus();
    loadTiming(id);
    setTimeout(() => loadProjectStatus(false), 1500);   // card: new last build + freshness
  });
  es.onerror = () => {};
}

// Stream the device console into the log viewer (for runtime/addressables errors).
function streamDeviceLogs(p, dev) {
  if (es) es.close();
  currentBuildId = null; showStop(false); stopProgress();
  liveLines = []; pending = []; truncatedCount = 0;
  $("fulllogwrap").style.display = "none"; $("timing").style.display = "none"; timingFor = null;
  $("buildCard").style.display = "block";
  $("buildTitle").textContent = "Device logs: " + p.name + (dev && devById(dev) ? " · " + devById(dev).name : "");
  $("log").textContent = "Launching the app on the phone with console attached… (unlock the phone)\n";
  setState("running");
  $("buildCard").scrollIntoView({behavior:"smooth"});
  es = new EventSource(`/device-logs/${p.id}?device=${encodeURIComponent(dev || "")}`);
  es.onmessage = e => { pending.push(e.data); scheduleFlush(); };
  es.addEventListener("done", e => { flushLog(); setState("idle"); es.close(); });
  es.onerror = () => {};
}

// Pull the LAST run's logs off the device WITHOUT relaunching the app, so a
// crash or failure from a previous run is recoverable. Hits /device-logs-last,
// which collects the unified log + any crash reports. Does not start the app.
function streamLastRunLogs(p, dev) {
  if (es) es.close();
  currentBuildId = null; showStop(false); stopProgress();
  liveLines = []; pending = []; truncatedCount = 0;
  $("fulllogwrap").style.display = "none"; $("timing").style.display = "none"; timingFor = null;
  $("buildCard").style.display = "block";
  $("buildTitle").textContent = "Last run logs: " + p.name + (dev && devById(dev) ? " · " + devById(dev).name : "");
  $("log").textContent = "Pulling the last run's logs from the phone (no relaunch)… "
    + "this can take ~15-30s while the unified log is collected. Keep the phone unlocked.\n";
  setState("running");
  $("buildCard").scrollIntoView({behavior:"smooth"});
  es = new EventSource(`/device-logs-last/${p.id}?device=${encodeURIComponent(dev || "")}`);
  es.onmessage = e => { pending.push(e.data); scheduleFlush(); };
  es.addEventListener("done", e => { flushLog(); setState("idle"); es.close(); });
  es.onerror = () => {};
}

// ---- elapsed timer / ETA / progress bar --------------------------------- //
// Seeded from the server each status poll; ticks locally every second so it's
// smooth. Bar fills elapsed/avg; past the ETA it turns amber and keeps counting.
let progTimer = null, progStartMs = 0, progAvg = null, progForId = null;
function fmtDur(s){
  s = Math.max(0, Math.round(s));
  const m = Math.floor(s/60), sec = s%60;
  return m ? `${m}m ${sec}s` : `${sec}s`;
}
function startProgress(_unused, elapsedSec, avgSec, startedIso){
  progAvg = (avgSec && avgSec > 0) ? avgSec : null;  // avg can refine each poll
  // Seed the start time only once per build so the local clock doesn't jump on
  // every poll; use the server's elapsed (avoids phone/mini clock skew).
  if (progForId !== currentBuildId) {
    progForId = currentBuildId;
    progStartMs = Date.now() - (elapsedSec||0)*1000;
    if (progTimer) clearInterval(progTimer);
    tickProgress();
    progTimer = setInterval(tickProgress, 1000);
  }
  $("progwrap").style.display = "block";
  $("progstart").textContent = startedIso ? ("started " + startedIso) : "";
}
function tickProgress(){
  const elapsed = (Date.now() - progStartMs)/1000;
  const fill = $("progfill"), txt = $("progtext");
  if (progAvg){
    const pct = Math.min(100, (elapsed/progAvg)*100);
    fill.style.width = pct + "%";
    fill.classList.toggle("over", elapsed > progAvg);
    txt.textContent = elapsed > progAvg
      ? `${fmtDur(elapsed)} — over the ~${fmtDur(progAvg)} average`
      : `${fmtDur(elapsed)} of ~${fmtDur(progAvg)} avg (${Math.round(pct)}%)`;
  } else {
    // No history yet — no ETA, just a live elapsed clock and an indeterminate bar.
    fill.style.width = "100%"; fill.classList.remove("over");
    txt.textContent = `${fmtDur(elapsed)} elapsed · no average yet`;
  }
}
function stopProgress(){
  if (progTimer){ clearInterval(progTimer); progTimer = null; }
  progForId = null;
  $("progwrap").style.display = "none";
}
// "View full log" loads the complete on-disk log for the current build.
async function loadFullLog() {
  if (!currentBuildId) return;
  try {
    const r = await fetch(`/logs/${currentBuildId}/raw`);
    if (r.ok) {
      $("log").textContent = await r.text();
      truncatedCount = 0; $("fulllogwrap").style.display = "none";
      $("log").scrollTop = $("log").scrollHeight;
    }
  } catch(e){ alert("Could not load full log: " + e.message); }
}
$("stopBuild").onclick = async () => {
  if (!currentBuildId) return;
  if (!confirm("Stop this build? Unity (and Xcode/adb) will be terminated.")) return;
  $("stopBuild").disabled = true;
  try { await api("POST", `/cancel/${currentBuildId}`); setState("cancelling"); }
  catch(e){ alert("Stop failed: " + e.message); }
  finally { $("stopBuild").disabled = false; }
};

// Track whether the user wants to follow the tail. Scrolling up turns it off;
// scrolling back to the bottom (or tapping Jump to latest) turns it back on.
let userFollowing = true;
(function wireLogScroll(){
  const log = $("log");
  log.addEventListener("scroll", () => {
    const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    userFollowing = atBottom;
    $("jumpLatest").style.display = atBottom ? "none" : "inline-block";
    $("logfollow").textContent = atBottom ? "following live output" : "scrolled up — paused";
  });
})();
$("jumpLatest").onclick = () => {
  const log = $("log"); log.scrollTop = log.scrollHeight;
  userFollowing = true; $("jumpLatest").style.display="none";
  $("logfollow").textContent = "following live output";
};
$("fullLog").onclick = loadFullLog;
$("closeBuild").onclick = () => { if (es) es.close(); $("buildCard").style.display="none"; };

// Load a finished build's saved log (tapped from history), no live stream.
// ---- timing breakdown ------------------------------------------------------ //
// Phases come from the build script's ">>>" headers, timestamped live by the
// server; the Unity section is parsed from Unity's own asset-pipeline summary.
let timingFor = null;
async function loadTiming(id) {
  timingFor = id;
  let t;
  try { const r = await fetch(`/api/builds/${id}/timing`); if (!r.ok) throw 0; t = await r.json(); }
  catch(e){ if (timingFor === id) $("timing").style.display = "none"; return; }
  if (timingFor !== id) return;   // user moved on to another build
  renderTiming(t);
}
function timingRows(rows, total, nameKey, secKey) {
  const max = Math.max(1, ...rows.map(r => r[secKey]));
  return rows.map(r => {
    const sec = r[secKey], pct = total ? sec/total*100 : 0;
    return `<div class="trow${pct >= 25 ? " hot" : ""}" title="${esc(r[nameKey])}">
      <span class="tname">${esc(r[nameKey])}</span>
      <span class="tdur">${fmtDur(sec)}${total ? ` · ${Math.round(pct)}%` : ""}</span>
      <div class="tbar"><div style="width:${(sec/max*100).toFixed(1)}%"></div></div></div>`;
  }).join("");
}
function renderTiming(t) {
  const box = $("timing"), body = $("timingBody");
  const total = t.total || 0;
  // Fold sub-second phases (one-line status messages) so the list stays readable.
  const phases = (t.phases||[]).filter(p => p.duration >= 1);
  const unity = t.unity || [];
  if (!phases.length && !unity.length) { box.style.display = "none"; return; }
  let html = "";
  if (phases.length) {
    html += `<div class="thead">Build steps (in order)</div>` + timingRows(phases, total, "name", "duration");
  } else {
    html += `<div class="meta">No step timings for this build (recorded for builds started after this update).</div>`;
  }
  if (unity.length) {
    html += `<div class="thead">Inside Unity: asset pipeline</div>` + timingRows(unity, total, "name", "seconds");
  }
  body.innerHTML = html;
  box.style.display = "block";
}

async function viewLog(b) {
  if (es) es.close();
  currentBuildId = null; showStop(false); stopProgress();
  pending = []; liveLines = []; truncatedCount = 0;
  $("fulllogwrap").style.display = "none";   // finished log is loaded whole
  $("buildCard").style.display="block";
  $("buildTitle").textContent = b.project_name + " · " + b.created_iso;
  setState(b.state);
  loadTiming(b.id);
  $("buildCard").scrollIntoView({behavior:"smooth"});
  try {
    const r = await fetch(`/logs/${b.id}/raw`);
    $("log").textContent = r.ok ? await r.text() : "(log not found — it may have been rotated away)";
  } catch(e){ $("log").textContent = "(could not load log)"; }
}

// ---- status / history panel --------------------------------------------- //
const ICON = { success:"✓", failed:"✕", running:"●", queued:"…",
               interrupted:"⚠", cancelled:"⊘" };
async function refreshStatus() {
  let st;
  try { st = await (await fetch("/status")).json(); } catch(e){ return; }
  // Disk-space banner: warn before writes start failing.
  const dw = $("diskWarn");
  if (st.disk_free_gb != null && st.disk_low) {
    dw.style.display = "block";
    dw.textContent = `⚠ Low disk on the build machine: ${st.disk_free_gb} GB free. `
      + `Builds and saves may fail. Delete old build outputs under output_root.`;
  } else { dw.style.display = "none"; }
  const wrap = $("history"); wrap.innerHTML = "";

  // #history shows ONLY the live running/queued builds; finished builds live in
  // the paginated "All builds" list below (so nothing is hidden by a 10 cap).
  const active = [];
  if (st.current) active.push(st.current);
  for (const q of st.queued) active.push(q);
  for (const b of active) wrap.appendChild(historyRow(b, true));
  if (!wrap.children.length)
    wrap.innerHTML = '<div class="card meta">No active builds.</div>';
  // Keep the full list fresh too (cheap; shows newly-finished builds).
  if (!selectModeOn) loadAllBuilds(true);

  // Drive the progress bar from the running build, but only while we're
  // actually viewing it (currentBuildId set by stream()). Re-seeds each poll so
  // the elapsed clock stays accurate and the average updates as it's learned.
  if (st.current && st.current.state === "running" && currentBuildId === st.current.id) {
    startProgress(st.current.started_at ? null : null,  // started_at is epoch below
                  st.current.elapsed, st.current.avg_duration, st.current.started_iso);
    loadTiming(st.current.id);   // live breakdown, refreshed each poll
  } else if (!st.current || st.current.state !== "running") {
    stopProgress();
  }
}

// ---- paginated "All builds" list + batch delete ------------------------- //
let allOffset = 0, allTotal = 0, allLoaded = [];
let selectModeOn = false;
const selected = new Set();
const PAGE = 20;

async function loadAllBuilds(reset) {
  if (reset) { allOffset = 0; allLoaded = []; }
  let data;
  const q = new URLSearchParams({ offset: allOffset, limit: PAGE });
  if ($("fProject").value) q.set("project_id", $("fProject").value);
  if ($("fState").value) q.set("state", $("fState").value);
  try { data = await api("GET", `/api/builds?${q}`); }
  catch(e){ return; }
  allTotal = data.total;
  if (reset) allLoaded = data.builds;
  else allLoaded = allLoaded.concat(data.builds);
  renderAllBuilds();
}
function renderAllBuilds() {
  const wrap = $("allbuilds"); wrap.innerHTML = "";
  const filtered = $("fProject").value || $("fState").value;
  if (!allLoaded.length) { wrap.innerHTML = `<div class="card meta">${filtered ? "No builds match these filters." : "No builds yet."}</div>`; }
  for (const b of allLoaded) wrap.appendChild(allBuildRow(b));
  $("loadMore").style.display = allLoaded.length < allTotal ? "block" : "none";
  $("loadMore").textContent = `Load more (${allLoaded.length} of ${allTotal})`;
  $("selCount").textContent = `${selected.size} selected`;
}
function allBuildRow(b) {
  const el = document.createElement("div");
  el.className = "card"; el.style.padding = "9px 12px";
  const when = esc(b.created_iso||""); const dur = b.elapsed!=null ? " · "+fmtDur(b.elapsed) : "";
  const rc = (b.returncode!=null && b.state!=='success') ? " (rc="+b.returncode+")" : "";
  // Action buttons on finished builds, so Install/Distribute/Download work
  // straight from the list without opening the log. Hidden in select mode
  // (where the whole row is a checkbox target) and while a build is in flight.
  // Show for any SUCCESSFUL build (e.g. build ok but install failed while the
  // phone was away) — the server returns a clean error if the artifact is gone.
  // Download is gated on has_artifact since there must be a file to fetch.
  const showActions = !selectModeOn && b.state === 'success';
  const actions = showActions ? `
    <div class="row" style="margin-top:8px;gap:6px">
      ${b.has_artifact ? `<a href="${b.artifact_url}"><button class="sec">⤓ Download</button></a>` : ""}
      <button class="sec" data-a="install">📲 Install</button>
      ${b.platform === "android" ? "" : '<button class="sec" data-a="distribute">🚀 Distribute</button>'}
      <button class="sec" data-a="tag" title="Name / tag this build">🏷 Tag</button>
    </div>` : "";
  // Version + commit line (only when we have them). version_label is "1.4.2 (57)".
  const idbits = [];
  if (b.version_label) idbits.push(`<b style="color:#cbd5e1">${esc(b.version_label)}</b>`);
  if (b.commit_short) idbits.push(`<span style="color:#93c5fd">${esc(b.commit_short)}</span>`);
  const idline = idbits.length ? `<div class="meta">${idbits.join(" · ")}</div>` : "";
  const labelline = b.label ? `<div class="meta" style="color:#fbbf24">🏷 ${esc(b.label)}</div>` : "";
  el.innerHTML = `
    <div class="proj-head">
      <div style="display:flex;align-items:center;gap:8px">
        ${selectModeOn ? `<input type="checkbox" class="selbox" ${selected.has(b.id)?"checked":""}>` : ""}
        <span class="${b.state}">${ICON[b.state]||"•"}</span>
        <b>${esc(b.project_name)}</b>
      </div>
      <span class="badge">${esc(b.source)}</span>
    </div>
    ${idline}${labelline}
    <div class="meta">${when}${dur} · ${esc(b.state)}${rc}${
      b.deploy && (b.device_names||[]).length ? " · → " + esc(b.device_names.join(", ")) : ""}${launchLabel(b)}</div>${actions}`;
  if (selectModeOn) {
    const cb = el.querySelector(".selbox");
    cb.onclick = (ev) => { ev.stopPropagation();
      if (cb.checked) selected.add(b.id); else selected.delete(b.id);
      $("selCount").textContent = `${selected.size} selected`; };
    el.onclick = () => { cb.checked = !cb.checked; cb.onclick({stopPropagation(){}}); };
  } else {
    el.style.cursor = "pointer";
    el.onclick = () => viewLog(b);
    if (showActions) {
      // Stop button clicks from also opening the log view.
      const inst = el.querySelector('[data-a="install"]');
      inst.onclick = (ev) => { ev.stopPropagation(); installTo(b.project_id, b.id, inst); };
      const dist = el.querySelector('[data-a="distribute"]');
      if (dist) dist.onclick = async (ev) => { ev.stopPropagation();
        if (!confirm("Upload this build to TestFlight / App Store Connect?")) return;
        dist.disabled = true; dist.textContent = "Uploading…";
        try { await api("POST", `/build/${b.project_id}/distribute/${b.id}`); refreshStatus(); }
        catch(e){ alert("Distribute failed: " + e.message); }
        finally { dist.disabled = false; dist.textContent = "🚀 Distribute"; }
      };
      const tag = el.querySelector('[data-a="tag"]');
      if (tag) tag.onclick = async (ev) => { ev.stopPropagation();
        const name = prompt("Name / tag for this build:", b.label || "");
        if (name === null) return;   // cancelled
        try {
          await api("PATCH", `/api/builds/${b.id}`, { label: name });
          b.label = name; renderAllBuilds();
        } catch(e){ alert("Couldn't save tag: " + e.message); }
      };
      // The download link shouldn't bubble up to the row's viewLog handler either.
      const dl = el.querySelector("a");
      if (dl) dl.onclick = (ev) => ev.stopPropagation();
    }
  }
  return el;
}
$("loadMore").onclick = () => { allOffset += PAGE; loadAllBuilds(false); };
// Filters: remembered on this device; the project list follows the registry.
function fillProjectFilter() {
  const sel = $("fProject"), shown = sel.value, want = sel.value || (() => { try { return localStorage.getItem("ubs_f_project") || ""; } catch(e) { return ""; } })();
  sel.innerHTML = `<option value="">All projects</option>` +
    PROJS.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  sel.value = PROJS.some(p => p.id === want) ? want : "";
  if (sel.value !== shown) loadAllBuilds(true);
}
try { $("fState").value = localStorage.getItem("ubs_f_state") || ""; } catch(e) {}
for (const [id, key] of [["fProject", "ubs_f_project"], ["fState", "ubs_f_state"]])
  $(id).onchange = () => { try { localStorage.setItem(key, $(id).value); } catch(e) {} loadAllBuilds(true); };

// ---- storage panel: disk free + per-project build sizes ----------------- //
function gb(n){ return (n==null) ? "?" : n.toFixed(n<10?2:1)+" GB"; }
function bar(pct){
  const c = pct>=90 ? "#ef4444" : pct>=75 ? "#fbbf24" : "#34d399";
  return `<div style="height:8px;background:#2a2f3a;border-radius:4px;overflow:hidden;margin:6px 0">
    <div style="height:100%;width:${Math.min(100,pct||0)}%;background:${c}"></div></div>`;
}
$("loadDisk").onclick = async () => {
  const panel = $("diskPanel");
  panel.innerHTML = "Measuring… (walking build directories, a few seconds)";
  let d;
  try { d = await api("GET", "/api/disk"); }
  catch(e){ panel.innerHTML = "Couldn't measure: " + esc(e.message); return; }
  const v = d.volume || {};
  let html = "";
  if (v.total_gb != null) {
    html += `<div><b>Volume</b> <span class="meta">${esc(v.path||"")}</span></div>`;
    html += bar(v.used_pct);
    html += `<div class="meta">${gb(v.free_gb)} free of ${gb(v.total_gb)} `
         +  `· ${gb(v.used_gb)} used (${v.used_pct}%)</div>`;
  } else {
    html += `<div class="meta">Volume stats unavailable: ${esc(v.error||"")}</div>`;
  }
  html += `<div style="margin-top:10px"><b>Build output</b> — `
       +  `${gb(d.builds_total_gb)} across ${d.project_count} project(s)</div>`;
  for (const p of (d.projects||[])) {
    const share = v.total_gb ? Math.round(p.bytes/ (v.total_gb*1e9) *100) : 0;
    html += `<div style="margin-top:8px;border-top:1px solid #222;padding-top:8px">
      <div style="display:flex;justify-content:space-between">
        <b>${esc(p.project_name)}</b><span>${gb(p.gb)} · ${p.build_count} build(s)</span>
      </div>
      <div class="meta">biggest builds:</div>`;
    for (const b of (p.builds||[]).slice(0,3)) {
      html += `<div class="meta">&nbsp;&nbsp;${esc(b.build_id).slice(0,8)} — `
           +  `${b.mb} MB · ${esc(b.mtime_iso)}</div>`;
    }
    html += `</div>`;
  }
  if (!(d.projects||[]).length) html += `<div class="meta">No build output on disk yet.</div>`;
  panel.innerHTML = html;
};

// ---- host disk: what fills it, who needs it, reclaiming it -------------- //
// /api/hostdisk. Sizes come from a background scan (du); big installs keep a
// cached size between scans. Actions name item ids; the server owns the paths.
let HD = null, hdPoll = null;
const HD_GROUPS = [
  ["toolchains", "Build tools", "g-tool"],
  ["caches", "Caches", "g-cache"],
  ["logs", "Logs", "g-logs"],
  ["projects", "Projects on this disk", "g-proj"],
];
const hdOpen = {};   // group -> open, survives re-renders
function hdStatusChip(it) {
  const by = it.used_by || [];
  if (it.status === "required" && by.length)
    return by.map(u => `<span class="chip">needed by ${esc(u.name)}</span>`).join("");
  const map = { unused: ["bad", "not used by any project"], missing: ["amber", "not installed yet"],
                "built-in": ["", "part of the editor"], selected: ["", "active Xcode"],
                "keep?": ["amber", "check before clearing"], cache: ["", "cache"],
                logs: ["", "logs"], info: ["", "info only"] };
  const m = map[it.status];
  if (!m || it.status === "project") return "";
  return `<span class="badge ${m[0]}">${m[1]}</span>`;
}
function hdItemHtml(it, child) {
  const a = it.action;
  const recl = a && it.reclaimable != null && it.bytes != null && it.reclaimable < it.bytes
    ? ` <span class="subj">· ${fmtBytes(it.reclaimable)} clearable</span>` : "";
  const sub = [it.detail ? esc(it.detail) : "", it.path ? `<span class="sha">${esc(it.path)}</span>` : ""]
    .filter(Boolean).join("<br>");
  const kids = (it.children || []).filter(c => c.bytes);
  return `<div class="sitem${child ? " child" : ""}">
    <div><b style="font-weight:${child ? 500 : 600}">${esc(it.label)}</b>${it.on_host === false ? ' <span class="badge">other volume</span>' : ""}
      <div>${hdStatusChip(it)}</div></div>
    <div class="sz">${it.bytes == null ? "?" : fmtBytes(it.bytes)}${recl}</div>
    ${sub ? `<div class="sub">${sub}</div>` : ""}
    ${a ? `<div class="acts"><button class="${a.risk === "careful" || it.status === "required" ? "danger" : "sec"}"
            data-hd="${esc(it.id)}">${esc(a.label)}${it.reclaimable ? " · " + fmtBytes(it.reclaimable) : ""}</button></div>` : ""}
  </div>` + kids.map(c => hdItemHtml(c, true)).join("");
}
function hdRender() {
  const st = HD, panel = $("hdPanel");
  const r = st && st.report;
  let html = "";
  if (st && st.state === "scanning") {
    const pg = st.progress || {};
    html += `<div class="meta">Measuring… ${pg.total ? `${pg.done}/${pg.total} · ` : ""}${esc(pg.current || "")}
             <br>(Xcode and Unity editors take a minute the first time; later scans reuse their size.)</div>`;
  }
  if (st && st.error) html += `<div class="meta" style="color:#fca5a5">Last scan failed: ${esc(st.error)}</div>`;
  if (!r) { panel.innerHTML = html || panel.innerHTML; return; }
  const h = r.host || {}, g = r.groups || {}, total = h.total || 1;
  const seg = (cls, b, label) => b > 0 ? `<div class="${cls}" style="width:${(b / total * 100).toFixed(2)}%" title="${label}: ${fmtBytes(b)}"></div>` : "";
  const recl = Object.values(g).reduce((a, x) => a + (x.reclaimable || 0), 0);
  const unused = Object.values(g).reduce((a, x) => a + (x.unused || 0), 0);
  html += `<div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap">
      <b>Build machine disk</b>
      <span class="meta" style="margin:0">${fmtBytes(h.free)} free of ${fmtBytes(h.total)}
        · measured ${ago(r.measured_at)}${r.stale ? " (before restart — rescan to act)" : ""}</span></div>
    <div class="segbar">${HD_GROUPS.map(([k, l, c]) => seg(c, (g[k] || {}).bytes || 0, l)).join("")}${seg("g-other", h.other, "Everything else")}</div>
    <div class="seg-legend">${HD_GROUPS.filter(([k]) => (g[k] || {}).bytes)
        .map(([k, l, c]) => `<span class="${c}">${l} ${fmtBytes(g[k].bytes)}</span>`).join("")}
      <span class="g-other">macOS, apps &amp; your files ${fmtBytes(h.other)}</span>
      <span class="g-free">free ${fmtBytes(h.free)}</span></div>
    <div class="meta">${fmtBytes(recl)} can be reclaimed from here
      ${unused ? `· <b style="color:#fca5a5">${fmtBytes(unused)}</b> of it is installs/caches no project uses` : ""}</div>`;
  // Room for more
  const caps = (r.capacity || []).map(c => {
    const spare = Math.max(0, c.spare);
    if (c.on_host) {
      return `<div><b>This disk</b>: ${fmtBytes(spare)} spare after a ${fmtBytes(c.reserve)} safety reserve`
        + (c.pending_editors ? ` and ${c.pending_editors} Unity version(s) a build will install` : "")
        + `. Fits <b>~${c.editors_fit}</b> more Unity version(s) at ~${fmtBytes(c.editor_avg)} each`
        + (c.projects_fit != null ? `, or <b>~${c.projects_fit}</b> more projects at ~${fmtBytes(c.per_project)} each` : "")
        + `. Projects on an already-installed Unity version cost almost nothing here.</div>`;
    }
    return `<div style="margin-top:6px"><b><span class="sha">${esc(c.path)}</span></b>: ${fmtBytes(spare)} spare`
      + (c.projects_fit != null ? ` → <b>~${c.projects_fit}</b> more projects at ~${fmtBytes(c.per_project)} each (clone + Library + kept builds, avg of ${c.projects_measured})` : "")
      + `.</div>`;
  });
  if (caps.length) html += `<div class="cap">${caps.join("")}</div>`;
  if (r.busy) html += `<div class="meta">A build is running — removing build tools and caches waits until it's done. Logs can be cleared now.</div>`;
  // Groups
  for (const [k, label] of HD_GROUPS) {
    const its = (r.items || []).filter(i => i.group === k && (k !== "projects" || i.bytes));
    if (!its.length) continue;
    its.sort((a, b) => (b.bytes || 0) - (a.bytes || 0));
    const gg = g[k] || {};
    html += `<details class="sgrp" data-g="${k}"${hdOpen[k] ? " open" : ""}><summary>
        <span>${label} <span class="hint">${its.length} item(s)${gg.unused ? ` · ${fmtBytes(gg.unused)} unused` : ""}</span></span>
        <span>${fmtBytes(its.reduce((a, i) => a + (i.on_host ? (i.bytes || 0) : 0), 0))}</span></summary>
      ${its.map(i => hdItemHtml(i)).join("")}</details>`;
  }
  panel.innerHTML = html;
  panel.querySelectorAll("details.sgrp").forEach(d => d.addEventListener("toggle", () => { hdOpen[d.dataset.g] = d.open; }));
  panel.querySelectorAll("button[data-hd]").forEach(b => b.onclick = () => hdAct(b.dataset.hd, b));
}
function hdFind(id) {
  for (const it of (HD && HD.report && HD.report.items) || []) {
    if (it.id === id) return it;
    for (const c of it.children || []) if (c.id === id) return c;
  }
  return null;
}
async function hdLoad() {
  try { HD = await api("GET", "/api/hostdisk"); } catch(e) { return; }
  hdRender();
  clearTimeout(hdPoll);
  if (HD.state === "scanning") hdPoll = setTimeout(hdLoad, 1500);
}
async function hdScan(force) {
  try { HD = await api("POST", "/api/hostdisk/scan" + (force ? "?force=1" : "")); }
  catch(e) { alert("Scan failed: " + e.message); return; }
  hdRender(); hdLoad();
}
function hdResults(rs) {
  const ok = rs.filter(r => r.ok), bad = rs.filter(r => !r.ok);
  const freed = ok.reduce((a, r) => a + Math.max(r.freed || 0, r.estimate || 0), 0);
  let msg = ok.length ? `Freed about ${fmtBytes(freed)}.` : "Nothing was removed.";
  const notes = ok.filter(r => r.message).map(r => `• ${r.label}: ${r.message}`);
  if (notes.length) msg += "\n" + notes.join("\n");
  if (bad.length) msg += "\n\nNot done:\n" + bad.map(r => `• ${r.label || r.id}: ${r.message}`).join("\n");
  alert(msg);
}
async function hdAct(id, btn) {
  if (HD && HD.report && HD.report.stale) { alert("These numbers are from before the server restarted. Scan first."); return; }
  const it = hdFind(id); if (!it || !it.action) return;
  const a = it.action, by = (it.used_by || []).map(u => u.name);
  let q = `${a.label}: ${it.label} (${fmtBytes(it.reclaimable || it.bytes)})?`;
  if (a.note) q += "\n\n" + a.note;
  const force = it.status === "required" && by.length > 0;
  if (force) q += `\n\n⚠ Still needed by: ${by.join(", ")}. Their next build reinstalls it.`;
  if (a.risk === "careful") q += "\n\n⚠ This can't be re-downloaded automatically.";
  if (!confirm(q)) return;
  btn.disabled = true; btn.textContent = "Working…";
  try { hdResults((await api("POST", "/api/hostdisk/clean", { ids: [id], force })).results); }
  catch(e) { alert("Failed: " + e.message); }
  hdLoad();
}
// From the load bar: jump to the Storage panel, scanning first if there's
// nothing (or only a pre-restart report) to show.
function openStorage() {
  $("mtStorage").click();      // switchMain scans if there's nothing to show yet
  const bar = $("hostBar");
  const y = $("mainTabs").getBoundingClientRect().top + window.scrollY - bar.getBoundingClientRect().height - 12;
  window.scrollTo({top: Math.max(0, y), behavior: "smooth"});
}
$("scanHostDisk").onclick = e => hdScan(e.shiftKey);
$("clearLogs").onclick = async () => {
  const days = +$("logAge").value;
  const what = days ? `logs older than ${days} days` : "all old logs";
  if (!confirm(`Clear ${what}?\n\nBuild logs (keeps each project's newest build and newest success, and anything running), `
      + `finished Launch runs (keeps the newest and any running), finished onboarding logs, ${days ? "" : "the server's output log, "}Unity editor / Hub logs, crash reports, simulator and Gradle daemon logs.`)) return;
  const b = $("clearLogs"); b.disabled = true; b.textContent = "Clearing…";
  try { hdResults((await api("POST", "/api/hostdisk/clear-logs", { older_than_days: days })).results); }
  catch(e) { alert("Clear logs failed: " + e.message); }
  b.disabled = false; b.textContent = "Clear logs";
  hdLoad();
};
hdLoad();

$("selectMode").onclick = () => {
  selectModeOn = true; selected.clear();
  $("batchBar").style.display = "flex"; renderAllBuilds();
};
$("selectCancel").onclick = () => {
  selectModeOn = false; selected.clear();
  $("batchBar").style.display = "none"; renderAllBuilds();
};
$("batchDelete").onclick = async () => {
  if (!selected.size) return;
  if (!confirm(`Delete ${selected.size} build(s)? Output and logs are removed.`)) return;
  try {
    const r = await api("POST", "/api/builds/delete", { ids: [...selected] });
    alert(`Deleted ${r.removed} of ${r.requested}.`);
    selectModeOn = false; selected.clear(); $("batchBar").style.display = "none";
    loadAllBuilds(true);
  } catch(e){ alert("Batch delete failed: " + e.message); }
};
$("cleanupOld").onclick = async () => {
  if (!confirm("Delete all builds older than 7 days?")) return;
  try {
    const r = await api("POST", "/api/builds/delete", { older_than_days: 7 });
    alert(`Deleted ${r.removed} old build(s).`);
    loadAllBuilds(true);
  } catch(e){ alert("Cleanup failed: " + e.message); }
};

function historyRow(b, active) {
  const el = document.createElement("div");
  el.className = "card"; el.style.padding = "10px 12px"; el.style.cursor = "pointer";
  el.innerHTML = `
    <div class="proj-head">
      <div><span class="${b.state}">${ICON[b.state]||"•"}</span>
           <b>${esc(b.project_name)}</b></div>
      <span class="badge">${esc(b.source)}${b.deploy ? " · → " + esc((b.device_names||[]).join(", ") || "defaults") : ""}</span>
    </div>
    <div class="meta">${esc(b.created_iso||"")} · ${esc(b.state)}${
      b.elapsed!=null ? " · " + fmtDur(b.elapsed) : ""}${
      b.returncode!=null && b.state!=='success' ? " (rc="+b.returncode+")" : ""}</div>
    ${(b.state==='running' || b.state==='queued') ? `
    <div class="logbar" data-noclick="1">
      <span></span>
      <button class="danger" data-a="stop">■ Stop</button>
    </div>` : (b.has_artifact || (b.state!=='running' && b.state!=='queued')) ? `
    <div class="logbar" data-noclick="1">
      <span>${b.has_artifact ? "artifact ready" : ""}</span>
      <span>
        ${b.has_artifact ? `<a href="${b.artifact_url}"><button class="sec">⤓ Download</button></a>
          <button class="sec" data-a="install">📲 Install</button>
          ${b.platform === "android" ? "" : '<button class="sec" data-a="distribute">🚀 Distribute</button>'}` : ""}
        <button class="danger" data-a="del">✕</button>
      </span>
    </div>` : ""}`;
  // Clicking the row opens the log, but not when tapping the action bar.
  el.onclick = (ev) => {
    if (ev.target.closest("[data-noclick]")) return;
    active && b.state==='running' ? reattach(b) : viewLog(b);
  };
  const stop = el.querySelector('[data-a="stop"]');
  if (stop) stop.onclick = async () => {
    if (!confirm("Stop this build?")) return;
    try { await api("POST", `/cancel/${b.id}`); refreshStatus(); }
    catch(e){ alert("Stop failed: " + e.message); }
  };
  const inst = el.querySelector('[data-a="install"]');
  if (inst) inst.onclick = () => installTo(b.project_id, b.id, inst);
  const dist = el.querySelector('[data-a="distribute"]');
  if (dist) dist.onclick = async () => {
    if (!confirm("Export this build and upload it to TestFlight?")) return;
    try { await api("POST", `/build/${b.project_id}/distribute/${b.id}`); refreshStatus(); }
    catch(e){ alert("Distribute failed: " + e.message); }
  };
  const del = el.querySelector('[data-a="del"]');
  if (del) del.onclick = async () => {
    if (!confirm("Delete this build and its output?")) return;
    try { await api("DELETE", `/api/builds/${b.id}`); refreshStatus(); }
    catch(e){ alert("Delete failed: " + e.message); }
  };
  return el;
}
function reattach(b) {
  $("buildCard").style.display="block";
  $("buildTitle").textContent = "Building: " + b.project_name;
  $("log").textContent=""; $("buildCard").scrollIntoView({behavior:"smooth"});
  stream(b.id);
}


// ---- per-project repo status ---------------------------------------------- //
// /api/projects/status: last build + last success (live from history) and a
// cached git check — origin tips, auto-sync parent, unpushed local commits,
// last webhook received. Cheap to poll; git runs in the background server-side.
let PSTATUS = {};
let pstatusTimer = null;
async function loadProjectStatus(refresh) {
  clearTimeout(pstatusTimer);
  try {
    PSTATUS = await (await fetch("/api/projects/status" + (refresh ? "?refresh=1" : ""))).json();
  } catch(e) {}
  for (const p of PROJS) {
    if (p.onboard_state) continue;
    const box = document.querySelector(`[data-status="${p.id}"]`);
    if (!box) continue;
    const open = [...box.querySelectorAll("details")].map(d => d.open);
    box.innerHTML = statusHtml(p);
    const sb = document.querySelector(`[data-sumbadges="${p.id}"]`);
    if (sb) sb.innerHTML = summaryBadges(p);
    box.querySelectorAll("details").forEach((d, i) => { if (open[i]) d.open = true; });
    wireStatus(box.closest(".card"), p);
  }
  // Re-poll sooner while a git check is in flight, otherwise every 20 s.
  const checking = Object.values(PSTATUS).some(s => s.checking);
  pstatusTimer = setTimeout(() => loadProjectStatus(false), checking ? 2500 : 20000);
}
const buildLink = (b, text) => `<a href="#build=${encodeURIComponent(b.id)}" title="Open this build's log">${text}</a>`;
const shaHtml = c => c ? `<span class="sha">${esc(c.short || (c.sha||"").slice(0,8))}</span>` : "";
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
function commitList(items, more) {
  if (!items || !items.length) return "";
  return `<ul>${items.map(c => `<li><span class="sha">${esc(c.short)}</span> ${esc(c.subject)}
    <span class="hint">· ${esc(c.author)} · ${c.time ? ago(c.time) : ""}</span></li>`).join("")}${
    more > items.length ? `<li class="hint">…and ${more - items.length} more</li>` : ""}</ul>`;
}
function deployLogLine(L) {
  const runLink = (e, text) => `<a href="#run=${L.run_id}${e ? `&dev=${e.idx}` : ""}" title="Open this device log on the Launch tab">${text}</a>`;
  const devs = L.entries.map(e => `${runLink(e, "📜 " + esc(e.device_name))}${
    e.device_bytes ? ` <span class="hint">${fmtBytes(e.device_bytes)}</span>` : ""}${
    L.live && e.state !== "running" ? ` <span class="hint">(${esc(RUN_TEXT[e.state] || e.state)})</span>` : ""}`);
  const when = L.live ? `<span class="badge run">● logging</span> since ${ago(L.started_at)}`
                      : `ended ${ago(L.finished_at || L.started_at)}${L.stop_reason ? " · " + esc(L.stop_reason) : ""}`;
  return `${devs.join(" · ")} <span class="hint">· ${when}${L.origin === "launch" ? " · Launch tab" : ""}</span>`
       + ` · <a href="/api/launch-runs/${L.run_id}/zip" title="Download every log of this run">⤓</a>`;
}
function buildLine(b, okText) {
  if (!b) return `<span class="hint">none in history</span>`;
  const icon = `<span class="${b.state}">${ICON[b.state] || "•"}</span>`;
  const bits = [ago(b.finished_at || b.created_at)];
  if (b.version_label) bits.push(esc(b.version_label));
  if (b.commit_short) bits.push(`<span class="sha">${esc(b.commit_short)}</span>`);
  bits.push(esc(b.source));
  return `${icon} ${buildLink(b, okText || esc(b.state))} <span class="hint">· ${bits.join(" · ")}</span>${
    b.has_artifact ? ` · <a href="${b.artifact_url}" title="Download the artifact">⤓</a>` : ""}`;
}

// Decide the two headline badges: build health and freshness.
function statusModel(p) {
  const s = PSTATUS[p.id];
  const m = { buildBadge:"", freshBadge:"", alerts:[] };
  if (!s) return m;
  const g = s.git || null;
  // Build health
  if (s.running) m.buildBadge = `<span class="badge run">● building now</span>`;
  else if (s.queued) m.buildBadge = `<span class="badge run">… queued</span>`;
  else if (!s.last) m.buildBadge = `<span class="badge">never built</span>`;
  else if (s.last.state === "success") m.buildBadge = `<span class="badge ok">✓ last build passed</span>`;
  else m.buildBadge = `<span class="badge bad">${ICON[s.last.state]||"✕"} last build ${esc(s.last.state)}</span>`;
  if (s.last && !s.running && !s.queued)
    m.buildBadge = m.buildBadge.replace("</span>", ` · ${ago(s.last.finished_at || s.last.created_at)}</span>`);

  // Freshness (needs the git check)
  if (!g) { m.freshBadge = `<span class="badge">${s.checking ? "checking git…" : "freshness unknown"}</span>`; return m; }
  if (g.error) { m.freshBadge = `<span class="badge warn">git: ${esc(g.error)}</span>`; return m; }
  const built = g.built, par = g.parent;
  if (!built) {
    m.freshBadge = `<span class="badge amber">no successful build to compare</span>`;
  } else if (built.unknown) {
    m.freshBadge = `<span class="badge">built commit ${esc(built.short)} not in this clone</span>`;
  } else if (built.current) {
    m.freshBadge = `<span class="badge ok">✓ up to date</span>`;
  } else {
    m.freshBadge = `<span class="badge amber" title="commits on origin missing from the last successful build">⚠ ${plural(built.behind_no_merges, "commit")} behind</span>`;
  }

  // Is newer work sitting on the trigger branch with no push received for it?
  // (Gitea webhooks sometimes fail to deliver.) Commits newer than the last
  // hook we received — and nothing queued/running — means the hook went missing.
  const pend = (built && !built.current && built.pending) || [];
  const newest = pend.length ? Math.max(...pend.map(c => c.time || 0)) : 0;
  const hook = s.last_hook;
  const attemptedCurrent = g.attempted && g.attempted.current;
  if (newest && !s.running && !s.queued) {
    if (attemptedCurrent && s.last && s.last.state !== "success") {
      m.alerts.push({cls:"red", html:`The newest commits were built but the build <b>${esc(s.last.state)}</b> — ${buildLink(s.last, "see the log")}.`});
    } else if (!hook || hook.time < newest - 30) {
      m.alerts.push({cls:"", act:"build", html:`No push webhook received since ${
        hook ? ago(hook.time) : "the server started tracking"} — newer commits on <b>${esc(s.trigger_branch)}</b> (${ago(newest)}) were never built. The hook may have failed to send.`});
    } else if (hook && hook.outcome.startsWith("ignored")) {
      m.alerts.push({cls:"", act:"build", html:`Last push (${ago(hook.time)}, <b>${esc(hook.branch)}</b>) was ${esc(hook.outcome)}.`});
    }
  }
  // Parent commits not on origin/<branch> but already in the build: the build's
  // merge-back push didn't land. (When the build is ALSO behind, the "not built"
  // badge and the auto-sync row already explain it.)
  if (par && par.behind && built && built.current) {
    m.alerts.push({cls:"", html:`The last build included <b>${esc(par.name)}</b>, but origin/${esc(g.branch ? g.branch.name : p.branch)} doesn't contain it yet — the merge-back push may have failed.`});
  }
  const loc = g.local || {};
  if (loc.unpushed) {
    m.alerts.push({cls:"red", html:`The clone on the Mac has ${plural(loc.unpushed, "local commit")} on <b>${esc(p.branch)}</b> that ${loc.unpushed === 1 ? "isn't" : "aren't"} on origin. The next build resets to origin/${esc(p.branch)} and will discard ${loc.unpushed === 1 ? "it" : "them"} — push first.${commitList(loc.unpushed_commits, loc.unpushed)}`});
  }
  return m;
}

// Collapsed-card summary: build health + how far behind origin, plus a ⚠ when
// an alert (missed webhook, unpushed local commits…) is waiting inside.
function summaryBadges(p) {
  if (!PSTATUS[p.id]) return `<span class="badge">loading…</span>`;
  const m = statusModel(p);
  const n = m.alerts.length;
  const L = PSTATUS[p.id].last_log;
  const logging = L && L.live ? ` <span class="badge run" title="a device log is being saved — open the card for the link">● logging</span>` : "";
  return `${m.buildBadge} ${m.freshBadge}${logging}${n ? ` <span class="badge warn" title="open the card for details">⚠ ${n}</span>` : ""}`;
}
function statusHtml(p) {
  const s = PSTATUS[p.id];
  if (!s) return `<div class="hint">Loading status…</div>`;
  const g = s.git || {};
  const m = statusModel(p);
  const rows = [];
  if (s.running) rows.push(["Building", `${buildLink(s.running, "watch live")} <span class="hint">· started ${ago(s.running.created_at)}</span>`]);
  rows.push(["Last build", buildLine(s.last)]);
  if (!s.last || s.last.state !== "success" || (s.last_success && s.last_success.id !== s.last.id))
    rows.push(["Last success", buildLine(s.last_success, "passed")]);
  if (s.last_log) rows.push(["Last deploy log", deployLogLine(s.last_log)]);

  const br = g.branch;
  if (br) rows.push([`origin/${esc(br.name)}`, `${shaHtml(br)} ${br.subject ? `<span class="subj">${esc(br.subject)}</span>` : ""}
      ${br.time ? `<span class="hint">· ${ago(br.time)}</span>` : ""}${br.unfetched ? ` <span class="hint">(not fetched yet)</span>` : ""}`]);
  const par = g.parent, built = g.built;
  if (par) {
    let v;
    if (par.in_sync === true) v = `<span class="success">✓ in sync</span> <span class="hint">· ${shaHtml(par)} is in ${esc(p.branch)}'s history${
      par.branch_only ? ` · ${esc(p.branch)} has ${plural(par.branch_only, "own commit")}` : ""}</span>`;
    else if (par.in_sync === false) v = `<span class="queued">⚠ ${plural(par.behind_no_merges || par.behind, "commit")} not merged into ${esc(p.branch)}${
      built && !built.current && built.behind_no_merges === (par.behind_no_merges || par.behind) ? " or built" : ""}</span>
      <span class="hint">· tip ${shaHtml(par)} ${par.time ? ago(par.time) : ""}</span>
      <details><summary>show</summary>${commitList(par.pending, par.behind_no_merges || par.behind)}</details>`;
    else v = `<span class="hint">${par.unfetched ? "not fetched yet" : "unknown"}</span>`;
    rows.push([`<span title="auto-sync parent: merged into ${esc(p.branch)} before each build">↳ ${esc(par.name)}</span>`, v]);
  } else if (p.merge_from) {
    rows.push([`↳ ${esc(p.merge_from)}`, `<span class="hint">${s.checking ? "checking…" : "unknown"}</span>`]);
  }
  // Skip the list when it's just the parent's unmerged commits shown again above.
  const sameAsParent = par && par.behind && built && built.behind_no_merges === par.behind_no_merges;
  if (built && !built.current && !built.unknown && !sameAsParent) {
    rows.push(["Not built yet", `${plural(built.behind_no_merges, "commit")}<details><summary>show</summary>${commitList(built.pending, built.behind_no_merges)}</details>`]);
  }
  const hook = s.last_hook;
  rows.push(["Last push", hook
    ? `${esc(hook.branch || "?")} ${hook.after ? `<span class="sha">${esc(hook.after.slice(0,8))}</span>` : ""} <span class="hint">· ${ago(hook.time)} · ${esc(hook.outcome)}</span>`
    : `<span class="hint">no webhook received yet (triggers on ${esc(s.trigger_branch)})</span>`]);

  const alerts = m.alerts.map(a => `<div class="st-alert ${a.cls}">${a.html}${
    a.act === "build" ? `<button data-act="stbuild">Build now</button>` : ""}</div>`).join("");
  const notes = (g.notes || []).map(n => `<div class="hint" style="color:#fbbf24">${esc(n)}</div>`).join("");
  return `
    ${rows.map(([k, v]) => `<div class="st-row"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("")}
    ${alerts}${notes}
    <div class="st-foot"><span>${g.checked_at ? "git checked " + ago(g.checked_at) + (g.source === "last-fetch" ? " (offline)" : "") : ""}${s.checking ? " · checking…" : ""}</span>
      <button data-act="strefresh" title="Re-check origin now">↻ check</button></div>`;
}
function wireStatus(el, p) {
  if (!el) return;
  const r = el.querySelector('[data-act="strefresh"]');
  if (r) r.onclick = (ev) => { ev.stopPropagation(); r.disabled = true; r.textContent = "checking…"; loadProjectStatus(true); };
  const b = el.querySelector('[data-act="stbuild"]');
  if (b) b.onclick = (ev) => { ev.stopPropagation(); startBuild(p); };
}

// ---- deep links: #build=<id> opens that build's log ----------------------- //
async function openBuildFromHash() {
  if (location.hash === "#launch") { switchMain("launch"); return; }
  if (location.hash === "#storage") { switchMain("storage"); return; }
  const rm = location.hash.match(/^#run=([0-9a-f]{12})(?:&dev=(\d+))?/);
  if (rm) { lnOpenRunLink(rm[1], rm[2] == null ? null : +rm[2]); return; }
  const m = location.hash.match(/^#build=([\w-]+)/);
  if (!m) return;
  switchMain("builds");
  try {
    const b = await api("GET", `/api/builds/${m[1]}`);
    (b.state === "running" || b.state === "queued") ? reattach(b) : viewLog(b);
  } catch(e) { alert("Build not found: " + e.message); }
}
window.addEventListener("hashchange", openBuildFromHash);
// Re-tapping the link that's already in the URL doesn't fire hashchange.
document.addEventListener("click", ev => {
  const a = ev.target.closest('a[href^="#build="], a[href^="#run="]');
  if (a && a.getAttribute("href") === location.hash) { ev.preventDefault(); openBuildFromHash(); }
});

// ---- main tabs: Builds | Launch | Storage --------------------------------- //
const MAIN_TABS = { builds: ["mtBuilds", "paneBuilds"], launch: ["mtLaunch", "paneLaunch"],
                    storage: ["mtStorage", "paneStorage"] };
function switchMain(tab) {
  if (!MAIN_TABS[tab]) tab = "builds";
  for (const [k, [btn, pane]] of Object.entries(MAIN_TABS)) {
    $(pane).style.display = k === tab ? "block" : "none";
    $(btn).classList.toggle("active", k === tab);
  }
  // Storage is opened on purpose (tab / load bar); a reload goes back to Builds.
  try { if (tab !== "storage") localStorage.setItem("ubs_main_tab", tab); } catch(e) {}
  if (tab === "launch") { lnRenderEntries(); lnResolveSoon(); lnLoadRuns(); }
  if (tab === "storage" && (!HD || !HD.report || HD.report.stale) && !(HD && HD.state === "scanning")) hdScan(false);
}
const tabHash = /^#(launch|storage|run=)/;
$("mtBuilds").onclick = () => { if (tabHash.test(location.hash)) history.replaceState(null, "", " "); switchMain("builds"); };
$("mtLaunch").onclick = () => { history.replaceState(null, "", "#launch"); switchMain("launch"); };
$("mtStorage").onclick = () => { history.replaceState(null, "", "#storage"); switchMain("storage"); };
const lnVisible = () => $("paneLaunch").style.display !== "none";

// ---- Launch tab: the manifest (a plan being edited) ----------------------- //
// A plan = devices, each with a project, a build ("" = latest successful when
// it runs) and launch settings (a shared profile, or custom args, + keep awake),
// plus run settings. The manifest is the plan on screen; it can run unsaved.
const LN = { planId: "", name: "", entries: [], settings: null, saved: "", resolved: {}, plans: [], busy: {} };
const LN_DEFAULTS = { timeout_minutes: 30, install: true, capture_logs: true, stop_apps: true };
const lnPlanBody = () => ({ name: $("lnName").value.trim(), entries: LN.entries, ...LN.settings });
const lnSig = () => JSON.stringify(lnPlanBody());
function lnLoadPlan(plan) {
  LN.planId = plan ? plan.id : "";
  LN.entries = plan ? JSON.parse(JSON.stringify(plan.entries || [])) : [];
  LN.settings = { ...LN_DEFAULTS };
  if (plan) for (const k of Object.keys(LN_DEFAULTS)) if (plan[k] !== undefined) LN.settings[k] = plan[k];
  $("lnName").value = plan ? plan.name : "";
  lnSettingsToForm();
  LN.saved = lnSig();
  try { localStorage.setItem("ubs_ln_plan", LN.planId); } catch(e) {}
  lnRenderEntries(); lnRenderPlans(); lnResolveSoon();
}
function lnSettingsToForm() {
  const s = LN.settings;
  $("lnTimeout").value = s.timeout_minutes; $("lnInstall").checked = s.install;
  $("lnCapture").checked = s.capture_logs; $("lnStopApps").checked = s.stop_apps;
  lnSetSummary();
}
function lnSetSummary() {
  const s = LN.settings;
  $("lnSetSum").textContent = [`auto-stop ${fmtMins(s.timeout_minutes)}`, s.install ? "install + launch" : "launch only",
    s.capture_logs ? "logs captured" : "no logs", s.stop_apps ? "apps stopped at the end" : "apps left running"].join(" · ");
}
const fmtMins = m => m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
for (const [id, k] of [["lnInstall", "install"], ["lnCapture", "capture_logs"], ["lnStopApps", "stop_apps"]])
  $(id).onchange = () => { LN.settings[k] = $(id).checked; lnSetSummary(); lnDirty(); if (k === "install") lnResolveSoon(); };
$("lnTimeout").oninput = () => { const v = parseInt($("lnTimeout").value); if (v > 0) { LN.settings.timeout_minutes = Math.min(720, v); lnSetSummary(); lnDirty(); } };
$("lnName").oninput = lnDirty;
function lnDirty() {
  const dirty = lnSig() !== LN.saved;
  const b = $("lnDirty");
  b.style.display = (LN.planId || LN.entries.length) ? "inline" : "none";
  b.className = "badge" + (dirty ? " amber" : " ok");
  b.textContent = !LN.planId ? "not saved" : dirty ? "unsaved changes" : "saved";
  $("lnSave").textContent = LN.planId ? "Save" : "Save plan";
  $("lnSave").disabled = LN.planId ? !dirty : !LN.entries.length;
  $("lnSaveAs").style.display = LN.planId ? "" : "none";
  $("lnDelete").style.display = LN.planId ? "" : "none";
}

// launchRow() (shared with Install) edits {choice, args, awake}; plan entries
// keep {profile, args, keep_awake_minutes: null = the profile's}.
function lnToRow(e) {
  const lp = lpByName(e.profile);
  return { choice: e.profile ? (lp ? e.profile : "") : (e.args ? LP_CUSTOM : ""), args: e.args || "",
           awake: e.keep_awake_minutes != null ? e.keep_awake_minutes : (lp ? lp.keep_awake_minutes || 0 : 0) };
}
function lnFromRow(r, e) {
  if (r.choice === LP_CUSTOM) { e.profile = ""; e.args = r.args; e.keep_awake_minutes = r.awake || null; return e; }
  const lp = lpByName(r.choice);
  e.profile = r.choice; e.args = "";
  e.keep_awake_minutes = (lp ? (lp.keep_awake_minutes || 0) : 0) === (r.awake || 0) ? null : r.awake;
  return e;
}
function lnLaunchText(e) {
  if (e.profile) return e.profile;
  return e.args ? `custom: ${e.args}` : "no arguments";
}

function lnRenderEntries() {
  if (!LN.settings) return;
  const wrap = $("lnEntries"); wrap.innerHTML = "";
  const n = LN.entries.length;
  $("lnCount").textContent = n ? `· ${n} device${n > 1 ? "s" : ""}` : "";
  if (!n) wrap.innerHTML = `<div class="meta" style="padding:10px 0">No devices yet. <b>+ Add devices</b> picks one
    or several, the project and build to put on them, and how each launches.</div>`;
  LN.entries.forEach((e, i) => {
    const d = devById(e.device) || { name: e.device, kind_label: "?", platform: "" };
    const p = PROJS.find(x => x.id === e.project_id);
    const r = LN.resolved[e.device];
    const plat = (d.platform || (p && p.platform) || "") === "ios" ? "iOS" : "Android";
    const buildTxt = r && r.version_label ? (e.build ? r.version_label : `latest · ${r.version_label}`)
                   : (e.build ? `build ${e.build}` : "latest build");
    const row = document.createElement("div"); row.className = "ln-entry";
    row.title = "Tap to change the project, build or launch settings";
    const awake = r ? r.keep_awake_minutes : 0;
    row.innerHTML = `
      <span class="${dotCls(d)}"></span>
      <div class="grow">
        <div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind || "")}</span></div>
        <div class="ln-badges">
          <span class="badge proj" title="project">${esc(p ? p.name : "(deleted project)")}</span>
          <span class="badge plat" title="platform">${plat}</span>
          <span class="badge build" title="build${r && r.commit_short ? " · " + esc(r.commit_short) : ""}">${esc(buildTxt)}</span>
          ${awake ? `<span class="badge awake" title="keep awake after launch">☀ ${awake} min</span>` : ""}
        </div>
        <select data-l="lp" aria-label="Launch configuration">${lpOptions(e.profile, [["", "▶ no arguments"]])}
          <option value="${LP_CUSTOM}" ${!e.profile && e.args ? "selected" : ""}>${!e.profile && e.args ? esc("Custom: " + e.args) : "Custom…"}</option></select>
        ${r && r.state !== "pending" ? `<div class="ln-warn">⚠ ${esc(r.note || r.state)} — this device will be skipped</div>`
          : r && r.note ? `<div class="ln-warn">${r.takeover ? "↻ " : ""}${esc(r.note)}</div>` : ""}
      </div>
      <button class="sec" data-a="rm" title="Remove from the manifest">✕</button>`;
    const sel = row.querySelector("select");
    if (!e.profile && !e.args) sel.value = "";
    sel.onclick = ev => ev.stopPropagation();
    sel.onchange = () => {
      if (sel.value === LP_CUSTOM) { lnOpenModal(i); return; }
      e.profile = sel.value; e.args = ""; e.keep_awake_minutes = null;
      lnChanged();
    };
    row.querySelector('[data-a="rm"]').onclick = ev => { ev.stopPropagation(); LN.entries.splice(i, 1); lnChanged(); };
    row.onclick = () => lnOpenModal(i);
    wrap.appendChild(row);
  });
  const ready = LN.entries.filter(e => (LN.resolved[e.device] || {}).state === "pending").length;
  $("lnGo").disabled = !n;
  $("lnGo").textContent = !n ? "▶ Launch" : `▶ Launch on ${ready || n} device${(ready || n) > 1 ? "s" : ""}`
    + (Object.keys(LN.resolved).length && ready < n ? ` (${n - ready} skipped)` : "")
    + (LN.entries.some(e => (LN.resolved[e.device] || {}).takeover) ? " · restarts running apps" : "");
  lnDirty();
}
function lnChanged() { lnRenderEntries(); lnResolveSoon(); }

// What would run right now: resolves "latest" to a build code, flags offline
// devices / missing builds. Debounced; refreshed while the tab is open.
let lnResolveTimer = null, lnResolveSeq = 0;
function lnResolveSoon() { clearTimeout(lnResolveTimer); lnResolveTimer = setTimeout(lnResolve, 250); }
async function lnResolve() {
  if (!LN.entries.length) { LN.resolved = {}; lnRenderEntries(); return; }
  const my = ++lnResolveSeq;
  try {
    const r = await api("POST", "/api/launch-plans/resolve", { plan: lnPlanBody() });
    if (my !== lnResolveSeq) return;
    LN.resolved = Object.fromEntries((r.entries || []).map(x => [x.device, x]));
    lnRenderEntries();
  } catch(e) { /* unknown device etc. — shown when saving / launching */ }
}

// ---- saved plans ----------------------------------------------------------- //
async function lnLoadPlans() {
  try { const r = await (await fetch("/api/launch-plans")).json(); LN.plans = r.plans || []; LN.busy = r.busy || {}; }
  catch(e) { LN.plans = []; }
  lnRenderPlans();
}
function lnRenderPlans() {
  const wrap = $("lnPlans"); wrap.innerHTML = "";
  if (!LN.plans.length) {
    wrap.innerHTML = '<div class="card meta">No saved plans. Build a manifest below and Save it to run it again with one tap.</div>';
    return;
  }
  for (const pl of LN.plans) {
    const el = document.createElement("div");
    el.className = "card ln-plan" + (pl.id === LN.planId ? " current" : "");
    el.style.padding = "10px 12px";
    const n = (pl.entries || []).length;
    const devs = (pl.entries || []).map(e => (devById(e.device) || {}).name || e.device);
    el.innerHTML = `
      <div class="grow">
        <div><b>${esc(pl.name)}</b> ${pl.id === LN.planId ? '<span class="badge">editing</span>' : ""}</div>
        <div class="meta">${n} device${n === 1 ? "" : "s"} · auto-stop ${fmtMins(pl.timeout_minutes || 30)}
          ${pl.install === false ? " · launch only" : ""}${pl.last_run ? ` · last run ${ago(pl.last_run.at)}` : ""}</div>
        <div class="meta" style="word-break:normal">${esc(devs.join(", "))}</div>
      </div>
      <button class="sec" data-a="edit">Edit</button>
      <button data-a="run" ${n ? "" : "disabled"}>▶ Run</button>`;
    el.querySelector('[data-a="edit"]').onclick = () => {
      if (lnSig() !== LN.saved && LN.entries.length && !confirm("Discard the unsaved changes in the manifest?")) return;
      lnLoadPlan(pl); $("lnManifest").scrollIntoView({ behavior: "smooth" });
    };
    const rb = el.querySelector('[data-a="run"]');
    rb.onclick = async () => {
      rb.disabled = true; rb.textContent = "Starting…";
      try { const run = await api("POST", `/api/launch-plans/${pl.id}/run`); lnShowRun(run.id); lnLoadRuns(); lnLoadPlans(); }
      catch(e) { alert("Couldn't start " + pl.name + ": " + e.message); }
      finally { rb.disabled = false; rb.textContent = "▶ Run"; }
    };
    wrap.appendChild(el);
  }
}
async function lnSavePlan(asNew) {
  $("lnErr").textContent = "";
  let name = $("lnName").value.trim();
  if (asNew || !name) {
    name = (prompt("Name for this launch plan:", asNew ? (name ? name + " copy" : "") : name) || "").trim();
    if (!name) return;
    $("lnName").value = name;
  }
  try {
    const body = lnPlanBody();
    const pl = (LN.planId && !asNew) ? await api("PUT", `/api/launch-plans/${LN.planId}`, body)
                                     : await api("POST", "/api/launch-plans", body);
    await lnLoadPlans();
    lnLoadPlan(pl);
  } catch(e) { $("lnErr").textContent = "Save failed: " + e.message; }
}
$("lnSave").onclick = () => lnSavePlan(false);
$("lnSaveAs").onclick = () => lnSavePlan(true);
$("lnDelete").onclick = async () => {
  if (!LN.planId || !confirm(`Delete the plan “${$("lnName").value}”? Past runs and their logs are kept.`)) return;
  try { await api("DELETE", `/api/launch-plans/${LN.planId}`); await lnLoadPlans(); lnLoadPlan(null); }
  catch(e) { alert("Delete failed: " + e.message); }
};
$("lnNew").onclick = () => {
  if (lnSig() !== LN.saved && LN.entries.length && !confirm("Discard the unsaved changes in the manifest?")) return;
  lnLoadPlan(null); $("lnManifest").scrollIntoView({ behavior: "smooth" });
};
$("lnGo").onclick = async () => {
  $("lnErr").textContent = "";
  const skipped = LN.entries.filter(e => LN.resolved[e.device] && LN.resolved[e.device].state !== "pending");
  if (skipped.length && skipped.length < LN.entries.length
      && !confirm(`${skipped.length} device(s) will be skipped:\n` + skipped.map(e =>
           `• ${(devById(e.device) || {}).name || e.device}: ${LN.resolved[e.device].note}`).join("\n") + "\n\nLaunch the rest?")) return;
  $("lnGo").disabled = true; $("lnGo").textContent = "Starting…";
  try {
    const run = await api("POST", "/api/launch-runs", { plan_id: LN.planId, plan: lnPlanBody() });
    lnShowRun(run.id); await lnLoadRuns(); lnLoadPlans();
    $("lnRunView").scrollIntoView({ behavior: "smooth" });
  } catch(e) { $("lnErr").textContent = "Launch failed: " + e.message; }
  finally { lnRenderEntries(); }
};

// ---- add / edit devices (modal) --------------------------------------------- //
// Add: tick one or several devices, then the project (only ones that deploy to
// every ticked device), build and launch settings shared by all of them.
// Edit (tap a manifest row): the same for one device.
function lnOpenModal(editIdx) {
  const editing = editIdx != null;
  const cur = editing ? LN.entries[editIdx] : null;
  const inPlan = new Set(LN.entries.map(e => e.device));
  const picked = new Set(editing ? [cur.device] : []);
  let proj = editing ? PROJS.find(p => p.id === cur.project_id) : null;
  let build = editing ? cur.build : "";
  let row = editing ? lnToRow(cur) : { choice: "", args: "", awake: 0 };
  let seq = 0;
  $("lmTitle").textContent = editing ? `${(devById(cur.device) || {}).name || cur.device}` : "Add devices";
  $("lmDevLabel").style.display = editing ? "none" : "block";
  $("lmRemove").style.display = editing ? "" : "none";
  $("lmErr").textContent = "";

  const devs = () => [...picked].map(devById).filter(Boolean);
  const okProjects = () => PROJS.filter(p => !p.onboard_state && devs().length && devs().every(d => compatible(p, d)));
  const drawDevices = () => {
    const wrap = $("lmDevices"); wrap.innerHTML = "";
    if (editing) return;
    const list = DEVS.filter(d => !inPlan.has(d.id));
    if (!list.length) wrap.innerHTML = '<div class="meta">Every known device is already in the manifest.</div>';
    for (const d of list) {
      const busy = LN.busy[d.id];
      const lab = document.createElement("label"); lab.className = "pick";
      lab.innerHTML = `<input type="checkbox" ${picked.has(d.id) ? "checked" : ""}>
        <span class="${dotCls(d)}"></span>
        <div class="grow" style="flex:1"><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label)}</span>
          <div class="meta">${esc(devState(d))}${busy ? ` · in launch run “${esc(busy)}”` : ""}</div></div>`;
      lab.querySelector("input").onchange = ev => { ev.target.checked ? picked.add(d.id) : picked.delete(d.id); drawProject(); };
      wrap.appendChild(lab);
    }
  };
  const drawProject = () => {
    const ps = okProjects();
    if (!proj || !ps.includes(proj)) {
      // Prefer a project that already targets these devices by default.
      proj = ps.find(p => devs().every(d => defaultIds(p).includes(d.id))) || ps[0] || null;
      build = "";
    }
    $("lmProject").innerHTML = ps.length ? ps.map(p => `<option value="${esc(p.id)}" ${p === proj ? "selected" : ""}>${esc(p.name)}</option>`).join("")
      : `<option value="">${picked.size ? "No project deploys to all of these devices" : "Tick a device first"}</option>`;
    $("lmProject").disabled = !ps.length;
    const mixed = new Set(devs().map(d => d.platform)).size > 1;
    $("lmProjNote").textContent = mixed ? "iOS and Android devices need different projects — add them separately." : "";
    drawLaunch(); loadBuilds();
  };
  const drawLaunch = () => {
    $("lmLaunch").innerHTML = "";
    const lr = launchRow(row); lr.style.padding = "0"; lr.style.borderBottom = "none";
    $("lmLaunch").appendChild(lr);
    $("lmAwakeNote").textContent = devs().some(d => d.platform === "ios")
      ? "iOS: launch args are passed as the app's command line; keep awake doesn't apply (set Auto-Lock → Never)." : "";
  };
  const loadBuilds = async () => {
    const my = ++seq;
    const sel = $("lmBuild");
    if (!proj) { sel.innerHTML = "<option value=''>—</option>"; sel.disabled = true; update(); return; }
    sel.innerHTML = "<option>Loading…</option>"; sel.disabled = true;
    let list = [];
    try {
      const r = await (await fetch(`/api/builds?project_id=${encodeURIComponent(proj.id)}&state=success&limit=200`)).json();
      list = (r.builds || []).filter(b => isInstallable(b) && !(proj.platform === "android" && isAab(b)));
    } catch(e) {}
    if (my !== seq) return;
    const latest = list[0];
    sel.innerHTML = `<option value="">Latest successful build when it runs${latest ? ` (now ${esc(latest.version_label || latest.created_iso)})` : " (none yet)"}</option>`
      + list.map(b => `<option value="${esc(b.id)}">${esc(buildOptionText(b))}</option>`).join("");
    if (build && !list.some(b => b.id === build)) sel.innerHTML += `<option value="${esc(build)}">build ${esc(build)} (no longer available)</option>`;
    sel.value = build || "";
    sel.disabled = false;
    update();
  };
  const update = () => {
    $("lmGo").disabled = !picked.size || !proj;
    $("lmGo").textContent = editing ? "Save" : picked.size > 1 ? `Add ${picked.size} devices` : "Add";
  };
  $("lmProject").onchange = () => { proj = PROJS.find(p => p.id === $("lmProject").value) || null; build = ""; loadBuilds(); };
  $("lmBuild").onchange = () => { build = $("lmBuild").value; };
  const close = () => { $("lnModal").style.display = "none"; seq++; };
  $("lmClose").onclick = close;
  $("lnModal").onclick = ev => { if (ev.target === $("lnModal")) close(); };
  $("lmRemove").onclick = () => { LN.entries.splice(editIdx, 1); close(); lnChanged(); };
  $("lmGo").onclick = () => {
    if (!proj) return;
    if (editing) {
      Object.assign(cur, lnFromRow(row, { device: cur.device, project_id: proj.id, build }));
    } else {
      for (const id of picked) LN.entries.push(lnFromRow(row, { device: id, project_id: proj.id, build }));
    }
    close(); lnChanged();
  };
  drawDevices(); drawProject();
  $("lnModal").style.display = "flex";
}
$("lnAdd").onclick = () => {
  if (!DEVS.length) { alert("No devices known yet — plug one in or add one over WiFi (Devices, above)."); return; }
  lnOpenModal(null);
};

// ---- runs -------------------------------------------------------------------- //
const RUN_ICON = { pending: "…", deploying: "⇣", running: "●", exited: "⏏", stopped: "■", failed: "✕", skipped: "–" };
const RUN_TEXT = { pending: "waiting", deploying: "deploying", running: "running", exited: "app exited",
                   stopped: "stopped", failed: "failed", skipped: "skipped" };
let LN_RUNS = { active: [], recent: [] }, lnShownRun = "", lnLinkedRun = null;
async function lnLoadRuns() {
  try { LN_RUNS = await (await fetch("/api/launch-runs")).json(); } catch(e) { return; }
  const n = LN_RUNS.active.length;
  $("mtLaunchBadge").style.display = n ? "inline" : "none";
  $("mtLaunchBadge").textContent = `● ${n}`;
  if (!lnVisible()) return;
  const wrap = $("lnRunsActive"); wrap.innerHTML = "";
  for (const r of LN_RUNS.active) wrap.appendChild(lnRunCard(r));
  // A finished run picked from the list (or one that just ended) stays open below.
  const shown = lnShownRun && !LN_RUNS.active.some(r => r.id === lnShownRun)
    ? (LN_RUNS.recent.find(r => r.id === lnShownRun)
       || (lnLinkedRun && lnLinkedRun.id === lnShownRun ? lnLinkedRun : null)) : null;
  $("lnRunView").innerHTML = "";
  if (shown) $("lnRunView").appendChild(lnRunCard(shown));
  const rec = $("lnRecent"); rec.innerHTML = "";
  const recent = LN_RUNS.recent.filter(r => r !== shown);
  if (!n && !recent.length && !shown) rec.innerHTML = '<div class="meta" style="padding:8px 0">No runs yet.</div>';
  if (recent.length) rec.innerHTML = '<div class="thead">Recent runs</div>';
  for (const r of recent) {
    const el = document.createElement("div"); el.className = "run-recent";
    const c = {};
    for (const e of r.entries) c[e.state] = (c[e.state] || 0) + 1;
    const sum = Object.entries(c).map(([k, v]) => `${RUN_ICON[k] || ""}${v} ${RUN_TEXT[k] || k}`).join(" · ");
    el.innerHTML = `<div class="grow"><b>${esc(r.name)}</b> <span class="meta">${esc(r.started_iso)}</span>
        <div class="meta" style="margin-top:0">${esc(r.stop_reason || "")} · ${esc(sum)}</div></div>
      <a href="/api/launch-runs/${r.id}/zip" title="Download every log of this run"><button class="sec">⤓ Logs</button></a>
      <button class="sec" data-a="rm" title="Delete this run and its logs">✕</button>`;
    el.querySelector(".grow").onclick = () => { lnShownRun = r.id; lnLoadRuns(); };
    el.querySelector('[data-a="rm"]').onclick = async () => {
      if (!confirm(`Delete the run “${r.name}” (${r.started_iso}) and its logs?`)) return;
      try { await api("DELETE", `/api/launch-runs/${r.id}`); lnLoadRuns(); } catch(e) { alert("Delete failed: " + e.message); }
    };
    rec.appendChild(el);
  }
}
function lnShowRun(id) { lnShownRun = id; }
// #run=<id>[&dev=<n>] (the project card's "Last deploy log"): open the run on
// the Launch tab and that device's log (the first device with one if no n).
async function lnOpenRunLink(id, idx) {
  switchMain("launch");
  let r;
  try { r = await api("GET", `/api/launch-runs/${id}`); }
  catch(e) { alert("That run's logs are gone (old runs are pruned): " + e.message); return; }
  lnLinkedRun = r; lnShownRun = id;
  await lnLoadRuns();
  const e = idx != null ? r.entries.find(x => x.idx === idx)
    : (r.entries.find(x => x.device_bytes) || r.entries[0]);
  if (e) lnOpenLog(r, e, e.device_bytes || e.state === "running" ? "device" : "deploy");
}
function lnRunCard(r) {
  const el = document.createElement("div"); el.className = "card";
  const live = r.state !== "done";
  const left = r.remaining_s;
  el.innerHTML = `
    <div class="run-head">
      <div style="min-width:0"><b>${esc(r.name)}</b>${r.build_id
          ? ` <a href="#build=${encodeURIComponent(r.build_id)}" class="hint" title="Open the build that deployed this">build log</a>` : ""}
        <span class="st-badge ${live ? (r.state === "stopping" ? "stopping" : "running") : ""}">${live ? (r.state === "stopping" ? "stopping…" : "● live") : "finished"}</span>
        <div class="meta">started ${esc(r.started_iso)}${live && left != null
          ? ` · auto-stop in <b>${fmtDur(left)}</b> (${fmtClock(r.deadline)})`
          : r.finished_iso ? ` · ended ${esc(r.finished_iso.slice(11))} · ${esc(r.stop_reason || "")}` : ""}</div></div>
      <span>
        ${live ? `<button class="sec" data-a="ext" title="Push the auto-stop back 15 minutes">+15 min</button>
                  <button class="danger" data-a="stop">■ Stop</button>` : `<button class="sec" data-a="hide">✕</button>`}
        <a href="/api/launch-runs/${r.id}/zip"><button class="sec" title="Download every log of this run">⤓ Logs</button></a>
      </span>
    </div>`;
  for (const e of r.entries) {
    const d = document.createElement("div"); d.className = "run-dev";
    const plat = e.platform === "ios" ? "iOS" : "Android";
    const launch = e.profile || (e.args ? "custom" : "no args");
    d.innerHTML = `
      <span class="st-badge ${e.state}">${RUN_ICON[e.state] || ""} ${RUN_TEXT[e.state] || e.state}</span>
      <div class="grow">
        <div><b>${esc(e.device_name)}</b> <span class="badge">${esc(e.kind_label || e.kind)}</span></div>
        <div class="ln-badges">
          <span class="badge proj">${esc(e.project_name)}</span><span class="badge plat">${plat}</span>
          <span class="badge build" title="${esc(e.commit_short || "")}">${esc(e.version_label || (r.settings.install ? "—" : "installed build"))}</span>
          <span class="badge" title="${esc(e.args || "")}">▶ ${esc(launch)}</span>
          ${e.keep_awake_minutes ? `<span class="badge awake">☀ ${e.keep_awake_minutes} min</span>` : ""}
        </div>
        ${e.note ? `<div class="meta">${esc(e.note)}</div>` : ""}
      </div>
      <span style="display:flex; flex-direction:column; gap:4px; flex:0 0 auto">
        ${e.device_bytes || (live && e.state === "running" && r.settings.capture_logs)
          ? `<button class="sec" data-log="device">📜 Log${e.device_bytes ? ` · ${fmtBytes(e.device_bytes)}` : ""}</button>` : ""}
        ${e.deploy_bytes ? `<button class="sec" data-log="deploy">Deploy log</button>` : ""}
        ${e.crash_bytes ? `<button class="sec" data-log="crash" style="color:#fca5a5">Crash</button>` : ""}
      </span>`;
    d.querySelectorAll("[data-log]").forEach(b => b.onclick = () => lnOpenLog(r, e, b.dataset.log));
    el.appendChild(d);
  }
  const ext = el.querySelector('[data-a="ext"]');
  if (ext) ext.onclick = async () => { try { await api("POST", `/api/launch-runs/${r.id}/extend`, { minutes: 15 }); lnLoadRuns(); }
                                       catch(e) { alert("Couldn't extend: " + e.message); } };
  const stop = el.querySelector('[data-a="stop"]');
  if (stop) stop.onclick = async () => {
    if (!confirm(`Stop “${r.name}” now?` + (r.settings.stop_apps ? " The apps are stopped too." : ""))) return;
    stop.disabled = true;
    try { await api("POST", `/api/launch-runs/${r.id}/stop`); lnShownRun = r.id; lnLoadRuns(); }
    catch(e) { alert("Stop failed: " + e.message); stop.disabled = false; }
  };
  const hide = el.querySelector('[data-a="hide"]');
  if (hide) hide.onclick = () => { lnShownRun = ""; lnLoadRuns(); };
  return el;
}

// One device's log in a run: live tail while it runs, the saved file after.
let lnEs = null, lnLines = [], lnPending = [], lnFlushQ = false;
const LN_MAX_LINES = 2000;
function lnFlush() {
  lnFlushQ = false;
  if (!lnPending.length) return;
  const pre = $("lnLog");
  const near = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 60;
  lnLines.push(...lnPending); lnPending = [];
  if (lnLines.length > LN_MAX_LINES) lnLines = lnLines.slice(-LN_MAX_LINES);
  pre.textContent = lnLines.join("\n") + "\n";
  if (near) pre.scrollTop = pre.scrollHeight;
}
function lnOpenLog(r, e, kind) {
  if (lnEs) lnEs.close();
  lnLines = []; lnPending = [];
  const what = { device: "device log", deploy: "deploy log", crash: "crash buffer" }[kind];
  $("lnLogTitle").textContent = `${e.device_name} · ${what} · ${r.name}`;
  $("lnLogRaw").href = `/api/launch-runs/${r.id}/logs/${e.idx}/raw?kind=${kind}`;
  $("lnLog").textContent = "";
  $("lnLogState").textContent = "connecting…";
  $("lnLogCard").style.display = "block";
  $("lnLogCard").scrollIntoView({ behavior: "smooth" });
  lnEs = new EventSource(`/api/launch-runs/${r.id}/logs/${e.idx}?kind=${kind}`);
  lnEs.onopen = () => { $("lnLogState").textContent = "following live output (last ~256 KB; “full log” for everything)"; };
  lnEs.onmessage = m => { lnPending.push(m.data); if (!lnFlushQ) { lnFlushQ = true; requestAnimationFrame(lnFlush); } };
  lnEs.addEventListener("done", () => { lnFlush(); lnEs.close(); lnEs = null;
    $("lnLogState").textContent = "end of log" + (lnLines.length ? "" : " (empty)"); });
  lnEs.onerror = () => {};
}
$("lnLogClose").onclick = () => { if (lnEs) lnEs.close(); lnEs = null; $("lnLogCard").style.display = "none"; };
$("lnRunsRefresh").onclick = lnLoadRuns;

async function lnInit() {
  await lnLoadPlans();
  let last = ""; try { last = localStorage.getItem("ubs_ln_plan") || ""; } catch(e) {}
  lnLoadPlan(LN.plans.find(p => p.id === last) || null);
  let tab = "builds"; try { tab = localStorage.getItem("ubs_main_tab") || "builds"; } catch(e) {}
  if (location.hash === "#launch" || location.hash.startsWith("#run=")) tab = "launch";
  if (location.hash === "#storage") tab = "storage";
  if (location.hash.startsWith("#build=")) tab = "builds";
  switchMain(tab);
  if (location.hash.startsWith("#run=")) openBuildFromHash();
  lnLoadRuns();
}
let lnPollN = 0;   // every 3 s on the Launch tab, every 15 s elsewhere (tab badge)
setInterval(() => { if (lnVisible() || ++lnPollN % 5 === 0) lnLoadRuns(); }, 3000);
setInterval(() => { if (lnVisible() && $("lnModal").style.display === "none") lnResolve(); }, 15000);

function esc(s){ return (s||"").replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
loadLaunchProfiles().then(loadProjects).then(async () => { await loadDevices(); lnInit(); loadProjectStatus(false); openBuildFromHash(); });
// ---- host utilisation bar (sticky, top of page) -------------------------- //
// CPU / memory / disk of the build machine with ~10 min sparklines. The pill
// sums it up: how much headroom is there for another build or project?
function fmtBytes(n){
  if (n == null) return "?";
  const u = ["B","KB","MB","GB","TB"]; let i = 0;
  while (n >= 1000 && i < u.length-1) { n /= 1000; i++; }
  return (n >= 100 || i === 0 ? n.toFixed(0) : n.toFixed(1)) + " " + u[i];
}
function lvlClass(p, mid, hi){ return p == null ? "" : p >= hi ? "lvl-hi" : p >= mid ? "lvl-mid" : "lvl-ok"; }
function sparkPoints(vals, scale){
  const v = vals.slice(-120), n = v.length;
  if (n < 2) return "";
  return v.map((y, i) => y == null ? null :
      `${(i/(n-1)*100).toFixed(1)},${(20 - Math.min(100, y*scale)/100*19 - .5).toFixed(1)}`)
    .filter(Boolean).join(" ");
}
function setMeter(id, pct, label, caption, series, lv, extra){
  const el = $(id);
  el.className = "hm " + lv;
  el.querySelector(".hm-v").textContent = label;
  el.querySelector(".hm-cap").textContent = caption || "";
  el.querySelector(".hm-bar > div").style.width = (pct == null ? 0 : Math.min(100, pct)) + "%";
  el.querySelector("polyline.m").setAttribute("points", sparkPoints(series, 1));
  const b = el.querySelector("polyline.b");
  if (b) b.setAttribute("points", extra ? sparkPoints(extra.vals, extra.scale) : "");
}
function avgLast(vals, n){
  const v = vals.slice(-n).filter(x => x != null);
  return v.length ? v.reduce((a,b) => a+b, 0) / v.length : null;
}
async function refreshHost(){
  if (document.hidden) return;
  const bar = $("hostBar");
  let h;
  try { const r = await fetch("/api/host"); if (!r.ok) throw 0; h = await r.json(); }
  catch(e){ bar.classList.add("stale"); bar.title = "Host stats unavailable"; return; }
  bar.classList.remove("stale");
  const n = h.now, s = h.series, cores = n.cores || 1;
  const cpu = n.cpu, mem = n.mem || {}, disks = n.disks || [];
  const fullest = disks.reduce((a, d) => (!a || (d.pct||0) > (a.pct||0)) ? d : a, null);
  // CPU: dashed line = the build's own process tree, as a share of the whole machine.
  const pctTxt = p => p == null ? "–" : `${Math.round(p)}%`;
  const bshare = n.build ? `build ${Math.round(n.build.cpu / cores)}%` : (n.load ? `load ${n.load[0].toFixed(1)}/${cores}` : "");
  setMeter("hmCpu", cpu, pctTxt(cpu), bshare, s.cpu, lvlClass(cpu, 70, 90),
           {vals: s.build_cpu, scale: 1 / cores});
  const swapped = mem.swap_used > 256e6;
  setMeter("hmMem", mem.pct, pctTxt(mem.pct),
           `${fmtBytes(mem.used)} / ${fmtBytes(mem.total)}` + (swapped ? " · swap" : ""),
           s.mem, lvlClass(mem.pct + (swapped ? 10 : 0), 75, 90));
  setMeter("hmDisk", fullest && fullest.pct, pctTxt(fullest && fullest.pct),
           fullest ? `${fmtBytes(fullest.free)} free · breakdown ›` : "",
           s.disk, lvlClass(fullest && fullest.pct, 80, 92));

  // Headroom verdict: CPU averaged over the last minute (a burst isn't "full"),
  // memory as-is, and swapping counts as memory pressure.
  const cpu1m = avgLast(s.cpu, Math.round(60 / (h.interval_s || 3))) ?? cpu;
  const memScore = (mem.pct || 0) + (swapped ? 10 : 0);
  const score = Math.max(cpu1m || 0, memScore, (fullest && fullest.pct >= 95) ? 100 : 0);
  const pill = $("hbPill");
  pill.className = "hb-pill " + lvlClass(score, 65, 88);
  pill.textContent = score >= 88 ? "Saturated" : score >= 65 ? "Busy" : "Headroom";
  pill.title = `CPU 1-min avg ${cpu1m == null ? "?" : Math.round(cpu1m) + "%"}, memory ${Math.round(mem.pct||0)}%`
             + (swapped ? ", swapping" : "") + (h.building ? ` — building ${h.build_project}` : "")
             + (h.queued ? `, ${h.queued} queued` : "");

  // Detail panel (tap the bar).
  const rows = [];
  const row = (k, v) => rows.push(`<div class="st-row"><span class="k">${k}</span><span class="v">${v}</span></div>`);
  if (n.load) row("Load", `${n.load.map(x => x.toFixed(2)).join(" / ")} <span class="subj">(1/5/15 min, ${cores} cores)</span>`);
  row("CPU 1 min", cpu1m == null ? "?" : `${Math.round(cpu1m)}% avg`);
  row("Memory", `${fmtBytes(mem.used)} of ${fmtBytes(mem.total)} · ${fmtBytes(mem.available)} available`);
  if (mem.swap_total) row("Swap", `${fmtBytes(mem.swap_used)} of ${fmtBytes(mem.swap_total)}`
                            + (swapped ? ' <span class="badge amber">swapping</span>' : ""));
  if (n.io) row("Disk I/O", `read ${fmtBytes(n.io.read_bps)}/s · write ${fmtBytes(n.io.write_bps)}/s`);
  if (n.build) {
    const b = n.build;
    row("Build", `${esc(h.build_project)}: ${Math.round(b.cpu)}% CPU (${(b.cpu/100).toFixed(1)} of ${cores} cores) · `
        + `${fmtBytes(b.rss)} · ${b.count} procs`
        + (b.top && b.top.length ? `<br><span class="subj">${b.top.map(t => `${esc(t.name)} ${Math.round(t.cpu)}%`).join(", ")}</span>` : ""));
  } else if (h.building) {
    row("Build", `${esc(h.build_project)} running` + (h.psutil ? "" : ' <span class="subj">(install psutil for per-build stats)</span>'));
  } else {
    row("Build", h.queued ? `${h.queued} queued` : "idle");
  }
  for (const d of disks)
    row("Volume", `<span class="sha">${esc(d.path)}</span> ${Math.round(d.pct)}% · ${fmtBytes(d.free)} free of ${fmtBytes(d.total)}`);
  const hr = HD && HD.report;
  const hdg = hr ? Object.values(hr.groups || {}) : [];
  const hdRecl = hdg.reduce((a, x) => a + (x.reclaimable || 0), 0);
  const hdUnused = hdg.reduce((a, x) => a + (x.unused || 0), 0);
  row("Storage", (HD && HD.state === "scanning" ? "measuring… " : "")
      + (hr ? `${fmtBytes(hdRecl)} reclaimable` + (hdUnused ? ` · ${fmtBytes(hdUnused)} unused installs/caches` : "")
              + ` <span class="subj">(scanned ${ago(hr.measured_at)})</span>`
            : '<span class="subj">not scanned yet</span>')
      + `<br><span style="display:inline-flex; gap:6px; margin-top:4px">
          <button class="sec" data-storage="open" style="padding:4px 10px; font-size:12px">${hr ? "Breakdown & cleanup →" : "Scan disk →"}</button>
          <button class="sec" data-storage="logs" style="padding:4px 10px; font-size:12px">Clear logs</button></span>`);
  if (!h.psutil) row("", '<span class="subj">psutil not installed — CPU is estimated from load average; no I/O or per-build stats.</span>');
  $("hbDetail").innerHTML = rows.join("");
}
(() => {
  // Starts collapsed (just the three meters) on every load; tap to expand.
  // Scrolling the page folds it back up so it never sits over the content.
  const bar = $("hostBar");
  let openedAtY = 0;
  const setOpen = open => {
    bar.setAttribute("aria-expanded", String(open));
    openedAtY = window.scrollY;
  };
  const toggle = () => setOpen(bar.getAttribute("aria-expanded") !== "true");
  window.addEventListener("scroll", () => {
    if (bar.getAttribute("aria-expanded") === "true" && Math.abs(window.scrollY - openedAtY) > 60)
      setOpen(false);
  }, {passive: true});
  bar.addEventListener("click", e => {
    const b = e.target.closest("[data-storage]");
    if (b) { e.stopPropagation(); b.dataset.storage === "logs" ? $("clearLogs").click() : openStorage(); return; }
    if (e.target.closest("#hmDisk")) { e.stopPropagation(); openStorage(); return; }
    toggle();
  });
  bar.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshHost(); });
})();
refreshHost();
setInterval(refreshHost, 3000);
refreshStatus();
setInterval(refreshStatus, 4000);  // keep the page live without a reload
setInterval(() => { if ($("picker").style.display === "none" && $("devPanel").style.display === "none"
                         && $("lnModal").style.display === "none") loadDevices(); }, 15000);
</script>
</body>
</html>
"""