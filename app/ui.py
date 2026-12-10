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
  .inh { display:flex; align-items:center; gap:6px; margin:6px 0 2px; font-size:12px; opacity:.8; font-weight:400; }
  .inh input { width:auto; margin:0; }
  .inherited { opacity:.55; }
  .gset-row { border-top:1px solid #222733; padding:6px 0; }
  .scr-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(170px, 1fr)); gap:10px; margin:6px 0; }
  .scr-tile { background:#151922; border:1px solid #2a3040; border-radius:10px; padding:6px; cursor:pointer;
              display:flex; flex-direction:column; gap:4px; min-width:0; }
  .scr-tile img { width:100%; aspect-ratio:var(--ar, 9/16); object-fit:contain; background:#000; border-radius:6px; }
  .scr-tile.wide { grid-column:span 2; }       /* a landscape screen gets two columns */
  .scr-tile .scr-name { font-weight:600; font-size:13px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .scr-tile .scr-sub { font-size:11px; opacity:.7; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .scr-tile.stale img { opacity:.45; }
  .rv-box { max-width:1400px !important; width:96vw; max-height:92vh; display:flex; flex-direction:column; }
  .rv-grid { display:grid; grid-template-columns:minmax(180px, 26%) minmax(240px, 30%) 1fr; gap:14px; min-height:0; flex:1; }
  .rv-grid > div { min-width:0; min-height:0; }
  .rv-img { width:100%; max-height:74vh; object-fit:contain; background:#000; border-radius:10px; }
  .rv-kv { display:grid; grid-template-columns:auto 1fr; gap:3px 10px; font-size:13px; margin-top:6px; }
  .rv-kv b { opacity:.65; font-weight:500; }
  .rv-kv span { overflow-wrap:anywhere; }
  .rv-ctl { display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }
  .rv-ctl button { flex:1 1 45%; padding:9px 10px; font-size:14px; }
  #rvLog { height:64vh; max-height:64vh; overflow:auto; margin:6px 0 0; font-size:11.5px; white-space:pre-wrap; word-break:break-all; }
  @media (max-width:900px){ .rv-grid { grid-template-columns:1fr; } #rvLog { height:40vh; } .rv-img { max-height:50vh; } }
  .gset-row .inh { opacity:1; font-size:14px; }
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
  .progfill.idle { opacity:.35; }          /* no average yet: elapsed only */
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
  .da-head { display:flex; align-items:center; gap:8px; }
  .da-head button { margin-left:auto; padding:3px 9px; font-size:12px; }
  .da-line { font-size:13px; margin:4px 0; overflow-wrap:anywhere; }
  .da-line a { color:#93c5fd; }
  .da-app { border:1px solid #2a2f3a; border-radius:8px; padding:8px 10px; margin-top:8px; }
  .da-app .da-title { display:flex; align-items:center; gap:6px; flex-wrap:wrap; font-weight:600; }
  .da-app .row { margin-top:8px; flex-wrap:wrap; gap:6px; }
  .da-app .row button { padding:5px 10px; font-size:12px; flex:0 0 auto; }
  .da-ver { font-family:ui-monospace,Menlo,monospace; color:#e5e7eb; }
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
  /* merge resolver */
  .mr-box { max-width:860px; max-height:90vh; }
  .mr-file { border:1px solid #2a2f3a; border-radius:10px; padding:10px; margin-top:10px; }
  .mr-file h3 { margin:0 0 6px; font-size:14px; overflow-wrap:anywhere; }
  .mr-hunk { margin-top:8px; border-top:1px dashed #2a2f3a; padding-top:8px; }
  .mr-ctx, .mr-side { font:12px/1.35 ui-monospace, SFMono-Regular, Menlo, monospace; white-space:pre-wrap;
                      word-break:break-word; margin:0; padding:6px 8px; border-radius:6px;
                      height:auto; max-height:40vh; overflow:auto; border:1px solid #1a1d24; }
  .mr-ctx { color:#9ca3af; background:#0b0d12; }
  .mr-sides { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin:4px 0; }
  @media (max-width:640px){ .mr-sides { grid-template-columns:1fr; } }
  .mr-side { background:#0b0d12; border:2px solid transparent; cursor:pointer; min-height:22px; }
  .mr-side.ours { box-shadow:inset 3px 0 #3b82f6; } .mr-side.theirs { box-shadow:inset 3px 0 #a855f7; }
  .mr-side.picked { border-color:#22c55e; }
  .mr-side .mr-lab { display:block; font-family:system-ui, sans-serif; font-size:11px; opacity:.7; margin-bottom:2px; }
  .mr-picks { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
  .mr-picks button { padding:4px 9px; font-size:12px; }
  .mr-picks button.on { background:#14532d; border-color:#22c55e; color:#dcfce7; }
  /* build info modal */
  .bi-box { max-width:560px; }
  .bi-kv { display:grid; grid-template-columns:auto 1fr; gap:7px 14px; font-size:13px; margin-top:12px; }
  .bi-kv > b { opacity:.6; font-weight:500; white-space:nowrap; }
  .bi-kv > span { overflow-wrap:anywhere; min-width:0; }
  .bi-kv code { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px;
                background:#222733; padding:1px 6px; border-radius:5px; }
  .bi-subj { display:block; margin-top:3px; color:#e5e7eb; }
  .bi-kv .hint { opacity:.6; font-size:12px; }
  .bi-subj + .hint { display:block; }
  .bi-commits { margin:4px 0 0; padding-left:16px; font-size:12px; }
  .bi-commits li { margin:2px 0; }
  .bi-tag { margin-top:14px; padding-top:12px; border-top:1px solid #2a2f3a; }
  .bi-tag .row { display:flex; gap:8px; align-items:center; }
  .bi-tag input[type=text] { flex:1; min-width:0; }
  .bi-tag .toggle { margin-top:10px; font-size:13px; }
  .bi-acts { display:flex; flex-wrap:wrap; gap:8px; margin-top:16px; padding-top:12px; border-top:1px solid #2a2f3a; }
  .bi-acts button { flex:1 1 140px; }
  .bi-acts a { flex:1 1 140px; display:flex; }
  .bi-acts a button { flex:1; }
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
  /* Background jobs (deletions) — app/jobs.py */
  #jobsBar { display:flex; flex-direction:column; gap:6px; margin-bottom:10px; }
  #jobsBar:empty { display:none; }
  .job { background:#1a1d24; border:1px solid #2a2f3a; border-radius:10px; padding:8px 10px; font-size:14px; }
  .job.job-failed { border-color:#7f1d1d; }
  .job-head { display:flex; align-items:center; gap:8px; }
  .job-head .job-title { font-weight:600; flex:1; min-width:0; }
  .job-head button { padding:2px 8px; font-size:13px; background:transparent; opacity:.7; }
  .job-bar { height:4px; background:#2a2f3a; border-radius:4px; margin-top:6px; overflow:hidden; }
  .job-bar > div { height:100%; background:#60a5fa; transition:width .4s; }
  /* ⚙ Edit / ⧉ Duplicate next to a target's Build: same height, icon only. */
  .head-btns { display:flex; gap:6px; flex:0 0 auto; align-items:center; }
  button.icon-btn { padding:8px 11px; flex:0 0 auto; font-size:15px; line-height:1.2; min-width:38px; }
  /* ▶ Launch on target cards: just ▶ on a phone, so the target's name keeps its room */
  @media (max-width:560px){ .ql-lbl { display:none; } [data-act="launch"]:has(.ql-lbl) { padding:8px 11px; min-width:38px; } }
  .peer-card .pc-btns button.icon-btn { padding:7px 10px; }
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
  /* Project (repo) -> Branch -> Target hierarchy */
  .proj-section { border:1px solid #2a2f3a; border-radius:14px; margin:12px 0; padding:8px 10px 4px;
                  background:#14171d; }
  .peer-card { padding:10px 12px; }
  /* A paired machine's targets inside a project: a dashed block per machine. */
  .remote-list:empty { display:none; }
  .remote-list { margin:4px 0 6px; }
  .peer-proj { border-style:dashed; border-color:#334055; background:#12151b; margin:8px 0; }
  .peer-proj .branch { margin-left:4px; }
  .remote-only { border-style:dashed; }
  .peer-machine { padding:10px 12px; }
  .peer-machine .sec-head a { font-size:13px; white-space:nowrap; }
  .peer-machine .tprog { margin:6px 0 0; }
  .peer-card .btn-row { margin-top:8px; }
  .remote-note { color:#93c5fd; opacity:.9; margin-bottom:6px; }
  .peer-card .proj-name { font-weight:600; }
  .peer-card .pc-lines { font-size:13px; margin-top:6px; }
  .peer-card .pc-lines > div { margin-top:2px; }
  .peer-card .pc-btns { display:flex; gap:6px; flex:0 0 auto; }
  .peer-card .pc-btns button { padding:7px 14px; font-size:14px; }
  .dot-on { color:#22c55e; } .dot-off { color:#6b7280; } .dot-warn { color:#f59e0b; }
  .mc-row { display:flex; align-items:center; gap:8px; flex-wrap:wrap; padding:8px 0; border-top:1px solid #2a2f3a; }
  .mc-row:first-child { border-top:0; }
  .mc-row .mc-name { font-weight:600; }
  .mc-row .mc-grow { flex:1; min-width:140px; }
  .mc-row button { padding:7px 12px; font-size:14px; }
  .sec-glance { margin:4px 0 6px; font-size:13px; }
  .sec-glance .glance-row { display:flex; gap:6px; align-items:center; flex-wrap:wrap; }
  .sec-glance .glance-row button { padding:4px 10px; font-size:13px; }
  .sec-glance .glance-fail { margin-top:4px; }
  .sec-head { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }
  .sec-head .collapser { font-size:17px; font-weight:700; padding:4px 2px; }
  .sec-tools { display:flex; gap:6px; }
  .sec-repo { margin:0 0 4px 22px; font-size:12px; }
  .branch { margin:6px 0 10px 8px; padding-left:10px; border-left:2px solid #2f3646; }
  .branch-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; font-size:14px; margin:4px 0 2px; }
  .branch-head .bname { font-family:ui-monospace,Menlo,monospace; font-weight:600; }
  .branch-head button { padding:3px 9px; font-size:12px; margin-left:auto; }
  .branch > .card { margin:6px 0; }
  .badge.def { font-family:ui-monospace,Menlo,monospace; background:#1f2937; color:#d1d5db; }
  .badge.def.amber { background:#78350f; color:#fde68a; }
  .badge.def.bad { background:#7f1d1d; color:#fecaca; }
  .badge.folder { background:#1c2433; color:#9fb3d1; }
  .badge.folder.shared { background:#123044; color:#7dd3fc; }
  .ed-sec { font-weight:700; font-size:13px; text-transform:uppercase; letter-spacing:.04em; opacity:.7;
            margin:18px 0 2px; padding-top:8px; border-top:1px solid #2a2f3a; }
  .ed-sec:first-of-type { border-top:0; }
  .st-alert { margin-top:6px; padding:7px 9px; border-radius:8px; font-size:12px;
              background:#3b2a0b; color:#fde68a; }
  .st-alert.red { background:#3f1212; color:#fecaca; }
  .st-alert button { padding:4px 9px; font-size:12px; margin-left:6px; }
  .st details summary { cursor:pointer; opacity:.7; font-size:12px; padding:2px 0; }
  .st ul { margin:4px 0 0 0; padding-left:18px; font-size:12px; }
  .sc-list { list-style:none; margin:4px 0 0; padding:0; font-size:12px; }
  .sc-list li { padding:2px 0; display:grid; grid-template-columns:16px 1fr; gap:4px; }
  .sc-list .w { font-weight:600; }
  .sc-ok { color:#86efac; } .sc-info { color:#93c5fd; } .sc-warn { color:#fbbf24; } .sc-bad { color:#fca5a5; }
  pre.sc-log { max-height:30vh; overflow:auto; font-size:11px; margin:6px 0 0; white-space:pre-wrap; }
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
  .badge.machine { background:#1f2937; color:#d1d5db; border:1px solid #374151; }
  .run-machine { font-size:12px; color:#9ca3af; padding:8px 2px 2px; border-top:1px solid #222733; }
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
  /* ---- settings ---- */
  .st-group { padding:8px 14px 12px; }
  .st-group > summary { cursor:pointer; font-weight:700; font-size:15px; padding:4px 0; }
  .st-field { margin-top:12px; }
  .st-field > label { display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin:0 0 4px; }
  .st-field .hint { display:block; margin-top:3px; }
  .st-field .row { gap:6px; align-items:center; }
  .st-field .row { flex-wrap:nowrap; }
  .st-field .row input { flex:1 1 auto; min-width:0; }
  .st-field .row button { flex:0 0 auto; padding:7px 10px; font-size:13px; min-width:0; }
  @media (max-width:700px){ .st-field .row button { padding:7px 8px; font-size:12px; } }
  .st-tag { font-size:10px; padding:1px 6px; border-radius:8px; background:#3f2d0a; color:#fcd34d; font-weight:600; }
  .st-tag.set { background:#0f3a24; color:#86efac; }
  .st-tag.dirty { background:#1e3a8a; color:#bfdbfe; }
  .st-check { display:flex; gap:8px; align-items:center; margin-top:12px; }
  .st-check input { width:20px; height:20px; flex:0 0 auto; }
  .st-ks { display:grid; grid-template-columns:2fr 1fr 1fr auto auto; gap:6px; align-items:center; margin-top:6px; }
  .st-ks input { padding:7px 8px; font-size:13px; }
  .st-ks button { padding:6px 9px; font-size:12px; }
  /* ---- config files editor ---- */
  .cf-list { display:flex; flex-direction:column; gap:4px; margin-top:8px; }
  .cf-item { display:flex; gap:8px; align-items:baseline; padding:7px 10px; border-radius:8px; cursor:pointer;
             background:rgba(255,255,255,.03); border:1px solid transparent; }
  .cf-item:hover { background:rgba(255,255,255,.07); }
  .cf-item.on { border-color:#3b82f6; background:rgba(59,130,246,.12); }
  .cf-item b { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:13px; }
  .cf-item .meta { margin-left:auto; white-space:nowrap; }
  .cf-ed { margin-top:10px; }
  .cf-ed textarea { width:100%; box-sizing:border-box; min-height:420px; resize:vertical; tab-size:2;
                    font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12.5px; line-height:1.45;
                    white-space:pre; overflow:auto; }
  .cf-bar { display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-top:6px; }
  .cf-bar button { padding:7px 12px; font-size:13px; }
  .cf-warn { font-size:12px; color:#fcd34d; margin-top:4px; }
  .ks-pw { display:grid; grid-template-columns:1fr 1fr auto; gap:6px; align-items:end; margin-top:6px; }
  .ks-pw input { min-width:0; }
  @media (max-width:700px){ .st-ks { grid-template-columns:1fr 1fr; } .st-ks .st-ks-path { grid-column:1 / -1; } }
  .st-bar { position:sticky; bottom:0; background:#0f1115ee; padding:10px 0; display:flex; gap:8px; align-items:center; z-index:5; }
  .st-bar button { flex:0 0 auto; }
  .st-banner { background:#3f2d0a; color:#fde68a; border-radius:10px; padding:10px 12px; margin-bottom:12px; font-size:14px; }
  .st-banner button { margin-left:8px; padding:6px 12px; font-size:13px; }
  /* ---- loading indicators ---- */
  .spin { display:inline-block; width:14px; height:14px; border:2px solid #ffffff33; border-top-color:#93c5fd;
          border-radius:50%; animation:spin .7s linear infinite; vertical-align:-2px; }
  .spin.big { width:34px; height:34px; border-width:3px; }
  @keyframes spin { to { transform:rotate(360deg); } }
  #busyBar { position:fixed; top:0; left:0; right:0; height:3px; z-index:100; display:none; overflow:hidden; background:#1e3a8a55; }
  #busyBar::after { content:""; position:absolute; top:0; bottom:0; width:30%; background:#60a5fa;
                    animation:busy 1s ease-in-out infinite; }
  @keyframes busy { from { left:-30%; } to { left:100%; } }
  body.busy, body.busy button { cursor:progress; }
  .pb-load { position:absolute; inset:0; display:flex; flex-direction:column; gap:10px; align-items:center; justify-content:center;
             background:#1a1d24ee; z-index:10; border-radius:14px; font-size:13px; }
  .pb-spin { position:absolute; top:50%; left:50%; margin:-17px 0 0 -17px; z-index:4; display:none; }
  /* ---- playback view ---- */
  .pb-box { position:relative; max-width:1500px !important; width:97vw; max-height:95vh; display:flex; flex-direction:column; gap:8px; }
  /* Tiles share a row's width in proportion to their video's aspect ratio (--ar,
     set from the video itself), so a row's tiles are the same height whatever
     mix of portrait and landscape it holds; --pb-h caps that height. */
  .pb-tiles { --pb-h:min(44vh, 520px); display:flex; flex-wrap:wrap; justify-content:center; align-items:flex-start;
              gap:8px; overflow:auto; min-height:0; flex:1 1 auto; }
  .pb-tile { --ar:9/16; flex:var(--ar-n, .5625) 1 calc(200px * var(--ar-n, .5625) + 4px); max-width:calc(var(--pb-h) * var(--ar-n, .5625) + 4px);
            background:#0b0d12; border:2px solid #222733; border-radius:10px; overflow:hidden; display:flex; flex-direction:column; min-width:0; transition:border-color .15s; }
  .pb-tile.hot { border-color:#ef4444; }
  .pb-tile.hot.warn { border-color:#f59e0b; }
  .pb-tile-h { display:flex; justify-content:space-between; gap:6px; padding:4px 8px; font-size:12px; background:#151820; }
  .pb-tile-h b { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .pb-vid { position:relative; background:#000; display:flex; align-items:center; justify-content:center; width:100%; aspect-ratio:var(--ar); max-height:var(--pb-h); }
  .pb-vid video, .pb-vid img { width:100%; height:100%; object-fit:contain; display:block; }
  .pb-vid img { position:absolute; inset:0; display:none; }
  #pbLive.on { background:#b91c1c; color:#fff; }
  .pb-age { position:absolute; top:6px; left:8px; z-index:4; font-size:10px; padding:1px 6px; border-radius:6px;
            background:#000a; color:#fca5a5; display:none; }
  .pb-ov { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; text-align:center;
           padding:10px; font-size:12px; color:#9ca3af; background:#000c; }
  .pb-hot { position:absolute; left:0; right:0; bottom:0; font-size:11px; padding:3px 8px; color:#fecaca; background:#450a0acc;
            white-space:nowrap; overflow:hidden; text-overflow:ellipsis; pointer-events:none; }
  .pb-hot:empty { display:none; }
  .pb-transport { display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
  .pb-transport button { padding:7px 12px; font-size:14px; }
  .pb-transport select { width:auto; padding:6px; }
  .pb-transport .toggle { margin:0; font-size:12px; }
  .pb-time { font-variant-numeric:tabular-nums; font-size:13px; }
  .pb-track { display:grid; grid-template-columns:minmax(70px, 130px) 1fr; gap:0 8px; user-select:none; -webkit-user-select:none; }
  .pb-labels > div, .pb-lanes > .pb-row { height:18px; line-height:18px; font-size:11px; }
  .pb-labels > div { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; opacity:.8; cursor:pointer; }
  .pb-labels > div.sel { opacity:1; font-weight:700; color:#93c5fd; }
  .pb-lanes { position:relative; cursor:pointer; touch-action:none; }
  .pb-row { position:relative; border-bottom:1px solid #1a1d24; }
  .pb-axis { position:relative; height:16px !important; font-size:10px; opacity:.55; }
  .pb-axis span { position:absolute; top:0; transform:translateX(-50%); white-space:nowrap; }
  .pb-alive { position:absolute; top:7px; height:4px; background:#2a2f3a; border-radius:2px; }
  .pb-seg { position:absolute; top:5px; height:8px; background:#1d4ed8aa; border-radius:3px; }
  .pb-seg.bad { background:repeating-linear-gradient(45deg,#1d4ed8aa 0 4px,#7f1d1daa 4px 8px); }
  .pb-m { position:absolute; top:1px; height:16px; min-width:3px; border-radius:2px; margin-left:-1px; opacity:.9; }
  .pb-m.crash { background:#ff2d55; min-width:5px; margin-left:-2px; z-index:3; }
  .pb-m.exception { background:#ef4444; z-index:2; }
  .pb-m.error { background:#f97316; z-index:1; }
  .pb-m.warning { background:#eab308; opacity:.55; top:5px; height:8px; }
  .pb-m.end { background:#e5e7eb; width:2px; min-width:2px; }
  .pb-m.sel { outline:2px solid #fff; }
  .pb-head { position:absolute; top:0; bottom:0; width:2px; background:#60a5fa; pointer-events:none; z-index:5; box-shadow:0 0 6px #60a5fa; }
  .pb-mk { font-size:12px; background:#151820; border-radius:8px; padding:6px 10px; display:none; white-space:pre-wrap; word-break:break-word; max-height:14vh; overflow:auto; }
  .pb-logbar { display:flex; gap:6px; align-items:center; flex-wrap:wrap; font-size:12px; }
  .pb-logbar input[type=text] { flex:1; min-width:140px; padding:5px 8px; }
  .pb-logbar .toggle { margin:0; }
  .pb-tab { padding:4px 9px; font-size:12px; background:#2a2f3a; }
  .pb-tab.sel { background:#3b82f6; }
  pre.pb-log { position:relative; height:22vh; margin:0; font-size:11.5px; padding:8px; flex:0 0 auto; }
  .pb-log div { cursor:pointer; min-height:1.2em; }
  .pb-log div:hover { background:#ffffff0d; }
  .pb-log .fut { opacity:.35; }
  .pb-log .now { background:#1e3a8a66; }
  .pb-log .k-err { color:#fdba74; } .pb-log .k-exc { color:#fca5a5; } .pb-log .k-crash { color:#ff6b81; font-weight:700; }
  .pb-log .hid { color:#6b7280; font-style:italic; }
  @media (max-width:700px){ .pb-tiles { --pb-h:30vh; } pre.pb-log { height:18vh; } }
  /* "Unlock the device" countdown: pinned to the bottom of the screen while a
     deploy waits for a locked device; the bar drains to the lockout. */
  .unlock-wrap { position:fixed; left:0; right:0; bottom:12px; z-index:900; display:flex;
                 flex-direction:column; align-items:center; gap:8px; padding:0 12px; pointer-events:none; }
  .unlock { pointer-events:auto; display:block; width:100%; max-width:696px; text-decoration:none;
            background:#3b2a06; border:1px solid #b45309; color:#fde68a; border-radius:12px;
            padding:10px 12px; box-shadow:0 6px 24px rgba(0,0,0,.55); }
  .unlock .ul-top { display:flex; justify-content:space-between; align-items:baseline; gap:10px; }
  .unlock .ul-title { font-weight:600; font-size:14px; overflow-wrap:anywhere; }
  .unlock .ul-time { font-size:20px; font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .unlock .ul-sub { font-size:12px; opacity:.8; margin-top:2px; }
  .unlock .ul-bar { height:6px; margin-top:8px; border-radius:4px; overflow:hidden; background:rgba(0,0,0,.4); }
  .unlock .ul-bar > div { height:100%; width:100%; border-radius:4px; background:#f59e0b; }
  .unlock.urgent { background:#450a0a; border-color:#dc2626; color:#fecaca; animation:ulpulse 1s infinite; }
  .unlock.urgent .ul-bar > div { background:#ef4444; }
  @keyframes ulpulse { 50% { box-shadow:0 0 0 4px rgba(239,68,68,.35), 0 6px 24px rgba(0,0,0,.55); } }
  body.has-unlock { padding-bottom:120px; }
  /* Floating "current build": the running build, pinned to the bottom of the
     page on every tab for as long as it runs. Tap = jump to its live log. */
  .cur-float { pointer-events:auto; display:none; width:100%; max-width:696px; cursor:pointer;
               background:#111827; border:1px solid #1d4ed8; color:#dbeafe; border-radius:12px;
               padding:8px 12px; box-shadow:0 6px 24px rgba(0,0,0,.55); }
  .cur-float.show { display:block; }
  .cur-float .cf-top { display:flex; justify-content:space-between; align-items:baseline; gap:10px; font-size:13px; }
  .cur-float .cf-name { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .cur-float .cf-more { font-size:12px; opacity:.75; white-space:nowrap; }
  .cur-float .rowprog { margin-top:4px !important; }
  .cur-float .cf-row { display:block; color:inherit; text-decoration:none; }
  .cur-float .cf-row + .cf-row { border-top:1px solid #1e3a8a; margin-top:6px; padding-top:6px; }
  .cur-float .cf-host { font-weight:400; opacity:.8; }
  body.has-curfloat { padding-bottom:80px; }
  body.has-curfloat-multi { padding-bottom:140px; }
  body.has-curfloat.has-unlock { padding-bottom:190px; }
  /* In-progress build on its target row (local and other machines' targets). */
  .tprog { margin-top:6px; }
  .tprog .tp-head { font-size:12px; display:flex; gap:6px; align-items:baseline; flex-wrap:wrap; }
  .tprog .tp-head a { font-size:12px; }
  /* ---- Finished-build notifications (side stack) -------------------------
     One card per build this page watched finish; stays until dismissed. */
  #doneStack { position:fixed; top:84px; right:12px; z-index:45; width:320px; max-width:calc(100vw - 24px);
               display:flex; flex-direction:column; gap:8px; pointer-events:none; }
  #doneStack:empty { display:none; }
  .dn { pointer-events:auto; background:#111827; border:1px solid #2a2f3a; border-left:4px solid #22c55e;
        border-radius:10px; padding:9px 10px 10px 12px; box-shadow:0 6px 24px rgba(0,0,0,.55);
        font-size:13px; animation:dnIn .25s ease-out; }
  .dn[data-st="failed"], .dn[data-st="interrupted"] { border-left-color:#ef4444; }
  .dn[data-st="cancelled"] { border-left-color:#6b7280; }
  @keyframes dnIn { from { opacity:0; transform:translateX(24px); } to { opacity:1; transform:none; } }
  .dn-head { display:flex; align-items:center; gap:6px; }
  .dn-head .dn-name { font-weight:600; font-size:14px; flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .dn-head .dn-x { padding:0 6px; font-size:14px; background:transparent; opacity:.6; line-height:1.4; }
  .dn-head .dn-x:hover { opacity:1; }
  .dn-meta { display:flex; flex-wrap:wrap; gap:4px 6px; margin-top:5px; align-items:center; }
  .dn-meta .hint { font-size:12px; }
  .dn-acts { display:flex; gap:6px; margin-top:8px; }
  .dn-acts button { flex:1; padding:6px 8px; font-size:13px; border-radius:8px; }
  .dn-clear { pointer-events:auto; align-self:flex-end; padding:3px 10px; font-size:12px; border-radius:8px;
              background:#1f2937; opacity:.85; }
  @media (max-width:740px) { #doneStack { top:8px; right:8px; left:8px; width:auto; max-width:none; } }

  /* ---- Wide screens ---------------------------------------------------
     Below 1100px the page is the phone layout: one 720px column. Wider than
     that, the page uses the whole window: projects sit side by side (at least
     --projcol each, sharing the width), and card lists (targets in a branch,
     builds, launch plans, devices, settings groups) flow into columns of
     about --col each. The page still scrolls vertically. */
  :root { --col:520px; --projcol:560px; }
  @media (min-width:1100px) {
    body { max-width:none; }
    /* Projects side by side; inside a wide project column its targets flow
       into columns too. */
    #projects { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(var(--projcol), 100%), 1fr));
                column-gap:12px; align-items:start; }
    #projects > .proj-section { margin:0 0 12px; min-width:0; }
    #projects > .meta { grid-column:1 / -1; }
    #peerProjects { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(var(--col), 100%), 1fr));
                    column-gap:12px; align-items:start; }
    #peerProjects > h2, #peerProjects > .meta { grid-column:1 / -1; }
    .branch, #history, #allbuilds, #lnPlans, #stForm {
      display:grid; grid-template-columns:repeat(auto-fill, minmax(min(var(--col), 100%), 1fr));
      column-gap:12px; align-items:start; }
    .branch > .branch-head { grid-column:1 / -1; }
    #history > .meta, #allbuilds > .meta, #lnPlans > .meta { grid-column:1 / -1; }
    #history > .card, #allbuilds > .card, #lnPlans > .card, #stForm > .card { margin:0 0 12px; }
    #devices { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(380px, 100%), 1fr));
               column-gap:24px; }
    #devices > .meta { grid-column:1 / -1; }
    #devices > .dev:last-child { border-bottom:1px solid #222733; }
    /* Bars and one-off forms would only stretch, so they keep a readable width. */
    .maintabs, #groupBar, #buildFilters, #toggleAdd { max-width:960px; }
    #addPanel, #addDevPanel, #addVirtPanel, #paneSettings > .card, #paneStorage > .card,
    #paneStorage > details.card, #lnManifest { max-width:1200px; }
  }
</style>
</head>
<body>
  <div class="unlock-wrap" id="bottomDock">
    <div class="cur-float" id="curFloat" role="button" tabindex="0" title="Builds running here and on paired machines"></div>
    <div id="unlockWrap" style="display:contents" aria-live="polite"></div>
  </div>
  <div id="doneStack" aria-live="polite"></div>
  <h1>Unity build machine <span class="hint" id="nodeName" style="font-weight:400"></span></h1>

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

  <div class="card" id="tokenNag" style="display:none; border-color:#b45309">
    <b>Access token needed.</b> <span class="meta">This browser has no (or a wrong) token, so it can't start builds or change anything.</span>
    <button class="sec" id="tokenNagGo" style="margin-left:6px">Enter it in ⚙ Settings</button>
  </div>

  <div id="jobsBar" aria-live="polite"></div>

  <div class="logbar" style="margin-top:4px">
    <h2 style="margin:0"><button class="sec collapser" id="devToggle" aria-expanded="false" aria-controls="devSection">
      <span class="caret">▸</span> Devices <span class="hint" id="devSummary"></span></button></h2>
    <span>
      <select id="devHost" aria-label="Whose devices" title="Show and manage this machine's devices or a paired machine's"
        style="display:none; width:auto; padding:6px 8px; font-size:14px"></select>
      <button class="sec" id="toggleAddVirt" title="Create iOS Simulators / Android Emulators / Windows clients the server runs apps on">+ Sim / Emu</button>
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
  <div class="card" id="addVirtPanel" style="display:none">
    <b>Add a simulator / emulator / Windows client <span class="hint" id="avHostName"></span></b>
    <div class="meta" style="margin-top:6px">They run headless on the Mac. Runs (Launch tab, Build to…, Install)
      boot them when needed and shut them down at the end; only a few run at once, since each holds 1.5–3 GB of memory.
      iOS Simulators need a <b>Simulator build</b> (Build to… a simulator makes one); emulators take the normal APK
      (ARM64).</div>
    <div class="row" style="margin-top:6px">
      <div><label for="avPlat">Kind</label>
        <select id="avPlat"><option value="ios">iOS Simulator</option><option value="android">Android Emulator</option><option value="windows">Windows client</option></select></div>
      <div><label for="avCount">How many</label>
        <input id="avCount" type="number" min="1" max="8" value="1"></div>
    </div>
    <div id="avIos">
      <label for="avRuntime">iOS version</label><select id="avRuntime"></select>
      <label for="avType">Device</label><select id="avType"></select>
    </div>
    <div id="avAnd" style="display:none">
      <label for="avImage">System image</label><select id="avImage"></select>
      <label for="avProfile">Hardware</label><select id="avProfile"></select>
    </div>
    <div id="avWin" style="display:none" class="meta">A Windows client is a slot that runs a copy of this machine's
      Windows build (no install: it runs from the build's folder, with its own args and log). Give it a name like
      <i>Host</i> or <i>Client 2</i>; remove it from its device panel when you don't need it.</div>
    <label for="avName">Name <small class="hint">(several get numbered)</small></label>
    <input id="avName" type="text" autocomplete="off" data-auto="1">
    <div class="meta" id="avWhere"></div>
    <div class="btn-row"><button id="avCreate">Create</button></div>
    <div class="meta" id="avOut" style="white-space:pre-wrap"></div>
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

  <div class="logbar" id="groupBar" style="margin-top:8px; gap:8px; flex-wrap:wrap">
    <select id="groupSel" aria-label="Project" style="flex:1; min-width:180px"
      title="Show one project: its targets, builds, launch plans and runs"></select>
  </div>
  <div class="card" id="groupPanel" style="display:none"></div>
  <div class="card" id="branchPanel" style="display:none"></div>

  <div class="tabs maintabs" id="mainTabs" role="tablist">
    <button id="mtBuilds" class="active" role="tab">🔨 Builds</button>
    <button id="mtLaunch" role="tab">▶ Launch<span class="badge" id="mtLaunchBadge" style="display:none"></span></button>
    <button id="mtStorage" role="tab">💾 Storage</button>
    <button id="mtSettings" role="tab">⚙ Settings<span class="badge" id="mtSettingsBadge" style="display:none" title="A restart is needed">!</span></button>
  </div>

  <div id="paneBuilds">
  <div id="projects"></div>
  <div id="peerHold" hidden></div>
  <div id="peerProjects"></div>

  <button class="full sec" id="toggleAdd" title="Clone a repo the server doesn't have yet. For another build of a repo you already have, use + Target on its project.">+ New project (another repo)</button>

  <div class="card" id="addPanel" style="display:none">
    <h2>New project</h2>
    <div class="meta">A project is one repo. Adding a dev / release / Quest build of a repo that's already here?
      Use <b>+ Target</b> on that project instead: it can build in the existing folder, no new clone.</div>
    <div class="tabs">
      <button id="tabClone" class="active">Clone from Gitea</button>
      <button id="tabBrowse">Browse this machine</button>
    </div>

    <div id="clonePane">
      <label>Project name <small class="hint">(the repo's section; defaults to the repo's name, rename any time in ⚙ Project)</small></label>
      <input id="cloneProject" type="text" placeholder="MyGame">
      <label>First target's name <small class="hint">(also names its clone folder; the target can be renamed later, the folder stays)</small></label>
      <input id="cloneName" type="text" placeholder="MyGame_main_ios" data-auto="1">
      <label>Repo URL</label>
      <input id="cloneUrl" type="text" placeholder="http://terronas:3000/etc/game.git">
      <div class="meta" id="cloneKnown" style="display:none; color:#fbbf24"></div>
      <label>Branch</label>
      <input id="cloneBranch" type="text" value="main">
      <label>Platform</label>
      <select id="clonePlatform"><option value="ios">iOS</option><option value="android">Android / Quest</option><option value="windows">Windows (IL2CPP)</option></select>
      <button class="full" id="cloneGo">Clone &amp; onboard</button>
      <small class="hint">The service clones it in the background, detects the Unity version, and installs the build script. Big repos can take a while — you can leave or reload the page; progress shows on the project card. If an earlier attempt left a clone of the same repo under this name, it's reused.</small>
    </div>

    <div id="browsePane" style="display:none">
      <label>Pick a project folder on the build machine</label>
      <div class="meta" id="browsePath"></div>
      <div class="card" id="browseList" style="padding:0; max-height:40vh; overflow:auto"></div>
      <label>Project name</label>
      <input id="browseName" type="text" placeholder="My Game">
      <label>Platform</label>
      <select id="browsePlatform"><option value="ios">iOS</option><option value="android">Android / Quest</option><option value="windows">Windows (IL2CPP)</option></select>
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
      <button class="sec" id="cleanupOld" title="Delete every failed build, every install run, every build older than its target's most recent successful build, and old deployment logs (locked builds are kept)">Trim to current</button>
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
    <select id="fProject" aria-label="Filter by target"><option value="">All targets</option></select>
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
        <label class="toggle"><input type="checkbox" id="lnRecord"> Record each device's screen <small class="hint">(iOS Simulators and Android devices / emulators, recorded by the build machine, so the app pays nothing and crashes are on the video; not physical iPhones / iPads. Android needs scrcpy on the build machine)</small></label>
        <label class="toggle"><input type="checkbox" id="lnShutVirt" checked> Shut down the simulators / emulators it booted <small class="hint">(frees their memory; ones already running before the run are left on)</small></label>
      </details>
      <div class="btn-row">
        <button class="sec" id="lnSave">Save</button>
        <button class="sec" id="lnSaveAs">Save as new…</button>
        <button class="danger" id="lnDelete" style="flex:0 0 auto">Delete</button>
      </div>
      <button class="full" id="lnGo">▶ Launch</button>
      <div class="meta" id="lnErr" style="color:#fca5a5; white-space:pre-wrap"></div>
    </div>

    <div class="logbar" style="margin-top:14px" id="scrHead">
      <h2 style="margin:0">📺 Screens <span class="hint" id="scrSummary"></span></h2>
      <span style="display:flex; gap:6px; align-items:center">
        <select id="scrEvery" aria-label="Refresh every" style="width:auto; padding:6px 8px">
          <option value="2000">every 2 s</option><option value="4000" selected>every 4 s</option>
          <option value="10000">every 10 s</option></select>
        <button class="sec" id="scrToggle">Pause</button>
      </span>
    </div>
    <div id="scrGrid" class="scr-grid"></div>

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
          <a id="lnLogDl" style="margin-right:6px"><button class="sec" style="padding:6px 10px" title="Download the whole log file">⤓</button></a>
          <button class="sec" id="lnLogClose" style="padding:6px 10px">✕</button>
        </span>
      </div>
      <div class="row" style="margin-top:6px; align-items:center">
        <input type="text" id="lnLogShow" placeholder="show lines containing… (a|b)" autocomplete="off" style="flex:1">
        <input type="text" id="lnLogHide" placeholder="hide lines containing… (RenderPass|Not inside)" autocomplete="off" style="flex:1">
        <button class="sec" id="lnLogFilter" style="flex:0 0 auto">Filter</button>
        <button class="sec" id="lnLogClear" style="flex:0 0 auto; display:none">✕ Live</button>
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
  <div id="paneSettings" style="display:none">
  <div class="card" id="setupCard" style="display:none">
    <h2 style="margin-top:0">Welcome — set up this build server</h2>
    <div class="meta">Choose an access token first. Every browser that uses this server asks for it once,
      so anyone else on your network can't start builds. Everything else (Unity account, App Store Connect key, Android keystores, paths…) is on this Settings tab next.</div>
    <label for="setupToken" style="margin-top:12px">Access token</label>
    <div class="row">
      <input type="text" id="setupToken" autocomplete="off" placeholder="a long random string">
      <button class="sec" id="setupGen" style="flex:0 0 auto">Generate</button>
    </div>
    <button class="full" id="setupSave">Save and continue</button>
    <div class="meta" id="setupMsg"></div>
  </div>
  <div class="card" id="tokenCard">
    <label for="token" style="margin-top:0">This browser's access token
      <small class="hint">(stored on this device only; it must match the server's token, “Access token” under Access below)</small></label>
    <div class="row">
      <input id="token" type="password" placeholder="token" autocomplete="off">
      <button class="sec" id="tokenShow" style="flex:0 0 auto">Show</button>
      <button id="tokenApply" style="flex:0 0 auto">Use</button>
      <button class="sec" id="signOut" style="flex:0 0 auto" title="Forget the token on this device and show the sign-in page">Sign out</button>
    </div>
    <div class="meta" id="tokenMsg"></div>
  </div>
  <div class="card" id="machinesCard">
    <h2 style="margin-top:0">Other build machines</h2>
    <div class="meta">Paired machines show their targets under yours on the Builds tab, where you can start and
      cancel their builds. Pairing needs the other machine's access token and pairs both ways.</div>
    <div class="meta" id="mcSelf"></div>
    <div id="mcPaired"></div>
    <div id="mcFound"></div>
    <details id="mcAdd" style="margin-top:8px">
      <summary style="cursor:pointer" class="meta">Not listed? Add a machine by address</summary>
      <div class="row" style="margin-top:6px">
        <input id="mcAddr" type="text" placeholder="192.168.1.20 or pc.local:8712" autocomplete="off">
        <input id="mcAddrTok" type="password" placeholder="its access token (blank = same as this one)" autocomplete="off">
        <button id="mcAddBtn" style="flex:0 0 auto">Pair</button>
      </div>
    </details>
    <div class="meta" id="mcMsg"></div>
  </div>
  <div class="st-banner" id="stRestart" style="display:none"></div>
  <div class="logbar" style="margin-top:0">
    <h2 style="margin:0">Settings</h2>
    <span class="meta" id="stPath"></span>
  </div>
  <div id="stForm"><div class="meta">Loading…</div></div>
  <div class="st-bar">
    <button id="stSave" disabled>Save</button>
    <button class="sec" id="stDiscard" disabled>Discard changes</button>
    <span class="meta" id="stMsg" style="flex:1"></span>
  </div>
  <details class="card" id="cfCard" style="display:none">
    <summary style="cursor:pointer; font-weight:700; font-size:15px">Config files</summary>
    <div class="meta">The server's files as text: config.json, the project / target list and the rest.
      Saved files take effect at once (config.json like a Settings save). JSON is checked before saving and
      the previous version is kept in a <code>.backups</code> folder next to the file.
      <b>config.json shows its secrets in plain text here.</b></div>
    <div class="cf-list" id="cfList"><div class="meta">Loading…</div></div>
    <div class="cf-ed" id="cfEd" style="display:none">
      <div class="logbar" style="margin:0"><b id="cfName"></b><span class="meta" id="cfPath"></span></div>
      <textarea id="cfText" spellcheck="false" autocapitalize="off" autocomplete="off"></textarea>
      <div class="cf-bar">
        <button id="cfSave" disabled>Save</button>
        <button class="sec" id="cfFormat" title="Re-indent the JSON (2 spaces)">Format JSON</button>
        <button class="sec" id="cfReload" title="Load the file again from the server">Reload</button>
        <button class="sec" id="cfClose">Close</button>
        <span class="meta" id="cfMsg" style="flex:1"></span>
      </div>
      <div class="cf-warn" id="cfWarn"></div>
    </div>
  </details>
  </div><!-- /paneSettings -->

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

<div class="modal" id="buildInfo" style="display:none" role="dialog" aria-modal="true" aria-labelledby="biTitle">
  <div class="modal-box bi-box">
    <div class="proj-head">
      <b id="biTitle" style="min-width:0; overflow:hidden; text-overflow:ellipsis">Build</b>
      <button class="sec" id="biClose" style="padding:6px 10px" aria-label="Close">✕</button>
    </div>
    <div id="biBadges"></div>
    <div class="bi-kv" id="biInfo"></div>
    <div class="bi-tag" id="biTag"></div>
    <div class="meta" id="biMsg"></div>
    <div class="bi-acts" id="biActs"></div>
  </div>
</div>

<div class="modal" id="mergeModal" style="display:none" role="dialog" aria-modal="true" aria-labelledby="mrTitle">
  <div class="modal-box mr-box">
    <div class="proj-head">
      <b id="mrTitle" style="min-width:0; overflow:hidden; text-overflow:ellipsis">Resolve merge</b>
      <button class="sec" id="mrClose" style="padding:6px 10px" aria-label="Close">✕</button>
    </div>
    <div id="mrBody"></div>
  </div>
</div>
<div class="modal" id="lnModal" style="display:none">
  <div class="modal-box">
    <div class="proj-head">
      <b id="lmTitle">Add devices</b>
      <button class="sec" id="lmClose" style="padding:6px 10px">✕</button>
    </div>
    <div id="lmNodeWrap" style="display:none">
      <label for="lmNode">Machine</label>
      <select id="lmNode"></select>
    </div>
    <label id="lmDevLabel">Devices</label>
    <div id="lmDevices"></div>
    <label for="lmProject">Target</label>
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

<div class="modal" id="qlModal" style="display:none">
  <div class="modal-box">
    <div class="proj-head">
      <b id="qlTitle">Launch</b>
      <button class="sec" id="qlClose" style="padding:6px 10px" aria-label="Close">✕</button>
    </div>
    <div class="meta">An ad-hoc launch run — nothing is saved as a plan. “Add to manifest” moves these devices to the Launch tab instead.</div>
    <div id="qlNodeWrap" style="display:none">
      <label for="qlNode">Machine</label>
      <select id="qlNode"></select>
    </div>
    <label for="qlTarget">Target</label>
    <select id="qlTarget"></select>
    <div class="meta" id="qlTargetNote"></div>
    <div class="logbar" style="margin-top:12px">
      <b style="opacity:1">Devices <span class="hint" id="qlDevCount"></span></b>
      <span><button class="sec" id="qlShowOff" style="padding:4px 10px; font-size:12px; display:none"></button></span>
    </div>
    <div id="qlDevices"></div>
    <div id="qlBuildWrap">
      <label for="qlBuild">Build</label>
      <select id="qlBuild"></select>
    </div>
    <label>Launch</label>
    <div id="qlLaunch"></div>
    <details class="ln-set" id="qlSettings" style="margin-top:10px">
      <summary style="cursor:pointer; font-size:13px; opacity:.85">Run settings · <span id="qlSetSum"></span></summary>
      <label for="qlTimeout">Auto-stop after (minutes)</label>
      <input id="qlTimeout" type="number" min="1" max="720" step="1" value="30" style="width:110px">
      <label class="toggle"><input type="checkbox" id="qlInstall"> Install the build first <small class="hint">(untick: launch what's already on each device)</small></label>
      <label class="toggle"><input type="checkbox" id="qlCapture"> Capture each device's log</label>
      <label class="toggle"><input type="checkbox" id="qlStopApps"> Stop the apps when the run ends</label>
      <label class="toggle"><input type="checkbox" id="qlRecord"> Record each device's screen <small class="hint">(simulators, emulators, Android devices)</small></label>
      <label class="toggle"><input type="checkbox" id="qlShutVirt"> Shut down the simulators / emulators it booted</label>
    </details>
    <div class="meta" id="qlErr" style="color:#fca5a5; white-space:pre-wrap"></div>
    <div class="btn-row">
      <button class="sec" id="qlToManifest" title="Put these devices in the Launch tab's manifest (to save as a plan or combine with others)">Add to manifest</button>
      <button id="qlGo">▶ Launch</button>
    </div>
  </div>
</div>

<div class="modal" id="runView" style="display:none">
  <div class="modal-box rv-box">
    <div class="proj-head">
      <b id="rvTitle">Device</b>
      <button class="sec" id="rvClose" style="padding:6px 10px">✕</button>
    </div>
    <div class="rv-grid">
      <div>
        <img id="rvImg" class="rv-img" alt="">
        <div class="meta" id="rvShotAge"></div>
      </div>
      <div>
        <div class="meta" id="rvState"></div>
        <div class="rv-kv" id="rvInfo"></div>
        <div class="rv-ctl" id="rvCtl"></div>
        <div class="meta" id="rvMsg" style="white-space:pre-wrap"></div>
      </div>
      <div style="display:flex; flex-direction:column">
        <div class="row" style="align-items:center">
          <input type="text" id="rvShow" placeholder="show… (a|b)" autocomplete="off" style="flex:1; padding:6px 8px">
          <input type="text" id="rvHide" placeholder="hide… (RenderPass)" autocomplete="off" style="flex:1; padding:6px 8px">
          <a id="rvLogDl" title="Download the whole log"><button class="sec" style="padding:6px 10px">⤓</button></a>
          <button class="sec" id="rvLogFull" style="padding:6px 10px" title="Open in the run's log viewer (whole-file filters)">↗</button>
        </div>
        <div class="meta" id="rvLogState"></div>
        <pre id="rvLog"></pre>
      </div>
    </div>
  </div>
</div>

<div id="busyBar"></div>
<div class="modal" id="pbView" style="display:none">
  <div class="modal-box pb-box">
    <div class="pb-load" id="pbLoad" style="display:none"><span class="spin big"></span><span id="pbLoadMsg">Loading the run…</span></div>
    <div class="proj-head">
      <div style="min-width:0"><b id="pbTitle">Playback</b> <span class="meta" id="pbSub"></span></div>
      <span style="display:flex; gap:6px; flex:0 0 auto">
        <button class="sec" id="pbReload" style="padding:6px 10px" title="Reload (a live run keeps growing)">↻</button>
        <button class="sec" id="pbClose" style="padding:6px 10px">✕</button>
      </span>
    </div>
    <div class="pb-tiles" id="pbTiles"></div>
    <div class="pb-transport">
      <button class="sec" id="pbPrev" title="Previous marker (,)">⏮</button>
      <button id="pbPlay" title="Play / pause (space)">▶</button>
      <button class="sec" id="pbNext" title="Next marker (.)">⏭</button>
      <button class="sec" id="pbLive" style="display:none" title="Follow the run as it happens: live screens, the log as it's written">● Live</button>
      <select id="pbRate" title="Speed"><option value="0.25">¼×</option><option value="0.5">½×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option><option value="8">8×</option></select>
      <span class="pb-time" id="pbTime"></span>
      <span style="flex:1"></span>
      <label class="toggle"><input type="checkbox" id="pbWarn" checked> warnings</label>
    </div>
    <div class="pb-track">
      <div class="pb-labels" id="pbLabels"></div>
      <div class="pb-lanes" id="pbLanes"></div>
    </div>
    <div class="pb-mk" id="pbMk"></div>
    <div class="pb-logbar">
      <span id="pbLogTabs" style="display:flex; gap:4px; flex-wrap:wrap"></span>
      <input type="text" id="pbHide" placeholder="hide entries containing… (RenderPass|Not inside)" autocomplete="off">
      <label class="toggle"><input type="checkbox" id="pbFollow" checked> follow</label>
      <span class="meta" id="pbLogState"></span>
    </div>
    <pre class="pb-log" id="pbLog"></pre>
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

    <div class="dp-sec da-head">Now
      <span class="meta" id="daChecked" style="font-weight:400; margin:0"></span>
      <button class="sec" id="daRefresh" title="Ask the device again now">↻</button>
    </div>
    <div id="daNow"><div class="meta">Checking…</div></div>

    <div class="dp-sec">Apps from this server</div>
    <div id="daApps"></div>
    <div class="meta" id="daErr" style="color:#fca5a5"></div>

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
    <div id="dpVirt" style="display:none">
      <div class="row" style="margin-top:8px; align-items:center">
        <button class="sec" id="dvBoot" title="Boot it now (fails if every boot slot is taken)">▶ Boot</button>
        <button class="sec" id="dvShut" title="Shut it down (frees its memory)">■ Shut down</button>
        <button class="sec" id="dvShot" title="Screenshot of its screen (it runs headless)">📷 Screen</button>
        <button class="sec" id="dvLive" title="Refresh the screenshot every 2 s while this panel is open">◉ Live</button>
      </div>
      <div class="row" style="margin-top:8px; align-items:center">
        <button class="sec" id="dvErase" title="Factory reset: apps and data gone">Erase</button>
        <button class="danger" id="dvDelete" title="Delete it and its data">Delete</button>
      </div>
      <div class="meta" id="dvNote"></div>
      <div class="meta" id="dvErr" style="color:#fca5a5"></div>
      <div class="row" id="dvDispRow" style="display:none; align-items:center; margin-top:6px">
        <span class="meta" style="flex:0 0 auto; margin:0">Screen</span>
        <select id="dvDisp" style="flex:1"></select>
      </div>
      <img id="dvImg" alt="screenshot" style="display:none; max-width:100%; max-height:60vh; margin-top:8px; border-radius:8px; border:1px solid #333">
    </div>
    <div class="meta" id="dpPowerErr" style="color:#fca5a5"></div>

    <div class="dp-sec">Install</div>
    <div class="meta" id="diBlocked"></div>
    <div id="diForm">
    <label for="diProject">Target</label>
    <select id="diProject"></select>
    <label for="diBuild">Build</label>
    <select id="diBuild"></select>
    <div class="meta" id="diBuildInfo"></div>
    <button class="sec" id="diBuildSim" style="display:none; margin-top:6px"
      title="Make a Simulator build of this project; when it's done it's installed and launched here">Build for Simulator &amp; install here</button>
    <div id="diLaunchWrap">
      <label>Launch</label>
      <div id="diLaunch"></div>
    </div>
    <div class="meta" id="diErr" style="color:#fca5a5"></div>
    <div class="btn-row">
      <button id="diGo">Install</button>
      <button class="sec" id="diLaunchOnly" title="Start the copy already installed on the device (no reinstall); boots a simulator / emulator first">▶ Launch</button>
    </div>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
// Signed out underneath the page (the token was changed, or this browser's
// session cookie was dropped): the server refuses reads with X-UBS-Auth:
// session. Go back to / , which shows the sign-in page, instead of rendering
// a page full of errors. (A refused write keeps its old meaning: wrong token
// in this browser → the "Access token needed" nag.)
(() => {
  const real = window.fetch.bind(window);
  let gone = false;
  window.fetch = async (...args) => {
    const r = await real(...args);
    if (r.status === 401 && !gone && !window.UBS_SETUP && r.headers.get("X-UBS-Auth") === "session") {
      gone = true; location.replace("/");
    }
    return r;
  };
})();
const token = () => $("token").value;
$("token").value = localStorage.getItem("ubs_token") || "";
$("token").addEventListener("change", e => localStorage.setItem("ubs_token", e.target.value));
// The token lives on the Settings tab; anything that's refused for want of it
// shows a nag at the top that leads there.
function tokenNag(on) { $("tokenNag").style.display = on && !window.UBS_SETUP ? "block" : "none"; }
$("tokenNagGo").onclick = () => {
  history.replaceState(null, "", "#settings"); switchMain("settings");
  $("token").focus(); $("tokenCard").scrollIntoView({ block: "center" });
};
$("tokenShow").onclick = () => {
  const t = $("token"); t.type = t.type === "password" ? "text" : "password";
  $("tokenShow").textContent = t.type === "password" ? "Show" : "Hide";
};
$("tokenApply").onclick = async () => {
  localStorage.setItem("ubs_token", token());
  $("tokenMsg").style.color = ""; $("tokenMsg").textContent = "Checking…";
  try {
    const r = await fetch("/api/settings", { headers: hdr() });
    if (r.status === 401) throw new Error("the server doesn't accept this token");
    $("tokenMsg").style.color = "#86efac"; $("tokenMsg").textContent = "✓ Accepted — this browser is signed in.";
    tokenNag(false); stLoad();
  } catch(e) { $("tokenMsg").style.color = "#fca5a5"; $("tokenMsg").textContent = "✕ " + e.message; tokenNag(true); }
};
$("token").addEventListener("keydown", e => { if (e.key === "Enter") $("tokenApply").click(); });
$("signOut").onclick = async () => {
  if (!confirm("Sign this browser out? It will need the access token again.")) return;
  try { localStorage.removeItem("ubs_token"); } catch(e) {}
  try { await fetch("/api/session", { method: "DELETE" }); } catch(e) {}
  location.replace("/");
};
if (!$("token").value) setTimeout(() => tokenNag(true), 0);

const hdr = () => ({ "x-build-token": token(), "content-type": "application/json" });
// The session cookie follows the token: after this browser's token changes,
// get a cookie for the new one before the next plain fetch() needs it.
async function renewSession() {
  try { await fetch("/api/session", { method: "POST", headers: { "x-build-token": token() } }); } catch(e) {}
}

// A thin bar at the top (and a progress cursor) while a request you started
// is taking a moment; background polling doesn't trigger it.
const BUSY = { n: 0, lastInput: 0, t: 0 };
["pointerdown", "keydown"].forEach(ev => document.addEventListener(ev, () => { BUSY.lastInput = performance.now(); }, true));
function busyStart() {
  if (performance.now() - BUSY.lastInput > 1500) return false;
  if (BUSY.n++ === 0) BUSY.t = setTimeout(() => { $("busyBar").style.display = "block"; document.body.classList.add("busy"); }, 250);
  return true;
}
function busyEnd() {
  if (--BUSY.n > 0) return;
  BUSY.n = 0; clearTimeout(BUSY.t); $("busyBar").style.display = "none"; document.body.classList.remove("busy");
}
async function api(method, url, body) {
  const opt = { method, headers: hdr() };
  if (body !== undefined) opt.body = JSON.stringify(body);
  const busy = busyStart();
  try {
    const r = await fetch(url, opt);
    if (r.status === 401) tokenNag(true);
    if (!r.ok) {
      const e = new Error((await r.json().catch(()=>({}))).detail || r.status);
      e.status = r.status; e.guard = r.headers.get("X-UBS-Ship-Guard") === "1";
      throw e;
    }
    return await r.json();
  } finally { if (busy) busyEnd(); }
}
// ---- background jobs (app/jobs.py) ---------------------------------------- //
// Deleting builds, Trim to current, freeing disk and removing a clone run on
// the server as jobs: the request answers at once, the work carries on even if
// this page closes, and every open page shows it in the bar under the header.
// jobWatch(job, onDone): follow a job this page just started; onDone(job) runs
// here when it ends (if the page is still open).
const JOBS = { list: [], mine: new Map(), t: 0 };
const JOB_SHOW_DONE_S = 600;               // finished jobs stay in the bar this long
const jobDismissed = (() => { try { return new Set(JSON.parse(localStorage.getItem("ubs_jobs_hidden") || "[]")); } catch(e) { return new Set(); } })();
function jobWatch(job, onDone) {
  if (!job) return;
  if (onDone) JOBS.mine.set(job.id, onDone);
  JOBS.list = [job, ...JOBS.list.filter(j => j.id !== job.id)];
  renderJobs(); pollJobsSoon(700);
}
function pollJobsSoon(ms) {
  clearTimeout(JOBS.t);
  JOBS.t = setTimeout(() => document.hidden ? pollJobsSoon(ms) : loadJobs(), ms);
}
async function loadJobs() {
  let r = null;
  try { const res = await fetch("/api/jobs"); if (res.ok) r = await res.json(); } catch(e) {}
  if (!r) { pollJobsSoon(15000); return; }
  const was = new Map(JOBS.list.map(j => [j.id, j.state]));
  JOBS.list = r.jobs || [];
  for (const j of JOBS.list) if (j.state !== "running" && was.get(j.id) === "running") jobEnded(j);
  renderJobs();
  pollJobsSoon(JOBS.list.some(j => j.state === "running") ? 1500 : 15000);
}
function jobEnded(j) {
  const cb = JOBS.mine.get(j.id);
  JOBS.mine.delete(j.id);
  // Whatever page started it, the lists it touched are stale now.
  if (["trim", "builds-delete"].includes(j.kind)) {
    try { loadAllBuilds(true); } catch(e) {}
    try { refreshStatus(); } catch(e) {}
  }
  if (["disk-clean", "clear-logs", "trim", "builds-delete", "project-delete"].includes(j.kind)) { try { hdLoad(); } catch(e) {} }
  if (cb) { try { cb(j); } catch(e) { console.error(e); } }
}
function renderJobs() {
  const bar = $("jobsBar"); if (!bar) return;
  const now = Date.now() / 1000;
  const show = JOBS.list.filter(j => j.state === "running"
    || (!jobDismissed.has(j.id) && now - (j.finished_at || now) < JOB_SHOW_DONE_S));
  bar.innerHTML = show.map(j => {
    const icon = j.state === "running" ? `<span class="spin"></span>` : j.state === "success" ? `<span class="success">✓</span>` : `<span class="failed">✕</span>`;
    const pct = j.total ? Math.round(100 * j.done / j.total) : null;
    const text = j.state === "failed" ? `Failed: ${j.error}` : j.message || "";
    const when = j.state === "running" ? fmtDur(j.elapsed || 0) + (j.total ? ` · ${j.done}/${j.total}` : "")
      : ago(j.finished_at);
    return `<div class="job job-${esc(j.state)}" data-job="${esc(j.id)}">
      <div class="job-head">${icon}<span class="job-title">${esc(j.title)}</span><span class="hint">${esc(when)}</span>
        ${j.state !== "running" ? `<button data-job-hide title="Hide">✕</button>` : ""}</div>
      ${text ? `<div class="meta" style="word-break:normal">${esc(text)}</div>` : ""}
      ${j.state === "running" && pct != null ? `<div class="job-bar"><div style="width:${pct}%"></div></div>` : ""}</div>`;
  }).join("");
  bar.querySelectorAll("[data-job-hide]").forEach(b => b.onclick = () => {
    jobDismissed.add(b.closest("[data-job]").dataset.job);
    try { localStorage.setItem("ubs_jobs_hidden", JSON.stringify([...jobDismissed].slice(-50))); } catch(e) {}
    renderJobs();
  });
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadJobs(); });
setTimeout(loadJobs, 0);

// ☁ Steam / 🚀 Distribute: the server refuses (409) a build that wouldn't
// move the app forward on its store. Say why and offer to send it anyway.
async function shipPost(url) {
  try { return await api("POST", url); }
  catch (e) {
    if (!e.guard) throw e;
    if (!confirm(`⛔ ${e.message}\n\nUpload it anyway?`)) return null;
    return await api("POST", url, { force: true });
  }
}

// ---- devices ------------------------------------------------------------- //
// The inventory comes from /api/devices (adb + devicectl scan on the mini).
// Projects target device KINDS (quest / android / iphone / ipad) and keep a
// list of default device ids; Install / Build to… / logs pick per run.
let DEVS = [];
let KIND_LABEL = { quest:"Quest", android:"Android", iphone:"iPhone", ipad:"iPad",
                   "ios-sim":"iOS Simulator", "android-emu":"Android Emulator" };
let PLATFORM_KINDS = { ios:["iphone","ipad","ios-sim"], android:["quest","android","android-emu"], windows:["win-local"] };
const isWinClient = d => d && d.kind === "win-local";
const isVirt = d => d && (d.kind === "ios-sim" || d.kind === "android-emu");
let VCAP = null;       // simulator / emulator boot slots (from /api/devices)
let PROJS = [];
// The last /status answer's running / queued builds (target rows, floating bar).
let LIVE = { current: null, queued: [] };
let DEV_ERRORS = [];
let DEVS_LOADED = false;

const devById = id => DEVS.find(d => d.id === id);

// Whose projects / targets an editor (Edit, ⚙ Project, + Target) works on:
// this machine (LOCAL_CTX: the page's own lists) or a paired one (peerCtx:
// its records, fetched when the editor opens and saved through
// /api/peers/<id>/api/…, so secrets and paths stay on that machine).
const LOCAL_CTX = {
  node: "", remote: false, where: "this machine",
  get projects() { return PROJS; }, get groups() { return GROUPS; },
  get inheritable() { return INHERITABLE; }, get devices() { return DEVS; },
  get devicesLoaded() { return DEVS_LOADED; }, get profiles() { return LAUNCH_PROFILES; },
  get platformKinds() { return PLATFORM_KINDS; }, buildPlatforms: null,
  url: path => path,
  async reload() { await loadGroups(); await loadProjects(); renderDevices(); },
};
const ctxGroup = (ctx, id) => id ? ctx.groups.find(g => g.id === id) : undefined;
const ctxDev = (ctx, id) => ctx.devices.find(d => d.id === id);
// Section / card keys: a paired machine's ids are prefixed with its node id.
const ctxKey = (ctx, id) => ctx.node ? `${ctx.node}:${id}` : id;
async function peerCtx(node) {
  const base = `/api/peers/${encodeURIComponent(node)}`;
  const ctx = {
    node, remote: true, where: "", projects: [], groups: [], inheritable: [], devices: [],
    devicesLoaded: false, profiles: [], platformKinds: PLATFORM_KINDS, buildPlatforms: null,
    url: path => base + path,
    async fetch() {
      const ov = (typeof PEER !== "undefined" && PEER.ov[node]) || {};
      const [projs, gr, devs, lps] = await Promise.all([
        api("GET", base + "/api/projects"), api("GET", base + "/api/groups"),
        api("GET", base + "/api/devices").catch(() => null),
        api("GET", base + "/api/launch-profiles").catch(() => null)]);
      this.where = peerName(node);
      this.projects = projs || []; this.groups = gr.groups || []; this.inheritable = gr.inheritable || [];
      // Its devices: a fresh list, else the overview's (5 s old); without
      // either the editor leaves the target's devices alone.
      if (devs && devs.devices) {
        this.devices = devs.devices; this.devicesLoaded = true;
        this.platformKinds = devs.platform_kinds || PLATFORM_KINDS;
      } else if ((ov.devices || []).length) { this.devices = ov.devices; this.devicesLoaded = true; }
      this.profiles = (lps && lps.profiles) || ov.launch_profiles || [];
      this.buildPlatforms = ov.build_platforms || null;
    },
    async reload() { await this.fetch(); await loadPeers(true); },
  };
  await ctx.fetch();
  return ctx;
}
const platOf = p => (p.platform || "ios");
function allowedKinds(p) {
  const every = PLATFORM_KINDS[platOf(p)] || [];
  const ks = (p.target_kinds || []).filter(k => every.includes(k));
  return ks.length ? ks : every;
}
const compatible = (p, d) => d.platform === platOf(p) && allowedKinds(p).includes(d.kind);
function defaultIds(p, devs = DEVS) {
  if ((p.deploy_devices || []).length) return p.deploy_devices;
  if (p.device_udid) {   // legacy single target
    const d = devs.find(d => [d.id, d.transport, d.wifi_address, d.udid].includes(p.device_udid));
    return [d ? d.id : p.device_udid];
  }
  return [];
}
function devState(d) {
  if (isVirt(d)) {
    if (!d.online) return d.state || "unavailable";
    return d.booted ? "running" : (d.state || "shut down");
  }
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
const dotCls = d => isVirt(d) ? (d.booted ? "dot on" : d.online ? (/^(booting|waiting)/.test(d.state || "") ? "dot warn" : "dot") : "dot")
  : d.online ? "dot on" : (d.state === "unauthorized" ? "dot warn" : "dot");

// Devices section host: "" = this machine, else a paired machine's node id,
// whose devices come through this server (/api/peers/<id>/api/devices).
let DEV_HOST = "";
const REMOTE_DEV = { node: "", devs: [], errors: [], vcap: null, loaded: false, error: "" };
const devApi = path => DEV_HOST ? `/api/peers/${encodeURIComponent(DEV_HOST)}${path}` : path;
const devHostName = () => { if (!DEV_HOST) return ""; try { return peerName(DEV_HOST); } catch(e) { return DEV_HOST; } };
async function loadRemoteDevices(refresh) {
  const node = DEV_HOST; if (!node) return;
  try {
    const r = await fetch(devApi("/api/devices" + (refresh ? "?refresh=1" : "")));
    const j = await r.json();
    if (node !== DEV_HOST) return;
    if (!r.ok) throw new Error(j.detail || r.status);
    Object.assign(REMOTE_DEV, { node, devs: j.devices || [], errors: j.errors || [], vcap: j.virtual || null,
                                loaded: true, error: "" });
  } catch(e) {
    if (node === DEV_HOST) Object.assign(REMOTE_DEV, { node, devs: [], errors: [], vcap: null, loaded: true, error: e.message });
  }
  renderDevices();
}
function fillDevHost() {
  const sel = $("devHost"); if (!sel) return;
  let paired = [];
  try { paired = (PEER.list && PEER.list.paired) || []; } catch(e) {}
  sel.style.display = paired.length ? "" : "none";
  if (!paired.some(p => p.node_id === DEV_HOST) && DEV_HOST) { DEV_HOST = ""; }
  const opts = [["", "This machine"], ...paired.map(p => [p.node_id, "🖥 " + (p.name || p.node_id)])];
  const html = opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
  if (sel.dataset.html !== html) { sel.innerHTML = html; sel.dataset.html = html; }
  sel.value = DEV_HOST;
}
$("devHost").onchange = async () => {
  DEV_HOST = $("devHost").value;
  Object.assign(REMOTE_DEV, { node: DEV_HOST, devs: [], errors: [], vcap: null, loaded: false, error: "" });
  $("addVirtPanel").style.display = "none"; $("addDevPanel").style.display = "none"; VOPTS = null;
  setDevOpen(true);
  renderDevices();
  if (DEV_HOST) await loadRemoteDevices(false);
};
async function loadDevices(refresh) {
  if (DEV_HOST) loadRemoteDevices(refresh);
  try {
    const r = await (await fetch("/api/devices" + (refresh ? "?refresh=1" : ""))).json();
    DEVS = r.devices || []; KIND_LABEL = r.kinds || KIND_LABEL;
    PLATFORM_KINDS = r.platform_kinds || PLATFORM_KINDS;
    DEV_ERRORS = r.errors || []; DEVS_LOADED = true; VCAP = r.virtual || null;
    renderDevices(); renderAllChips();
    if (typeof scrRender === "function") scrRender();
  } catch(e) { $("devices").innerHTML = `<div class="meta">Device scan failed: ${esc(e.message)}</div>`; }
}
function renderDevices() {
  const remote = !!DEV_HOST;
  if (remote ? !REMOTE_DEV.loaded : !DEVS_LOADED) {
    if (remote) { $("devSummary").textContent = `· ${devHostName()} · loading…`;
                  $("devices").innerHTML = `<div class="meta">Asking ${esc(devHostName())}…</div>`; }
    return;
  }
  const list = remote ? REMOTE_DEV.devs : DEVS, errs = remote ? REMOTE_DEV.errors : DEV_ERRORS;
  const vcap = remote ? REMOTE_DEV.vcap : VCAP;
  const on = list.filter(d => d.online && !isVirt(d) && !isWinClient(d)).length;
  const virt = list.filter(isVirt), wins = list.filter(isWinClient);
  $("devSummary").textContent = (remote ? `· ${devHostName()} ` : "") + (list.length
    ? `· ${list.length - virt.length - wins.length} known · ${on} online`
      + (virt.length ? ` · ${virt.length} sim/emu (${vcap ? vcap.running : virt.filter(d => d.booted).length} running)` : "")
      + (wins.length ? ` · ${plural(wins.length, "Windows client")}` : "")
      + (errs.length || (remote && REMOTE_DEV.error) ? " · ⚠" : "") : "· none yet");
  const wrap = $("devices"); wrap.innerHTML = "";
  if (remote && REMOTE_DEV.error) {
    wrap.innerHTML = `<div class="meta" style="padding:8px 0; color:#fbbf24">${esc(REMOTE_DEV.error)}</div>`;
    return;
  }
  if (!list.length) {
    wrap.innerHTML = `<div class="meta" style="padding:8px 0">No devices yet${remote ? " on " + esc(devHostName()) : ""}. Plug one in over USB
      (Quest: Developer Mode on, accept “Allow USB debugging”), or add one over WiFi.</div>`;
  }
  // Another machine's targets' default devices, for its "default for" lines.
  let peerProjs = [];
  if (remote) { try { peerProjs = ((PEER.ov[DEV_HOST] || {}).projects) || []; } catch(e) {} }
  let peerBase = "";
  if (remote) { try { const o = PEER.ov[DEV_HOST] || {}; peerBase = o.url || ((PEER.list.paired || []).find(p => p.node_id === DEV_HOST) || {}).url || ""; } catch(e) {} }
  for (const d of remote ? list : sortByGroup(list)) {
    const row = document.createElement("div"); row.className = "dev click";
    row.title = remote ? `Opens ${devHostName()}'s page for this device's panel (install, screen, power)`
      : isWinClient(d) ? "Windows client: open a Windows build here, see what's running"
      : isVirt(d) ? "Simulator / emulator: boot, shut down, install, screenshot"
      : "Device panel: install, wake, stay awake";
    const users = (remote ? peerProjs.filter(p => (p.deploy_devices || []).includes(d.id))
                          : PROJS.filter(p => defaultIds(p).includes(d.id))).map(p => p.name);
    // Simulators and Windows clients are deleted (they're this server's own); devices are forgotten.
    const removable = isWinClient(d) || (isVirt(d) && d.state !== "not seen");
    row.innerHTML = `
      <span class="${dotCls(d)}"></span>
      <div class="grow">
        <div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind)}</span>${remote ? "" : holdBadge(d) + groupBadges(d)}</div>
        <div class="meta">${esc(devState(d))}${d.model && d.model !== d.name ? " · " + esc(d.model) : ""}
          · <span title="device id">${esc(d.id)}</span></div>
        ${users.length ? `<div class="meta">default for: ${users.map(esc).join(", ")}</div>` : ""}
      </div>
      <button class="sec" data-a="ren" title="Rename">✎</button>
      ${isWinClient(d) ? '<button class="sec" data-a="del" title="Remove this Windows client">✕</button>'
        : removable ? "" : '<button class="sec" data-a="forget" title="Forget">✕</button>'}`;
    // The row opens the device panel; its own buttons keep their actions.
    row.onclick = (e) => {
      if (e.target.closest("button")) return;
      if (remote) { if (peerBase) window.open(peerBase.replace(/\/+$/, "") + "/", "_blank", "noopener"); return; }
      openDevicePanel(d.id);
    };
    row.querySelector('[data-a="ren"]').onclick = async () => {
      const n = prompt("Name for this device:", d.name); if (n === null) return;
      try { await api("PATCH", devApi(`/api/devices/${encodeURIComponent(d.id)}`), { name:n }); loadDevices(); }
      catch(e){ alert("Rename failed: " + e.message); }
    };
    const fb = row.querySelector('[data-a="forget"]');
    if (fb) fb.onclick = async () => {
      if (!confirm(`Forget ${d.name}? It's removed from project defaults; it reappears if scanned again.`)) return;
      try { await api("DELETE", devApi(`/api/devices/${encodeURIComponent(d.id)}`)); if (!remote) await loadProjects(); loadDevices(); }
      catch(e){ alert("Forget failed: " + e.message); }
    };
    const db = row.querySelector('[data-a="del"]');
    if (db) db.onclick = async () => {
      if (!confirm(`Remove the Windows client ${d.name}? It's also taken out of launch plans.`)) return;
      try { await api("DELETE", devApi(`/api/virtual/${encodeURIComponent(d.id)}`)); if (!remote) await loadProjects(); loadDevices(); }
      catch(e){ alert("Remove failed: " + e.message); }
    };
    wrap.appendChild(row);
  }
  if (vcap && virt.length) {
    const m = document.createElement("div"); m.className = "meta";
    m.textContent = `Simulators / emulators: ${vcap.running} of ${vcap.limit} boot slots in use`
      + (vcap.build_running && vcap.limit < vcap.max_running ? ` (${vcap.max_running} when no build runs)` : "")
      + (vcap.mem_available != null ? ` · ${(vcap.mem_available / 1e9).toFixed(1)} GB memory free` : "")
      + ". Runs boot them when needed and shut them down at the end.";
    wrap.appendChild(m);
  }
  for (const e of errs) {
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
  $("addVirtPanel").style.display = "none";
};
// ---- + Simulator / Emulator ------------------------------------------------ //
let VOPTS = null;
const vkey = v => String(v || "").split(".").filter(x => /^\d+$/.test(x)).map(Number);
// Compare dotted versions numerically: <0, 0, >0.
function vcmp(a, b) {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const d = (a[i] || 0) - (b[i] || 0);
    if (d) return d;
  }
  return 0;
}
$("toggleAddVirt").onclick = async () => {
  const p = $("addVirtPanel"); const open = p.style.display === "none";
  p.style.display = open ? "block" : "none"; $("addDevPanel").style.display = "none";
  if (open) { setDevOpen(true); await loadVirtOptions(); }
};
async function loadVirtOptions() {
  $("avOut").textContent = "Loading…";
  $("avHostName").textContent = DEV_HOST ? "on " + devHostName() : "";
  try {
    const r = await fetch(devApi("/api/virtual")); const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.status);
    VOPTS = j.options; $("avOut").textContent = "";
  }
  catch(e) { $("avOut").textContent = "Couldn't load options: " + e.message; return; }
  avRender();
}
function avRender() {
  if (!VOPTS) return;
  // Offer what the machine can make: Windows clients only on a Windows machine,
  // simulators / emulators only where they exist.
  const winOk = !!(VOPTS.windows && VOPTS.windows.available);
  const winOpt = [...$("avPlat").options].find(o => o.value === "windows");
  if (winOpt) winOpt.hidden = !winOk;
  if (winOk && !(VOPTS.ios || {}).runtimes?.length && !(VOPTS.android || {}).available && $("avPlat").dataset.picked !== "1")
    $("avPlat").value = "windows";
  if (!winOk && $("avPlat").value === "windows") $("avPlat").value = "ios";
  const win = $("avPlat").value === "windows";
  const ios = $("avPlat").value === "ios", o = win ? VOPTS.windows : ios ? VOPTS.ios : VOPTS.android;
  $("avIos").style.display = ios ? "block" : "none";
  $("avAnd").style.display = !ios && !win ? "block" : "none";
  $("avWin").style.display = win ? "block" : "none";
  if (win) {
    if (!$("avName").value || $("avName").dataset.auto === "1") { $("avName").value = `Client ${(o.count || 0) + 1}`; $("avName").dataset.auto = "1"; }
    $("avWhere").textContent = `${o.count || 0} of ${o.max} Windows clients on ${o.host}.`
      + (o.desktop ? "" : " The server has no desktop (session 0): clients run headless only.");
    return;
  }
  if (ios) {
    const rts = o.runtimes || [];
    // Each runtime build with how many models it runs: a device-specific
    // build (new hardware) says so instead of looking like the general one.
    const nameOf = id => ((o.device_types || []).find(t => t.id === id) || {}).name || id.split(".").pop();
    const rtLabel = r => {
      const n = (r.device_types || []).length;
      const what = !n ? "" : n <= 2 ? ` — only ${r.device_types.map(nameOf).join(", ")}` : ` — ${n} models`;
      return `${r.name} (${r.build})${what}`;
    };
    // value = "<identifier>|<build>": two builds of one iOS version share
    // the identifier, so it alone can't tell them apart.
    const prevKey = $("avRuntime").value;
    $("avRuntime").innerHTML = rts.length ? rts.map(r => `<option value="${esc(r.id + "|" + r.build)}">${esc(rtLabel(r))}</option>`).join("")
      : "<option value=''>No iOS runtime installed (Xcode → Settings → Components)</option>";
    if (prevKey && [...$("avRuntime").options].some(o => o.value === prevKey)) $("avRuntime").value = prevKey;
    const rt = rts.find(r => r.id + "|" + r.build === $("avRuntime").value) || rts[0];
    // Models this iOS version runs (Xcode's min / max OS per model), lightest
    // first; labelled with screen size, which drives most of a simulator's
    // memory and GPU load.
    const ver = vkey(rt ? rt.version : "");
    const runs = t => (!t.min_os || vcmp(vkey(t.min_os), ver) <= 0) && (!t.max_os || vcmp(ver, vkey(t.max_os)) <= 0);
    // The runtime's own list of models is the authority; Xcode's per-model OS
    // range is the fallback when a runtime doesn't list any.
    const sup = new Set((rt && rt.device_types) || []);
    let types = (o.device_types || []).filter(t => sup.size ? sup.has(t.id) : (!rt || !ver.length || runs(t)));
    if (!types.length) types = o.device_types || [];
    // If every model reports the same size, it isn't their screen (some other
    // value got read): fall back to the by-name weights.
    const sizes = new Set((o.device_types || []).filter(t => t.width).map(t => t.width + "x" + t.height));
    const sizesOk = !((o.device_types || []).length > 4 && sizes.size === 1);
    const px = t => sizesOk ? (t.width || 0) * (t.height || 0) : 0;
    const W = { light: 1, medium: 2, heavy: 3 };
    const weight = t => px(t) || W[/\bSE\b|mini/i.test(t.name) ? "light" : /Max|Plus|Duo|Fold|iPad/i.test(t.name) ? "heavy" : "medium"] * 1e6;
    types = [...types].sort((a, b) => (a.family === b.family ? 0 : a.family === "iPhone" ? -1 : 1)
                                      || weight(a) - weight(b));
    const prev = $("avType").value;
    // Weight from the screen size; without one, a guess from the name.
    const guess = n => /\bSE\b|mini/i.test(n) ? "light" : /Max|Plus|Duo|Fold|iPad/i.test(n) ? "heavy" : "medium";
    const tier = t => !px(t) ? guess(t.name) : px(t) <= 1.2e6 ? "light" : px(t) <= 3.2e6 ? "medium" : "heavy";
    const label = t => t.name + (px(t) ? ` — ${t.width}×${t.height} · ${tier(t)}` : ` — ${tier(t)} (by name)`);
    $("avType").innerHTML = types.map(t => `<option value="${esc(t.id)}" data-name="${esc(t.name)}">${esc(label(t))}</option>`).join("");
    if (types.some(t => t.id === prev)) $("avType").value = prev;
    else { const ph = types.find(t => t.family === "iPhone"); if (ph) $("avType").value = ph.id; }
    if (!$("avName").value || $("avName").dataset.auto === "1") {
      $("avName").value = (($("avType").selectedOptions[0] || {}).dataset || {}).name || ""; $("avName").dataset.auto = "1";
    }
    $("avWhere").textContent = (sup.size && sup.size <= 2
        ? `This iOS ${rt.version} build only runs ${[...sup].map(nameOf).join(", ")} — for other iPhones install the general `
          + `iOS runtime (Xcode → Settings → Components, or: xcodebuild -downloadPlatform iOS). ` : "")
      + `Stored in ${o.device_set} (separate from Xcode's own simulators).`;
  } else {
    $("avImage").innerHTML = (o.images || []).length ? o.images.map(i => `<option value="${esc(i.id)}">${esc(i.name)}</option>`).join("")
      : "<option value=''>No system image — run dev/setup-android-emulator.sh</option>";
    $("avProfile").innerHTML = (o.profiles || []).map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
    if (!$("avName").value || $("avName").dataset.auto === "1") {
      $("avName").value = (($("avProfile").selectedOptions[0] || {}).text || "Emulator").replace(/\s+/g, "_"); $("avName").dataset.auto = "1";
    }
    $("avWhere").textContent = !o.available ? "The Android emulator isn't installed: run dev/setup-android-emulator.sh on the Mac, then restart the server."
      : !o.can_create ? "SDK command-line tools missing (avdmanager) — rerun dev/setup-android-emulator.sh."
      : `Stored in ${o.avd_home}.`;
  }
}
$("avPlat").onchange = () => { $("avPlat").dataset.picked = "1"; $("avName").dataset.auto = "1"; $("avName").value = ""; avRender(); };
$("avRuntime").onchange = avRender;
$("avType").onchange = () => { if ($("avName").dataset.auto === "1") $("avName").value = $("avType").selectedOptions[0].dataset.name; };
$("avProfile").onchange = () => { if ($("avName").dataset.auto === "1") $("avName").value = $("avProfile").selectedOptions[0].text.replace(/\s+/g, "_"); };
$("avName").oninput = () => { $("avName").dataset.auto = "0"; };
$("avCreate").onclick = async () => {
  const plat = $("avPlat").value, ios = plat === "ios";
  const body = plat === "windows" ? { platform: "windows", name: $("avName").value.trim() }
             : ios ? { platform: "ios", name: $("avName").value.trim(), device_type: $("avType").value, runtime: $("avRuntime").value.split("|")[0] }
                   : { platform: "android", name: $("avName").value.trim(), image: $("avImage").value, profile: $("avProfile").value };
  body.count = parseInt($("avCount").value) || 1;
  $("avCreate").disabled = true; $("avOut").textContent = "Creating…";
  try {
    const r = await api("POST", devApi("/api/virtual"), body);
    $("avOut").textContent = `✓ Created ${r.created.length}.` + (r.errors.length ? " " + r.errors.join("; ") : "")
      + (plat === "windows" ? " Add it to a launch plan, or open a build on it from its device panel."
                            : " Allow its kind in a project's settings to target it.");
    if (plat === "windows") { $("avName").dataset.auto = "1"; $("avName").value = ""; VOPTS.windows.count += r.created.length; avRender(); }
    loadDevices();
  } catch(e) { $("avOut").textContent = "✕ " + e.message; }
  finally { $("avCreate").disabled = false; }
};
// Devices list is collapsible (it gets tall with a few headsets). It always
// starts collapsed — the header shows the counts — and opens on a tap, a host
// change, or + Sim / Emu.
function setDevOpen(open) {
  $("devSection").style.display = open ? "block" : "none";
  $("devToggle").setAttribute("aria-expanded", open ? "true" : "false");
}
$("devToggle").onclick = () => setDevOpen($("devSection").style.display === "none");
try { localStorage.removeItem("ubs_devices_open"); } catch(e) {}
setDevOpen(false);
async function devWifi(kind) {
  const body = { address: $("devAddr").value.trim() };
  if (kind === "pair") body.code = $("devCode").value.trim();
  $("devOut").textContent = kind === "pair" ? "Pairing…" : "Connecting…";
  try {
    const r = await api("POST", devApi(`/api/devices/${kind}`), body);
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
function pickDevices(p, { title, go, multi = true, launch = false, only = null, hint = "" }) {
  // launch=true (Install / Build to…): each checked target also picks what it
  // launches with (profile / custom args; keep-awake on Android); resolves to
  // { ids, launches: [{target, profile, args}] } instead of the bare id array.
  // One entry per target today; the same plan shape is meant to hold
  // simulators / local processes (several per kind) later.
  const withLaunch = launch;
  const awakeOk = (p.platform || "ios") === "android";   // no host-side keep-awake on iOS
  // only: keep just the devices this run can use (e.g. a Simulator build → simulators).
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
        list = sortByGroup(r.devices || []); incompatible = r.incompatible_count || 0;
        if (only) { const n = list.length; list = list.filter(only); incompatible += n - list.length; }
        $("pickSub").textContent = `${p.name} deploys to `
          + (r.allowed_kinds || []).map(k => KIND_LABEL[k] || k).join(" / ")
          + (incompatible ? ` · ${incompatible} other device(s) hidden` : "") + (hint ? " · " + hint : "");
      } catch(e) { list = []; $("pickSub").textContent = "Scan failed: " + e.message; }
    };
    await fetchList(false);
    if (!multi) {
      const on = list.filter(d => d.online);
      if (on.length === 1) { resolve([on[0].id]); return; }
    }
    // iOS: simulators and devices need different builds, so a pick is one or the other.
    const iosMix = (p.platform || "ios") === "ios" && multi;
    const checked = new Set(list.filter(d => d.online && d.default).map(d => d.id));
    if ((p.platform || "ios") === "ios" && [...checked].some(id => (list.find(x => x.id === id) || {}).kind === "ios-sim")
        && [...checked].some(id => (list.find(x => x.id === id) || {}).kind !== "ios-sim"))
      for (const d of list) if (d.kind === "ios-sim") checked.delete(d.id);   // mixed defaults: devices first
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
            ${d.default ? '<span class="badge ok">default</span>' : ""}${groupBadges(d)}
            <div class="meta">${esc(devState(d))}</div></div>`;
        const inp = row.querySelector("input");
        // Launch controls sit OUTSIDE the <label> so clicking them never toggles the device.
        const lrow = withLaunch && d.online ? launchRow(planFor(d.id), { awake: awakeOk }) : null;   // display set by sync()
        inp.onchange = () => {
          if (!multi) checked.clear();
          if (iosMix && inp.checked)      // drop the other kind (sim vs device)
            for (const id of [...checked]) { const o = list.find(x => x.id === id);
              if (o && (o.kind === "ios-sim") !== (d.kind === "ios-sim")) checked.delete(id); }
          inp.checked ? checked.add(d.id) : checked.delete(d.id);
          if (iosMix) render(); else update();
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
    if (lp.source) {
      const src = lp.source, up = lpUpstream(lp);
      const from = src.node || "another machine";
      const note = document.createElement("div"); note.className = "meta"; note.style.marginTop = "4px";
      note.innerHTML = `Copied from ${esc(from)}${src.name !== lp.name ? ` (“${esc(src.name)}”)` : ""}`
        + (src.copied_at ? ` · ${esc(new Date(src.copied_at * 1000).toLocaleDateString())}` : "")
        + (up ? ` · <b>changed there</b>: <code>${esc(up.args || "no arguments")}</code>${up.keep_awake_minutes ? ` · keep awake ${up.keep_awake_minutes} min` : ""}` : "");
      if (up) {
        const b = document.createElement("button"); b.className = "sec"; b.style.marginLeft = "6px";
        b.textContent = `Update from ${from}`;
        b.title = "Take that machine's current settings (then Save profiles)";
        b.onclick = () => {
          lp.args = up.args || ""; lp.keep_awake_minutes = up.keep_awake_minutes || 0;
          lp.source = { ...src, args: lp.args, keep_awake_minutes: lp.keep_awake_minutes, copied_at: Date.now() / 1000 };
          renderLaunchProfiles();
        };
        note.appendChild(b);
      }
      const unlink = document.createElement("button"); unlink.className = "sec"; unlink.style.marginLeft = "6px";
      unlink.textContent = "Forget source"; unlink.title = "Keep this profile but stop tracking the other machine's copy";
      unlink.onclick = () => { delete lp.source; renderLaunchProfiles(); };
      note.appendChild(unlink);
      row.appendChild(note);
    }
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
  const list = (lpDraft || []).map(x => ({ name: x.name.trim(), args: x.args, keep_awake_minutes: x.keep_awake_minutes || 0,
                                           ...(x.source ? { source: x.source } : {}) }))
    .filter(x => x.name || x.args.trim() || x.keep_awake_minutes);
  try { lpDraft = null; await saveLaunchProfiles(list); await loadProjects(); }   // defaults may have been cleared
  catch(e) { lpDraft = list; renderLaunchProfiles(); alert("Save failed: " + e.message); }
};

// <option>s for a launch-profile <select>. extra = leading [value, text] pairs.
function lpOptions(selected, extra, list = LAUNCH_PROFILES) {
  return extra.concat(list.map(x => [x.name, x.name]))
    .map(([v, t]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(t)}</option>`).join("");
}

// ---- paired machines' launch profiles ------------------------------------- //
// Shown under "From <machine>" in the launch selects of a launch plan. Picking
// one copies it into this machine's library (POST /api/launch-profiles/import)
// and selects the copy, so the plan keeps working when that machine is off.
const LP_PEER = "__ubs_peer__";
const lpPeerValue = (node, name) => LP_PEER + encodeURIComponent(node) + "/" + encodeURIComponent(name);
function lpPeerParse(v) {
  if (!v || !v.startsWith(LP_PEER)) return null;
  const [node, name] = v.slice(LP_PEER.length).split("/").map(decodeURIComponent);
  return { node, name };
}
// PEER is declared further down (paired machines); null until then.
const lpPeers = () => { try { return PEER; } catch(e) { return null; } };
const lpSame = (a, b) => (a.args || "") === (b.args || "") && (a.keep_awake_minutes || 0) === (b.keep_awake_minutes || 0);
// This machine's copy of a peer profile, if it has one.
const lpLocalCopy = (node, lp) => LAUNCH_PROFILES.find(x => x.source && x.source.node_id === node && x.source.name === lp.name)
  || LAUNCH_PROFILES.find(x => x.name === lp.name && lpSame(x, lp));
// <optgroup>s of the paired machines' profiles this machine has no copy of.
// prefer = a node id listed first (the machine the devices are on).
function lpPeerOptgroups(prefer) {
  const P = lpPeers();
  if (!P || !P.list) return "";
  const peers = [...(P.list.paired || [])].sort((a, b) => (b.node_id === prefer) - (a.node_id === prefer));
  return peers.map(p => {
    const ov = P.ov[p.node_id];
    const lps = ((ov && ov.launch_profiles) || []).filter(lp => !lpLocalCopy(p.node_id, lp));
    if (!lps.length) return "";
    return `<optgroup label="From ${esc((ov && ov.name) || p.name)} (copies it here)">` + lps.map(lp =>
      `<option value="${esc(lpPeerValue(p.node_id, lp.name))}" title="${esc(lp.args || "no arguments")}">${esc(lp.name)}${lp.args ? " — " + esc(lp.args.length > 40 ? lp.args.slice(0, 40) + "…" : lp.args) : ""}</option>`).join("")
      + "</optgroup>";
  }).join("");
}
// Copy a peer's profile here; returns this machine's profile (or null + alert).
async function lpImportPeer(ref) {
  try {
    const r = await api("POST", "/api/launch-profiles/import", { node_id: ref.node, name: ref.name });
    LAUNCH_PROFILES = r.profiles || LAUNCH_PROFILES;
    lpDraft = null; renderLaunchProfiles();
    return r.profile;
  } catch(e) { alert(`Couldn't copy the launch profile: ${e.message}`); return null; }
}
// A copied profile whose original has changed on its machine: that machine's
// current version (else null). Unknown while the machine is offline.
function lpUpstream(lp) {
  const src = lp && lp.source;
  const P = lpPeers();
  if (!src || !P) return null;
  const ov = P.ov[src.node_id];
  if (!ov || !ov.online) return null;
  const now = (ov.launch_profiles || []).find(x => x.name === src.name);
  return now && !lpSame(now, src) ? now : null;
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
// opts.awake=false hides keep-awake (iOS / Simulator: nothing the Mac can hold).
function launchRow(entry, opts = {}) {
  const showAwake = opts.awake !== false;
  const el = document.createElement("div");
  el.style.cssText = "padding:0 4px 10px 34px; border-bottom:1px solid #222733; flex-direction:column";
  const draw = () => {
    const custom = entry.choice === LP_CUSTOM;
    el.innerHTML = `<div class="row" style="align-items:center">
      <select data-l="choice" style="flex:1">${lpOptions(entry.choice,
        [["", "▶ launch with no arguments"]])}
        <option value="${LP_CUSTOM}" ${custom ? "selected" : ""}>Custom…</option>${opts.peers ? lpPeerOptgroups(opts.peerNode) : ""}</select>
      ${custom ? `<input type="text" data-l="args" value="${esc(entry.args)}" placeholder="-DFlag1 -DFlag2"
                   style="flex:2; font-family:ui-monospace,monospace; font-size:13px">` : ""}
      </div><div class="row" data-l="awakeRow" style="align-items:center; justify-content:space-between"></div>`;
    const ar = el.querySelector('[data-l="awakeRow"]');
    if (showAwake) ar.appendChild(awakeControl(() => entry.awake, v => { entry.awake = v; }));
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
    sel.onchange = async () => {
      const ref = lpPeerParse(sel.value);
      if (ref) {
        sel.disabled = true;
        const lp = await lpImportPeer(ref);
        if (lp) { entry.choice = lp.name; entry.awake = lp.keep_awake_minutes || 0; }
        draw(); if (opts.onChange) opts.onChange();
        return;
      }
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

async function installTo(projectId, buildId, btn, sim) {
  const p = PROJS.find(x => x.id === projectId);
  if (!p) { alert("Project no longer exists"); return; }
  const ios = (p.platform || "ios") === "ios";
  const pick = await pickDevices(p, { title: "Install to…", go: "Install", launch: true,
    only: ios ? (d => (d.kind === "ios-sim") === !!sim) : null,
    hint: ios ? (sim ? "Simulator build: simulators only" : "device build: simulators need a Simulator build") : "" });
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
// The same choice as a launch-plan entry's fields.
function launchPayloadEntry(e) {
  return e.choice === LP_CUSTOM ? { profile: "", args: e.args, keep_awake_minutes: e.awake }
                                : { profile: e.choice, args: "", keep_awake_minutes: e.awake };
}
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
  if (isWinClient(d)) return "Nothing to install on a Windows client: ▶ Open above runs a build straight from its folder (with its log on the Launch tab). For several clients at once with their own args, use a launch plan.";
  if (isVirt(d) && !d.online) return d.state || "Not available.";
  if (!d.online) return d.state === "unauthorized"
    ? "Accept the USB debugging prompt on the device first." : "The device is offline — it can be installed to once it's seen again.";
  if (!devInstallProjects(d).length) return `No project deploys to ${d.kind_label || d.kind} — allow that device kind in a project's settings.`;
  return "";
}
// Install / distribute runs reuse another build's artifact; they aren't builds
// themselves, so they get no Install / Distribute / Download of their own.
const isDerivedRun = (b) => b.derived ?? ["install", "distribute", "steam"].includes(b.source);
// ☁ Steam: a successful Windows build of a target with Steam set up.
function canSteam(b) {
  if (b.platform !== "windows" || isDerivedRun(b) || b.state !== "success" || !b.has_artifact) return false;
  const p = (typeof PROJS !== "undefined" ? PROJS : []).find(x => x.id === b.project_id);
  return !!(p && p.steam_content_dir && p.steam_upload_script);
}
// Download buttons: with debug symbols, ⤓ Download is the app + its symbols
// in one zip, and the app or the symbols alone are one tap away.
function dlHtml(b, cls, wrap) {
  wrap = wrap || (u => u);
  const btn = (href, label, title) =>
    `<a href="${esc(wrap(href))}" title="${esc(title)}"><button${cls ? ` class="${cls}"` : ""}>${label}</button></a>`;
  if (!b.has_symbols) return btn(b.artifact_url, "⤓ Download", "Download the build");
  return btn(b.bundle_url, "⤓ Download + symbols", "The build and its debug symbols (dSYMs / Android symbols.zip / PDBs) in one zip")
    + ` <a class="hint" href="${esc(wrap(b.artifact_url))}" title="Just the build">app only</a>`
    + ` · <a class="hint" href="${esc(wrap(b.symbols_url))}" title="Just the debug symbols, for Play Console / Meta / crash reporters">🐞 symbols</a>`;
}
function dlLinks(b, wrap) {
  wrap = wrap || (u => u);
  if (!b.has_artifact || !b.artifact_url) return "";
  return ` · <a href="${esc(wrap(b.artifact_url))}" title="Download the artifact">⤓</a>`
    + (b.has_symbols ? ` <a href="${esc(wrap(b.symbols_url))}" title="Debug symbols">🐞</a>` : "");
}
const steamBtnHtml = (b) => canSteam(b)
  ? `<button class="sec" data-a="steam" title="Fill the Steam content folder and run the upload batch file">☁ Steam${b.steam_build_id ? " ✓" : ""}</button>` : "";
async function steamUpload(b, btn, after) {
  if (!confirm("Upload this build to Steam? The target's content folder is replaced with it and its batch file runs.")) return;
  if (btn) { btn.disabled = true; btn.textContent = "Queuing…"; }
  try { if (await shipPost(`/build/${b.project_id}/steam/${b.id}`)) { refreshStatus(); loadProjectStatus(false); if (after) after(); } }
  catch(e){ alert("Steam upload failed: " + e.message); }
  finally { if (btn) { btn.disabled = false; btn.textContent = "☁ Steam"; } }
}
const isInstallable = (b) => b.has_artifact && !isDerivedRun(b);
// Builds that go onto devices (Install); Windows builds are a download only.
const canInstall = (b) => ["ios", "android"].includes(b.platform || "ios");
const isAab = (b) => /\.aab$/i.test(b.artifact || "");
function buildOptionText(b) {
  const bits = [b.version_label || "build", b.commit_short, b.created_iso, b.sim ? "Simulator" : ""].filter(Boolean);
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
  if (typeof dvLiveStop === "function") dvLiveStop();
  $("devPanel").style.display = "none";
  DP.id = null; DP.seq++; clearInterval(DP.timer); DP.timer = null;
  if (typeof daStop === "function") daStop();
}
$("dpClose").onclick = closeDevicePanel;
$("devPanel").onclick = (e) => { if (e.target === $("devPanel")) closeDevicePanel(); };

// Header, live status and power controls from the latest device record.
function renderPanelHead(d) {
  const virt = isVirt(d);
  const android = d.platform === "android" && !virt;
  $("dpTitle").textContent = d.name;
  $("dpSub").textContent = `${d.kind_label || d.kind}${d.model && d.model !== d.name ? " · " + d.model : ""} · ${devState(d)}`;
  $("dpLive").textContent = d.online && android ? (liveText(DP.live) || "") : "";
  $("dpPower").style.display = android ? "block" : "none";
  $("dpVirt").style.display = virt ? "block" : "none";
  $("dpIosNote").style.display = android || virt ? "none" : "block";
  if (virt) {
    const busy = d.state === "booting" || d.state === "shutting down";
    $("dvBoot").disabled = !d.online || d.booted || busy;
    $("dvShut").disabled = !d.booted && !busy;
    $("dvShot").disabled = !d.booted;
    $("dvLive").disabled = !d.booted;
    if (!d.booted && DP.liveShot) dvLiveStop();
    $("dvErase").disabled = $("dvDelete").disabled = busy;
    $("dvNote").textContent = (d.os_version ? `${d.kind === "ios-sim" ? "iOS" : ""} ${d.os_version} · ` : "")
      + (VCAP ? `${VCAP.running}/${VCAP.limit} boot slots in use` : "")
      + (d.kind === "ios-sim" ? " · installs need a Simulator build" : "")
      + " · runs headless: no window on the Mac — use Screen / Live to see it";
    return;
  }
  if (isWinClient(d)) {
    $("dpIosNote").innerHTML = `A client slot on this Windows PC. <b>▶ Open</b> below runs a Windows build here straight
      from the build's folder (nothing to install), with its log saved on the Launch tab. In a launch plan, several slots
      in one run = several clients side by side (host + clients, a VR client …), each with its own args and log.
      <div class="btn-row" style="margin-top:8px"><button class="danger" id="wcRemove" title="Remove this client (also from launch plans)">Remove this client</button></div>`;
    $("wcRemove").onclick = async () => {
      if (!confirm(`Remove the Windows client ${d.name}? It's also taken out of launch plans.`)) return;
      try { await api("DELETE", `/api/virtual/${encodeURIComponent(d.id)}`); closeDevicePanel(); await loadProjects(); loadDevices(); }
      catch(e) { alert("Remove failed: " + e.message); }
    };
    return;
  }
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
  daStart(id);
  $("devPanel").style.display = "flex";
  $("dvImg").style.display = "none"; $("dvImg").removeAttribute("src"); $("dvErr").textContent = "";
  $("dvDispRow").style.display = "none"; $("dvDisp").innerHTML = ""; DP.disp = "";
  if (isVirt(d)) {
    DP.timer = setInterval(async () => { if (DP.id === id) { await loadDevices(); const x = devById(id); if (x) renderPanelHead(x); } }, 8000);
  } else if (d.platform === "android") {
    refreshPanel();
    DP.timer = setInterval(refreshPanel, 10000);   // live screen state + hold countdown
  }
}
async function virtAction(action, label, force) {
  const id = DP.id; const d = devById(id); if (!d) return;
  if (action === "erase" && !force && !confirm(`Erase ${d.name}? Its apps and data are wiped.`)) return;
  const btns = ["dvBoot", "dvShut", "dvErase", "dvDelete"].map($);
  btns.forEach(b => b.disabled = true);
  $("dvErr").textContent = ""; $("dvNote").textContent = label + "…";
  if (action !== "boot") dvLiveStop();
  try {
    const r = await api("POST", `/api/devices/${encodeURIComponent(id)}/virtual`, { action, force: !!force });
    $("dvNote").textContent = "✓ " + r.message;
    if (action !== "boot") { $("dvImg").style.display = "none"; }
  } catch(e) {
    // Held by a launch run: offer to end the run's hold and go ahead.
    if (!force && /launch run/.test(e.message)
        && confirm(`${d.name} is ${e.message.replace(/^in use by /, "in use by ")}.\n\nStop the app there and ${action === "erase" ? "erase" : "shut down"} anyway?`)) {
      return virtAction(action, label, true);
    }
    $("dvErr").textContent = `${label} failed: ${e.message}`;
  }
  await loadDevices();
  if (DP.id === id) { const x = devById(id); if (x) renderPanelHead(x); btns.forEach(b => { if (b.id === "dvErase" || b.id === "dvDelete") b.disabled = false; }); }
}
$("dvBoot").onclick = () => virtAction("boot", "Booting");
$("dvShut").onclick = () => virtAction("shutdown", "Shutting down");
$("dvErase").onclick = () => virtAction("erase", "Erasing");
$("dvDelete").onclick = async () => {
  const d = devById(DP.id); if (!d) return;
  if (!confirm(`Delete ${d.name} and all its data? It's also removed from project targets and launch plans.`)) return;
  try { await api("DELETE", `/api/virtual/${encodeURIComponent(d.id)}`); closeDevicePanel(); await loadProjects(); loadDevices(); }
  catch(e) { $("dvErr").textContent = "Delete failed: " + e.message; }
};
async function dvShotOnce() {
  const id = DP.id; if (!id) return false;
  try {
    const want = DP.disp || "";
    const r = await fetch(`/api/devices/${encodeURIComponent(id)}/screenshot?t=${Date.now()}`
                          + (want ? `&display=${encodeURIComponent(want)}` : ""));
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    // Several screens (foldables): offer a choice, keep the one shot.
    let disps = []; try { disps = JSON.parse(r.headers.get("X-Displays") || "[]"); } catch(e) {}
    if (disps.length > 1 && DP.id === id) {
      const shot = r.headers.get("X-Display") || want;
      if ($("dvDisp").options.length !== disps.length)
        $("dvDisp").innerHTML = disps.map(([i, l]) => `<option value="${esc(i)}">${esc(l || "display " + i)}</option>`).join("");
      // Show what was shot only until someone picks a screen: a Live refresh
      // already in flight must not undo the pick.
      if (!DP.disp) $("dvDisp").value = shot;
      $("dvDispRow").style.display = "flex";
    }
    const url = URL.createObjectURL(await r.blob());
    if (DP.id !== id) return false;
    const old = $("dvImg").src;
    $("dvImg").src = url; $("dvImg").style.display = "block";
    if (old && old.startsWith("blob:")) URL.revokeObjectURL(old);
    $("dvErr").textContent = "";
    return true;
  } catch(e) { $("dvErr").textContent = "Screenshot failed: " + e.message; return false; }
}
$("dvShot").onclick = () => dvShotOnce();
$("dvDisp").onchange = () => { DP.disp = $("dvDisp").value; if (!DP.liveShot) dvShotOnce(); };
// Live: a screenshot every 2 s (each waits for the last), until toggled off,
// the panel closes, or a screenshot fails.
function dvLiveStop() { DP.liveShot = false; $("dvLive").textContent = "◉ Live"; }
$("dvLive").onclick = async () => {
  if (DP.liveShot) { dvLiveStop(); return; }
  DP.liveShot = true; $("dvLive").textContent = "■ Stop live";
  const id = DP.id;
  while (DP.liveShot && DP.id === id) {
    if (!await dvShotOnce()) { dvLiveStop(); break; }
    await new Promise(r => setTimeout(r, 2000));
  }
};

// ---- device panel: Now (activity) + Apps from this server ------------------ //
// /api/devices/{id}/apps: what's in front / running, what the server is doing
// with the device, and each tracked app's installed version vs our builds.
const DA = { seq: 0, timer: null, loading: false, busy: 0, data: null };
function daStop() { clearInterval(DA.timer); DA.timer = null; DA.seq++; DA.data = null; }
function daStart(id) {
  daStop();
  $("daNow").innerHTML = `<div class="meta">Checking…</div>`;
  $("daApps").innerHTML = ""; $("daErr").textContent = ""; $("daChecked").textContent = "";
  daLoad(id, false);
  DA.timer = setInterval(() => { if (DP.id === id && !DA.busy) daLoad(id, false); }, 10000);
}
async function daLoad(id, refresh) {
  if (DA.loading && !refresh) return;
  const my = DA.seq; DA.loading = true;
  try {
    const r = await fetch(`/api/devices/${encodeURIComponent(id)}/apps${refresh ? "?refresh=1" : ""}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const data = await r.json();
    if (my !== DA.seq || DP.id !== id) return;
    DA.data = data; $("daErr").textContent = "";
    daRender(id, data);
  } catch(e) {
    if (my === DA.seq) $("daErr").textContent = "Couldn't ask the device: " + e.message;
  } finally { if (my === DA.seq) DA.loading = false; }
}
$("daRefresh").onclick = () => { if (DP.id) daLoad(DP.id, true); };
// Build / run links inside the panel: close it so the log isn't hidden behind.
$("devPanel").addEventListener("click", (e) => {
  if (e.target.closest('#daNow a[href^="#"], #daApps a[href^="#"]')) closeDevicePanel();
});

const daVer = (v, b) => v && b ? `${v} (${b})` : (v || (b ? `build ${b}` : ""));
function daBuildLink(b, text) {
  return `<a href="#build=${encodeURIComponent(b.id)}" title="Open this build">${esc(text || b.version_label || b.id.slice(0, 8))}</a>`;
}
function daBuildBits(b) {
  return [b.commit_short ? `<span class="da-ver">${esc(b.commit_short)}</span>` : "",
          b.branch ? esc(b.branch) : "", b.created_at ? ago(b.created_at) : ""].filter(Boolean).join(" · ");
}

// A Windows client: each Windows target of this machine with its newest
// successful build. ▶ Open starts it here as a one-entry launch run (log
// captured, as on the Launch tab); ■ Close stops that run's client.
function winClientRender(id, r) {
  const d = devById(id) || {};
  const targets = PROJS.filter(p => !p.onboard_state && platOf(p) === "windows" && !p.host_block);
  const runs = (r.activity || []).filter(a => a.kind === "run");
  if (!targets.length) {
    $("daApps").innerHTML = `<div class="meta">No Windows target on this machine yet: add one (+ Target → Platform Windows) and build it.</div>`;
    return;
  }
  $("daApps").innerHTML = targets.map((p, i) => {
    const s = PSTATUS[p.id] || {};
    const ok = s.last_success;
    const mine = runs.find(a => a.project_id === p.id);
    return `<div class="da-app">
      <div class="da-title">${esc(p.name)} ${mine ? `<span class="badge ok">running here</span>` : ""}</div>
      <div class="da-line">${ok ? `Latest build: ${daBuildLink(ok, ok.version_label || "build")} <span class="meta" style="margin:0">· ${ago(ok.finished_at || ok.created_at)}</span>`
                               : `<span class="meta" style="margin:0">No successful build yet.</span>`}</div>
      <div class="row">
        <button class="sec" data-wc="open" data-i="${i}" ${ok ? "" : "disabled"} title="Run ${esc(ok ? ok.version_label || "the latest build" : "")} here, with its log saved (Launch tab)">▶ Open${ok && ok.version_label ? " " + esc(ok.version_label) : ""}</button>
        <button class="sec" data-wc="close" data-i="${i}" ${mine ? "" : "disabled"} title="Close it like its window's ✕">■ Close</button>
        ${mine ? `<a href="${esc(mine.link)}">log ›</a>` : ""}
      </div>
    </div>`;
  }).join("");
  $("daApps").querySelectorAll("button[data-wc]").forEach(b => b.onclick = async () => {
    const p = targets[+b.dataset.i], mine = runs.find(a => a.project_id === p.id);
    b.disabled = true; $("daErr").textContent = "";
    try {
      if (b.dataset.wc === "open") {
        const plan = { name: `${p.name} on ${d.name || id}`, entries: [{ device: id, project_id: p.id, build: "" }],
                       capture_logs: true, install: false, stop_apps: true };
        const run = await api("POST", "/api/launch-runs", { plan });
        $("daErr").style.color = "#86efac";
        $("daErr").innerHTML = `✓ Started — <a href="#run=${esc(run.id || "")}">its log is on the Launch tab</a>.`;
        setTimeout(() => { $("daErr").textContent = ""; $("daErr").style.color = ""; }, 8000);
      } else if (mine) {
        await api("POST", `/api/launch-runs/${encodeURIComponent(mine.run_id)}/entries/${mine.idx}/stop`);
      }
    } catch(e) { $("daErr").style.color = ""; $("daErr").textContent = (b.dataset.wc === "open" ? "Open" : "Close") + " failed: " + e.message; }
    setTimeout(() => { if (DP.id === id) daLoad(id, true); }, 1500);
  });
}

function daRender(id, r) {
  const d = devById(id) || {};
  if (isWinClient(d)) {
    $("daChecked").textContent = r.checked_at ? `checked ${new Date(r.checked_at * 1000).toLocaleTimeString()}` : "";
    const now = (r.activity || []).map(a => `<div class="da-line"><span class="badge run">${a.kind === "build" ? "⚙" : "▶"} ${esc(a.state)}</span>
      <a href="${esc(a.link)}">${esc(a.text)}</a></div>`);
    $("daNow").innerHTML = now.length ? now.join("") : `<div class="da-line meta" style="margin:4px 0">Nothing running on this client.</div>`;
    winClientRender(id, r);
    return;
  }
  $("daChecked").textContent = r.checked_at ? `checked ${new Date(r.checked_at * 1000).toLocaleTimeString()}` : "";
  const names = {};
  (r.apps || []).forEach(a => names[a.bundle_id] = (a.projects || []).map(p => p.name).join(" / "));

  // ---- Now ----
  const now = [];
  (r.activity || []).forEach(a => now.push(`<div class="da-line"><span class="badge run">${a.kind === "build" ? "⚙" : "▶"} ${esc(a.state)}</span>
    <a href="${esc(a.link)}">${esc(a.text)}</a></div>`));
  if (!(r.activity || []).length) now.push(`<div class="da-line meta" style="margin:4px 0">Server: not building or running anything on this device.</div>`);
  if (!r.online) {
    now.push(`<div class="da-line meta">${isVirt(d) ? "Not running — boot it to see what's on it." : "Offline — can't ask what's on it."}</div>`);
  } else {
    if (r.foreground) {
      const fg = r.foreground, tracked = names[fg.package];
      const act = (fg.activity || "").startsWith(fg.package + ".") ? fg.activity.slice(fg.package.length) : fg.activity;
      now.push(`<div class="da-line">In front: <b>${esc(tracked || fg.package)}</b>
        <span class="meta" style="margin:0">${tracked ? esc(fg.package) + " · " : ""}${esc(act || "")}</span></div>`);
    } else if (r.can_foreground) {
      now.push(`<div class="da-line meta">In front: unknown (screen off or locked?)</div>`);
    }
    if (r.lock) now.push(`<div class="da-line">Lock: ${r.lock === "locked" ? `<span class="badge amber">locked</span>` : esc(r.lock)}</div>`);
    const running = (r.apps || []).filter(a => a.running).map(a => `<b>${esc(names[a.bundle_id])}</b>`)
      .concat((r.running_apps || []).filter(a => !a.foreground).map(a => esc(a.name)));
    if (running.length) now.push(`<div class="da-line">Running: ${running.join(", ")}</div>`);
    else if (!r.can_foreground) now.push(`<div class="da-line meta">No apps running.</div>`);
    (r.notes || []).forEach(n => now.push(`<div class="meta">${esc(n)}</div>`));
  }
  $("daNow").innerHTML = now.join("");

  // ---- Apps ----
  if (!(r.apps || []).length) {
    $("daApps").innerHTML = `<div class="meta">No project with a bundle id / package name targets this kind of device.</div>`;
    return;
  }
  $("daApps").innerHTML = r.apps.map((a, i) => {
    const inst = a.installed === true, unknown = a.installed == null;
    const badges = [];
    if (a.foreground) badges.push(`<span class="badge ok">in front</span>`);
    else if (a.running) badges.push(`<span class="badge ok">running</span>`);
    if (a.status === "latest") badges.push(`<span class="badge ok">✓ latest build</span>`);
    else if (a.status === "behind") {
      // Commits are what matter (several builds can share one commit); builds as the hint.
      const bt = `${a.behind} newer build${a.behind === 1 ? "" : "s"} here`;
      badges.push(a.behind_commits != null
        ? `<span class="badge warn" title="${esc(bt)}${a.behind_commits_exact ? "" : " · commit count estimated from those builds"}">${
            a.behind_commits === 0 ? "newer build of the same commit" : `${a.behind_commits_exact ? "" : "~"}${plural(a.behind_commits, "commit")} behind`}</span>`
        : `<span class="badge warn">${a.behind} build${a.behind === 1 ? "" : "s"} behind</span>`);
    }
    else if (a.status === "ahead") badges.push(`<span class="badge amber" title="Its build number is higher than any successful build on this server — built elsewhere or from TestFlight?">newer than builds here</span>`);
    const lines = [];
    if (unknown) lines.push(`<div class="da-line meta">Installed: ${r.online ? esc(a.error || "couldn't tell") : "unknown (device offline)"}</div>`);
    else if (!inst) lines.push(`<div class="da-line">Installed: <span class="meta" style="margin:0">not installed</span></div>`);
    else {
      const when = a.updated_at ? ` · updated ${ago(a.updated_at)}` : "";
      lines.push(`<div class="da-line">Installed: <span class="da-ver">${esc(daVer(a.version, a.build) || "?")}</span><span class="meta" style="margin:0">${when}</span></div>`);
      if (a.match) lines.push(`<div class="da-line meta" style="margin:2px 0">= ${daBuildLink(a.match)}${a.match.project_name && (a.projects || []).length > 1 ? ` (${esc(a.match.project_name)})` : ""} · ${daBuildBits(a.match)}</div>`);
      else if (a.build && a.status !== "no_builds") lines.push(`<div class="da-line meta" style="margin:2px 0">No build here has number ${esc(a.build)}${a.status === "behind" ? " (an older one, since trimmed?)" : ""}.</div>`);
    }
    if (a.latest && (a.status === "behind" || !inst))
      lines.push(`<div class="da-line">Latest build: ${daBuildLink(a.latest)}${a.latest.project_name && (a.projects || []).length > 1 ? ` (${esc(a.latest.project_name)})` : ""} <span class="meta" style="margin:0">· ${daBuildBits(a.latest)}</span></div>`);
    else if (!a.latest) lines.push(`<div class="da-line meta">No successful ${d.kind === "ios-sim" ? "Simulator " : ""}builds of this app on the server yet.</div>`);
    const lp = a.last_push;
    if (lp) {
      const st = lp.in_progress ? `<span class="badge run">${esc(lp.state)}</span>`
        : lp.state === "success" ? `<span class="badge ok">✓</span>` : `<span class="badge bad">${esc(lp.state)}</span>`;
      lines.push(`<div class="da-line">Last pushed here: ${daBuildLink(lp, lp.version_label || "build")}
        <span class="meta" style="margin:0">· ${lp.source === "install" ? "Install" : "build + deploy"} · ${ago(lp.finished_at || lp.created_at)}</span> ${st}</div>`);
      if (lp.mismatch) lines.push(`<div class="da-line" style="color:#fdba74">⚠ The device has ${esc(daVer(a.version, a.build))}, not the ${esc(lp.version_label || "build")} pushed last — that install didn't take. Check the build log.</div>`);
    }
    const li = a.latest_installable;
    const offerInstall = li && r.online && (!inst || a.status === "behind" || (lp && lp.mismatch))
      && !(lp && lp.in_progress);
    const dis = r.online ? "" : "disabled";
    return `<div class="da-app">
      <div class="da-title">${esc(names[a.bundle_id])} ${badges.join(" ")}</div>
      <div class="meta" style="margin:0">${esc(a.bundle_id)}</div>
      ${lines.join("")}
      <div class="row">
        <button class="sec" data-da="open" data-i="${i}" ${dis || (!inst ? "disabled" : "")} title="Start the installed app (no logs — use ▶ Launch below to capture them)">▶ Open</button>
        <button class="sec" data-da="close" data-i="${i}" ${dis || (!a.running ? "disabled" : "")} title="Force-stop the app">■ Close</button>
        ${offerInstall ? `<button data-da="install" data-i="${i}" title="Install ${esc(li.version_label || "the latest build")} here">⤓ Install ${esc(li.version_label || "latest")}</button>` : ""}
        <button class="danger" data-da="uninstall" data-i="${i}" ${dis || (!inst ? "disabled" : "")} title="Remove the app and its data from the device">Uninstall</button>
      </div>
    </div>`;
  }).join("");
  $("daApps").querySelectorAll("button[data-da]").forEach(b => b.onclick = () => daAction(id, r.apps[+b.dataset.i], b.dataset.da, b));
}

async function daAction(id, a, action, btn) {
  const d = devById(id) || {}; const name = (a.projects || []).map(p => p.name).join(" / ") || a.bundle_id;
  if (action === "uninstall" && !confirm(`Uninstall ${name} from ${d.name || "this device"}?\n\nIts data on the device (saves, settings, downloaded content) is deleted too.`)) return;
  DA.busy++; btn.disabled = true; const label = btn.textContent;
  btn.textContent = { open: "Opening…", close: "Closing…", uninstall: "Uninstalling…", install: "Queuing…" }[action] || "…";
  $("daErr").textContent = "";
  try {
    if (action === "install") {
      const li = a.latest_installable;
      await api("POST", `/build/${encodeURIComponent(li.project_id)}/install/${encodeURIComponent(li.id)}`, { devices: [id] });
      if (typeof refreshStatus === "function") refreshStatus();
      setTimeout(() => { if (DP.id === id) daLoad(id, true); }, 1500);
      return;
    }
    const r = await api("POST", `/api/devices/${encodeURIComponent(id)}/apps`, { bundle_id: a.bundle_id, action });
    if (DP.id !== id) return;
    DA.data = r; daRender(id, r);
  } catch(e) {
    if (DP.id === id) { $("daErr").textContent = e.message; btn.textContent = label; btn.disabled = false; }
  } finally { DA.busy--; }
}

function setupInstall(d) {
  const why = devInstallBlocker(d);
  $("diBlocked").textContent = why;
  $("diForm").style.display = why ? "none" : "block";
  $("diErr").textContent = ""; $("diErr").style.color = "#fca5a5";
  if (why) return;
  const projs = devInstallProjects(d);
  const withLaunch = true;     // every platform launches with a profile / args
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
    const lr = launchRow(entry, { awake: d.platform === "android" });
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
      list = (r.builds || []).filter(isInstallable)
        .filter(b => d.platform !== "ios" || !!b.sim === (d.kind === "ios-sim"));
    } catch(e) { $("diErr").textContent = "Couldn't load builds: " + e.message; }
    if (my !== seq || panelSeq !== DP.seq) return;
    builds = list;
    const first = builds.find(b => !isAab(b)) || builds[0];
    $("diBuild").innerHTML = builds.length
      ? builds.map(b => `<option value="${esc(b.id)}" ${b === first ? "selected" : ""} ${isAab(b) ? "disabled" : ""}>${esc(buildOptionText(b))}</option>`).join("")
      : (d.kind === "ios-sim" ? "<option value=''>No Simulator builds yet — use Build to… and pick a simulator</option>"
         : "<option value=''>No successful builds with an artifact — build this project first</option>");
    $("diBuild").disabled = !builds.length;
    // A simulator with no Simulator build yet: make one from here.
    $("diBuildSim").style.display = d.kind === "ios-sim" ? "block" : "none";
    $("diBuildSim").textContent = builds.length ? "New Simulator build & install here" : "Build for Simulator & install here";
    update();
  };
  $("diBuildSim").onclick = async () => {
    $("diBuildSim").disabled = true; $("diErr").textContent = ""; $("diErr").style.color = "#fca5a5";
    try {
      await api("POST", `/build/${proj.id}`, { devices: [d.id] });
      $("diErr").style.color = "#86efac";
      $("diErr").textContent = `✓ Simulator build of ${proj.name} queued. When it finishes, ${d.name} boots and the build is `
        + "installed and launched (Launch tab). It's also listed here for later installs.";
      refreshStatus();
    } catch(e) { $("diErr").textContent = "Build failed to start: " + e.message; }
    finally { $("diBuildSim").disabled = false; }
  };

  $("diProject").onchange = () => {
    proj = projs.find(p => p.id === $("diProject").value) || projs[0];
    $("diErr").textContent = "";
    drawLaunch(); loadBuilds();
  };
  $("diBuild").onchange = update;
  // Launch what's installed: a launch run with install off, so the device's
  // log is captured and the run's Stop / timeout apply as usual.
  $("diLaunchOnly").onclick = async () => {
    const plan = { name: `${proj.name} · launch on ${d.name}`, timeout_minutes: 60, install: false,
                   capture_logs: true, stop_apps: true,
                   entries: [{ device: d.id, project_id: proj.id, build: "",
                               ...(withLaunch && entry ? launchPayloadEntry(entry) : {}) }] };
    $("diLaunchOnly").disabled = true; $("diErr").textContent = ""; $("diErr").style.color = "#fca5a5";
    try {
      await api("POST", "/api/launch-runs", { plan });
      $("diErr").style.color = "#86efac";
      $("diErr").textContent = `✓ Launching ${proj.name} on ${d.name}${isVirt(d) && !d.booted ? " (booting it first)" : ""} — the run is on the Launch tab.`;
      if (typeof lnLoadRuns === "function") lnLoadRuns();
    } catch(e) { $("diErr").textContent = "Launch failed: " + e.message; }
    finally { $("diLaunchOnly").disabled = false; }
  };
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
      $("diErr").textContent = `✓ Install queued — ${proj.name} ${b.version_label || ""} → ${d.name}. `
        + (isVirt(d) ? "It boots if needed; progress is on the Launch tab." : "Progress is in the build list.");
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
  if (!ids.length) return `<span class="meta">Installs onto ${esc(kinds)} · no default device — Build won't install; use “Build to…”</span>`;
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

// ---- project list: Project (repo) → Branch → Target ---------------------- //
// What the server calls a "group" (one repo) is a PROJECT on this page, and
// each record the server calls a project is a TARGET: one build configuration
// of a branch (dev / release / Quest …). Targets of one branch can build in
// the same folder, so a dev and a release build cost one clone.
// Which project a section is: its repo, so a paired machine's project of the
// same repo lands in this machine's section. g = null: targets outside any project.
const groupRkey = g => !g ? "_loose" : (repoKey(g.repo_url) || "id:" + g.id);
const secOpen = k => { try { return localStorage.getItem("ubs_sec_" + k) !== "0"; } catch(e) { return true; } };
const splitDefs = s => String(s || "").split(/[;,\s]+/).map(x => x.trim()).filter(Boolean);
const debugDefsOf = (p, ctx = LOCAL_CTX) => splitDefs((ctxGroup(ctx, p.group) || {}).debug_defines);
const releaseClash = (p, ctx = LOCAL_CTX) => p.channel === "release" ? splitDefs(p.scripting_defines).filter(d => debugDefsOf(p, ctx).includes(d)) : [];
const baseName = path => String(path || "").replace(/\/+$/, "").split("/").pop() || path;

async function loadProjects() {
  let projs = [];
  try { projs = await (await fetch("/api/projects")).json(); } catch(e){}
  PROJS = projs;
  const wrap = $("projects");
  // The ⚙ Project / + Target panels live inside a section; park them while the
  // sections are rebuilt, then put an open one back (with what was typed in it).
  const panels = [$("groupPanel"), $("branchPanel")];
  const inPeer = pn => !!pn.closest(".peer-proj, #peerProjects") && pn.style.display !== "none";
  const openPanel = panels.find(pn => pn.style.display !== "none" && !inPeer(pn));
  $("groupBar").after(...panels.filter(pn => !inPeer(pn)));
  // A paired machine's targets in a project with an editor open survive the
  // rebuild (renderPeers puts them back); the rest are redrawn.
  $("peerHold").append(...[...wrap.querySelectorAll(".peer-proj")].filter(peerEditing));
  wrap.innerHTML = "";
  if (!projs.length) {
    wrap.innerHTML = '<div class="card meta">No projects yet. “+ New project” below clones a repo.</div>';
  } else {
    const secs = GROUPS.filter(g => !CUR_GROUP || g.id === CUR_GROUP).map(g => [g, projs.filter(p => p.group === g.id)]);
    const loose = projs.filter(p => !groupById(p.group));
    if (!CUR_GROUP && loose.length) secs.push([null, loose]);
    for (const [g, items] of secs) wrap.appendChild(projectSection(g, items));
    if (openPanel) {
      const slot = wrap.querySelector(`[data-section="${openPanel.dataset.gid}"] [data-slot]`);
      if (slot) slot.appendChild(openPanel); else openPanel.style.display = "none";
    }
  }
  renderGroupBar();
  if (typeof renderPeers === "function") renderPeers();
  renderDevices();   // refresh the "default for" lines
  fillProjectFilter();
  scheduleOnboardPoll();
}

function projectSection(g, items) {
  const key = g ? g.id : "_loose";
  const sec = document.createElement("div"); sec.className = "proj-section"; sec.dataset.section = key;
  sec.dataset.rkey = groupRkey(g);
  const branches = [...new Set(items.map(p => p.branch || "?"))]
    .sort((a, b) => (b === "main") - (a === "main") || a.localeCompare(b));
  const nb = branches.length;
  sec.innerHTML = `
    <div class="sec-head">
      <button class="sec collapser" data-act="sec" aria-expanded="true">
        <span class="caret">▸</span> ${esc(g ? g.name : "Other targets")}
        <span class="hint" style="font-weight:400">${plural(items.length, "target")} · ${nb} branch${nb === 1 ? "" : "es"}</span></button>
      ${g ? `<span class="sec-tools">
        ${items.some(p => !p.onboard_state) ? `<button class="sec" data-act="launch" title="Launch ${esc(g.name)} on devices you pick — pick a target or let each device use its own">▶ Launch</button>` : ""}
        <button class="sec" data-act="gset" title="Settings its targets share, debug-only defines, and its devices">⚙ Project</button>
        <button class="sec" data-act="addt" title="Another build of this repo: a new branch, or another configuration of a branch (dev / release / Quest …)">+ Target</button>
      </span>` : ""}
    </div>
    <div class="meta sec-repo">${g ? esc(g.repo_url) : "Adopted folders without a remote"}</div>
    ${g ? `<div class="sec-glance" data-glance="${esc(g.id)}"></div>` : ""}
    <div data-slot></div>
    <div class="sec-body"></div>`;
  const body = sec.querySelector(".sec-body");
  for (const b of branches) {
    const ts = items.filter(p => (p.branch || "?") === b);
    const merges = [...new Set(ts.map(p => p.merge_from).filter(Boolean))];
    const folders = new Set(ts.map(p => p.local_path));
    const br = document.createElement("div"); br.className = "branch";
    br.innerHTML = `<div class="branch-head">⎇ <span class="bname">${esc(b)}</span>
        ${merges.length ? `<span class="hint" title="Before building, merges these branches into ${esc(b)}">⤵ merges ${merges.map(esc).join(", ")}</span>` : ""}
        <span class="hint">${plural(ts.length, "target")}${ts.length > 1 ? ` · ${plural(folders.size, "folder")}` : ""}</span>
        ${g ? `<button class="sec" data-addb title="Another configuration of ${esc(b)} (e.g. a release build next to the dev one)">+ Target on ${esc(b)}</button>` : ""}</div>`;
    for (const p of ts) br.appendChild(p.onboard_state ? onboardingCard(p) : projectCard(p));
    const add = br.querySelector("[data-addb]");
    if (add) add.onclick = () => openGroupPanel("target", g, { branch: b });
    body.appendChild(br);
  }
  if (!items.length) body.innerHTML = `<div class="meta" style="margin:6px 0 10px">No targets yet here — + Target adds one.</div>`;
  body.insertAdjacentHTML("beforeend", `<div class="remote-list"></div>`);   // paired machines' targets (renderPeers)
  const tog = sec.querySelector('[data-act="sec"]');
  const setOpen = open => {
    body.style.display = open ? "" : "none";
    tog.setAttribute("aria-expanded", open ? "true" : "false");
  };
  tog.onclick = () => {
    const open = body.style.display === "none";
    try { localStorage.setItem("ubs_sec_" + key, open ? "1" : "0"); } catch(e) {}
    setOpen(open);
  };
  setOpen(secOpen(key));
  if (g) renderGlance(sec.querySelector("[data-glance]"), g);
  if (g) {
    sec.querySelector('[data-act="gset"]').onclick = () => openGroupPanel("settings", g);
    sec.querySelector('[data-act="addt"]').onclick = () => openGroupPanel("target", g);
    const lb = sec.querySelector('[data-act="launch"]');
    if (lb) lb.onclick = () => qlOpen({ group: g.id });
  }
  return sec;
}

// ---- a project at a glance ---------------------------------------------- //
// Under the project's header: how many of its targets (here and on paired
// machines, same repo) have a successful build of what's on origin, a Build
// button for the rest, and each failed build with a link to its log. Either
// there's something to do (kick off / investigate) or it says so.
function glanceTargets(g) {
  const out = [];
  for (const p of PROJS) {
    if (p.group !== g.id || p.onboard_state || p.host_block) continue;
    out.push({ node: "", id: p.id, name: p.name, s: PSTATUS[p.id] || null });
  }
  let P = null;
  try { P = PEER; } catch(e) {}
  const want = repoKey(g.repo_url);
  if (P && P.list && want) for (const peer of P.list.paired || []) {
    const ov = P.ov[peer.node_id];
    if (!ov || !ov.online) continue;
    for (const t of ov.projects || []) {
      if (repoKey(t.repo_url) !== want || t.onboard_state || t.host_block) continue;
      out.push({ node: peer.node_id, machine: ov.name || peer.name, base: ov.url || peer.url,
                 id: t.id, name: t.name, s: t.status || null });
    }
  }
  return glanceMark(out);
}
// A paired machine's own targets in one of its projects (its section's glance).
function peerGlanceTargets(p, ov, items) {
  if (!ov || !ov.online || ov.error) return [];
  return glanceMark(items.filter(t => !t.onboard_state && !t.host_block).map(t => ({
    node: p.node_id, machine: ov.name || p.name, base: ov.url || p.url, id: t.id, name: t.name, s: t.status || null })));
}
function glanceMark(out) {
  for (const t of out) {
    const s = t.s || {};
    const built = s.git && s.git.built;
    t.busy = !!(s.running || s.queued);
    t.failed = !!(s.last && (s.last.state === "failed" || s.last.state === "interrupted"));
    // Up to date: a successful build, and the git check doesn't say it's behind origin.
    t.ok = !!(s.last_success && !(built && !built.current && !built.unknown));
    t.need = !!t.s && !t.busy && !t.ok;
  }
  return out;
}
function glanceLogLink(t, b) {
  return t.node
    ? `<a href="${peerUrl(t.base, "/#build=" + encodeURIComponent(b.id))}" target="_blank" rel="noopener" title="Open the log on ${esc(t.machine)}">log ↗</a>`
    : buildLink(b, "view log");
}
function renderGlance(el, g) {
  if (!el) return;
  renderGlanceTargets(el, glanceTargets(g));
}
// The badge, the ▶ Build button for what isn't up to date, and the failures,
// for any set of targets: this machine's project (with the same repo's targets
// on paired machines) or one of a paired machine's projects. Builds on another
// machine go through /api/peers/<id>/build/… like its cards' Build button.
function renderGlanceTargets(el, ts) {
  if (!ts.length) { el.innerHTML = ""; el.dataset.sig = ""; return; }
  const known = ts.filter(t => t.s);
  const ok = ts.filter(t => t.ok).length, busy = ts.filter(t => t.busy), need = ts.filter(t => t.need);
  const failed = ts.filter(t => t.failed && !t.busy);
  // All on one paired machine (its own section): say so once, not per line.
  const oneRemote = ts.every(t => t.node && t.node === ts[0].node);
  const where = t => t.node && !oneRemote ? ` <span class="hint">on ${esc(t.machine)}</span>` : "";
  const scope = oneRemote ? ` on ${ts[0].machine}` : ts.some(t => t.node) ? " (here and on paired machines)" : "";
  const parts = [`<span class="badge ${ok === ts.length ? "ok" : ok ? "amber" : "bad"}"
      title="Targets with a successful build of what's on origin, of ${ts.length}${esc(scope)}">✓ ${ok}/${ts.length} up to date</span>`];
  if (busy.length) parts.push(`<span class="badge run">● ${busy.length} building / queued</span>`);
  if (need.length) parts.push(`<button class="sec" data-glance-build title="Build${esc(oneRemote ? scope : "")}: ${esc(need.map(t => t.name + (t.node && !oneRemote ? " (" + t.machine + ")" : "")).join(", "))}">▶ Build ${
      need.length === 1 ? esc(need[0].name) : plural(need.length, "target")}</button>`);
  if (!need.length && !busy.length && !failed.length && known.length === ts.length)
    parts.push(`<span class="hint">nothing to do</span>`);
  const fails = failed.map(t => `<div class="glance-fail"><span class="failed">✕</span> <b>${esc(t.name)}</b>${where(t)}
      <span class="hint">${esc(t.s.last.state)} ${ago(t.s.last.finished_at || t.s.last.created_at)}</span> · ${glanceLogLink(t, t.s.last)}</div>`).join("");
  const sig = parts.join("") + fails;
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  el.innerHTML = `<div class="glance-row">${parts.join(" ")}</div>${fails}`;
  const btn = el.querySelector("[data-glance-build]");
  if (btn) btn.onclick = async () => {
    if (need.length > 1 && !confirm(`Build ${need.length} targets${oneRemote ? scope : ""}?\n\n${need.map(t => "• " + t.name + (t.node ? "  (on " + t.machine + ")" : "")).join("\n")}`)) return;
    btn.disabled = true; btn.textContent = "Starting…";
    const errs = [];
    for (const t of need) {
      try {
        await api("POST", t.node ? `/api/peers/${encodeURIComponent(t.node)}/build/${encodeURIComponent(t.id)}` : `/build/${encodeURIComponent(t.id)}`, {});
      } catch(e) { errs.push(`${t.name}: ${e.message}`); }
    }
    if (errs.length) alert("Some builds didn't start:\n" + errs.join("\n"));
    refreshStatus(); loadProjectStatus(false);
    try { loadPeers(true); } catch(e) {}
  };
}
function renderGlances() {
  document.querySelectorAll("[data-glance]").forEach(el => {
    const g = groupById(el.dataset.glance); if (g) renderGlance(el, g);
  });
}

// Opens ⚙ Project or + Target inside the project's section. Tapping the same
// button again closes it; a preset (Duplicate, + Target on a branch) reopens it.
function openGroupPanel(kind, g, preset, ctx = LOCAL_CTX) {
  const pn = $(kind === "settings" ? "groupPanel" : "branchPanel");
  const other = $(kind === "settings" ? "branchPanel" : "groupPanel");
  other.style.display = "none";
  const key = ctxKey(ctx, g.id);
  if (pn.style.display !== "none" && pn.dataset.gid === key && !preset) { pn.style.display = "none"; return; }
  const sec = document.querySelector(`[data-section="${CSS.escape(key)}"]`);
  if (!sec) return;
  // Make sure the section is expanded so the panel is visible.
  const body = sec.querySelector(".sec-body");
  if (body.style.display === "none") sec.querySelector('[data-act="sec"]').click();
  // A paired machine's targets sit inside a project section: open that too.
  for (let up = sec.parentElement && sec.parentElement.closest(".proj-section"); up; up = up.parentElement && up.parentElement.closest(".proj-section")) {
    const ub = up.querySelector(":scope > .sec-body");
    if (ub && ub.style.display === "none") up.querySelector(':scope > .sec-head [data-act="sec"]').click();
  }
  sec.querySelector("[data-slot]").appendChild(pn);
  pn.dataset.gid = key; pn.style.display = "block";
  kind === "settings" ? renderGroupPanel(g, ctx) : renderTargetPanel(g, preset || {}, ctx);
  pn.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// ---- groups (= projects, one per repo) ----------------------------------- //
// A project's targets share settings (a field "from project" takes the
// project's value) and a device list (badged + sorted first in lists and
// pickers). The picker narrows targets, builds, launch plans and runs to one.
let GROUPS = [], INHERITABLE = [];
let CUR_GROUP = (() => { try { return localStorage.getItem("ubs_group") || ""; } catch(e) { return ""; } })();
const groupById = id => GROUPS.find(g => g.id === id);
const curGroup = () => groupById(CUR_GROUP);
const inCurGroup = p => !CUR_GROUP || p.group === CUR_GROUP;
// home: the machine the plan / run belongs to ("" = this one). Another
// machine's targets count when they build the group's repo.
function entriesInGroup(entries, home) {
  if (!CUR_GROUP || !(entries || []).length) return true;
  const want = repoKey((curGroup() || {}).repo_url);
  return entries.some(e => {
    const node = entryNode(e, home);
    if (!node) { const p = PROJS.find(x => x.id === e.project_id); return p && p.group === CUR_GROUP; }
    const t = projOn(node, e.project_id);
    return !!(want && t && repoKey(t.repo_url) === want);
  });
}
// A project's devices: its list plus its targets' default devices.
function groupDeviceSet(g) {
  const s = new Set(g.devices || []);
  for (const p of PROJS) if (p.group === g.id) for (const id of defaultIds(p)) s.add(id);
  return s;
}
function groupBadges(d) {
  const gs = CUR_GROUP ? [curGroup()].filter(Boolean) : GROUPS;
  return gs.filter(g => groupDeviceSet(g).has(d.id))
    .map(g => ` <span class="badge ok" title="In ${esc(g.name)}'s devices">★ ${esc(g.name)}</span>`).join("");
}
function sortByGroup(list) {
  const g = curGroup(); if (!g) return list;
  const s = groupDeviceSet(g);
  return [...list].sort((a, b) => (s.has(b.id) ? 1 : 0) - (s.has(a.id) ? 1 : 0));
}
async function loadGroups() {
  try {
    const r = await (await fetch("/api/groups")).json();
    GROUPS = r.groups || []; INHERITABLE = r.inheritable || [];
  } catch(e) { GROUPS = []; }
  if (CUR_GROUP && !curGroup()) CUR_GROUP = "";
  renderGroupBar();
}
function renderGroupBar() {
  const sel = $("groupSel");
  const count = id => PROJS.filter(p => p.group === id).length;
  sel.innerHTML = `<option value="">All projects (${PROJS.length} targets)</option>`
    + GROUPS.map(g => `<option value="${esc(g.id)}">${esc(g.name)} (${plural(count(g.id), "target")})</option>`).join("");
  sel.value = CUR_GROUP;
  $("groupBar").style.display = GROUPS.length > 1 || CUR_GROUP ? "flex" : "none";
}
$("groupSel").onchange = () => {
  CUR_GROUP = $("groupSel").value;
  try { localStorage.setItem("ubs_group", CUR_GROUP); } catch(e) {}
  $("groupPanel").style.display = $("branchPanel").style.display = "none";
  loadProjects(); fillProjectFilter(); loadAllBuilds(true); renderDevices();
  if (typeof lnRenderPlans === "function") { lnRenderPlans(); lnLoadRuns(); }
};

// Pre-build steps editor (target settings and ⚙ Project). lock(on, s)
// shows s read-only (a target using the project's steps).
function stepsEditor(wrap, initial, addBtn) {
  let steps = JSON.parse(JSON.stringify(initial || [])), locked = false;
  const render = () => {
    wrap.innerHTML = "";
    wrap.classList.toggle("inherited", locked);
    wrap.style.pointerEvents = locked ? "none" : "";
    if (addBtn) addBtn.disabled = locked;
    if (!steps.length) { wrap.innerHTML = '<div class="meta">No pre-build steps.</div>'; return; }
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
          if (inp.dataset.k === "type") render();
        };
      });
      row.querySelector('[data-m="up"]').onclick = () => { [steps[idx-1],steps[idx]]=[steps[idx],steps[idx-1]]; render(); };
      row.querySelector('[data-m="down"]').onclick = () => { [steps[idx+1],steps[idx]]=[steps[idx],steps[idx+1]]; render(); };
      row.querySelector('[data-m="rm"]').onclick = () => { steps.splice(idx,1); render(); };
      wrap.appendChild(row);
    });
  };
  if (addBtn) addBtn.onclick = () => { steps.push({name:"", type:"executeMethod", value:"", enabled:true}); render(); };
  render();
  return {
    get: () => steps,
    set: (v) => { steps = JSON.parse(JSON.stringify(v || [])); render(); },
    lock: (on, v) => { locked = on; if (v !== undefined) steps = JSON.parse(JSON.stringify(v || [])); render(); },
  };
}

// "from project" toggles on a target's inheritable fields. Returns a getter for
// the target's inherit list. A ticked field shows the project's value, locked.
function wireInherit(area, p, stepsEd, ctx = LOCAL_CTX) {
  const g = ctxGroup(ctx, p.group);
  if (!g) return null;
  const st = g.settings || {};
  const inh = new Set((p.inherit || []).filter(k => k in st));
  for (const spec of ctx.inheritable) {
    const k = spec.key;
    if (!(k in st)) continue;
    let el = null, anchor = null;
    if (spec.type === "steps") { el = area.querySelector(`#steps-${p.id}`); anchor = el; }
    else if (spec.type === "profile") { el = area.querySelector("[data-lp-default]"); anchor = el; }
    else {
      el = area.querySelector(`[data-f="${k}"]`);
      anchor = el && (spec.type === "bool" ? el.closest(".toggle") : el);
    }
    if (!el || !anchor) continue;
    const tg = document.createElement("label"); tg.className = "inh";
    tg.innerHTML = `<input type="checkbox"> from project`;
    tg.title = `Use ${g.name}'s shared value (⚙ Project) — untick to set it for this target only`;
    anchor.parentNode.insertBefore(tg, anchor);
    const cb = tg.querySelector("input"); cb.checked = inh.has(k);
    const apply = () => {
      const on = cb.checked;
      if (spec.type === "steps") { stepsEd.lock(on, on ? st[k] : undefined); return; }
      if (spec.type === "bool") { if (on) el.checked = !!st[k]; el.disabled = on; anchor.classList.toggle("inherited", on); return; }
      if (on) el.value = st[k] || "";
      if (spec.type === "profile" && on) el.dispatchEvent(new Event("change"));
      el.disabled = on; el.classList.toggle("inherited", on);
    };
    cb.onchange = () => { cb.checked ? inh.add(k) : inh.delete(k); apply(); };
    apply();
  }
  return () => [...inh];
}

// ---- ⚙ Project: shared settings, debug-only defines, device list ---------- //
function renderGroupPanel(g, ctx = LOCAL_CTX) {
  const pn = $("groupPanel");
  const st = JSON.parse(JSON.stringify(g.settings || {}));
  const members = ctx.projects.filter(p => p.group === g.id);
  const PL = { ios: " (iOS)", android: " (Android / Quest)", windows: " (Windows)" };
  pn.innerHTML = `
    <div class="proj-head"><b>⚙ ${esc(g.name)} — project settings</b><button class="sec" data-g="close" style="padding:6px 10px">✕</button></div>
    ${ctx.remote ? `<div class="meta remote-note">On <b>${esc(ctx.where)}</b>: saved there, through this machine. Its devices and launch profiles;
      folder paths are on ${esc(ctx.where)}.</div>` : ""}
    <label>Name</label><input type="text" data-g="name" value="${esc(g.name)}">
    <div class="meta">${esc(g.repo_url)} · ${plural(members.length, "target")}: ${members.map(p => esc(p.name)).join(", ") || "—"}</div>

    <label style="margin-top:14px">Debug-only defines
      <small class="hint">(scripting defines that must never ship: a <b>release</b> target refuses to build if its defines,
      or the repo's ProjectSettings for that platform, contain any of these. Separate with ; or spaces)</small></label>
    <input type="text" data-g="debugdefs" value="${esc(g.debug_defines || "")}" placeholder="DEBUG_MENU;CHEATS;TK_IOS_DEV">
    <div class="meta" data-g="dbgnote"></div>

    <div class="meta" style="margin-top:14px">Shared settings: tick “shared” and every target of the project uses that value
      (a target can still override one in its own settings). What makes a target a target stays per target:
      branch, platform, scripting defines, Addressables profile / path, CCD environment, devices, auto-build.</div>
    <div class="row" style="align-items:center; margin-top:6px">
      <select data-g="fillsel" style="flex:2"><option value="">Fill from a target…</option>
        ${members.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}</select>
    </div>
    <div data-g="rows"></div>
    <label style="margin-top:14px">Devices <small class="hint">(this project's devices: badged ★ and listed first everywhere; nothing is hidden. Its targets' default devices count too.)</small></label>
    <div data-g="devs"></div>
    <div class="btn-row" style="margin-top:12px"><button data-g="save">Save project</button></div>
    <div class="meta" data-g="err" style="color:#fca5a5"></div>`;
  const q = k => pn.querySelector(`[data-g="${k}"]`);
  // Which release targets would be blocked by the list as typed.
  const dbgNote = () => {
    const defs = new Set(splitDefs(q("debugdefs").value));
    const rel = members.filter(p => p.channel === "release");
    const hit = rel.map(p => [p, splitDefs(p.scripting_defines).filter(d => defs.has(d))]).filter(([, b]) => b.length);
    const n = q("dbgnote");
    n.style.color = hit.length ? "#fca5a5" : "";
    n.textContent = hit.length
      ? "Would block: " + hit.map(([p, b]) => `${p.name} (${b.join(", ")})`).join("; ")
      : rel.length ? `Guards ${plural(rel.length, "release target")}: ${rel.map(p => p.name).join(", ")}.`
                   : "No target is marked release yet (a target's Kind, in its Edit panel).";
  };
  q("debugdefs").oninput = dbgNote; dbgNote();
  const rowsW = q("rows");
  const editors = {};
  const drawRows = () => {
    rowsW.innerHTML = "";
    for (const spec of ctx.inheritable) {
      const k = spec.key, on = k in st;
      const row = document.createElement("div"); row.className = "gset-row";
      row.innerHTML = `<label class="inh"><input type="checkbox" ${on ? "checked" : ""}> shared · ${esc(spec.label)}<small class="hint">${PL[spec.platform] || ""}</small></label>
        <div data-v></div>`;
      const v = row.querySelector("[data-v]");
      v.style.display = on ? "" : "none";
      if (spec.type === "text") {
        v.innerHTML = `<input type="text" value="${esc(st[k] || "")}">`;
        v.querySelector("input").oninput = (e) => { st[k] = e.target.value; };
      } else if (spec.type === "bool") {
        v.innerHTML = `<label class="toggle" style="margin-top:2px"><input type="checkbox" ${st[k] ? "checked" : ""}> on</label>`;
        v.querySelector("input").onchange = (e) => { st[k] = e.target.checked; };
      } else if (spec.type === "profile") {
        v.innerHTML = `<select>${lpOptions(st[k] || "", [["", "— none (plain launch) —"]], ctx.profiles)}</select>`;
        v.querySelector("select").onchange = (e) => { st[k] = e.target.value; };
      } else if (spec.type === "steps") {
        v.innerHTML = `<div></div><button class="sec" style="margin-top:6px">+ Add step</button>`;
        editors[k] = stepsEditor(v.firstElementChild, st[k] || [], v.querySelector("button"));
      }
      row.querySelector(".inh input").onchange = (e) => {
        if (e.target.checked) {
          st[k] = spec.type === "bool" ? false : spec.type === "steps" ? [] : "";
        } else { delete st[k]; }
        drawRows();
      };
      rowsW.appendChild(row);
    }
  };
  drawRows();
  // Fill from a target: its values for every setting, all ticked shared.
  q("fillsel").onchange = (e) => {
    const p = ctx.projects.find(x => x.id === e.target.value); if (!p) return;
    for (const spec of ctx.inheritable) {
      const v = p[spec.key];
      if (spec.type === "bool") st[spec.key] = !!v;
      else if (spec.type === "steps") { if ((v || []).length) st[spec.key] = v; }
      else if (v) st[spec.key] = v;
    }
    e.target.value = ""; drawRows();
  };
  const devs = new Set(g.devices || []);
  const dw = q("devs");
  for (const d of ctx.devices) {
    const l = document.createElement("label"); l.className = "pick";
    l.innerHTML = `<input type="checkbox" ${devs.has(d.id) ? "checked" : ""}><span class="${dotCls(d)}"></span>
      <div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind)}</span></div>`;
    l.querySelector("input").onchange = (e) => { e.target.checked ? devs.add(d.id) : devs.delete(d.id); };
    dw.appendChild(l);
  }
  q("close").onclick = () => { pn.style.display = "none"; };
  q("save").onclick = async () => {
    for (const [k, ed] of Object.entries(editors)) if (k in st) st[k] = ed.get();
    q("err").textContent = "";
    try {
      await api("PATCH", ctx.url(`/api/groups/${g.id}`), { name: q("name").value, settings: st, devices: [...devs],
                                                  debug_defines: q("debugdefs").value, if_edited_at: g.edited_at || 0 });
      pn.style.display = "none";
      await ctx.reload();
    } catch(e) { q("err").textContent = "Save failed: " + e.message; }
  };
}

// ---- + Target: a new build configuration of the project's repo ------------ //
// preset: {branch, base, platform, share, duplicate} — e.g. from Duplicate on a
// target card, or "+ Target on <branch>".
function cloneSizeText(p, ctx = LOCAL_CTX) {
  if (ctx.remote) return "";     // the disk report is this machine's
  const it = (HD && HD.report && HD.report.items || []).find(i => i.id === "proj:clone:" + p.id);
  return it && it.bytes ? fmtBytes(it.bytes) : "";
}
function renderTargetPanel(g, preset, ctx = LOCAL_CTX) {
  const pn = $("branchPanel");
  const members = ctx.projects.filter(p => p.group === g.id && !p.onboard_state);
  const known = [...new Set(members.map(p => p.branch))].sort();
  const base0 = preset.base ? ctx.projects.find(p => p.id === preset.base) : null;
  pn.innerHTML = `
    <div class="proj-head"><b>${base0 ? `Duplicate ${esc(base0.name)}` : `Add a target to ${esc(g.name)}`}</b>
      <button class="sec" data-b="close" style="padding:6px 10px">✕</button></div>
    ${ctx.remote ? `<div class="meta remote-note">On <b>${esc(ctx.where)}</b>: saved there, through this machine. Its devices and launch profiles;
      folder paths are on ${esc(ctx.where)}.</div>` : ""}
    <div class="meta">A target is one build of this repo: a branch + platform with its own scripting defines,
      Addressables profile, CCD environment, devices and triggers. Targets of the same branch can build in the same
      folder — a dev and a release target cost one clone.</div>
    <div class="row">
      <div style="flex:2"><label>Branch</label>
        <div class="row"><select data-b="branch" style="flex:1">
            <optgroup label="Branches with targets">${known.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("")}</optgroup>
            <optgroup label="Other branches on origin" data-b="remote"><option value="" disabled>loading…</option></optgroup>
          </select>
          <input type="text" data-b="branchTxt" placeholder="or type a branch" style="flex:1"></div></div>
      <div><label>Platform</label><select data-b="platform">
        ${[["ios", "iOS"], ["android", "Android / Quest"], ["windows", "Windows (IL2CPP)"]].map(([v, t]) =>
          `<option value="${v}">${t}${ctx.buildPlatforms && !ctx.buildPlatforms.includes(v) ? ` — not on ${esc(ctx.where)}` : ""}</option>`).join("")}
        </select></div>
    </div>
    <div class="row">
      <div style="flex:2"><label>Start as a copy of</label>
        <select data-b="base"><option value="">— nothing (the project's shared settings only) —</option>
          ${members.map(p => `<option value="${esc(p.id)}">${esc(p.name)} · ${esc(p.branch)} · ${PLATFORM_LABEL[p.platform || "ios"]}</option>`).join("")}</select></div>
      <div><label>Kind</label><select data-b="channel">
        <option value="">—</option><option value="dev">Dev</option><option value="release">Release</option></select></div>
    </div>
    <div class="toggle" data-b="dupwrap"><input type="checkbox" data-b="dup" checked><label>Copy all of its settings
      <small class="hint">(defines, Addressables, CCD environment, devices, launch, triggers — then change what differs.
      Untick to copy only settings the project can share)</small></label></div>
    <label>Name</label><input type="text" data-b="name" data-auto="1">
    <label>Folder</label>
    <div data-b="folders"></div>
    <div class="btn-row" style="margin-top:12px"><button data-b="go">Add target</button></div>
    <div class="meta" data-b="err" style="white-space:pre-wrap"></div>`;
  const q = s => pn.querySelector(`[data-b="${s}"]`);
  const branch = () => q("branchTxt").value.trim() || q("branch").value;
  const taken = n => ctx.projects.some(p => p.name.toLowerCase() === n.toLowerCase());
  const autoName = () => {
    if (q("name").dataset.auto !== "1") return;
    const b = branch(); if (!b) { q("name").value = ""; return; }
    const plat = q("platform").value, ch = q("channel").value;
    const bp = ctx.projects.find(p => p.id === q("base").value);
    if (bp && bp.branch === b && (bp.platform || "ios") === plat) {
      // A copy on the same branch: named after what it copies, e.g. game_ios -> game_ios_release.
      const stem = bp.name.replace(/_(dev|release)$/i, "") + (ch ? `_${ch}` : "");
      let n = stem, i = 2;
      while (taken(n)) n = `${stem}_${i++}`;
      q("name").value = n; return;
    }
    const multiPlat = members.some(p => p.branch === b && (p.platform || "ios") !== plat) || /^(main|master|develop)$/.test(b);
    let stem = `${g.name}_${b}` + (multiPlat ? `_${plat}` : "") + (ch ? `_${ch}` : "");
    let n = stem, i = 2;
    if (taken(n) && !multiPlat) n = stem = `${g.name}_${b}_${plat}` + (ch ? `_${ch}` : "");
    while (taken(n)) n = `${stem}_${i++}`;
    q("name").value = n;
  };
  q("name").oninput = () => { q("name").dataset.auto = "0"; };
  let folder = "", folderTouched = false;
  const drawFolders = () => {
    const plat = q("platform").value, b = branch();
    const same = members.filter(p => (p.platform || "ios") === plat);
    // One option per folder (several targets can already share one).
    const byDir = new Map();
    for (const p of same) { if (!byDir.has(p.local_path)) byDir.set(p.local_path, []); byDir.get(p.local_path).push(p); }
    const dirs = [...byDir.values()];
    const onBranch = ts => ts.some(p => p.branch === b);
    if (!folderTouched) {
      // Default: share the folder already on this branch (the base's if it is).
      const pick = (base0 && (base0.platform || "ios") === plat && base0.branch === b && base0)
        || (dirs.find(onBranch) || [])[0];
      folder = pick ? pick.id : "";
    }
    if (folder && !same.some(p => p.id === folder)) folder = "";
    // Options are keyed by the first target of each folder.
    if (folder) { const f = same.find(p => p.id === folder); folder = byDir.get(f.local_path)[0].id; }
    const sizes = members.map(m => cloneSizeText(m, ctx)).filter(Boolean);
    const w = q("folders"); w.innerHTML = "";
    const opt = (val, title, sub) => {
      const l = document.createElement("label"); l.className = "pick";
      l.innerHTML = `<input type="radio" name="bfolder" ${folder === val ? "checked" : ""}>
        <div><b>${title}</b><div class="meta">${sub}</div></div>`;
      l.querySelector("input").onchange = () => { folder = val; folderTouched = true; };
      w.appendChild(l);
    };
    for (const ts of dirs.sort((x, y) => onBranch(y) - onBranch(x))) {
      const p = ts[0], sz = cloneSizeText(p, ctx), brs = [...new Set(ts.map(t => t.branch))];
      const names = ts.map(t => esc(t.name)).join(", ");
      if (onBranch(ts))
        opt(p.id, `Same folder as ${names}`, `📁 ${esc(baseName(p.local_path))} — already on ${esc(b)}: no new clone, no branch switch.
          Only what differs (defines, Addressables profile …) recompiles / re-imports when the two alternate.
          Give each target its own Addressables output path if both build content.`);
      else
        opt(p.id, `Share ${names}'s folder`, `📁 ${esc(baseName(p.local_path))} (${esc(brs.join(", "))} ⇄ ${esc(b || "this branch")})${sz ? `; saves ~${sz}` : ""}.
          Same build target, so most of the Library is reused; changed files and symbols re-import / recompile on each switch.`);
    }
    opt("", "Its own clone", `A fresh clone + Library${sizes.length ? ` (~${sizes[0]} like the others)` : ""}. Best for a branch
      that's built often alongside another one: no switching at all.`);
    if (!same.length) {
      const m = document.createElement("div"); m.className = "meta";
      m.textContent = `No ${plat === "ios" ? "iOS" : "Android"} target in this project to share a folder with — sharing across iOS and Android would re-import the whole Library on every switch.`;
      w.appendChild(m);
    }
  };
  const changed = () => { autoName(); drawFolders(); };
  q("branch").onchange = () => { q("branchTxt").value = ""; guessPlat(); changed(); };
  q("branchTxt").oninput = () => { guessPlat(); changed(); };
  q("platform").onchange = changed;
  q("channel").onchange = autoName;
  const guessPlat = () => {
    if (q("base").value) return;               // a copy keeps its base's platform
    const b = branch().toLowerCase();
    if (/ios|iphone|ipad/.test(b)) q("platform").value = "ios";
    else if (/android|quest|oculus|meta/.test(b)) q("platform").value = "android";
    else if (/(^|[^a-z])(win(dows)?|pc|desktop|steam)([^a-z]|$)/.test(b)) q("platform").value = "windows";
  };
  q("base").onchange = () => {
    const bp = ctx.projects.find(p => p.id === q("base").value);
    q("dupwrap").style.display = bp ? "" : "none";
    if (bp) {
      q("platform").value = bp.platform || "ios";
      if (!q("branchTxt").value.trim()) q("branch").value = bp.branch;
    }
    changed();
  };
  // Preset (Duplicate / + Target on a branch).
  if (preset.branch) q("branch").value = preset.branch;
  if (preset.platform) q("platform").value = preset.platform;
  if (base0) { q("base").value = base0.id; q("platform").value = base0.platform || "ios"; if (!preset.branch) q("branch").value = base0.branch; }
  else if (!preset.branch && members[0]) { q("branch").value = members[0].branch; q("platform").value = members[0].platform || "ios"; }
  q("dupwrap").style.display = q("base").value ? "" : "none";
  if (base0 && base0.channel === "dev") q("channel").value = "release";       // the usual reason to duplicate
  else if (base0 && base0.channel === "release") q("channel").value = "dev";
  changed();
  (async () => {
    const src = members[0], grp = q("remote");
    if (!src) { grp.innerHTML = "<option value='' disabled>type the branch →</option>"; return; }
    try {
      const r = await api("GET", ctx.url(`/api/projects/${src.id}/branches`));
      const others = (r.branches || []).filter(b => !known.includes(b));
      grp.innerHTML = others.length ? others.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("")
                                    : "<option value='' disabled>(none)</option>";
    } catch(e) { grp.innerHTML = "<option value='' disabled>couldn't list branches — type one →</option>"; }
  })();
  q("close").onclick = () => { pn.style.display = "none"; };
  q("go").onclick = async (ev, force) => {
    const body = { name: q("name").value.trim(), branch: branch(), platform: q("platform").value,
                   base: q("base").value, duplicate: !!q("base").value && q("dup").checked, share_with: folder };
    if (force) body.force = true;
    q("err").style.color = "#fca5a5"; q("err").textContent = "";
    if (!body.name || !body.branch) { q("err").textContent = "Pick a branch and a name."; return; }
    q("go").disabled = true; q("go").textContent = folder ? "Checking the branch…" : "Starting the clone…";
    try {
      const made = await api("POST", ctx.url(`/api/groups/${g.id}/projects`), body);
      const ch = q("channel").value;
      if (made && made.id && ch !== (made.channel || "")) await api("PATCH", ctx.url(`/api/projects/${made.id}`), { channel: ch });
      pn.style.display = "none";
      if (made && made.id && !ctx.remote) try { localStorage.setItem("ubs_open_" + made.id, "1"); } catch(e) {}
      await ctx.reload();
      const card = made && document.querySelector(`[data-card="${CSS.escape(ctxKey(ctx, made.id))}"]`);
      if (card) card.scrollIntoView({ block: "center", behavior: "smooth" });
    } catch(e) {
      if (!force && /Unity/.test(e.message) && /force/.test(e.message) &&
          confirm(e.message.replace(" Send force to do it anyway.", "") + "\n\nShare the folder anyway?")) {
        q("go").disabled = false; return q("go").onclick(ev, true);
      }
      q("err").textContent = "✕ " + e.message;
    } finally { q("go").disabled = false; q("go").textContent = "Add target"; }
  };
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
    try { jobWatch((await api("DELETE", `/api/projects/${p.id}?delete_files=${del}&background=1`)).job); await loadProjects(); }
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
const PLATFORM_LABEL = { ios: "iOS", android: "Android / Quest", windows: "Windows" };
// Platforms whose builds install onto devices; the rest (Windows) are a download.
const DEVICE_PLATFORMS = ["ios", "android"];
const onDevices = p => DEVICE_PLATFORMS.includes(platOf(p));

// What sets a target apart, at a glance: kind, defines (debug-only ones
// highlighted), Addressables profile, CCD environment, triggers, folder.
function targetBadges(p) {
  const out = [];
  if (p.channel === "release") out.push(`<span class="badge ok" title="Release target: refuses to build with the project's debug-only defines">RELEASE</span>`);
  else if (p.channel === "dev") out.push(`<span class="badge amber" title="Dev target">DEV</span>`);
  const dbg = new Set(debugDefsOf(p)), clash = releaseClash(p);
  if (clash.length) out.push(`<span class="badge bad" title="A release target can't build with debug-only defines">⚠ debug define in release</span>`);
  if (p.host_block) out.push(`<span class="badge amber" title="${esc(p.host_block)}">⚠ not on this machine</span>`);
  for (const d of splitDefs(p.scripting_defines))
    out.push(`<span class="badge def${dbg.has(d) ? (p.channel === "release" ? " bad" : " amber") : ""}" title="${
      dbg.has(d) ? "Debug-only define (⚙ Project)" : "Scripting define"}">${esc(d)}</span>`);
  if (p.addressables_profile) out.push(`<span class="badge" title="Addressables profile">📦 ${esc(p.addressables_profile)}</span>`);
  if (p.ccd_environment) out.push(`<span class="badge" title="CCD environment">☁ ${esc(p.ccd_environment)}</span>`);
  out.push(p.auto_build === false
    ? `<span class="badge" title="Git pushes don't build this target; build it by hand">✋ manual</span>`
    : `<span class="badge" title="A git push to ${esc(p.merge_from && p.push_merge !== false ? p.merge_from : p.branch)} builds this target">⚡ on push</span>`);
  if (p.merge_from) out.push(`<span class="badge" title="Merges origin/${esc(p.merge_from)} first${
    p.push_merge === false ? "; the merge is NOT pushed back" : " and pushes the merged branch back"}">⤵ ${esc(p.merge_from)}${p.push_merge === false ? " (local)" : " ↑"}</span>`);
  const sh = p.shares_folder_with || [];
  out.push(`<span class="badge folder${sh.length ? " shared" : ""}" title="${esc(p.local_path)}${
    sh.length ? "\nSame folder as: " + esc(sh.join(", ")) : ""}">📁 ${esc(baseName(p.local_path))}${sh.length ? ` ⇄ ${sh.length}` : ""}</span>`);
  return out.join(" ");
}

function projectCard(p) {
  const el = document.createElement("div"); el.className = "card"; el.dataset.card = p.id;
  const needs = [];
  // Only iOS needs the Apple bits (Android signs with the debug keystore by
  // default; Windows needs no identity at all).
  if (platOf(p) === "ios") {
    if (!p.development_team) needs.push("Team ID");
    if (!p.bundle_id) needs.push("Bundle ID");
  }
  const platBadge = `<span class="badge">${PLATFORM_LABEL[p.platform||"ios"] || esc(p.platform)}</span> ` + targetBadges(p);
  const versionBadge = p.unity_version
    ? `<span class="badge ok">${p.unity_version}</span>` : `<span class="badge warn">no version</span>`;
  const scriptBadge = p.build_script_installed
    ? `<span class="badge ok">build script ✓</span>` : `<span class="badge warn">no build script</span>`;
  el.innerHTML = `
    <div class="proj-head">
      <button class="sec collapser proj-toggle" data-act="toggle" aria-expanded="false" title="Show / hide details">
        <span class="caret">▸</span> <span class="proj-name">${esc(p.name)}</span></button>
      <span class="head-btns">
        <button class="sec icon-btn" data-act="edit" title="Edit this target's settings" aria-label="Edit">⚙</button>
        ${groupById(p.group) ? `<button class="sec icon-btn" data-act="dup" title="Duplicate: a new target starting as a copy of this one (e.g. a release build next to this dev one)" aria-label="Duplicate">⧉</button>` : ""}
        <button class="sec" data-act="launch" title="Launch ${esc(p.name)} on devices you pick (an ad-hoc launch run)" aria-label="Launch">▶<span class="ql-lbl"> Launch</span></button>
        <button data-act="build" class="build-btn" ${needs.length || releaseClash(p).length || p.host_block ?"disabled":""}
          ${p.host_block ? `title="${esc(p.host_block)}"` : releaseClash(p).length ? `title="Release target with debug-only defines: ${esc(releaseClash(p).join(", "))}"` : ""}>Build${needs.length?" (configure first)":""}</button>
      </span>
    </div>
    <div class="sum-badges">${platBadge} <span data-sumbadges="${p.id}">${summaryBadges(p)}</span></div>
    <div data-tprog="${p.id}">${targetProgHtml(p.id)}</div>
    <div class="proj-body" style="display:none">
    <div style="margin-top:8px">${versionBadge} ${scriptBadge}</div>
    <div class="meta">⎇ ${esc(p.branch)}${p.bundle_id ? " · " + esc(p.bundle_id) : ""}${
      isAndroid(p) ? " · " + (p.android_build_aab ? "AAB" : "APK")
                   + (p.keystore_path ? " · release-signed" : " · debug-signed") : ""}</div>
    <div class="meta">${esc(p.local_path)}</div>
    ${needs.length ? `<div class="meta" style="color:#fbbf24">Needs: ${needs.join(", ")} — tap ⚙ Edit</div>` : ""}
    ${p.host_block ? `<div class="meta" style="color:#fbbf24">${esc(p.host_block)}</div>` : ""}
    <div data-chips="${p.id}" style="margin-top:6px">${chipsHtml(p)}</div>
    <div class="st" data-status="${p.id}">${statusHtml(p)}</div>
    <div class="btn-row">
      ${onDevices(p) ? `<button class="sec" data-act="buildto" ${needs.length || p.host_block ?"disabled":""} title="Build and install to devices you pick">Build to…</button>` : ""}
      ${p.merge_from && p.merge_from !== p.branch ? `<button class="sec" data-act="merge" title="Merge origin/${esc(p.merge_from)} into ${esc(p.branch)} here, resolving any conflicts on the page">⤵ Merge…</button>` : ""}
    </div>
    ${!isAndroid(p) && allowedKinds(p).includes("ios-sim") ? `<div class="btn-row">
      <button class="sec" data-act="buildsim" ${p.bundle_id ? "" : "disabled"}
        title="Build for the iOS Simulator (unsigned, no Team ID needed) without installing anywhere — launch plans and Install pick it up">Build for Simulator</button>
    </div>` : ""}
    ${onDevices(p) ? `<div class="btn-row">
      <button class="sec" data-act="devlogs">Device logs (relaunch)</button>
      <button class="sec" data-act="lastlogs">Last run logs</button>
      <button class="sec" data-act="logzip" title="Download all log sources as a zip">⤓ Logs zip</button>
    </div>` : ""}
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
  el.querySelector('[data-act="launch"]').onclick = (ev) => { ev.stopPropagation(); qlOpen({ target: p.id }); };
  if (el.querySelector('[data-act="buildto"]')) el.querySelector('[data-act="buildto"]').onclick = async () => {
    const pick = await pickDevices(p, { title: "Build and install to…", go: "Build & install", launch: true });
    const ids = pick && (Array.isArray(pick) ? pick : pick.ids);
    if (ids && ids.length) startBuild(p, ids, Array.isArray(pick) ? null : pick);
  };
  // The editor lives in the card's details: open them first if they're folded.
  el.querySelector('[data-act="edit"]').onclick = () => {
    if (body.style.display === "none") setOpen(true);
    toggleEdit(el, p);
    if (el.querySelector(".editArea").style.display === "block") el.querySelector(".editArea").scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const mb = el.querySelector('[data-act="merge"]');
  if (mb) mb.onclick = () => openMerge(p);
  const dup = el.querySelector('[data-act="dup"]');
  if (dup) dup.onclick = () => openGroupPanel("target", groupById(p.group), { base: p.id, branch: p.branch });
  const bs = el.querySelector('[data-act="buildsim"]');
  if (bs) bs.onclick = () => startBuild(p, null, null, { simulator: true });
  wireStatus(el, p);
  // Logs read from ONE device: auto-picked when only one is online.
  const logDev = async () => {
    const ids = await pickDevices(p, { title: "Logs from which device?", go: "Show logs", multi: false });
    return ids && ids.length ? ids[0] : null;
  };
  if (onDevices(p)) {
  el.querySelector('[data-act="devlogs"]').onclick = async () => { const d = await logDev(); if (d) streamDeviceLogs(p, d); };
  el.querySelector('[data-act="lastlogs"]').onclick = async () => { const d = await logDev(); if (d) streamLastRunLogs(p, d); };
  el.querySelector('[data-act="logzip"]').onclick = async () => {
    const d = await logDev(); if (d) location.href = `/device-logs-zip/${p.id}?device=${encodeURIComponent(d)}`;
  };
  }
  return el;
}

function toggleEdit(el, p, ctx = LOCAL_CTX) {
  const area = el.querySelector(".editArea");
  if (area.style.display === "block") { area.style.display = "none"; return; }
  area.style.display = "block";
  const plat = p.platform || "ios";
  const pg = ctxGroup(ctx, p.group);
  area.innerHTML = `
    ${ctx.remote ? `<div class="meta remote-note">On <b>${esc(ctx.where)}</b>: saved there, through this machine. Its devices and launch profiles;
      folder paths are on ${esc(ctx.where)}.</div>` : ""}
    ${pg ? `<div class="meta">A target of <b>${esc(pg.name)}</b>. Settings marked “from project” use the project's
      shared value (⚙ Project changes it for every target); untick one to set it just here.</div>` : ""}

    <div class="ed-sec">Build configuration</div>
    <label>Name <small class="hint">(just a label: builds, logs, launch plans and the clone folder follow the target, not its name)</small></label>
    <div class="row">
      <input type="text" data-f="name" value="${esc(p.name)}" style="flex:1">
      <button class="sec" data-s="suggest" style="flex:0 0 auto" title="Project, branch, platform and kind">Suggest</button>
    </div>
    <div class="row">
      <div><label>Kind <small class="hint">(release: refuses the project's debug-only defines)</small></label>
        <select data-f="channel">
          <option value="" ${!p.channel?"selected":""}>—</option>
          <option value="dev" ${p.channel==="dev"?"selected":""}>Dev</option>
          <option value="release" ${p.channel==="release"?"selected":""}>Release</option>
        </select></div>
      <div><label>Platform</label>
        <select data-f="platform">
          <option value="ios" ${plat==="ios"?"selected":""}>iOS</option>
          <option value="android" ${plat==="android"?"selected":""}>Android / Quest</option>
          <option value="windows" ${plat==="windows"?"selected":""}>Windows (IL2CPP)</option>
        </select></div>
    </div>
    <label>Scripting defines <small class="hint">(semicolon-separated, e.g. TK_IOS_DEV / TK_ANDROID_DEV / TK_QUEST_DEV / TK_WIN_DEV — needed for CCD auth)</small></label>
    <input type="text" data-f="scripting_defines" value="${esc(p.scripting_defines)}" placeholder="${{android:"TK_ANDROID_DEV", windows:"TK_WIN_DEV"}[plat] || "TK_IOS_DEV"}">
    <div class="meta" data-defnote></div>
    <div class="row">
      <div><label>Addressables profile</label><input type="text" data-f="addressables_profile" value="${esc(p.addressables_profile)}" placeholder="Development"></div>
      <div><label>CCD environment</label><input type="text" data-f="ccd_environment" value="${esc(p.ccd_environment)}" placeholder="production"></div>
    </div>
    <label>Remote build path <small class="hint">(where Addressables writes bundles, e.g. ServerData/iOS — targets sharing a folder should each have their own)</small></label>
    <input type="text" data-f="remote_build_path" value="${esc(p.remote_build_path)}" placeholder="${{android:"ServerData/Android", windows:"ServerData/StandaloneWindows64"}[plat] || "ServerData/iOS"}">

    <div class="ed-sec">Branch &amp; triggers</div>
    <label>Branch <small class="hint">(pushed platform deltas must live on this branch)</small></label>
    <div class="row">
      <select data-f="branch" id="branchSel-${p.id}"><option value="${esc(p.branch)}">${esc(p.branch)}</option></select>
      <button class="sec" data-s="loadbr" style="flex:0 0 auto">↻ branches</button>
    </div>
    <label>Auto-merge from <small class="hint">(merge this branch into the build branch first; e.g. main → ios / android. Conflict aborts.)</small></label>
    <input type="text" data-f="merge_from" value="${esc(p.merge_from)}" placeholder="main">
    <div class="toggle"><input type="checkbox" data-f="push_merge" ${p.push_merge!==false?"checked":""}><label>Push the merged branch back to origin <small class="hint">(off: the merge is only used for this build, origin is never written to)</small></label></div>
    <div class="toggle"><input type="checkbox" data-f="auto_build" ${p.auto_build!==false?"checked":""}><label>Build on git push <small class="hint">(off: manual builds only)</small></label></div>
    <div class="toggle" data-only="ios android"><input type="checkbox" data-f="webhook_deploys" ${p.webhook_deploys?"checked":""}><label>…and install to the default devices after a git-push build</label></div>
    <div class="toggle" data-only="ios"><input type="checkbox" data-f="auto_distribute" ${p.auto_distribute?"checked":""}><label>…and upload successful git-push builds to TestFlight</label></div>

    <div class="ed-sec">App identity &amp; signing</div>
    <div data-only="ios">
      <label>Apple Team ID</label><input type="text" data-f="development_team" value="${esc(p.development_team)}">
    </div>
    <label><span data-only="ios">Bundle ID</span><span data-only="android">Package name <small class="hint">(applicationId, e.g. com.terro.game — used to launch &amp; read logs)</small></span><span data-only="windows">App id <small class="hint">(optional on Windows; the zip is named after the exe)</small></span>
      <small class="hint">(targets with the same one share a build-number counter)</small></label>
    <input type="text" data-f="bundle_id" value="${esc(p.bundle_id)}">
    <div data-only="android">
      <div class="toggle"><input type="checkbox" data-f="android_build_aab" ${p.android_build_aab?"checked":""}><label>Build AAB (Play Store) instead of APK — AABs can't be adb-installed</label></div>
      <div class="row">
        <div><label>Keystore path <small class="hint">(on ${ctx.remote ? esc(ctx.where) : "the build machine"}; blank = debug key)</small></label>
          <input type="text" data-f="keystore_path" value="${esc(p.keystore_path)}" placeholder="~/keys/game.keystore"></div>
        <div><label>Key alias</label><input type="text" data-f="keystore_alias" value="${esc(p.keystore_alias)}"></div>
      </div>
      <div data-kspw>
        <label style="margin-top:8px">Keystore passwords <span class="st-tag" data-ksstat>…</span>
          <small class="hint">(kept in config.json on ${ctx.remote ? esc(ctx.where) : "the build machine"}, not with the target; empty = keep what's stored)</small></label>
        <div class="ks-pw">
          <input type="password" data-ks="store_pass" autocomplete="new-password" placeholder="store password">
          <input type="password" data-ks="key_pass" autocomplete="new-password" placeholder="key password (= store)">
          <button class="sec" data-ks="save" style="padding:7px 10px">Save passwords</button>
        </div>
        <small class="hint" data-ksmsg></small>
      </div>
      <div class="toggle"><input type="checkbox" data-f="bump_version_from_devices" ${p.bump_version_from_devices!==false?"checked":""}><label>Bump the build number past the versionCode already on the default devices (checked before building)</label></div>
      <div class="toggle"><input type="checkbox" data-f="uninstall_on_conflict" ${p.uninstall_on_conflict?"checked":""}><label>Uninstall &amp; reinstall if the device's copy still blocks the install (newer version / different key) — <b>wipes the app's data on the device</b></label></div>
    </div>

    <div data-only="windows">
      <div class="ed-sec">Output</div>
      <div class="meta">A Windows build is a 64-bit IL2CPP player, zipped (⤓ on the build) — there are no devices to
        install it on. It builds only on a Windows build machine with Visual Studio's C++ tools
        (“Desktop development with C++”).</div>
      <div class="ed-sec">Steam</div>
      <div class="meta">☁ Steam on a finished build hands it to your own SteamPipe ContentBuilder: the server empties the
        content folder below, extracts the build into it, then runs your upload batch file (the one that logs in and runs
        <code>steamcmd +run_app_build</code>) and saves its output as the run's log. The Steam account is whichever one that
        batch file logs in as — use a different batch file per project for a different account. Run it once by hand on
        ${ctx.remote ? esc(ctx.where) : "this PC"} to get past Steam Guard. Pass <code>%UBS_STEAM_DESC%</code> (“&lt;target&gt; b57 v1.4.2 &lt;commit&gt;”) as the build
        description — <code>+run_app_build -desc "%UBS_STEAM_DESC%" …</code> — so Steam's build list says which version each
        BuildID is; <code>%UBS_BUILD_NUMBER%</code> is there too.</div>
      <label>Content folder <small class="hint">(on ${ctx.remote ? esc(ctx.where) : "this PC"} — what your depot .vdf's ContentRoot points at, e.g. …\\ContentBuilder\\content\\windows)</small></label>
      <input type="text" data-f="steam_content_dir" value="${esc(p.steam_content_dir || "")}" placeholder="C:\\steamworks\\tools\\ContentBuilder\\content\\windows">
      <label>Upload batch file <small class="hint">(.bat / .cmd / .ps1 — run from its own folder)</small></label>
      <input type="text" data-f="steam_upload_script" value="${esc(p.steam_upload_script || "")}" placeholder="C:\\steamworks\\tools\\ContentBuilder\\run_build.bat">
      <div class="toggle"><input type="checkbox" data-f="steam_clean_content" ${p.steam_clean_content!==false?"checked":""}><label>Empty the content folder before each upload <small class="hint">(so files deleted from the game don't linger in the depot)</small></label></div>
      <label>Steam App ID <small class="hint">(optional — with a Steamworks Web API key in ⚙ Settings → Steam the card shows what's live, and uploads are checked against Steam's builds too; targets with the same App ID count each other's uploads)</small></label>
      <input type="text" inputmode="numeric" data-f="steam_app_id" value="${esc(p.steam_app_id || "")}" placeholder="e.g. 1234560">
      <label>Branch to watch <small class="hint">(empty = default)</small></label>
      <input type="text" data-f="steam_branch" value="${esc(p.steam_branch || "")}" placeholder="default">
    </div>
    <div data-only="ios windows">
      <div class="ed-sec">Ship guard</div>
      <div class="meta">Checked when you tap ☁ Steam / 🚀 Distribute (and before auto-distribute): the build must have a higher build
        number than everything already uploaded for this app and must not be an older version. You can still upload anyway from the dialog.</div>
      <div class="toggle"><input type="checkbox" data-f="ship_guard" ${p.ship_guard!==false?"checked":""}><label>Block uploads that would repeat or roll back the build number / version</label></div>
      <div class="toggle"><input type="checkbox" data-f="ship_require_new_version" ${p.ship_require_new_version?"checked":""}><label>…and require a new version (bundleVersion) for every upload <small class="hint">(not just a new build number)</small></label></div>
    </div>
    <div data-only="ios android">
    <div class="ed-sec">Devices &amp; launch</div>
    <label>Device kinds <small class="hint">(what this target may install onto — e.g. only Quest, so it never lands on a phone)</small></label>
    <div class="kinds" data-kinds></div>
    <label>Default devices <small class="hint">(Build and git-push deploys install to each one that's online; none = build only)</small></label>
    <div data-targets></div>
    <div data-only="android">
      <label style="margin-top:14px">Default launch profile <small class="hint">(how each device starts the app — args, keep awake — after Build / git-push deploys; preselected in Install / Build to… — manage profiles under “Launch profiles”)</small></label>
      <select data-lp-default></select>
      <label>Per-device override <small class="hint">(a default device can launch something else)</small></label>
      <div data-lp-targets></div>
    </div>
    <div class="toggle"><input type="checkbox" data-f="record_deploys" ${p.record_deploys?"checked":""}><label>Record device screens after a deploy <small class="hint">(the run that follows a build / Install: iOS Simulators and Android; not physical iPhones)</small></label></div>
    </div>

    <div class="toggle"><input type="checkbox" data-f="debug_symbols" ${p.debug_symbols!==false?"checked":""}><label>Keep debug symbols with the download <small class="hint">(Android symbols.zip for Play / Meta, iOS dSYMs, Windows PDBs + Burst info; ⤓ Download zips them in)</small></label></div>

    <div class="ed-sec">Content / CCD</div>
    <div class="row">
      <div><label>CCD project id</label><input type="text" data-f="ccd_project_id" value="${esc(p.ccd_project_id)}"></div>
      <div><label>CCD bucket</label><input type="text" data-f="ccd_bucket" value="${esc(p.ccd_bucket)}"></div>
    </div>
    <small class="hint">The CCD service-account auth is shared on the host (⚙ Settings).</small>

    <div class="ed-sec">Build machine</div>
    <div class="toggle"><input type="checkbox" data-f="reclaim_disk" ${p.reclaim_disk?"checked":""}><label>Uninstall other Unity versions to save space</label></div>
    <div class="toggle"><input type="checkbox" data-f="clean_ignored" ${p.clean_ignored?"checked":""}><label>git clean -fdx (nukes Library/, slower builds)${(p.shares_folder_with || []).length ? " — also for the targets sharing this folder" : ""}</label></div>
    <label>Pre-build steps <small class="hint">(run in order before the build; first failure aborts)</small></label>
    <div id="steps-${p.id}"></div>
    <button class="sec" data-s="addstep" style="margin-top:6px">+ Add step</button>

    <div class="btn-row" style="margin-top:12px">
      <button data-s="save">Save</button>
      <button class="sec" data-s="verify">Re-verify</button>
      <button class="danger" data-s="del">Remove</button>
    </div>`;

  // ---- Suggest: <project>_<branch>_<platform>[_<kind>], unique.
  area.querySelector('[data-s="suggest"]').onclick = () => {
    const plat = area.querySelector('[data-f="platform"]').value;
    const kinds = (p.target_kinds || []);
    const platName = plat === "ios" ? "ios" : plat === "windows" ? "win"
      : (kinds.length === 1 && kinds[0] === "quest" ? "quest" : "android");
    const br = area.querySelector('[data-f="branch"]').value || p.branch;
    const ch = area.querySelector('[data-f="channel"]').value;
    const parts = [pg ? pg.name : p.name.split("_")[0]];
    if (br && br !== platName) parts.push(br);
    parts.push(platName); if (ch) parts.push(ch);
    const stem = parts.join("_");
    let n = stem, i = 2;
    while (ctx.projects.some(o => o.id !== p.id && o.name.toLowerCase() === n.toLowerCase())) n = `${stem}_${i++}`;
    area.querySelector('[data-f="name"]').value = n;
  };

  // ---- live check: a release target must not carry a debug-only define.
  const defNote = () => {
    const ch = area.querySelector('[data-f="channel"]').value;
    const dbg = debugDefsOf(p, ctx);
    const hit = splitDefs(area.querySelector('[data-f="scripting_defines"]').value).filter(d => dbg.includes(d));
    const n = area.querySelector("[data-defnote]");
    n.style.color = hit.length && ch === "release" ? "#fca5a5" : hit.length ? "#fbbf24" : "";
    n.textContent = hit.length && ch === "release" ? `✕ Release target with debug-only ${hit.join(", ")} — it won't build.`
      : hit.length ? `Debug-only: ${hit.join(", ")} (fine for a dev target).`
      : ch === "release" && !dbg.length ? "Tip: list your debug-only defines in ⚙ Project so release targets are guarded."
      : "";
  };
  area.querySelector('[data-f="channel"]').addEventListener("change", defNote);
  area.querySelector('[data-f="scripting_defines"]').addEventListener("input", defNote);
  defNote();

  // ---- platform-specific sections: show only the selected platform's fields.
  // Hidden fields still save (they keep their values), so switching back and
  // forth never loses e.g. the Team ID.
  const platSel = area.querySelector('[data-f="platform"]');
  const applyPlat = () => area.querySelectorAll("[data-only]").forEach(n => {
    n.style.display = n.dataset.only.split(" ").includes(platSel.value) ? "" : "none";
  });
  // ---- device targeting: kinds for the selected platform, then the known
  // devices of those kinds as default-target checkboxes.
  let kinds = new Set((p.target_kinds || []).length ? p.target_kinds : (ctx.platformKinds[plat] || []));
  const targets = new Set(defaultIds(p, ctx.devices).filter(id => ctxDev(ctx, id)));
  const legacy = defaultIds(p, ctx.devices).find(id => !ctxDev(ctx, id));   // device_udid not seen by a scan yet
  const renderTargeting = () => {
    const pl = platSel.value, every = ctx.platformKinds[pl] || [];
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
    const devs = ctx.devices.filter(d => d.platform === pl && kinds.has(d.kind));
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
    if (!ctx.devicesLoaded) return {};   // inventory not loaded yet: don't touch targets
    const every = ctx.platformKinds[platSel.value] || [];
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
  const stepsEd = stepsEditor(stepsWrap, p.pre_build_steps || [], area.querySelector('[data-s="addstep"]'));
  area._getSteps = () => stepsEd.get();  // save handler reads this
  // ---- launch defaults (Android). Not data-f fields: read via _getLaunch.
  let lpDefault = ctx.profiles.some(x => x.name === p.default_launch_profile) ? p.default_launch_profile : "";
  const lpOver = { ...(p.default_launches || {}) };      // target id -> profile ("" = no args)
  const LP_INHERIT = "__ubs_inherit__";
  const lpSel = area.querySelector("[data-lp-default]");
  lpSel.innerHTML = lpOptions(lpDefault, [["", "— none (plain launch) —"]], ctx.profiles);
  lpSel.onchange = () => { lpDefault = lpSel.value; renderLpTargets(); };
  const curTargets = () => (area._getTargeting ? area._getTargeting().deploy_devices : null) || defaultIds(p, ctx.devices);
  const renderLpTargets = () => {
    const w = area.querySelector("[data-lp-targets]"); w.innerHTML = "";
    const ids = curTargets();
    if (!ids.length) { w.innerHTML = '<div class="meta">No default targets.</div>'; return; }
    for (const id of ids) {
      const d = ctxDev(ctx, id);
      const row = document.createElement("div"); row.className = "row"; row.style.alignItems = "center"; row.style.marginTop = "4px";
      const cur = id in lpOver ? lpOver[id] : LP_INHERIT;
      row.innerHTML = `<div class="meta" style="flex:1">${esc(d ? d.name : id)}</div>
        <select style="flex:2">${lpOptions(cur, [[LP_INHERIT, `same as default${lpDefault ? " (" + lpDefault + ")" : ""}`],
                                                ["", "no arguments"]], ctx.profiles)}</select>`;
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
      const r = await api("GET", ctx.url(`/api/projects/${p.id}/branches`));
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
    if (area._getInherit) fields.inherit = area._getInherit();
    fields.if_edited_at = p.edited_at || 0;     // 409 if it was saved elsewhere since this opened
    try {
      await api("PATCH", ctx.url(`/api/projects/${p.id}`), fields);
      area.style.display = "none";
      await ctx.reload();
      if (fields.name !== p.name && !ctx.remote) { loadAllBuilds(true); if (typeof lnRenderPlans === "function") lnRenderPlans(); }
    }
    catch(e){ alert("Save failed: " + e.message); }
  };
  area._getInherit = wireInherit(area, p, stepsEd, ctx);
  // ---- keystore passwords: stored in config.json's android_keystores under
  // the keystore path, set from here without visiting ⚙ Settings.
  (() => {
    const box = area.querySelector("[data-kspw]"); if (!box) return;
    const pathEl = area.querySelector('[data-f="keystore_path"]');
    const stat = box.querySelector("[data-ksstat]"), msg = box.querySelector("[data-ksmsg]");
    const show = st => {
      const ok = st.store_pass_set;
      stat.className = "st-tag" + (ok ? " set" : "");
      stat.textContent = !st.path ? "debug key" : !ok ? "not set" : st.own ? "set" : "using “default”";
      msg.textContent = st.path && !st.file_exists ? `⚠ No file at ${st.path} on ${ctx.remote ? ctx.where : "the build machine"} (upload one under ⚙ Settings → Android).` : "";
      box.querySelectorAll("input,button").forEach(el => el.disabled = !st.path);
    };
    const refresh = async () => {
      try { show(await api("GET", ctx.url(`/api/settings/keystore?path=${encodeURIComponent(pathEl.value.trim())}`))); }
      catch(e) { stat.textContent = "token needed"; box.querySelectorAll("input,button").forEach(el => el.disabled = true); }
    };
    let t; pathEl.addEventListener("input", () => { clearTimeout(t); t = setTimeout(refresh, 400); });
    box.querySelector('[data-ks="save"]').onclick = async () => {
      const sp = box.querySelector('[data-ks="store_pass"]'), kp = box.querySelector('[data-ks="key_pass"]');
      if (!sp.value && !kp.value) { msg.textContent = "Type a password first."; return; }
      msg.innerHTML = '<span class="spin"></span> saving…';
      try {
        const st = await api("PUT", ctx.url("/api/settings/keystore"), { path: pathEl.value.trim(), store_pass: sp.value, key_pass: kp.value });
        sp.value = ""; kp.value = ""; show(st);
        msg.textContent = `✓ Saved for ${st.path}` + (st.path !== (p.keystore_path || "") ? " — also Save the target so it uses this path." : "");
      } catch(e) { msg.textContent = "✕ " + e.message; }
    };
    refresh();
  })();
  area.querySelector('[data-s="verify"]').onclick = async () => {
    try { await api("POST", ctx.url(`/api/projects/${p.id}/verify`)); area.style.display = "none"; await ctx.reload(); }
    catch(e){ alert("Verify failed: " + e.message); }
  };
  area.querySelector('[data-s="del"]').onclick = async () => {
    if (!confirm(`Remove the target ${p.name} from ${ctx.remote ? ctx.where : "the service"}? (clone files are kept)`
        + ((p.shares_folder_with || []).length ? `\n\nIts folder stays: ${p.shares_folder_with.join(", ")} build in it too.` : ""))) return;
    try { await api("DELETE", ctx.url(`/api/projects/${p.id}`)); area.style.display = "none"; await ctx.reload(); }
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

// A repo that's already a project: point at + Target instead of a second clone.
const normRepo = u => String(u || "").trim().replace(/\/+$/, "").replace(/\.git$/i, "").toLowerCase();
$("cloneUrl").addEventListener("input", () => {
  const g = GROUPS.find(x => normRepo(x.repo_url) && normRepo(x.repo_url) === normRepo($("cloneUrl").value));
  const n = $("cloneKnown");
  n.style.display = g ? "block" : "none";
  if (!g) return;
  n.innerHTML = `This repo is already the project <b>${esc(g.name)}</b>. A new branch or another build of it
    (dev / release / Quest) is a target there, and can reuse its folder. <button class="sec" style="padding:3px 9px">+ Target on ${esc(g.name)}</button>`;
  n.querySelector("button").onclick = () => {
    $("addPanel").style.display = "none";
    if (CUR_GROUP && CUR_GROUP !== g.id) { $("groupSel").value = g.id; $("groupSel").onchange(); setTimeout(() => openGroupPanel("target", g), 300); }
    else openGroupPanel("target", g);
  };
});

// Target name follows project / branch / platform until it's typed in.
const cloneAutoName = () => {
  const repo = normRepo($("cloneUrl").value).split(/[\/:]/).pop() || "";
  if ($("cloneProject").dataset.typed !== "1") $("cloneProject").value = repo;
  if ($("cloneName").dataset.auto !== "1") return;
  const proj = $("cloneProject").value.trim() || repo, br = $("cloneBranch").value.trim() || "main";
  const plat = $("clonePlatform").value;
  $("cloneName").value = proj ? [proj, br === plat ? "" : br, plat].filter(Boolean).join("_") : "";
};
$("cloneProject").addEventListener("input", () => { $("cloneProject").dataset.typed = "1"; cloneAutoName(); });
$("cloneName").addEventListener("input", () => { $("cloneName").dataset.auto = "0"; });
for (const id of ["cloneUrl", "cloneBranch"]) $(id).addEventListener("input", cloneAutoName);
$("clonePlatform").addEventListener("change", cloneAutoName);

$("cloneGo").onclick = async () => {
  const body = { name:$("cloneName").value, repo_url:$("cloneUrl").value, branch:$("cloneBranch").value || "main",
                 platform:$("clonePlatform").value, project_name:$("cloneProject").value.trim() };
  if (!body.name || !body.repo_url) { alert("Name and repo URL required"); return; }
  $("cloneGo").disabled = true; $("cloneGo").textContent = "Starting clone…";
  // Returns within a few seconds: bad URLs / auth / branches fail here, a real
  // download continues in the background and shows up as a "cloning…" card.
  try {
    await api("POST","/api/projects/clone", body);
    $("addPanel").style.display="none";
    $("cloneName").value = ""; $("cloneUrl").value = ""; $("cloneProject").value = "";
    $("cloneName").dataset.auto = "1"; $("cloneProject").dataset.typed = "";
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
async function startBuild(p, deviceIds, launch, opts) {
  const sim = !!(opts && opts.simulator);
  $("buildCard").style.display="block";
  $("buildTitle").textContent = "Building: " + p.name + (sim ? " (Simulator)" : "");
  $("log").textContent=""; setState("submitting");
  $("buildCard").scrollIntoView({behavior:"smooth"});
  try {
    let body = deviceIds ? { devices: deviceIds } : undefined;
    if (body && launch) body.launches = launch.launches;
    // Build for Simulator: the Simulator SDK, installed nowhere.
    if (sim) body = { ...(body || {}), simulator: true };
    const b = await api("POST", `/build/${p.id}` + (sim && !deviceIds ? "?deploy=false" : ""), body);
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
let progTimer = null, progStartMs = 0, progAvg = null, progForId = null, progBasis = null;
function fmtDur(s){
  s = Math.max(0, Math.round(s));
  const m = Math.floor(s/60), sec = s%60;
  return m ? `${m}m ${sec}s` : `${sec}s`;
}
// What the average is of, e.g. "last 3 Simulator builds + deploy", or "rough:
// other builds" when this target has no finished run of this kind yet.
function avgBasisText(basis){
  if (!basis || !basis.n) return "";
  if (!basis.exact) return `rough: no ${basis.kind} yet, from ${basis.n} other build${basis.n > 1 ? "s" : ""}`;
  return `last ${basis.n > 1 ? basis.n + " " : ""}${basis.kind}${basis.n > 1 ? "s" : ""}`
    .replace(/(build|run)( \+ deploy)s$/, "$1s$2");
}
function startProgress(_unused, elapsedSec, avgSec, startedIso, basis){
  progAvg = (avgSec && avgSec > 0) ? avgSec : null;  // avg can refine each poll
  progBasis = basis || null;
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
    const of = avgBasisText(progBasis);
    txt.textContent = (elapsed > progAvg
      ? `${fmtDur(elapsed)} — over the ~${fmtDur(progAvg)} average`
      : `${fmtDur(elapsed)} of ~${fmtDur(progAvg)} avg (${Math.round(pct)}%)`) + (of ? ` · ${of}` : "");
  } else {
    // No history yet — no ETA, just a live elapsed clock and an indeterminate bar.
    fill.style.width = "100%"; fill.classList.remove("over");
    const kind = progBasis && progBasis.kind;
    txt.textContent = `${fmtDur(elapsed)} elapsed · no average yet${kind ? ` (${kind})` : ""}`;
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
// ---- "unlock the device" countdown banner -------------------------------- //
// /status lists deploys waiting on a locked device ({reason, device_name, what,
// started, deadline, link}). One banner each, with a bar that drains to the
// lockout; the tab title counts down too, so it shows from another tab.
const UNLOCK = { waits: [], skew: 0, timer: 0, fast: 0, baseTitle: document.title };
// Other machines' waits (from their overview), converted to this server's clock
// and linked to their page.
function peerWaits() {
  const out = [];
  for (const p of (PEER.list && PEER.list.paired) || []) {
    const ov = PEER.ov[p.node_id];
    if (!ov || !ov.online || !(ov.waits || []).length) continue;
    // Their clock → this server's: shift by (our fetch time − their "now").
    const shift = ov.now && ov.fetched_at ? ov.fetched_at - ov.now : 0;
    const name = ov.name || p.name;
    for (const w of ov.waits) out.push({ ...w, started: (w.started || 0) + shift, deadline: (w.deadline || 0) + shift,
      device_name: `${w.device_name || w.device} (on ${name})`,
      link: String(ov.url || p.url || "").replace(/\/+$/, "") + "/" + (w.link || ""), external: true,
      key: `${p.node_id}:${w.key || w.device}` });
  }
  return out;
}
function setUnlockWaits(st) {
  if (st) {
    if (st.now) UNLOCK.skew = st.now * 1000 - Date.now();      // server clock, not ours
    UNLOCK.local = st.waits || [];
  }
  UNLOCK.waits = (UNLOCK.local || []).concat(peerWaits());
  const wrap = $("unlockWrap");
  const sig = UNLOCK.waits.map(w => `${w.build_id || w.run_id || ""}|${w.key}|${w.deadline}`).join(",");
  if (wrap.dataset.sig !== sig) {
    wrap.dataset.sig = sig;
    wrap.innerHTML = "";
    for (const w of UNLOCK.waits) {
      const a = document.createElement("a");
      a.className = "unlock";
      a.href = w.link || "#";
      if (w.external) { a.target = "_blank"; a.rel = "noopener"; }
      a.title = w.external ? "Open the log on that machine" : "Open the log";
      a.innerHTML = '<div class="ul-top"><span class="ul-title"></span><span class="ul-time"></span></div>'
                  + '<div class="ul-sub"></div><div class="ul-bar"><div></div></div>';
      a.querySelector(".ul-title").textContent = `🔒 ${w.reason || "Unlock"}: ${w.device_name || w.device}`;
      a.querySelector(".ul-sub").textContent = (w.what ? w.what + " · " : "")
        + "time left before the deploy stops waiting for the unlock";
      wrap.appendChild(a);
    }
  }
  document.body.classList.toggle("has-unlock", UNLOCK.waits.length > 0);
  if (UNLOCK.waits.length) {
    if (!UNLOCK.timer) UNLOCK.timer = setInterval(tickUnlock, 200);
    // Poll faster while something waits, so the banner goes as soon as it's unlocked.
    if (!UNLOCK.fast) UNLOCK.fast = setInterval(async () => {
      try { setUnlockWaits(await (await fetch("/status")).json()); } catch(e) {}
      // Another machine's wait: re-read it every 2 s so its banner goes when it's unlocked.
      if (UNLOCK.waits.some(w => w.external) && (UNLOCK.n = (UNLOCK.n || 0) + 1) % 2 === 0) loadPeers(true);
    }, 1000);
    tickUnlock();
  } else {
    clearInterval(UNLOCK.timer); clearInterval(UNLOCK.fast);
    UNLOCK.timer = UNLOCK.fast = 0;
    setTitle(UNLOCK.baseTitle);
  }
}
function fmtLeft(s) {
  s = Math.max(0, Math.ceil(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
function tickUnlock() {
  const wrap = $("unlockWrap"), now = (Date.now() + UNLOCK.skew) / 1000;
  let minLeft = Infinity;
  UNLOCK.waits.forEach((w, i) => {
    const el = wrap.children[i];
    if (!el) return;
    const total = Math.max(1, (w.deadline || 0) - (w.started || 0));
    const left = Math.max(0, (w.deadline || 0) - now);
    el.querySelector(".ul-time").textContent = left > 0 ? fmtLeft(left) : "timing out…";
    el.querySelector(".ul-bar > div").style.width = (100 * left / total).toFixed(2) + "%";
    el.classList.toggle("urgent", left <= 20);
    minLeft = Math.min(minLeft, left);
  });
  setTitle(minLeft !== Infinity ? `🔒 ${fmtLeft(minLeft)} · ${UNLOCK.baseTitle}` : UNLOCK.baseTitle);
}
// One writer for the tab title, and only when it actually changes, so the
// tab doesn't flicker as the status poll and the peers refresh take turns.
function setTitle(t) { if (document.title !== t) document.title = t; }

// ---- finished-build notifications --------------------------------------- //
// Every status poll lists the running + queued builds. A build this page saw
// live that has dropped off that list has finished: show a card on the side
// (project, platform, how long it took, Log / Launch) until it's dismissed.
// The first poll only seeds what's live, so a reload doesn't replay old builds.
const DONE = { live: null, list: [] };     // live: ids running/queued last poll
const DONE_MAX = 6;
function doneWatch(st) {
  const now = new Set([st.current, ...(st.queued || [])].filter(Boolean).map(b => b.id));
  const was = DONE.live; DONE.live = now;
  if (!was) return;
  for (const id of was) {
    if (now.has(id) || DONE.list.some(n => n.b.id === id)) continue;
    const hit = (st.history || []).find(b => b.id === id);
    if (hit) doneAdd(hit);
    else api("GET", `/api/builds/${encodeURIComponent(id)}`).then(b => {
      if (b && !["running", "queued"].includes(b.state)) doneAdd(b);
    }).catch(() => {});
  }
}
function doneAdd(b) {
  if (DONE.list.some(n => n.b.id === b.id)) return;
  DONE.list.unshift({ b, at: Date.now() });
  DONE.list = DONE.list.slice(0, DONE_MAX);
  renderDone();
}
function doneCanLaunch(b) {
  if (b.state !== "success" || isDerivedRun(b) || b.sim) return false;
  const t = PROJS.find(p => p.id === b.project_id);
  return !!(t && !t.onboard_state);
}
function doneTitle(b) {
  const verb = { install: "Install", distribute: "Upload", steam: "Steam upload" }[b.source];
  const what = { success: verb ? `${verb} done` : "Build succeeded", failed: verb ? `${verb} failed` : "Build failed",
                 cancelled: "Cancelled", interrupted: "Interrupted" }[b.state] || b.state;
  return what;
}
function renderDone() {
  const box = $("doneStack"); if (!box) return;
  box.innerHTML = DONE.list.map(({ b }) => {
      const plat = PLAT_LABEL[b.platform] || b.platform || "";
      return `<div class="dn" data-st="${esc(b.state)}" data-dn="${esc(b.id)}">
        <div class="dn-head"><span class="${esc(b.state)}">${ICON[b.state] || "•"}</span>
          <span class="dn-name" title="${esc(b.project_name)}">${esc(b.project_name || "Build")}</span>
          <button class="dn-x" data-dn-x title="Dismiss" aria-label="Dismiss">✕</button></div>
        <div class="dn-meta">
          ${plat ? `<span class="badge">${esc(plat)}${b.sim ? " Sim" : ""}</span>` : ""}
          <span class="badge" title="Build duration">⏱ ${b.elapsed != null ? esc(fmtDur(b.elapsed)) : "—"}</span>
          <span class="hint">${esc(doneTitle(b))}${b.version_label ? " · " + esc(b.version_label) : ""}</span>
        </div>
        <div class="dn-acts">
          <button class="sec" data-dn-log>📄 Logs</button>
          ${doneCanLaunch(b) ? `<button data-dn-launch>▶ Launch</button>` : ""}
        </div></div>`;
    }).join("") + (DONE.list.length > 1 ? `<button class="dn-clear" data-dn-clear>Clear all (${DONE.list.length})</button>` : "");
  const byId = id => (DONE.list.find(n => n.b.id === id) || {}).b;
  const drop = id => { DONE.list = DONE.list.filter(n => n.b.id !== id); renderDone(); };
  box.querySelectorAll("[data-dn]").forEach(el => {
    const id = el.dataset.dn, b = byId(id);
    el.querySelector("[data-dn-x]").onclick = () => drop(id);
    el.querySelector("[data-dn-log]").onclick = () => { switchMain("builds"); viewLog(b); };
    const lb = el.querySelector("[data-dn-launch]");
    if (lb) lb.onclick = () => qlOpen({ target: b.project_id, build: b.id });
  });
  const clr = box.querySelector("[data-dn-clear]");
  if (clr) clr.onclick = () => { DONE.list = []; renderDone(); };
}

async function refreshStatus() {
  let st;
  try { st = await (await fetch("/status")).json(); } catch(e){ return; }
  setUnlockWaits(st);
  // Disk-space banner: warn before writes start failing.
  const dw = $("diskWarn");
  if (st.disk_free_gb != null && st.disk_low) {
    dw.style.display = "block";
    dw.textContent = `⚠ Low disk on the build machine: ${st.disk_free_gb} GB free. `
      + `Builds and saves may fail. Delete old build outputs under output_root.`;
  } else { dw.style.display = "none"; }
  LIVE = { current: st.current, queued: st.queued || [] };
  doneWatch(st);
  renderTargetProgress();
  renderCurFloat();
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
                  st.current.elapsed, st.current.avg_duration, st.current.started_iso,
                  st.current.avg_basis);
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
  else if (CUR_GROUP) q.set("group_id", CUR_GROUP);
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
  // Install / distribute runs get none: their artifact is the source build's.
  // Tag and lock live in the build details modal.
  const showActions = !selectModeOn && b.state === 'success';
  const isBuild = !isDerivedRun(b);
  const actions = showActions ? `
    <div class="row" style="margin-top:8px;gap:6px">
      ${isBuild && b.has_artifact ? dlHtml(b, "sec") : ""}
      ${isBuild && canInstall(b) ? '<button class="sec" data-a="install">📲 Install</button>' : ""}
      ${!isBuild || b.platform === "android" || b.platform === "windows" || b.sim ? "" : '<button class="sec" data-a="distribute">🚀 Distribute</button>'}
      ${steamBtnHtml(b)}
    </div>` : "";
  const hasActs = showActions && isBuild;
  // Version + commit line (only when we have them). version_label is "1.4.2 (57)".
  const idbits = [];
  if (b.version_label) idbits.push(`<b style="color:#cbd5e1">${esc(b.version_label)}</b>`);
  if (b.commit_short) idbits.push(`<span style="color:#93c5fd">${esc(b.commit_short)}</span>`
    + (b.merge_from_short ? ` <span title="${esc(b.merge_from || "merged-in branch")} was at this commit">← ${esc(b.merge_from || "")} ${esc(b.merge_from_short)}</span>` : ""));
  const idline = idbits.length ? `<div class="meta">${idbits.join(" · ")}</div>` : "";
  const labelline = b.label ? `<div class="meta" style="color:#fbbf24">🏷 ${esc(b.label)}</div>` : "";
  el.innerHTML = `
    <div class="proj-head">
      <div style="display:flex;align-items:center;gap:8px">
        ${selectModeOn ? `<input type="checkbox" class="selbox" ${selected.has(b.id)?"checked":""}>` : ""}
        <span class="${b.state}">${ICON[b.state]||"•"}</span>
        <b>${esc(b.project_name)}</b>${b.locked ? ' <span title="Locked: kept by Trim to current">🔒</span>' : ""}
      </div>
      <span>${b.sim ? '<span class="badge" title="Built with the iOS Simulator SDK — runs on simulators only">Simulator</span> ' : ""}<span class="badge">${esc(b.source)}</span></span>
    </div>
    ${idline}${labelline}
    <div class="meta">${when}${dur} · ${esc(b.state)}${rc}${
      b.deploy && (b.device_names||[]).length ? " · → " + esc(b.device_names.join(", ")) : ""}${launchLabel(b)}</div>${hasActs ? actions : ""}`;
  if (selectModeOn) {
    const cb = el.querySelector(".selbox");
    cb.onclick = (ev) => { ev.stopPropagation();
      if (cb.checked) selected.add(b.id); else selected.delete(b.id);
      $("selCount").textContent = `${selected.size} selected`; };
    el.onclick = () => { cb.checked = !cb.checked; cb.onclick({stopPropagation(){}}); };
  } else {
    el.style.cursor = "pointer";
    el.title = "Build details, log and actions";
    el.onclick = () => openBuildInfo(b);
    if (showActions) {
      // Stop button clicks from also opening the build details.
      const inst = el.querySelector('[data-a="install"]');
      if (inst) inst.onclick = (ev) => { ev.stopPropagation(); installTo(b.project_id, b.id, inst, b.sim); };
      const stm = el.querySelector('[data-a="steam"]');
      if (stm) stm.onclick = (ev) => { ev.stopPropagation(); steamUpload(b, stm); };
      const dist = el.querySelector('[data-a="distribute"]');
      if (dist) dist.onclick = async (ev) => { ev.stopPropagation();
        if (!confirm("Upload this build to TestFlight / App Store Connect?")) return;
        dist.disabled = true; dist.textContent = "Uploading…";
        try { if (await shipPost(`/build/${b.project_id}/distribute/${b.id}`)) { refreshStatus(); loadProjectStatus(false); } }
        catch(e){ alert("Distribute failed: " + e.message); }
        finally { dist.disabled = false; dist.textContent = "🚀 Distribute"; }
      };
      // The download link shouldn't bubble up to the row's click handler either.
      const dl = el.querySelector("a");
      if (dl) dl.onclick = (ev) => ev.stopPropagation();
    }
  }
  return el;
}
$("loadMore").onclick = () => { allOffset += PAGE; loadAllBuilds(false); };

// ---- build info modal ------------------------------------------------------ //
// Tapping a build in the list opens this: what it was built from (branch,
// commit, version), where it went, and what you can do with it. The log is one
// of the actions rather than the default, since a successful build's log is
// rarely what you want. Renders from the list row at once, then refines with
// /api/builds/{id}/details (commit subject/author from the local clone).
let biFor = null;
function closeBuildInfo() { biFor = null; $("buildInfo").style.display = "none"; }
$("biClose").onclick = closeBuildInfo;
$("buildInfo").onclick = (e) => { if (e.target === $("buildInfo")) closeBuildInfo(); };
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("buildInfo").style.display !== "none") closeBuildInfo();
});

async function openBuildInfo(b) {
  biFor = b.id;
  $("biMsg").textContent = "";
  renderBuildInfo(b, true);
  $("buildInfo").style.display = "flex";
  try {
    const d = await api("GET", `/api/builds/${encodeURIComponent(b.id)}/details`);
    if (biFor === b.id) renderBuildInfo(d, false);
  } catch(e) {
    if (biFor === b.id) $("biMsg").textContent = "Couldn't load all details: " + e.message;
  }
}

function renderBuildInfo(b, loading) {
  const live = b.state === "running" || b.state === "queued";
  const ok = b.state === "success";
  $("biTitle").innerHTML = `<span class="${esc(b.state)}">${ICON[b.state] || "•"}</span> `
    + esc(b.project_name) + (b.version_label ? ` <span class="meta" style="font-weight:400">${esc(b.version_label)}</span>` : "");
  const badges = [`<span class="badge">${esc(b.state)}</span>`, `<span class="badge">${esc(b.source)}</span>`];
  if (b.sim) badges.push('<span class="badge" title="Built with the iOS Simulator SDK — runs on simulators only">Simulator</span>');
  if (b.platform) badges.push(`<span class="badge">${esc(b.platform)}</span>`);
  if (b.label) badges.push(`<span class="badge" style="color:#fbbf24">🏷 ${esc(b.label)}</span>`);
  if (b.locked) badges.push('<span class="badge" title="Locked: kept by Trim to current and can\'t be deleted">🔒 locked</span>');
  $("biBadges").innerHTML = `<div style="margin-top:6px">${badges.join(" ")}</div>`;

  const rows = [];
  const pending = loading ? '<span class="hint">loading…</span>' : '<span class="hint">not recorded</span>';
  if (b.branch) {
    rows.push(["Branch", `<code>${esc(b.branch)}</code>`
      + (b.branch_inferred ? ' <span class="hint" title="This build predates branch tracking; these are the remote branches that contain its commit">· contains this commit (not recorded at build time)</span>' : "")
      + (b.merge_from && !b.merge
      ? ` <span class="hint">· merged <code>${esc(b.merge_from)}</code> in first</span>` : "")]);
  } else {
    rows.push(["Branch", loading ? pending : '<span class="hint">not recorded (built before this was tracked)</span>']);
  }
  if (b.commit_sha) {
    const sha = esc(b.commit_short || b.commit_sha.slice(0, 8));
    let v = b.commit_url
      ? `<a href="${esc(b.commit_url)}" target="_blank" rel="noopener" title="Open this commit"><code>${sha}</code> ↗</a>`
      : `<code>${sha}</code>`;
    if (b.commit_subject) v += `<span class="bi-subj">${esc(b.commit_subject)}</span>`;
    const by = [b.commit_author ? esc(b.commit_author) : "", b.commit_time ? ago(b.commit_time) : ""].filter(Boolean);
    if (by.length) v += `<span class="hint">${by.join(" · ")}</span>`;
    else if (loading) v += ` <span class="hint">loading…</span>`;
    rows.push([b.merge && !b.merge.up_to_date ? "Built commit" : "Commit", v]);
  } else {
    rows.push(["Commit", live ? '<span class="hint">known once the build syncs git</span>' : pending]);
  }
  const mg = b.merge;
  if (mg && mg.head) {
    // The auto-merge: the merged-in branch's head as of this build, and what it brought.
    const h = mg.head, hs = esc(h.short || (h.sha || "").slice(0, 8));
    let v = (mg.branch ? `<code>${esc(mg.branch)}</code> at ` : "")
      + (mg.head_url ? `<a href="${esc(mg.head_url)}" target="_blank" rel="noopener" title="Open this commit"><code>${hs}</code> ↗</a>`
                     : `<code>${hs}</code>`);
    if (h.subject) v += `<span class="bi-subj">${esc(h.subject)}</span>`;
    const by = [h.author ? esc(h.author) : "", h.time ? ago(h.time) : ""].filter(Boolean);
    if (by.length) v += `<span class="hint">${by.join(" · ")}</span>`;
    if (mg.up_to_date) {
      v += `<span class="hint" style="display:block;margin-top:4px">Nothing new to merge: <code>${esc(b.branch || "the branch")}</code> already had these commits.</span>`;
    } else if (mg.count != null) {
      const more = mg.count - (mg.commits || []).length;
      v += `<span class="hint" style="display:block;margin-top:6px">Brought in ${mg.count} commit${mg.count === 1 ? "" : "s"}`
        + (mg.compare_url ? ` · <a href="${esc(mg.compare_url)}" target="_blank" rel="noopener">compare ↗</a>` : "") + `</span>`;
      if ((mg.commits || []).length) {
        v += `<ul class="bi-commits">` + mg.commits.map(c =>
          `<li><code>${esc(c.short)}</code> ${esc(c.subject)}<span class="hint"> · ${esc(c.author)}${c.time ? " · " + ago(c.time) : ""}</span></li>`).join("")
          + (more > 0 ? `<li class="hint">…and ${more} more</li>` : "") + `</ul>`;
      }
    }
    if (mg.inferred) v += `<span class="hint" style="display:block;margin-top:4px" title="This build predates merge tracking; read from its merge commit's parents">(read from the merge commit; not recorded at build time)</span>`;
    rows.push(["Merged in", v]);
  } else if (b.merge_from && loading) {
    rows.push(["Merged in", `<code>${esc(b.merge_from)}</code> <span class="hint">loading…</span>`]);
  }
  if (b.version_label) rows.push(["Version", esc(b.version_label)]);
  rows.push(["Started", esc(b.started_iso || b.created_iso || "")
    + (b.elapsed != null ? ` <span class="hint">· ${live ? "running for " : "took "}${fmtDur(b.elapsed)}</span>` : "")]);
  if (!ok && !live) rows.push(["Result", esc(b.state) + (b.returncode != null ? ` <span class="hint">(exit ${esc(String(b.returncode))})</span>` : "")]);
  if (b.deploy) rows.push(["Deployed to", (b.device_names || []).length ? esc(b.device_names.join(", ")) : '<span class="hint">project defaults</span>']);
  const ll = launchLabel(b);
  if (ll) rows.push(["Launch", ll.replace(/^ · /, "")]);
  if (b.steam_build_id) rows.push(["Steam", b.steam_build_id === "uploaded" ? "uploaded"
    : `BuildID <code>${esc(b.steam_build_id)}</code> <span class="hint">(set it live in Steamworks → Builds)</span>`]);
  if (b.from_build) rows.push([["distribute", "steam"].includes(b.source) ? "Uploaded from" : "Installed from",
    `<a href="#" data-a="frombuild">${esc(b.from_build_label || b.from_build)}</a>`]);
  if (b.log_run_url) rows.push(["Device logs", `<a href="${esc(b.log_run_url)}">open the run</a>`]);
  rows.push(["Artifact", b.has_artifact ? "available" : '<span class="hint">none on disk</span>']);
  rows.push(["Build ID", `<code>${esc(b.id)}</code>`]);
  $("biInfo").innerHTML = rows.map(([k, v]) => `<b>${k}</b><span>${v}</span>`).join("");
  const fb = $("biInfo").querySelector('[data-a="frombuild"]');
  if (fb) fb.onclick = async (ev) => {
    ev.preventDefault();
    try { openBuildInfo(await api("GET", `/api/builds/${encodeURIComponent(b.from_build)}`)); }
    catch(e) { $("biMsg").textContent = "That build is gone: " + e.message; }
  };
  const runLink = $("biInfo").querySelector('a[href^="#run="]');
  if (runLink) runLink.addEventListener("click", closeBuildInfo);

  renderBuildTag(b, live);

  // Actions
  const acts = [];
  acts.push(live && b.state === "running"
    ? '<button data-a="log">● Watch live</button>'
    : `<button ${ok ? 'class="sec"' : ""} data-a="log">📄 View log</button>`);
  const isBuild = !isDerivedRun(b);   // install / distribute runs: see "Installed from"
  if (isBuild && b.has_artifact) acts.push(dlHtml(b, ""));
  if (ok) {
    if (isBuild) {
      if (canInstall(b)) acts.push('<button class="sec" data-a="install">📲 Install</button>');
      if (b.platform !== "android" && b.platform !== "windows" && !b.sim) acts.push('<button class="sec" data-a="distribute">🚀 Distribute</button>');
      if (canSteam(b)) acts.push(steamBtnHtml(b));
    }
  }
  if (b.commit_sha && navigator.clipboard) acts.push('<button class="sec" data-a="copysha">📋 Copy commit</button>');
  if (live) acts.push('<button class="danger" data-a="stop">■ Stop</button>');
  else acts.push(b.locked
    ? '<button class="danger" disabled title="Unlock this build to delete it">✕ Delete</button>'
    : '<button class="danger" data-a="del">✕ Delete</button>');
  const box = $("biActs");
  box.innerHTML = acts.join("");
  const on = (a, fn) => { const el = box.querySelector(`[data-a="${a}"]`); if (el) el.onclick = () => fn(el); };
  on("log", () => { closeBuildInfo(); b.state === "running" ? reattach(b) : viewLog(b); });
  on("install", (el) => installTo(b.project_id, b.id, el, b.sim));
  on("steam", (el) => steamUpload(b, el, () => { $("biMsg").textContent = "Steam upload queued — it shows under active builds."; }));
  on("distribute", async (el) => {
    if (!confirm("Upload this build to TestFlight / App Store Connect?")) return;
    el.disabled = true; el.textContent = "Uploading…";
    try { if (await shipPost(`/build/${b.project_id}/distribute/${b.id}`)) { refreshStatus(); loadProjectStatus(false);
          $("biMsg").textContent = "Distribute queued — it shows under active builds."; } }
    catch(e){ alert("Distribute failed: " + e.message); }
    finally { el.disabled = false; el.textContent = "🚀 Distribute"; }
  });
  on("copysha", async (el) => {
    try { await navigator.clipboard.writeText(b.commit_sha); el.textContent = "✓ Copied"; }
    catch(e) { el.textContent = "Copy failed"; }
    setTimeout(() => { el.textContent = "📋 Copy commit"; }, 1500);
  });
  on("stop", async () => {
    if (!confirm("Stop this build?")) return;
    try { await api("POST", `/cancel/${b.id}`); closeBuildInfo(); refreshStatus(); }
    catch(e){ alert("Stop failed: " + e.message); }
  });
  on("del", async () => {
    if (!confirm("Delete this build and its output?")) return;
    try { jobWatch((await api("DELETE", `/api/builds/${b.id}?background=1`)).job); closeBuildInfo(); loadAllBuilds(true); }
    catch(e){ alert("Delete failed: " + e.message); }
  });
}
// Tag + lock editor in the build details modal. Saves through PATCH
// /api/builds/{id}; a locked build survives "Trim to current" and output
// pruning, and can't be deleted until it's unlocked.
function renderBuildTag(b, live) {
  const box = $("biTag");
  if (live) { box.style.display = "none"; box.innerHTML = ""; return; }
  box.style.display = "block";
  // Don't clobber a tag being typed when the details refresh lands.
  const cur = box.querySelector("input[type=text]");
  if (cur && cur.dataset.id === b.id && document.activeElement === cur) return;
  box.innerHTML = `
    <label style="margin-top:0">Tag</label>
    <div class="row">
      <input type="text" maxlength="120" placeholder="e.g. demo for Dan, good RC" autocomplete="off">
      <button class="sec" data-t="save" style="flex:0 0 auto">Save</button>
    </div>
    <label class="toggle"><input type="checkbox" data-t="lock"> 🔒 Locked
      <small class="hint">— kept by “Trim to current” and can't be deleted</small></label>`;
  const inp = box.querySelector("input[type=text]"), save = box.querySelector('[data-t="save"]');
  const lock = box.querySelector('[data-t="lock"]');
  inp.dataset.id = b.id; inp.value = b.label || ""; lock.checked = !!b.locked;
  const sync = () => { save.disabled = inp.value.trim() === (b.label || ""); };
  sync(); inp.oninput = sync;
  const patch = async (fields) => {
    const r = await api("PATCH", `/api/builds/${b.id}`, fields);
    b.label = r.label; b.locked = r.locked;
    const row = allLoaded.find(x => x.id === b.id); if (row) { row.label = r.label; row.locked = r.locked; }
    renderAllBuilds(); if (biFor === b.id) renderBuildInfo(b, false);
  };
  const doSave = async () => {
    save.disabled = true;
    try { await patch({ label: inp.value }); $("biMsg").textContent = "✓ Tag saved."; }
    catch(e) { $("biMsg").textContent = "Couldn't save tag: " + e.message; sync(); }
  };
  save.onclick = doSave;
  inp.onkeydown = (e) => { if (e.key === "Enter" && !save.disabled) doSave(); };
  lock.onchange = async () => {
    lock.disabled = true;
    try { await patch({ locked: lock.checked }); }
    catch(e) { lock.checked = !lock.checked; lock.disabled = false;
               $("biMsg").textContent = "Couldn't change lock: " + e.message; }
  };
}

// Filters: remembered on this device; the project list follows the registry.
function fillProjectFilter() {
  const sel = $("fProject"), shown = sel.value, want = sel.value || (() => { try { return localStorage.getItem("ubs_f_project") || ""; } catch(e) { return ""; } })();
  const ps = PROJS.filter(inCurGroup);
  const opts = list => list.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  const gs = GROUPS.filter(g => ps.some(p => p.group === g.id));
  const loose = ps.filter(p => !groupById(p.group));
  sel.innerHTML = `<option value="">${CUR_GROUP ? "All targets of " + esc((curGroup() || {}).name || "project") : "All targets"}</option>` +
    (gs.length > 1 || loose.length
      ? gs.map(g => `<optgroup label="${esc(g.name)}">${opts(ps.filter(p => p.group === g.id))}</optgroup>`).join("")
        + (loose.length ? `<optgroup label="Other">${opts(loose)}</optgroup>` : "")
      : opts(ps));
  sel.value = ps.some(p => p.id === want) ? want : "";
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
    const ru = hdRemovable(its), ruBytes = ru.reduce((a, i) => a + (i.reclaimable || i.bytes || 0), 0);
    html += `<details class="sgrp" data-g="${k}"${hdOpen[k] ? " open" : ""}><summary>
        <span>${label} <span class="hint">${its.length} item(s)${gg.unused ? ` · ${fmtBytes(gg.unused)} unused` : ""}</span></span>
        <span>${fmtBytes(its.reduce((a, i) => a + (i.on_host ? (i.bytes || 0) : 0), 0))}</span></summary>
      ${ru.length ? `<div class="acts" style="margin:6px 0 2px"><button class="sec" data-hdunused="${k}"
          title="Remove everything in this group that nothing uses and that can be re-downloaded">
          🧹 Remove unused (${ru.length}) · ${fmtBytes(ruBytes)}</button></div>` : ""}
      ${its.map(i => hdItemHtml(i)).join("")}</details>`;
  }
  panel.innerHTML = html;
  panel.querySelectorAll("details.sgrp").forEach(d => d.addEventListener("toggle", () => { hdOpen[d.dataset.g] = d.open; }));
  panel.querySelectorAll("button[data-hd]").forEach(b => b.onclick = () => hdAct(b.dataset.hd, b));
  panel.querySelectorAll("button[data-hdunused]").forEach(b => b.onclick = () => hdRemoveUnused(b.dataset.hdunused, b));
}
// Items in a group that nothing uses and that come back on demand: unused
// simulator runtimes and emulator system images, Unity editors / modules no
// project needs, device symbols, Xcode's own simulators. Never "careful" ones
// (another Xcode, manual archives) — those stay one-by-one.
function hdRemovable(its) {
  const out = [];
  const ok = i => i.status === "unused" && i.action && i.action.risk !== "careful";
  for (const it of its) {
    if (ok(it)) { out.push(it); continue; }          // its modules go with it
    for (const c of it.children || []) if (ok(c) && c.bytes) out.push(c);
  }
  return out;
}
async function hdRemoveUnused(group, btn) {
  if (HD && HD.report && HD.report.stale) { alert("These numbers are from before the server restarted. Scan first."); return; }
  const its = (HD.report.items || []).filter(i => i.group === group);
  const ru = hdRemovable(its);
  if (!ru.length) return;
  const total = ru.reduce((a, i) => a + (i.reclaimable || i.bytes || 0), 0);
  const lines = ru.map(i => `• ${i.label} — ${fmtBytes(i.reclaimable || i.bytes || 0)}`).join("\n");
  if (!confirm(`Remove ${ru.length} unused item(s), about ${fmtBytes(total)}?\n\n${lines}\n\n`
      + "Nothing uses them; each comes back on demand (a build reinstalls an editor or module it needs; "
      + "runtimes and system images can be re-downloaded).")) return;
  btn.disabled = true; btn.textContent = "Removing…";
  hdStart("/api/hostdisk/clean", { ids: ru.map(i => i.id) });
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
// Disk clean-ups run as background jobs; their results pop up here when they
// end, if this page is still open (the jobs bar has the one-line outcome either way).
async function hdStart(url, body, after) {
  try {
    const r = await api("POST", url, { ...body, background: true });
    jobWatch(r.job, j => {
      if (j.state === "success" && j.result) hdResults(j.result.results || []);
      else if (j.state === "failed") alert("Failed: " + j.error);
      if (after) after(); hdLoad();
    });
  } catch(e) { alert("Failed: " + e.message); if (after) after(); hdLoad(); }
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
  hdStart("/api/hostdisk/clean", { ids: [id], force });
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
  await hdStart("/api/hostdisk/clear-logs", { older_than_days: days },
                () => { b.disabled = false; b.textContent = "Clear logs"; });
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
    const r = await api("POST", "/api/builds/delete", { ids: [...selected], background: true });
    jobWatch(r.job);                       // the files go in the background; the bar above shows it
    selectModeOn = false; selected.clear(); $("batchBar").style.display = "none";
    loadAllBuilds(true);
  } catch(e){ alert("Batch delete failed: " + e.message); }
};
$("cleanupOld").onclick = async () => {
  if (!confirm("Trim to current?\n\nDeletes (output and logs):\n"
    + "• every failed / cancelled build and every install run\n"
    + "• for each target, every build older than its most recent successful build\n"
    + "• the deployment logs of finished launch runs (except those of builds that are kept)\n\n"
    + "Locked 🔒 builds and anything still running are kept.")) return;
  try {
    // The builds leave the list at once; their files are deleted by a background
    // job (the bar above), which keeps going if you leave the page.
    const r = await api("POST", "/api/builds/delete", { keep_current: true, clear_launch_runs: true, background: true });
    jobWatch(r.job);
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
      <span class="badge">${b.sim ? "Simulator · " : ""}${esc(b.source)}${b.deploy ? " · → " + esc((b.device_names||[]).join(", ") || "defaults") : ""}</span>
    </div>
    <div class="meta">${esc(b.created_iso||"")} · ${esc(b.state)}${
      b.elapsed!=null ? " · " + fmtDur(b.elapsed) : ""}${
      b.returncode!=null && b.state!=='success' ? " (rc="+b.returncode+")" : ""}</div>
    ${active && b.state==='running' ? rowProgHtml(b) : ""}
    ${(b.state==='running' || b.state==='queued') ? `
    <div class="logbar" data-noclick="1">
      <span></span>
      <button class="danger" data-a="stop">■ Stop</button>
    </div>` : (b.has_artifact || (b.state!=='running' && b.state!=='queued')) ? `
    <div class="logbar" data-noclick="1">
      <span>${isInstallable(b) ? "artifact ready" : ""}</span>
      <span>
        ${isInstallable(b) ? `${dlHtml(b, "sec")}
          ${canInstall(b) ? '<button class="sec" data-a="install">📲 Install</button>' : ""}
          ${b.platform === "android" || b.platform === "windows" || b.sim ? "" : '<button class="sec" data-a="distribute">🚀 Distribute</button>'}
          ${steamBtnHtml(b)}` : ""}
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
  if (inst) inst.onclick = () => installTo(b.project_id, b.id, inst, b.sim);
  const stm = el.querySelector('[data-a="steam"]');
  if (stm) stm.onclick = () => steamUpload(b, stm);
  const dist = el.querySelector('[data-a="distribute"]');
  if (dist) dist.onclick = async () => {
    if (!confirm("Export this build and upload it to TestFlight?")) return;
    try { if (await shipPost(`/build/${b.project_id}/distribute/${b.id}`)) { refreshStatus(); loadProjectStatus(false); } }
    catch(e){ alert("Distribute failed: " + e.message); }
  };
  const del = el.querySelector('[data-a="del"]');
  if (del) del.onclick = async () => {
    if (!confirm("Delete this build and its output?")) return;
    try { jobWatch((await api("DELETE", `/api/builds/${b.id}?background=1`)).job); refreshStatus(); }
    catch(e){ alert("Delete failed: " + e.message); }
  };
  return el;
}
// ---- at-a-glance progress bar on the running build's row ----------------- //
// Same elapsed/avg math as the build card's bar, but compact. The row is rebuilt
// every status poll, so the bar is rendered at its current width (no jump back
// to 0) and one shared 1 s ticker keeps every row bar moving between polls.
function rowProgState(startMs, avg) {
  const elapsed = (Date.now() - startMs) / 1000;
  if (!avg) return { pct: 100, over: false, idle: true,
                     text: `${fmtDur(elapsed)} elapsed · no average yet` };
  const pct = Math.min(100, (elapsed / avg) * 100);
  return { pct, over: elapsed > avg, idle: false,
           text: elapsed > avg ? `${fmtDur(elapsed)} — over the ~${fmtDur(avg)} average`
                               : `${fmtDur(elapsed)} of ~${fmtDur(avg)} (${Math.round(pct)}%)` };
}
function rowProgHtml(b) {
  const avg = (b.avg_duration && b.avg_duration > 0) ? b.avg_duration : 0;
  const startMs = Date.now() - (b.elapsed || 0) * 1000;
  const s = rowProgState(startMs, avg);
  return `
    <div class="rowprog" data-rowprog="1" data-start="${startMs}" data-avg="${avg}" style="margin-top:6px">
      <div class="progbar" style="height:6px"><div class="progfill${s.over ? " over" : ""}${s.idle ? " idle" : ""}"
        style="width:${s.pct}%"></div></div>
      <div class="meta" style="margin-top:3px">${esc(s.text)}</div>
    </div>`;
}
function tickRowProgress() {
  for (const el of document.querySelectorAll("[data-rowprog]")) {
    const s = rowProgState(+el.dataset.start, +el.dataset.avg);
    const fill = el.querySelector(".progfill");
    fill.style.width = s.pct + "%";
    fill.classList.toggle("over", s.over);
    el.querySelector(".meta").textContent = s.text;
  }
}
setInterval(tickRowProgress, 1000);

// ---- the running build on its target row + the floating "current build" --- //
function targetProgHtml(pid) {
  const cur = LIVE.current;
  const q = (LIVE.queued || []).filter(b => b.project_id === pid).length;
  if (cur && cur.project_id === pid && (cur.state === "running" || cur.state === "queued")) {
    return `<div class="tprog">
      <div class="tp-head"><span class="running">●</span> <b>${cur.source === "install" ? "installing" : "building"}</b>
        ${cur.version_label ? `<span class="hint">${esc(cur.version_label)}</span>` : ""}
        <a href="#build=${encodeURIComponent(cur.id)}" data-tp-live="${esc(cur.id)}" title="Follow the live log">live log</a>
        ${q ? `<span class="queued">· ${q} queued</span>` : ""}</div>
      ${rowProgHtml(cur)}</div>`;
  }
  return q ? `<div class="tprog"><div class="tp-head"><span class="queued">…</span> ${q} build${q === 1 ? "" : "s"} queued</div></div>` : "";
}
function renderTargetProgress() {
  document.querySelectorAll("[data-tprog]").forEach(el => {
    const html = targetProgHtml(el.dataset.tprog);
    // Rebuild only when what's shown changes, so the bar's CSS transition stays smooth.
    const sig = LIVE.current && LIVE.current.project_id === el.dataset.tprog
      ? `${LIVE.current.id}|${LIVE.current.state}|${LIVE.current.avg_duration}|${LIVE.current.version_label}|${html.length}` : html;
    if (el.dataset.sig === sig) return;
    el.dataset.sig = sig; el.innerHTML = html;
    const a = el.querySelector("[data-tp-live]");
    if (a) a.onclick = ev => { ev.preventDefault(); reattach(LIVE.current); };
  });
}
// Shown on every tab while a build runs here or on a paired machine (hidden
// only under a dialog): one row per machine that's building. This machine's
// row jumps to its live log; another machine's opens its log on that machine.
function curFloatRows() {
  const rows = [];
  const isLive = b => b && (b.state === "running" || b.state === "queued");
  const cur = LIVE.current;
  if (isLive(cur)) rows.push({ local: true, cur, q: (LIVE.queued || []).length, machine: "" });
  let P = null;
  try { P = PEER; } catch(e) {}     // declared further down; the first status poll can come first
  if (P && P.list) for (const p of P.list.paired || []) {
    const ov = P.ov[p.node_id];
    if (!ov || ov.online === false || !isLive(ov.current)) continue;
    rows.push({ local: false, cur: ov.current, q: (ov.queued || []).length, machine: ov.name || p.name,
                base: ov.url || p.url });
  }
  return rows;
}
function renderCurFloat() {
  const el = $("curFloat");
  const rows = curFloatRows();
  const modalOpen = [...document.querySelectorAll(".modal")].some(m => m.style.display && m.style.display !== "none");
  const show = rows.length && !modalOpen;
  el.classList.toggle("show", !!show);
  document.body.classList.toggle("has-curfloat", !!show);
  document.body.classList.toggle("has-curfloat-multi", !!show && rows.length > 1);
  if (!show) { el.dataset.sig = ""; return; }
  const sig = rows.map(r => `${r.machine}|${r.cur.id}|${r.cur.state}|${r.cur.avg_duration}|${r.q}`).join(";");
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  const many = rows.length > 1;
  let me = "this machine";
  try { me = (PEER.list && PEER.list.self && PEER.list.self.name) || me; } catch(e) {}
  el.innerHTML = rows.map(r => {
    const verb = r.cur.source === "install" ? "Installing" : r.cur.state === "queued" ? "Queued" : "Building";
    const where = r.local ? (many ? `<span class="cf-host">${esc(me)}</span> ` : "") : `<span class="cf-host">🖥 ${esc(r.machine)}</span> `;
    const more = (r.q ? `+${r.q} queued · ` : "") + (r.local ? "tap for the log ↓" : "log ↗");
    const top = `<div class="cf-top"><span class="cf-name"><span class="running">●</span> ${where}${verb} ${esc(r.cur.project_name || "")}${
        r.cur.version_label ? ` <span class="hint">${esc(r.cur.version_label)}</span>` : ""}</span>
      <span class="cf-more">${more}</span></div>${r.cur.state === "running" ? rowProgHtml(r.cur) : ""}`;
    return r.local ? `<div class="cf-row" data-cf-local>${top}</div>`
      : `<a class="cf-row" href="${peerUrl(r.base, "/#build=" + encodeURIComponent(r.cur.id))}" target="_blank" rel="noopener"
           title="Follow the live log on ${esc(r.machine)}">${top}</a>`;
  }).join("");
}
// From another tab, go to Builds first: the live log is there.
function curFloatOpen() {
  if (!LIVE.current) return;
  if ($("paneBuilds").style.display === "none") $("mtBuilds").click();
  reattach(LIVE.current);
}
$("curFloat").onclick = ev => { if (ev.target.closest("[data-cf-local]")) curFloatOpen(); };
$("curFloat").onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); curFloatOpen(); } };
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
    box.querySelectorAll("details").forEach((d, i) => { if (open[i] && !d.hasAttribute("data-sc")) d.open = true; });
    wireStatus(box.closest(".card"), p);
  }
  renderGlances();
  // Re-poll sooner while a git check is in flight, otherwise every 20 s.
  const checking = Object.values(PSTATUS).some(s => s.checking || (s.steam_setup && s.steam_setup.checking));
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
    dlLinks(b)}`;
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
  if (par && (par.conflicts || []).length) {
    const rules = p.merge_auto_resolve || [];
    const covered = par.conflicts.every(f => mrRuleFor(f, rules));
    m.alerts.push({cls: covered ? "" : "red", act: "merge", html: covered
      ? `origin/<b>${esc(par.name)}</b> conflicts with ${esc(p.branch)} in ${par.conflicts.map(f => `<code>${esc(f)}</code>`).join(", ")}; this target's auto-resolve rules cover ${par.conflicts.length === 1 ? "it" : "them all"}, so the build will resolve it.`
      : `origin/<b>${esc(par.name)}</b> doesn't merge cleanly into <b>${esc(p.branch)}</b> — conflicts in ${par.conflicts.slice(0, 4).map(f => `<code>${esc(f)}</code>`).join(", ")}${
          par.conflicts.length > 4 ? ` and ${par.conflicts.length - 4} more` : ""}. The next build will stop at the merge.`});
  }
  const loc = g.local || {};
  if (loc.unpushed) {
    m.alerts.push({cls:"red", html:`The clone on the build machine has ${plural(loc.unpushed, "local commit")} on <b>${esc(p.branch)}</b> that ${loc.unpushed === 1 ? "isn't" : "aren't"} on origin. The next build resets to origin/${esc(p.branch)} and will discard ${loc.unpushed === 1 ? "it" : "them"} — push first.${commitList(loc.unpushed_commits, loc.unpushed)}`});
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
  const vb = versionBadges(p);
  const sc = PSTATUS[p.id].steam_setup;
  const scb = sc && sc.configured && (sc.level === "bad" || sc.level === "warn")
    ? ` <span class="badge ${sc.level === "bad" ? "bad" : "amber"}" title="open the card: Steam setup">☁ Steam setup ${sc.level === "bad" ? "✕" : "⚠"}</span>` : "";
  return `${m.buildBadge} ${m.freshBadge}${logging}${scb}${n ? ` <span class="badge warn" title="open the card for details">⚠ ${n}</span>` : ""}${vb ? " " + vb : ""}`;
}

// ---- versions & store state (status.version / status.ship) ---------------- //
const SHIP_ICON = { steam: "☁", testflight: "✈" };
const steamBranchLabel = (b) => !b || b === "public" ? "default" : b;
// "1.4.3 (58)" for the next build: origin's bundleVersion + the next number.
function nextLabel(v) {
  const n = v.next_build_number, ov = v.origin_version;
  return ov && n ? `${ov} (${n})` : ov || (n ? `build ${n}` : "");
}
function versionBadges(p) {
  const s = PSTATUS[p.id]; if (!s || !s.version) return "";
  const v = s.version, sh = s.ship, out = [];
  if (v.built && v.built.label)
    out.push(`<span class="badge build" title="Last successful build: version (build number)">🏷 ${esc(v.built.label)}</span>`);
  const nl = nextLabel(v);
  if (nl) out.push(`<span class="badge" title="The next build: bundleVersion committed on origin, and the build number it will get${
    p.bundle_id ? " (shared by every target of " + esc(p.bundle_id) + ")" : ""}">next ${esc(nl)}</span>`);
  if (!sh) return out.join(" ");
  const ic = SHIP_ICON[sh.channel] || "⇪";
  const live = sh.live, latest = sh.latest;
  if (live && !live.missing) {
    out.push(`<span class="badge ok" title="Live on Steam branch “${esc(steamBranchLabel(live.branch))}”: BuildID ${esc(live.build_id)}${
      live.updated ? " · set live " + ago(live.updated) : ""}">${ic} ${esc(steamBranchLabel(live.branch))}: ${esc(live.label || "BuildID " + live.build_id)}</span>`);
    if (latest && latest.steam_build_id && latest.steam_build_id !== live.build_id)
      out.push(`<span class="badge amber" title="Newest upload to Steam (BuildID ${esc(latest.steam_build_id)}); not live on “${
        esc(steamBranchLabel(live.branch))}” yet — set it live in Steamworks → Builds">${ic} ↑ ${esc(latest.label)}</span>`);
  } else if (latest) {
    out.push(`<span class="badge ok" title="Newest ${esc(sh.label)} upload${latest.from === "steam" ? " (seen on Steam)" : " from this server"}${
      latest.steam_build_id ? ": BuildID " + esc(latest.steam_build_id) : ""}">${ic} ${esc(sh.label)} ${esc(latest.label || "uploaded")}${latest.pending ? " …" : ""}</span>`);
  } else if (sh.channel === "steam" ? (p.steam_content_dir || sh.app_id) : sh.channel === "testflight") {
    out.push(`<span class="badge" title="No ${esc(sh.label)} upload recorded for this app yet">${ic} nothing on ${esc(sh.label)}</span>`);
  }
  if (sh.remote_error) out.push(`<span class="badge warn" title="${esc(sh.remote_error)}">${ic} Steam check failed</span>`);
  if (sh.guard) {
    const bc = sh.built_check, nc = sh.next_check;
    if (bc && !bc.ok && !bc.shipped)
      out.push(`<span class="badge bad" title="${esc(bc.reason)}">⛔ last build can't ship</span>`);
    else if (nc && !nc.ok)
      out.push(`<span class="badge amber" title="${esc(nc.reason)}">⚠ next build won't ship</span>`);
  }
  return out.join(" ");
}
function versionRows(p) {
  const s = PSTATUS[p.id]; if (!s || !s.version) return [];
  const v = s.version, sh = s.ship, rows = [];
  const bits = [];
  if (v.built) bits.push(`${buildLink(v.built, esc(v.built.label || "last build"))} <span class="hint">last successful</span>`);
  const nl = nextLabel(v);
  if (nl) bits.push(`<b>${esc(nl)}</b> <span class="hint">next build</span>`);
  const ov = v.origin_versions || {};
  if (ov.parent && ov.branch && ov.parent !== ov.branch)
    bits.push(`<span class="hint">origin/${esc(p.branch)} ${esc(ov.branch)} · ${esc(p.merge_from)} ${esc(ov.parent)}</span>`);
  if (bits.length) rows.push(["Version", bits.join(" · ")]);
  if (!sh) return rows;
  const parts = [];
  if (sh.live && !sh.live.missing)
    parts.push(`<span class="success">live on ${esc(steamBranchLabel(sh.live.branch))}</span>: ${sh.live.label ? esc(sh.live.label) + " " : ""}<span class="hint">${sh.live.label ? "· " : ""}BuildID ${
      esc(sh.live.build_id)}${sh.live.updated ? " · " + ago(sh.live.updated) : ""}</span>`);
  else if (sh.live && sh.live.missing)
    parts.push(`<span class="queued">no branch “${esc(steamBranchLabel(sh.live.branch))}” on Steam</span> <span class="hint">(has: ${
      esc((sh.live.branches || []).map(steamBranchLabel).join(", ") || "none")})</span>`);
  if (sh.latest) parts.push(`newest upload ${esc(sh.latest.label || "?")}${sh.latest.steam_build_id ? ` <span class="hint">· BuildID ${esc(sh.latest.steam_build_id)}</span>` : ""}${
    sh.latest.pending ? ` <span class="hint">· in progress</span>` : ""}${sh.latest.from === "steam" ? ` <span class="hint">· from Steam's build list</span>` : ""}`);
  else parts.push(`<span class="hint">nothing uploaded yet</span>`);
  if (sh.remote === "steamcmd") parts.push(`<span class="hint">branches read with steamcmd ${sh.checked_at ? ago(sh.checked_at) : ""} (↻ check)</span>`);
  else if (sh.remote === "steam") parts.push(`<span class="hint">${sh.remote_error ? "⚠ " + esc(sh.remote_error)
    : sh.checked_at ? "Steam checked " + ago(sh.checked_at) : "checking Steam…"}</span>`);
  else if (sh.remote_note) parts.push(`<span class="hint">${esc(sh.remote_note)}</span>`);
  else if (sh.channel === "steam") parts.push(`<span class="hint">set a Steam App ID (Edit → Steam) to see what's live</span>`);
  else parts.push(`<span class="hint">this server's distributes</span>`);
  if (!sh.guard) parts.push(`<span class="hint">guard off</span>`);
  else {
    const bc = sh.built_check, nc = sh.next_check;
    if (bc && !bc.ok && !bc.shipped) parts.push(`<span class="failed">⛔ ${esc(bc.reason)}</span>`);
    if (nc && !nc.ok) parts.push(`<span class="queued">⚠ next build: ${esc(nc.reason)}</span>`);
  }
  rows.push([`${SHIP_ICON[sh.channel] || ""} ${esc(sh.label)}`, parts.join("<br>")]);
  return rows;
}
// ---- Steam setup check (status.steam_setup, ↻ check runs steamcmd) -------- //
const SC_ICON = { ok: "✓", info: "ℹ", warn: "⚠", bad: "✕" };
const SC_OPEN = {};                 // project id -> the user opened/closed the details
function steamSetupRows(p) {
  const s = PSTATUS[p.id], sc = s && s.steam_setup;
  if (!sc) return [];
  if (!sc.configured && !(sc.items || []).length) return [];
  const counts = { bad: 0, warn: 0 };
  (sc.items || []).forEach(i => { if (i.level in counts) counts[i.level]++; });
  let head;
  if (sc.probing) head = `<span class="badge run">● testing steamcmd login…</span>`;
  else if (!sc.level) head = `<span class="hint">${sc.checking ? "checking…" : "not checked yet"}</span>`;
  else if (!sc.configured) head = `<span class="hint">not set up (Edit → Steam)</span>`;
  else if (counts.bad) head = `<span class="failed">✕ ${plural(counts.bad, "problem")}</span>${counts.warn ? ` <span class="queued">⚠ ${counts.warn}</span>` : ""}`;
  else if (counts.warn) head = `<span class="queued">⚠ ${plural(counts.warn, "warning")}</span>`;
  else head = `<span class="success">✓ looks right</span>`;
  const when = [];
  if (sc.checked_at) when.push("files read " + ago(sc.checked_at));
  if (sc.probed_at) when.push("steamcmd tested " + ago(sc.probed_at));
  else if (sc.configured && !sc.probing) when.push("press ↻ check to test the steamcmd login");
  const list = (sc.items || []).map(i => `<li><span class="sc-${i.level}">${SC_ICON[i.level] || "•"}</span><span><span class="w">${esc(i.what)}</span>${
    i.detail ? ` <span class="hint">— ${esc(i.detail)}</span>` : ""}</span></li>`).join("");
  const log = sc.log ? `<details><summary>steamcmd output</summary><pre class="sc-log">${esc(sc.log)}</pre></details>` : "";
  // Open the details by default when something needs attention.
  const want = SC_OPEN[p.id] ?? !!(counts.bad || counts.warn);
  const open = want ? " open" : "";
  return [["☁ Steam setup", `${head} <span class="hint">· ${when.join(" · ")}</span>${
    list ? `<details${open} data-sc><summary>details</summary><ul class="sc-list">${list}</ul>${log}</details>` : ""}`]];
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
  rows.push(...versionRows(p));
  rows.push(...steamSetupRows(p));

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
    a.act === "build" ? `<button data-act="stbuild">Build now</button>`
    : a.act === "merge" ? `<button data-act="stmerge">⤵ Resolve merge…</button>` : ""}</div>`).join("");
  const notes = (g.notes || []).map(n => `<div class="hint" style="color:#fbbf24">${esc(n)}</div>`).join("");
  return `
    ${rows.map(([k, v]) => `<div class="st-row"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("")}
    ${alerts}${notes}
    <div class="st-foot"><span>${g.checked_at ? "git checked " + ago(g.checked_at) + (g.source === "last-fetch" ? " (offline)" : "") : ""}${s.checking ? " · checking…" : ""}</span>
      <button data-act="strefresh" title="${s.steam_setup ? "Re-check origin, and test the Steam setup (runs a steamcmd login)" : "Re-check origin now"}">↻ check</button></div>`;
}
function wireStatus(el, p) {
  if (!el) return;
  const r = el.querySelector('[data-act="strefresh"]');
  if (r) r.onclick = (ev) => { ev.stopPropagation(); r.disabled = true; r.textContent = "checking…"; loadProjectStatus(true); };
  // Remember the user's open/close (a click on the summary; "toggle" also fires for the render).
  const scs = el.querySelector("details[data-sc] > summary");
  if (scs) scs.addEventListener("click", () => { SC_OPEN[p.id] = !scs.parentElement.open; });
  const b = el.querySelector('[data-act="stbuild"]');
  if (b) b.onclick = (ev) => { ev.stopPropagation(); startBuild(p); };
  const mg = el.querySelector('[data-act="stmerge"]');
  if (mg) mg.onclick = (ev) => { ev.stopPropagation(); openMerge(p); };
}

// ---- merge resolver (targets with merge_from) ------------------------------ //
// GET /api/projects/<id>/merge merges origin/<merge_from> into origin/<branch>
// in memory on the server and lists the conflicts; pick a side per file or per
// hunk, and POST commits the merge and pushes it to origin/<branch>.
const MR = { p: null, data: null, picks: {}, remember: new Set() };
function mrGlob(g) {
  let re = "";
  for (let i = 0; i < g.length; i++) {
    const c = g[i];
    if (c === "*") re += "[\\s\\S]*";
    else if (c === "?") re += "[\\s\\S]";
    else if (c === "[") { const j = g.indexOf("]", i + 1); if (j > i) { re += "[" + g.slice(i + 1, j).replace(/^!/, "^").replace(/\\/g, "\\\\") + "]"; i = j; } else re += "\\["; }
    else re += c.replace(/[.+^${}()|\\\/]/g, "\\$&");
  }
  return new RegExp("^" + re + "$");
}
function mrRuleFor(path, rules) {
  for (const r of rules || []) { try { if (mrGlob(r.path).test(path)) return r.take; } catch(e) {} }
  return null;
}
function closeMerge() { $("mergeModal").style.display = "none"; MR.p = null; }
$("mrClose").onclick = closeMerge;
$("mergeModal").onclick = e => { if (e.target === $("mergeModal")) closeMerge(); };
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("mergeModal").style.display !== "none") closeMerge(); });

async function openMerge(p) {
  MR.p = p; MR.data = null; MR.picks = {}; MR.remember = new Set();
  $("mrTitle").textContent = `Merge ${p.merge_from} → ${p.branch} · ${p.name}`;
  $("mrBody").innerHTML = `<div class="meta">Fetching both branches and merging them on the build machine (nothing is checked out)…</div>`;
  $("mergeModal").style.display = "flex"; renderCurFloat();
  try { MR.data = await api("GET", `/api/projects/${encodeURIComponent(p.id)}/merge`); }
  catch(e) { $("mrBody").innerHTML = `<div class="meta" style="color:#fca5a5">✕ ${esc(e.message)}</div>`; return; }
  for (const f of MR.data.files) {
    // Start from the saved rule, if any; otherwise undecided.
    if (f.rule) MR.picks[f.path] = { take: f.rule };
    else if (f.kind === "text") MR.picks[f.path] = { hunks: f.hunks.map(() => null) };
    else MR.picks[f.path] = {};
  }
  mrRender();
}
const mrSideName = (side) => side === "ours" ? MR.p.branch : MR.p.merge_from;
function mrDone(f) {
  const c = MR.picks[f.path] || {};
  return !!c.take || (Array.isArray(c.hunks) && c.hunks.length && c.hunks.every(h => h != null));
}
function mrRender() {
  const d = MR.data, p = MR.p, body = $("mrBody");
  const head = `<div class="meta">${esc(p.branch)} <span class="sha">${esc(d.ours.short)}</span> ${esc(d.ours.subject || "")}<br>
    ${esc(p.merge_from)} <span class="sha">${esc(d.theirs.short)}</span> ${esc(d.theirs.subject || "")}</div>`;
  if (d.state === "up_to_date" || d.state === "clean") {
    body.innerHTML = head + `<div class="st-alert" style="margin-top:10px">${d.state === "up_to_date"
      ? `${esc(p.branch)} already has everything from ${esc(p.merge_from)}. Nothing to merge.`
      : `It merges cleanly now — the build does this merge itself.`}</div>
      <div class="btn-row"><button data-mr="build">Build now</button><button class="sec" data-mr="close">Close</button></div>`;
    body.querySelector('[data-mr="build"]').onclick = () => { closeMerge(); startBuild(p); };
    body.querySelector('[data-mr="close"]').onclick = closeMerge;
    return;
  }
  const n = d.files.length, done = d.files.filter(mrDone).length;
  let html = head + `<div class="meta" style="margin-top:6px">${n} file${n === 1 ? "" : "s"} conflict. For each, keep
    <b style="color:#93c5fd">${esc(p.branch)}</b>'s side, <b style="color:#d8b4fe">${esc(p.merge_from)}</b>'s, or pick per hunk.
    The merge is committed with both parents and pushed to origin/${esc(p.branch)}.</div>`;
  d.files.forEach((f, fi) => {
    const c = MR.picks[f.path] || {};
    const whole = side => `<button class="sec ${c.take === side ? "on" : ""}" data-take="${side}" data-f="${fi}">Keep ${esc(mrSideName(side))}'s${
      side === "ours" ? (f.ours_exists ? "" : " (deleted)") : (f.theirs_exists ? "" : " (deleted)")}</button>`;
    html += `<div class="mr-file"><h3>${mrDone(f) ? "✓" : "○"} ${esc(f.path)} <span class="hint" style="font-weight:400">${
      f.kind === "text" ? `${f.hunks.length} hunk${f.hunks.length === 1 ? "" : "s"}` : f.kind === "deleted" ? "changed on one side, deleted on the other" : f.kind === "binary" ? "binary" : "whole file"}</span></h3>
      <div class="mr-picks">${whole("ours")} ${whole("theirs")}
        <label class="hint" style="display:inline-flex; gap:4px; align-items:center; margin:0" title="Saved on the target: future builds resolve a conflict in this file the same way instead of stopping">
          <input type="checkbox" data-rem="${fi}" ${MR.remember.has(f.path) ? "checked" : ""} ${c.take ? "" : "disabled"}> always do this on builds</label>
        ${f.rule ? `<span class="badge" title="This target's auto-resolve rule">rule: ${esc(mrSideName(f.rule))}'s</span>` : ""}</div>`;
    if (f.kind === "text") f.hunks.forEach((h, hi) => {
      const pick = c.take || (c.hunks || [])[hi];
      const side = (k) => `<pre class="mr-side ${k} ${pick === k || pick === "both" || pick === "both_theirs_first" ? "picked" : ""}" data-hunk="${hi}" data-f="${fi}" data-side="${k}"
        title="Use this side for this hunk"><span class="mr-lab">${esc(mrSideName(k))}</span>${esc(h[k]) || '<span class="hint">(nothing)</span>'}</pre>`;
      html += `<div class="mr-hunk">${h.before ? `<pre class="mr-ctx">${esc(h.before)}</pre>` : ""}
        <div class="mr-sides">${side("ours")}${side("theirs")}</div>
        <div class="mr-picks"><span class="hint">hunk ${hi + 1}:</span>
          ${["ours", "theirs", "both", "both_theirs_first"].map(k => `<button class="sec ${pick === k ? "on" : ""}" data-hunk="${hi}" data-f="${fi}" data-side="${k}">${
            k === "ours" ? esc(mrSideName("ours")) : k === "theirs" ? esc(mrSideName("theirs")) : k === "both" ? "both" : "both, " + esc(mrSideName("theirs")) + " first"}</button>`).join("")}</div>
        ${h.after ? `<pre class="mr-ctx">${esc(h.after)}</pre>` : ""}</div>`;
    });
    html += `</div>`;
  });
  html += `<div class="meta" id="mrMsg" style="margin-top:10px"></div>
    <div class="btn-row"><button data-mr="go" ${done === n ? "" : "disabled"}>Commit, push &amp; build</button>
      <button class="sec" data-mr="push" ${done === n ? "" : "disabled"}>Commit &amp; push only</button></div>
    <div class="hint">${done}/${n} resolved.</div>`;
  body.innerHTML = html;
  body.querySelectorAll("[data-take]").forEach(b => b.onclick = () => {
    const f = d.files[+b.dataset.f]; MR.picks[f.path] = { take: b.dataset.take }; mrRender();
  });
  body.querySelectorAll("[data-hunk]").forEach(b => b.onclick = () => {
    const f = d.files[+b.dataset.f];
    let c = MR.picks[f.path];
    if (!c || !Array.isArray(c.hunks)) c = MR.picks[f.path] = { hunks: f.hunks.map(() => null) };
    c.hunks[+b.dataset.hunk] = b.dataset.side;
    MR.remember.delete(f.path);       // per-hunk picks can't be a rule
    mrRender();
  });
  body.querySelectorAll("[data-rem]").forEach(cb => cb.onchange = () => {
    const f = d.files[+cb.dataset.rem];
    cb.checked ? MR.remember.add(f.path) : MR.remember.delete(f.path);
  });
  body.querySelectorAll('[data-mr="go"], [data-mr="push"]').forEach(b => b.onclick = () => mrSubmit(b.dataset.mr === "go"));
}
async function mrSubmit(build) {
  const p = MR.p, d = MR.data;
  const files = {};
  for (const f of d.files) files[f.path] = MR.picks[f.path].take ? { take: MR.picks[f.path].take } : { hunks: MR.picks[f.path].hunks };
  const remember = [...MR.remember].filter(x => files[x] && files[x].take);
  $("mrBody").querySelectorAll("button").forEach(b => b.disabled = true);
  $("mrMsg").style.color = ""; $("mrMsg").textContent = `Committing and pushing to origin/${p.branch}…`;
  try {
    const r = await api("POST", `/api/projects/${encodeURIComponent(p.id)}/merge`,
                        { ours: d.ours.sha, theirs: d.theirs.sha, files, remember, build });
    $("mrBody").innerHTML = `<div class="st-alert">✓ Pushed merge <span class="sha">${esc(r.short)}</span> to origin/${esc(p.branch)}.
      ${r.build_id ? `Build queued — <a href="#build=${encodeURIComponent(r.build_id)}">watch it</a>.` : ""}</div>
      <ul class="bi-commits">${(r.summary || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
      ${remember.length ? `<div class="meta">Saved ${remember.length} auto-resolve rule${remember.length === 1 ? "" : "s"} on this target.</div>` : ""}
      <div class="btn-row"><button class="sec" data-mr="close">Close</button></div>`;
    $("mrBody").querySelector('[data-mr="close"]').onclick = closeMerge;
    if (remember.length) loadProjects();
    loadProjectStatus(false); refreshStatus();
  } catch(e) {
    $("mrMsg").style.color = "#fca5a5"; $("mrMsg").textContent = "✕ " + e.message;
    $("mrBody").querySelectorAll("button").forEach(b => b.disabled = false);
  }
}

// ---- deep links: #build=<id> opens that build's log ----------------------- //
async function openBuildFromHash() {
  if (location.hash === "#launch") { switchMain("launch"); return; }
  if (location.hash === "#storage") { switchMain("storage"); return; }
  if (location.hash === "#settings") { switchMain("settings"); return; }
  const pm = location.hash.match(/^#play=([0-9a-f]{12})(?:@([\w-]+))?/);
  if (pm) { switchMain("launch"); if (!PB.tl || PB.tl.id !== pm[1]) pbOpen(pm[1], undefined, false, pm[2] || ""); return; }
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
                    storage: ["mtStorage", "paneStorage"], settings: ["mtSettings", "paneSettings"] };
function switchMain(tab) {
  if (!MAIN_TABS[tab]) tab = "builds";
  if (window.UBS_SETUP) tab = "settings";          // first run: set a token before anything else
  for (const [k, [btn, pane]] of Object.entries(MAIN_TABS)) {
    $(pane).style.display = k === tab ? "block" : "none";
    $(btn).classList.toggle("active", k === tab);
  }
  // Storage is opened on purpose (tab / load bar); a reload goes back to Builds.
  try { if (tab !== "storage" && tab !== "settings") localStorage.setItem("ubs_main_tab", tab); } catch(e) {}
  if (tab === "launch") { lnRenderEntries(); lnResolveSoon(); lnLoadRuns(); scrRender(); }
  if (tab === "storage" && (!HD || !HD.report || HD.report.stale) && !(HD && HD.state === "scanning")) hdScan(false);
  if (tab === "settings" && typeof stLoad === "function") stLoad();
}
const tabHash = /^#(launch|storage|settings|run=|play=)/;
$("mtBuilds").onclick = () => { if (tabHash.test(location.hash)) history.replaceState(null, "", " "); switchMain("builds"); };
$("mtLaunch").onclick = () => { history.replaceState(null, "", "#launch"); switchMain("launch"); };
$("mtStorage").onclick = () => { history.replaceState(null, "", "#storage"); switchMain("storage"); };
$("mtSettings").onclick = () => { history.replaceState(null, "", "#settings"); switchMain("settings"); };
const lnVisible = () => $("paneLaunch").style.display !== "none";

// ---- Launch tab: the manifest (a plan being edited) ----------------------- //
// A plan = devices, each with a project, a build ("" = latest successful when
// it runs) and launch settings (a shared profile, or custom args, + keep awake),
// plus run settings. The manifest is the plan on screen; it can run unsaved.
const LN = { planId: "", name: "", entries: [], settings: null, saved: "", resolved: {}, plans: [], busy: {},
             peerPlans: {}, lastNode: "" };

// ---- cross-machine plans: an entry with a `node` is a paired machine's device
// (ids, targets and builds are that machine's). It resolves and runs there.
const myNode = () => ((PEER.list || {}).self || {}).node_id || "";
const lnKey = e => (e.node || "") + "|" + e.device;
const pairedPeers = () => (PEER.list || {}).paired || [];
const peerOv = node => PEER.ov[node] || null;
function peerName(node) {
  const o = peerOv(node), p = pairedPeers().find(x => x.node_id === node);
  return (o && o.name) || (p && p.name) || "other machine";
}
const devOn = (node, id) => node ? ((peerOv(node) || {}).devices || []).find(d => d.id === id) : devById(id);
const projOn = (node, id) => node ? ((peerOv(node) || {}).projects || []).find(p => p.id === id) : PROJS.find(p => p.id === id);
// An entry's machine as seen from here, for a plan / run that lives on `home`.
function entryNode(e, home) {
  if (!home) return e.node || "";
  return e.node ? (e.node === myNode() ? "" : e.node) : home;
}
const PLAT_LABEL = { ios: "iOS", android: "Android", windows: "Windows" };
// Launch profiles are this machine's: an entry on another machine carries the
// profile's arguments themselves, so what runs there is what you see here.
function lnFlattenProfile(e) {
  if (!e.node || !e.profile) return e;
  const lp = lpByName(e.profile);
  e.args = lp ? (lp.args || "") : ""; e.profile = "";
  if (e.keep_awake_minutes == null && lp && lp.keep_awake_minutes) e.keep_awake_minutes = lp.keep_awake_minutes;
  return e;
}
const machineBadge = (node, always) => node ? ` <span class="badge machine" title="On another build machine">🖥 ${esc(peerName(node))}</span>`
  : always ? ` <span class="badge machine" title="This build machine">🖥 ${esc(((PEER.list || {}).self || {}).name || "This machine")}</span>` : "";
const LN_DEFAULTS = { timeout_minutes: 30, install: true, capture_logs: true, stop_apps: true, shutdown_virtual: true, record_screens: false };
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
  $("lnShutVirt").checked = s.shutdown_virtual !== false;
  $("lnRecord").checked = !!s.record_screens;
  lnSetSummary();
}
function lnSetSummary() {
  const s = LN.settings;
  $("lnSetSum").textContent = [`auto-stop ${fmtMins(s.timeout_minutes)}`, s.install ? "install + launch" : "launch only",
    s.capture_logs ? "logs captured" : "no logs", ...(s.record_screens ? ["screens recorded"] : []),
    s.stop_apps ? "apps stopped at the end" : "apps left running"].join(" · ");
}
const fmtMins = m => m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
for (const [id, k] of [["lnInstall", "install"], ["lnCapture", "capture_logs"], ["lnStopApps", "stop_apps"], ["lnShutVirt", "shutdown_virtual"], ["lnRecord", "record_screens"]])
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
  const cross = LN.entries.some(e => e.node);
  LN.entries.forEach((e, i) => {
    const r = LN.resolved[lnKey(e)];
    const d = devOn(e.node, e.device) || { name: (r && r.device_name) || e.device, kind_label: (r && r.kind_label) || "?",
                                           platform: (r && r.platform) || "" };
    const p = projOn(e.node, e.project_id) || (r && r.project_name ? { name: r.project_name, platform: r.platform } : null);
    const plat = PLAT_LABEL[d.platform || (p && p.platform) || ""] || "";
    const buildTxt = r && r.version_label ? (e.build ? r.version_label : `latest · ${r.version_label}`)
                   : (e.build ? `build ${e.build}` : "latest build");
    const row = document.createElement("div"); row.className = "ln-entry";
    row.title = "Tap to change the project, build or launch settings";
    const awake = r ? r.keep_awake_minutes : 0;
    row.innerHTML = `
      <span class="${dotCls(d)}"></span>
      <div class="grow">
        <div><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind || "")}</span>${machineBadge(e.node, cross)}</div>
        <div class="ln-badges">
          <span class="badge proj" title="project">${esc(p ? p.name : "(deleted project)")}</span>
          ${plat ? `<span class="badge plat" title="platform">${plat}</span>` : ""}
          <span class="badge build" title="build${r && r.commit_short ? " · " + esc(r.commit_short) : ""}">${esc(buildTxt)}</span>
          ${awake ? `<span class="badge awake" title="keep awake after launch">☀ ${awake} min</span>` : ""}
        </div>
        <select data-l="lp" aria-label="Launch configuration">${lpOptions(e.profile, [["", "▶ no arguments"]])}
          <option value="${LP_CUSTOM}" ${!e.profile && e.args ? "selected" : ""}>${!e.profile && e.args ? esc("Custom: " + e.args) : "Custom…"}</option>${lpPeerOptgroups(e.node || "")}</select>
        ${r && r.state !== "pending" ? `<div class="ln-warn">⚠ ${esc(r.note || r.state)} — this device will be skipped</div>`
          : r && r.note ? `<div class="ln-warn">${r.takeover ? "↻ " : ""}${esc(r.note)}</div>` : ""}
      </div>
      <button class="sec" data-a="rm" title="Remove from the manifest">✕</button>`;
    const sel = row.querySelector("select");
    if (!e.profile && !e.args) sel.value = "";
    sel.onclick = ev => ev.stopPropagation();
    sel.onchange = async () => {
      if (sel.value === LP_CUSTOM) { lnOpenModal(i); return; }
      const ref = lpPeerParse(sel.value);
      let pick = sel.value;
      if (ref) {
        sel.disabled = true;
        const lp = await lpImportPeer(ref);
        if (!lp) { lnRenderEntries(); return; }
        pick = lp.name;
      }
      e.profile = pick; e.args = ""; e.keep_awake_minutes = null;
      lnFlattenProfile(e);
      lnChanged();
    };
    row.querySelector('[data-a="rm"]').onclick = ev => { ev.stopPropagation(); LN.entries.splice(i, 1); lnChanged(); };
    row.onclick = () => lnOpenModal(i);
    wrap.appendChild(row);
  });
  const ready = LN.entries.filter(e => (LN.resolved[lnKey(e)] || {}).state === "pending").length;
  $("lnGo").disabled = !n;
  $("lnGo").textContent = !n ? "▶ Launch" : `▶ Launch on ${ready || n} device${(ready || n) > 1 ? "s" : ""}`
    + (Object.keys(LN.resolved).length && ready < n ? ` (${n - ready} skipped)` : "")
    + (LN.entries.some(e => (LN.resolved[lnKey(e)] || {}).takeover) ? " · restarts running apps" : "");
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
    LN.resolved = Object.fromEntries((r.entries || []).map(x => [lnKey(x), x]));
    lnRenderEntries();
  } catch(e) { /* unknown device etc. — shown when saving / launching */ }
}

// ---- saved plans ----------------------------------------------------------- //
async function lnLoadPlans() {
  try { const r = await (await fetch("/api/launch-plans")).json(); LN.plans = r.plans || []; LN.busy = r.busy || {}; }
  catch(e) { LN.plans = []; }
  // Each machine keeps its own plans; the other machines' are listed with them.
  const peerPlans = {};
  await Promise.all(pairedPeers().map(async p => {
    try {
      const r = await fetch(`/api/peers/${encodeURIComponent(p.node_id)}/launch-plans`);
      peerPlans[p.node_id] = r.ok ? ((await r.json()).plans || []) : null;
    } catch(e) { peerPlans[p.node_id] = null; }
  }));
  LN.peerPlans = peerPlans;
  lnRenderPlans();
}
function lnPlanDevices(pl, home) {
  return (pl.entries || []).map(e => {
    const node = entryNode(e, home);
    const name = (devOn(node, e.device) || {}).name || e.device;
    return node !== home ? `${name} (${node ? peerName(node) : (((PEER.list || {}).self || {}).name || "this machine")})` : name;
  });
}
function lnRenderPlans() {
  const wrap = $("lnPlans"); wrap.innerHTML = "";
  const all = [...LN.plans.map(pl => ({ pl, home: "" })),
               ...Object.entries(LN.peerPlans || {}).flatMap(([node, ps]) => (ps || []).map(pl => ({ pl, home: node })))];
  const plans = all.filter(x => entriesInGroup(x.pl.entries, x.home));
  if (all.length && !plans.length) {
    wrap.innerHTML = `<div class="card meta">No saved plans use ${esc((curGroup() || {}).name || "this group")}'s projects
      (${all.length} in other groups — pick “All groups” to see them).</div>`;
    return;
  }
  if (!all.length) {
    wrap.innerHTML = '<div class="card meta">No saved plans. Build a manifest below and Save it to run it again with one tap.</div>';
    return;
  }
  for (const { pl, home } of plans) {
    const el = document.createElement("div");
    const mine = !home;
    el.className = "card ln-plan" + (mine && pl.id === LN.planId ? " current" : "");
    el.style.padding = "10px 12px";
    const n = (pl.entries || []).length;
    const peer = pairedPeers().find(x => x.node_id === home) || {};
    el.innerHTML = `
      <div class="grow">
        <div><b>${esc(pl.name)}</b>${mine ? "" : machineBadge(home)} ${mine && pl.id === LN.planId ? '<span class="badge">editing</span>' : ""}</div>
        <div class="meta">${n} device${n === 1 ? "" : "s"} · auto-stop ${fmtMins(pl.timeout_minutes || 30)}
          ${pl.install === false ? " · launch only" : ""}${pl.last_run ? ` · last run ${ago(pl.last_run.at)}` : ""}
          ${mine ? "" : ` · saved on ${esc(peerName(home))}`}</div>
        <div class="meta" style="word-break:normal">${esc(lnPlanDevices(pl, home).join(", "))}</div>
      </div>
      ${mine ? `<button class="sec" data-a="edit">Edit</button>`
             : `<a href="${peerUrl(peer.url, "/#launch")}" target="_blank" title="Plans are edited on the machine that saved them"><button class="sec">Edit on ${esc(peerName(home))} ↗</button></a>`}
      <button data-a="run" ${n ? "" : "disabled"}>▶ Run</button>`;
    const ed = el.querySelector('[data-a="edit"]');
    if (ed) ed.onclick = () => {
      if (lnSig() !== LN.saved && LN.entries.length && !confirm("Discard the unsaved changes in the manifest?")) return;
      lnLoadPlan(pl); $("lnManifest").scrollIntoView({ behavior: "smooth" });
    };
    const rb = el.querySelector('[data-a="run"]');
    rb.onclick = async () => {
      rb.disabled = true; rb.textContent = "Starting…";
      try {
        const url = mine ? `/api/launch-plans/${pl.id}/run`
                         : `/api/peers/${encodeURIComponent(home)}/launch-plans/${encodeURIComponent(pl.id)}/run`;
        const run = await api("POST", url);
        lnShowRun(run.id, home); lnLoadRuns(); lnLoadPlans();
      }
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
  const res = e => LN.resolved[lnKey(e)];
  const skipped = LN.entries.filter(e => res(e) && res(e).state !== "pending");
  if (skipped.length && skipped.length < LN.entries.length
      && !confirm(`${skipped.length} device(s) will be skipped:\n` + skipped.map(e =>
           `• ${res(e).device_name || (devOn(e.node, e.device) || {}).name || e.device}${e.node ? ` (${peerName(e.node)})` : ""}: ${res(e).note}`).join("\n")
           + "\n\nLaunch the rest?")) return;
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
  const inPlan = new Set(LN.entries.map(lnKey));
  // Which machine's devices: this one, or a paired one (its devices, targets
  // and builds; it resolves and runs them).
  let node = editing ? (cur.node || "") : (pairedPeers().some(p => p.node_id === LN.lastNode) ? LN.lastNode : "");
  const picked = new Set(editing ? [cur.device] : []);
  const projList = () => node ? ((peerOv(node) || {}).projects || []) : PROJS;
  let proj = editing ? projList().find(p => p.id === cur.project_id) : null;
  let build = editing ? cur.build : "";
  let row = editing ? lnToRow(cur) : { choice: "", args: "", awake: 0 };
  let seq = 0;
  $("lmTitle").textContent = editing ? `${(devOn(cur.node, cur.device) || {}).name || cur.device}${cur.node ? " · " + peerName(cur.node) : ""}` : "Add devices";
  $("lmDevLabel").style.display = editing ? "none" : "block";
  $("lmRemove").style.display = editing ? "" : "none";
  $("lmErr").textContent = "";

  const devs = () => [...picked].map(id => devOn(node, id)).filter(Boolean);
  // Another machine's targets of the repos in this group / manifest come first.
  const repoRank = () => {
    const keys = new Set();
    if (CUR_GROUP) keys.add(repoKey((curGroup() || {}).repo_url));
    for (const e of LN.entries) { const t = projOn(e.node, e.project_id); if (t && t.repo_url) keys.add(repoKey(t.repo_url)); }
    for (const p of PROJS) if (!CUR_GROUP || p.group === CUR_GROUP) if (p.repo_url && !node) keys.add(repoKey(p.repo_url));
    keys.delete("");
    return t => keys.has(repoKey(t.repo_url)) ? 0 : 1;
  };
  const okProjects = () => {
    const ps = projList().filter(p => !p.onboard_state && devs().length && devs().every(d => compatible(p, d)));
    if (!node) return ps;
    const rank = repoRank();
    return ps.map((p, i) => [rank(p), i, p]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
  };
  const drawNode = () => {
    const peers = pairedPeers();
    $("lmNodeWrap").style.display = editing || !peers.length ? "none" : "block";
    const me = ((PEER.list || {}).self || {}).name || "This machine";
    $("lmNode").innerHTML = `<option value="">${esc(me)} (this machine)</option>` + peers.map(p => {
      const ov = peerOv(p.node_id);
      const off = ov ? !ov.online : p.online === false;
      return `<option value="${esc(p.node_id)}">${esc(p.name)}${off ? " — offline" : ""}</option>`;
    }).join("");
    $("lmNode").value = node;
  };
  const drawDevices = () => {
    const wrap = $("lmDevices"); wrap.innerHTML = "";
    if (editing) return;
    const ov = node ? peerOv(node) : null;
    if (node && !ov) { wrap.innerHTML = `<div class="meta">Loading ${esc(peerName(node))}'s devices…</div>`; return; }
    if (node && !ov.online) { wrap.innerHTML = `<div class="meta">${esc(peerName(node))} isn't answering${ov.error ? ": " + esc(ov.error) : ""}.</div>`; return; }
    const all = node ? (ov.devices || []) : DEVS;
    const list = all.filter(d => !inPlan.has((node || "") + "|" + d.id));
    if (!list.length) wrap.innerHTML = `<div class="meta">${all.length ? "Every known device is already in the manifest."
      : node ? `${esc(peerName(node))} has no devices yet${ov.devices_error ? " (" + esc(ov.devices_error) + ")" : ""}.` : "No devices."}</div>`;
    for (const d of list) {
      const busy = node ? "" : LN.busy[d.id];
      const lab = document.createElement("label"); lab.className = "pick";
      lab.innerHTML = `<input type="checkbox" ${picked.has(d.id) ? "checked" : ""}>
        <span class="${dotCls(d)}"></span>
        <div class="grow" style="flex:1"><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind || "")}</span>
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
      : `<option value="">${picked.size ? "No target deploys to all of these devices" : "Tick a device first"}</option>`;
    $("lmProject").disabled = !ps.length;
    const mixed = new Set(devs().map(d => d.platform)).size > 1;
    $("lmProjNote").textContent = mixed ? "Devices of different platforms (iOS / Android / Windows) need different targets — add them separately."
      : node ? `${peerName(node)}'s targets` + (proj && repoRank()(proj) === 0 ? " · same repo as this plan" : "") : "";
    drawLaunch(); loadBuilds();
  };
  const drawLaunch = () => {
    $("lmLaunch").innerHTML = "";
    const lr = launchRow(row, { peers: true, peerNode: node }); lr.style.padding = "0"; lr.style.borderBottom = "none";
    $("lmLaunch").appendChild(lr);
    $("lmAwakeNote").textContent = [
      devs().some(d => d.platform === "ios") ? "iOS: launch args are passed as the app's command line; keep awake doesn't apply (set Auto-Lock → Never)." : "",
      node ? `A launch profile is sent to ${peerName(node)} as its arguments.` : "",
      lpPeerOptgroups(node) ? "Profiles listed “From” another machine are copied to this one when picked." : ""].filter(Boolean).join(" ");
  };
  const loadBuilds = async () => {
    const my = ++seq;
    const sel = $("lmBuild");
    if (!proj) { sel.innerHTML = "<option value=''>—</option>"; sel.disabled = true; update(); return; }
    if (node) {
      // Another machine launches its own latest successful build of the target.
      sel.innerHTML = `<option value="">Latest successful build on ${esc(peerName(node))} when it runs</option>`
        + (build ? `<option value="${esc(build)}">build ${esc(build)}</option>` : "");
      sel.value = build || ""; sel.disabled = !build; update(); return;
    }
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
  $("lmNode").onchange = async () => {
    node = $("lmNode").value; LN.lastNode = node; picked.clear(); proj = null; build = "";
    drawDevices(); drawProject();
    if (node) { await loadPeers(true); if ($("lmNode").value === node) { drawNode(); drawDevices(); drawProject(); } }
  };
  $("lmProject").onchange = () => { proj = projList().find(p => p.id === $("lmProject").value) || null; build = ""; loadBuilds(); };
  $("lmBuild").onchange = () => { build = $("lmBuild").value; };
  const close = () => { $("lnModal").style.display = "none"; seq++; };
  $("lmClose").onclick = close;
  $("lnModal").onclick = ev => { if (ev.target === $("lnModal")) close(); };
  $("lmRemove").onclick = () => { LN.entries.splice(editIdx, 1); close(); lnChanged(); };
  $("lmGo").onclick = () => {
    if (!proj) return;
    const base = id => ({ ...(node ? { node } : {}), device: id, project_id: proj.id, build });
    if (editing) {
      const next = lnFlattenProfile(lnFromRow(row, base(cur.device)));
      for (const k of Object.keys(cur)) delete cur[k];
      Object.assign(cur, next);
    } else {
      for (const id of picked) LN.entries.push(lnFlattenProfile(lnFromRow(row, base(id))));
    }
    close(); lnChanged();
  };
  drawNode(); drawDevices(); drawProject();
  $("lnModal").style.display = "flex";
}
$("lnAdd").onclick = () => {
  if (!DEVS.length && !pairedPeers().length) { alert("No devices known yet — plug one in or add one over WiFi (Devices, above)."); return; }
  lnOpenModal(null);
};

// ---- ▶ Launch from a project / target card (ad-hoc run) --------------------- //
// The manifest's Add devices, scoped to one project (or one of its targets):
// tick the devices that can run it, then launch straight away as an unsaved
// run, or hand the devices to the manifest. opts: { node: "" | a paired
// machine, group: the project's id on that machine, target: a target's id }.
// "Each device's target" (a project with several targets) gives each ticked
// device the target that deploys to it by default, else the first that fits.
const QL_SET_KEY = "ubs_ql_settings";
function qlLoadSettings() {
  let s = {}; try { s = JSON.parse(localStorage.getItem(QL_SET_KEY) || "{}") || {}; } catch(e) {}
  const out = { ...LN_DEFAULTS };
  for (const k of Object.keys(LN_DEFAULTS)) if (s[k] !== undefined) out[k] = s[k];
  return out;
}
let qlResolveTimer = null, qlSeq = 0;
function qlOpen(opts) {
  const home = opts.node || "";
  const projsOn = n => n ? ((peerOv(n) || {}).projects || []) : PROJS;
  const groupsOn = n => n ? ((peerOv(n) || {}).groups || []) : GROUPS;
  const seed = opts.target ? projsOn(home).find(t => t.id === opts.target) : null;
  const groupId = opts.group || (seed && seed.group) || "";
  const grp = groupsOn(home).find(g => g.id === groupId) || null;
  const repo = repoKey((grp && grp.repo_url) || (seed && seed.repo_url) || "");
  // A machine's targets in scope: the project's, or (another machine) the same repo's.
  const targetsOn = n => projsOn(n).filter(t => !t.onboard_state && (
    (n === home && ((groupId && t.group === groupId) || (seed && t.id === seed.id)))
    || (repo && repoKey(t.repo_url) === repo)));
  const machines = () => {
    const out = [];
    if (targetsOn("").length || !home) out.push("");
    for (const p of pairedPeers()) {
      const ov = peerOv(p.node_id);
      if (p.node_id === home || (ov && ov.online && targetsOn(p.node_id).length)) out.push(p.node_id);
    }
    return out;
  };

  let node = home;
  let tsel = seed ? seed.id : (targetsOn(home).length === 1 ? targetsOn(home)[0].id : "*");
  const picked = new Set(), over = new Map();   // ticked device ids; "*" mode per-device target picks
  let build = opts.build || "", showOff = false, res = {};
  const lp0 = seed && !home ? lpByName(seed.default_launch_profile || (grp && (grp.settings || {}).default_launch_profile) || "") : null;
  let row = { choice: lp0 ? lp0.name : "", args: "", awake: lp0 ? lp0.keep_awake_minutes || 0 : 0 };
  const settings = qlLoadSettings();
  const my = ++qlSeq;

  const targets = () => targetsOn(node);
  const curT = () => tsel === "*" ? null : targets().find(t => t.id === tsel) || null;
  const devList = () => node ? ((peerOv(node) || {}).devices || []) : DEVS;
  const fits = d => { const t = curT(); return t ? compatible(t, d) : targets().some(t => compatible(t, d)); };
  const usable = d => !!d.online;
  const bestTarget = d => {
    const ok = targets().filter(t => compatible(t, d));
    return ok.find(t => defaultIds(t, devList()).includes(d.id)) || ok[0] || null;
  };
  const targetFor = id => {
    if (tsel !== "*") return curT();
    const d = devList().find(x => x.id === id);
    return targets().find(t => t.id === over.get(id)) || (d && bestTarget(d)) || null;
  };
  const scopeName = () => curT() ? curT().name : grp ? grp.name : seed ? seed.name : "project";
  const entries = () => [...picked].filter(id => devList().some(d => d.id === id && fits(d))).map(id => {
    const t = targetFor(id);
    return t ? lnFlattenProfile(lnFromRow(row, { ...(node ? { node } : {}), device: id, project_id: t.id,
                                                 build: tsel === "*" ? "" : build })) : null;
  }).filter(Boolean);
  const plan = () => ({ name: `Launch · ${scopeName()}`, entries: entries(), ...settings });

  $("qlTitle").textContent = `▶ Launch ${seed ? seed.name : grp ? grp.name : "project"}`;
  $("qlErr").textContent = "";

  const drawNode = () => {
    const ms = machines();
    $("qlNodeWrap").style.display = ms.length > 1 ? "block" : "none";
    const me = ((PEER.list || {}).self || {}).name || "This machine";
    $("qlNode").innerHTML = ms.map(n => n ? `<option value="${esc(n)}">${esc(peerName(n))}${(peerOv(n) || {}).online === false ? " — offline" : ""}</option>`
                                          : `<option value="">${esc(me)} (this machine)</option>`).join("");
    $("qlNode").value = node;
  };
  const drawTargets = () => {
    const ts = targets();
    if (tsel !== "*" && !ts.some(t => t.id === tsel)) tsel = ts.length === 1 ? ts[0].id : "*";
    $("qlTarget").innerHTML = (ts.length > 1 ? `<option value="*">Each device's target (any of ${ts.length})</option>` : "")
      + ts.map(t => `<option value="${esc(t.id)}">${esc(t.name)} · ${esc(PLAT_LABEL[platOf(t)] || platOf(t))}${t.branch ? " · ⎇ " + esc(t.branch) : ""}</option>`).join("");
    if (!ts.length) $("qlTarget").innerHTML = `<option value="">No targets${node ? " on " + esc(peerName(node)) : ""}</option>`;
    $("qlTarget").value = ts.length ? tsel : "";
    $("qlTarget").disabled = !ts.length;
    $("qlTargetNote").textContent = tsel === "*" && ts.length > 1
      ? "Each ticked device runs the target that deploys to it by default (else the first that fits); change one beside the device." : "";
    $("qlBuildWrap").style.display = tsel === "*" ? "none" : "block";
  };
  const drawDevices = () => {
    const wrap = $("qlDevices"); wrap.innerHTML = "";
    const ov = node ? peerOv(node) : null;
    if (node && (!ov || !ov.online)) {
      wrap.innerHTML = `<div class="meta">${esc(peerName(node))} isn't answering${ov && ov.error ? ": " + esc(ov.error) : ""}.</div>`;
      $("qlShowOff").style.display = "none"; $("qlDevCount").textContent = ""; update(); return;
    }
    const all = sortByGroup(devList().filter(fits));
    const on = all.filter(usable), off = all.filter(d => !usable(d));
    // A ticked device that went away / stopped fitting is dropped.
    for (const id of [...picked]) if (!all.some(d => d.id === id)) picked.delete(id);
    $("qlShowOff").style.display = off.length ? "" : "none";
    $("qlShowOff").textContent = showOff ? "Hide offline" : `Show ${off.length} offline`;
    $("qlDevCount").textContent = all.length ? `· ${on.length} ready${picked.size ? ` · ${picked.size} ticked` : ""}` : "";
    if (!all.length) {
      wrap.innerHTML = `<div class="meta" style="padding:8px 0">No ${node ? esc(peerName(node)) + " " : ""}device can run ${esc(scopeName())}
        (${esc([...new Set((curT() ? [curT()] : targets()).flatMap(allowedKinds))].map(k => KIND_LABEL[k] || k).join(" / ")) || "no device kinds"}).
        Plug one in, or add one over WiFi / a simulator under Devices.</div>`;
      update(); return;
    }
    if (!on.length && !showOff) wrap.innerHTML = `<div class="meta" style="padding:8px 0">None of the ${plural(all.length, "device")} that can run it is online right now.</div>`;
    for (const d of showOff ? [...on, ...off] : on) {
      const r = res[d.id];
      const busy = node ? "" : LN.busy[d.id];
      const el = document.createElement("div"); el.className = "pick"; el.style.cursor = "default";
      const tOpts = tsel === "*" && picked.has(d.id) ? targets().filter(t => compatible(t, d)) : [];
      const tCur = targetFor(d.id);
      el.innerHTML = `<label style="display:flex; align-items:center; gap:10px; flex:1; min-width:0; cursor:pointer">
          <input type="checkbox" ${picked.has(d.id) ? "checked" : ""}>
          <span class="${dotCls(d)}"></span>
          <div style="flex:1; min-width:0"><b>${esc(d.name)}</b> <span class="badge">${esc(d.kind_label || d.kind || "")}</span>${node ? "" : groupBadges(d)}
            <div class="meta">${esc(devState(d))}${busy ? ` · in launch run “${esc(busy)}”` : ""}</div>
            ${picked.has(d.id) && r ? (r.state !== "pending" ? `<div class="ln-warn">⚠ ${esc(r.note || r.state)} — will be skipped</div>`
              : `<div class="meta">${r.version_label ? `${settings.install ? "installs" : "launches"} ${esc(r.version_label)}` : ""}${r.note ? `${r.version_label ? " · " : ""}<span class="ln-warn">${r.takeover ? "↻ " : ""}${esc(r.note)}</span>` : ""}</div>`) : ""}
          </div></label>
        ${tOpts.length > 1 ? `<select aria-label="Target for ${esc(d.name)}" style="flex:0 1 180px; width:auto; padding:6px 8px; font-size:13px">${
          tOpts.map(t => `<option value="${esc(t.id)}" ${tCur && tCur.id === t.id ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select>`
          : tOpts.length === 1 ? `<span class="badge proj" style="flex:0 0 auto">${esc(tOpts[0].name)}</span>` : ""}`;
      el.querySelector("input").onchange = ev => { ev.target.checked ? picked.add(d.id) : picked.delete(d.id); drawDevices(); resolveSoon(); };
      const ts = el.querySelector("select");
      if (ts) ts.onchange = () => { over.set(d.id, ts.value); resolveSoon(); };
      wrap.appendChild(el);
    }
    update();
  };
  // Tick what this target / project deploys to by default (online ones); else the only one ready.
  const preselect = () => {
    picked.clear(); over.clear();
    const ready = devList().filter(d => fits(d) && usable(d));
    for (const d of ready) if ((curT() ? [curT()] : targets()).some(t => defaultIds(t, devList()).includes(d.id))) picked.add(d.id);
    if (!picked.size && ready.length === 1) picked.add(ready[0].id);
  };
  const loadBuilds = async () => {
    const mySeq = qlSeq, sel = $("qlBuild"), t = curT();
    if (!t) { update(); return; }
    if (node) {
      sel.innerHTML = `<option value="">Latest successful build on ${esc(peerName(node))} when it runs</option>`;
      sel.value = ""; sel.disabled = true; build = ""; update(); return;
    }
    sel.innerHTML = "<option>Loading…</option>"; sel.disabled = true;
    let list = [];
    try {
      const r = await (await fetch(`/api/builds?project_id=${encodeURIComponent(t.id)}&state=success&limit=200`)).json();
      list = (r.builds || []).filter(b => isInstallable(b) && !(t.platform === "android" && isAab(b)));
    } catch(e) {}
    if (mySeq !== qlSeq || curT() !== t) return;
    const latest = list[0];
    sel.innerHTML = `<option value="">Latest successful build${latest ? ` (${esc(latest.version_label || latest.created_iso)})` : " (none yet)"}</option>`
      + list.map(b => `<option value="${esc(b.id)}">${esc(buildOptionText(b))}</option>`).join("");
    sel.value = list.some(b => b.id === build) ? build : "";
    build = sel.value; sel.disabled = false;
    update();
  };
  const drawLaunch = () => {
    $("qlLaunch").innerHTML = "";
    const lr = launchRow(row, { peers: true, peerNode: node, onChange: resolveSoon });
    lr.style.padding = "0"; lr.style.borderBottom = "none";
    $("qlLaunch").appendChild(lr);
  };
  const drawSettings = () => {
    const s = settings;
    $("qlTimeout").value = s.timeout_minutes; $("qlInstall").checked = s.install; $("qlCapture").checked = s.capture_logs;
    $("qlStopApps").checked = s.stop_apps; $("qlRecord").checked = !!s.record_screens; $("qlShutVirt").checked = s.shutdown_virtual !== false;
    $("qlSetSum").textContent = [`auto-stop ${fmtMins(s.timeout_minutes)}`, s.install ? "install + launch" : "launch only",
      s.capture_logs ? "logs captured" : "no logs", ...(s.record_screens ? ["screens recorded"] : []),
      s.stop_apps ? "apps stopped at the end" : "apps left running"].join(" · ");
  };
  const saveSettings = () => { try { localStorage.setItem(QL_SET_KEY, JSON.stringify(settings)); } catch(e) {} drawSettings(); };
  for (const [id, k] of [["qlInstall", "install"], ["qlCapture", "capture_logs"], ["qlStopApps", "stop_apps"], ["qlShutVirt", "shutdown_virtual"], ["qlRecord", "record_screens"]])
    $(id).onchange = () => { settings[k] = $(id).checked; saveSettings(); if (k === "install") resolveSoon(); };
  $("qlTimeout").oninput = () => { const v = parseInt($("qlTimeout").value); if (v > 0) { settings.timeout_minutes = Math.min(720, v); saveSettings(); } };

  // What would run (latest → a build code, missing builds, devices in another run).
  const resolveSoon = () => { clearTimeout(qlResolveTimer); qlResolveTimer = setTimeout(resolve, 250); };
  const resolve = async () => {
    const es = entries(), mySeq = qlSeq;
    if (!es.length) { res = {}; update(); return; }
    const key = JSON.stringify(es);
    try {
      const r = await api("POST", "/api/launch-plans/resolve", { plan: plan() });
      if (mySeq !== qlSeq || key !== JSON.stringify(entries())) return;
      res = Object.fromEntries((r.entries || []).map(x => [x.device, x]));
    } catch(e) { res = {}; }
    drawDevices();
  };
  const update = () => {
    const es = entries(), n = es.length;
    const ready = es.filter(e => (res[e.device] || {}).state === "pending").length;
    const known = es.filter(e => res[e.device]).length === n;
    $("qlGo").disabled = !n || (known && !ready);
    $("qlGo").textContent = !n ? "▶ Launch" : `▶ Launch on ${known ? ready : n} device${(known ? ready : n) === 1 ? "" : "s"}`
      + (known && ready < n ? ` (${n - ready} skipped)` : "")
      + (es.some(e => (res[e.device] || {}).takeover) ? " · restarts running apps" : "");
    $("qlToManifest").disabled = !n;
  };

  $("qlNode").onchange = async () => {
    node = $("qlNode").value; build = ""; res = {};
    tsel = targets().length === 1 ? targets()[0].id : (seed && targets().some(t => t.id === seed.id) ? seed.id : "*");
    drawTargets(); preselect(); drawDevices(); drawLaunch(); loadBuilds(); resolveSoon();
    if (node) { await loadPeers(true); if (my === qlSeq && $("qlNode").value === node) { drawTargets(); drawDevices(); } }
  };
  $("qlTarget").onchange = () => {
    tsel = $("qlTarget").value; build = ""; res = {};
    drawTargets(); preselect(); drawDevices(); loadBuilds(); resolveSoon();
  };
  $("qlBuild").onchange = () => { build = $("qlBuild").value; resolveSoon(); };
  $("qlShowOff").onclick = () => { showOff = !showOff; drawDevices(); };
  const close = () => { $("qlModal").style.display = "none"; qlSeq++; clearTimeout(qlResolveTimer); };
  $("qlClose").onclick = close;
  $("qlModal").onclick = ev => { if (ev.target === $("qlModal")) close(); };
  $("qlToManifest").onclick = () => {
    const es = entries(); if (!es.length) return;
    for (const e of es) {
      const i = LN.entries.findIndex(x => lnKey(x) === lnKey(e));
      if (i >= 0) LN.entries[i] = e; else LN.entries.push(e);
    }
    close();
    history.replaceState(null, "", "#launch"); switchMain("launch"); lnChanged();
    $("lnManifest").scrollIntoView({ behavior: "smooth" });
  };
  $("qlGo").onclick = async () => {
    $("qlErr").textContent = "";
    const es = entries();
    const skipped = es.filter(e => res[e.device] && res[e.device].state !== "pending");
    if (skipped.length && !confirm(`${plural(skipped.length, "device")} will be skipped:\n` + skipped.map(e =>
          `• ${res[e.device].device_name || (devOn(e.node, e.device) || {}).name || e.device}: ${res[e.device].note || res[e.device].state}`).join("\n")
          + "\n\nLaunch the rest?")) return;
    $("qlGo").disabled = true; $("qlGo").textContent = "Starting…";
    try {
      const run = await api("POST", "/api/launch-runs", { plan: plan() });
      close();
      history.replaceState(null, "", "#launch"); switchMain("launch");
      lnShowRun(run.id); await lnLoadRuns(); lnLoadPlans();
      $("lnRunView").scrollIntoView({ behavior: "smooth" });
    } catch(e) { $("qlErr").textContent = "Launch failed: " + e.message; update(); }
  };

  drawNode(); drawTargets(); preselect(); drawDevices(); drawLaunch(); drawSettings(); loadBuilds(); resolveSoon();
  $("qlModal").style.display = "flex";
  // The peer's device list may be a few seconds old: refresh it, then redraw.
  if (node) loadPeers(true).then(() => { if (my === qlSeq) { drawTargets(); drawDevices(); } }).catch(() => {});
}

// ---- runs -------------------------------------------------------------------- //
const RUN_ICON = { pending: "…", deploying: "⇣", running: "●", exited: "⏏", stopped: "■", failed: "✕", skipped: "–" };
const RUN_TEXT = { pending: "waiting", deploying: "deploying", running: "running", exited: "app exited",
                   stopped: "stopped", failed: "failed", skipped: "skipped" };
let LN_RUNS = { active: [], recent: [] }, lnShownRun = "", lnShownNode = "", lnLinkedRun = null;
// Paired machines' runs (node id -> {active, recent}), listed with this one's.
let LN_PEER_RUNS = {};
const runBase = (r, home) => home ? `/api/peers/${encodeURIComponent(home)}/launch-runs/${encodeURIComponent(r.id)}`
                                  : `/api/launch-runs/${r.id}`;
// Every device of a run, with the machine it's on (as seen from here) and the
// URL its logs / videos are read from.
function runParts(r, home) {
  const parts = [{ node: home, name: home ? peerName(home) : "", base: runBase(r, home), entries: r.entries || [], rem: null }];
  for (const rem of r.remote || []) {
    const node = rem.node === myNode() ? "" : rem.node;
    const base = !rem.run_id ? "" : node ? `/api/peers/${encodeURIComponent(node)}/launch-runs/${encodeURIComponent(rem.run_id)}`
                                          : `/api/launch-runs/${rem.run_id}`;
    parts.push({ node, name: rem.name || peerName(node), base, entries: rem.entries || [], rem });
  }
  // A run started here with only another machine's devices: no empty "this machine" part.
  return parts.length > 1 && !parts[0].entries.length ? parts.slice(1) : parts;
}
const runAllEntries = (r, home) => runParts(r, home).flatMap(pt => pt.entries.map(e => ({ ...e, node: pt.node || undefined })));
async function lnLoadRuns() {
  try { LN_RUNS = await (await fetch("/api/launch-runs")).json(); } catch(e) { return; }
  const n = LN_RUNS.active.length;
  $("mtLaunchBadge").style.display = n ? "inline" : "none";
  $("mtLaunchBadge").textContent = `● ${n}`;
  if (!lnVisible()) return;
  const peerRuns = {};
  await Promise.all(pairedPeers().map(async p => {
    try {
      const r = await fetch(`/api/peers/${encodeURIComponent(p.node_id)}/launch-runs?limit=20`);
      if (r.ok) peerRuns[p.node_id] = await r.json();
    } catch(e) {}
  }));
  LN_PEER_RUNS = peerRuns;
  scrRender();
  const me = myNode();
  // A part another machine started is shown inside that machine's run card;
  // listed on its own only while that card can't be shown here.
  const listed = new Set();
  for (const [node, rs] of Object.entries(peerRuns)) for (const r of [...rs.active, ...rs.recent]) listed.add(node + "|" + r.id);
  const mergedAway = (r, home) => {
    const par = r.parent;
    if (!par || !par.node_id) return false;
    if (par.node_id === me) return !home ? false : true;         // our own coordinated run holds it
    return listed.has(par.node_id + "|" + par.run_id);
  };
  const runs = list => list.filter(x => !mergedAway(x.r, x.home) && entriesInGroup(runAllEntries(x.r, x.home), ""));
  const act = runs([...LN_RUNS.active.map(r => ({ r, home: "" })),
                    ...Object.entries(peerRuns).flatMap(([node, rs]) => (rs.active || []).map(r => ({ r, home: node })))]);
  const wrap = $("lnRunsActive"); wrap.innerHTML = "";
  for (const x of act) wrap.appendChild(lnRunCard(x.r, x.home));
  const nAll = LN_RUNS.active.length + Object.values(peerRuns).reduce((a, rs) => a + (rs.active || []).length, 0);
  if (CUR_GROUP && act.length < nAll) {
    const m = document.createElement("div"); m.className = "meta";
    m.textContent = `Other runs are going in other groups — “All groups” shows them.`;
    wrap.appendChild(m);
  }
  // A finished run picked from the list (or one that just ended) stays open below.
  const isActive = act.some(x => x.r.id === lnShownRun && x.home === lnShownNode);
  const recentAll = [...LN_RUNS.recent.map(r => ({ r, home: "" })),
                     ...Object.entries(peerRuns).flatMap(([node, rs]) => (rs.recent || []).map(r => ({ r, home: node })))]
    .sort((a, b) => (b.r.started_at || 0) - (a.r.started_at || 0));
  let shown = null;
  if (lnShownRun && !isActive) {
    shown = recentAll.find(x => x.r.id === lnShownRun && x.home === lnShownNode)
      || (lnLinkedRun && lnLinkedRun.id === lnShownRun && !lnShownNode ? { r: lnLinkedRun, home: "" } : null);
  }
  $("lnRunView").innerHTML = "";
  if (shown) $("lnRunView").appendChild(lnRunCard(shown.r, shown.home));
  const rec = $("lnRecent"); rec.innerHTML = "";
  const recent = runs(recentAll).filter(x => x !== shown).slice(0, 30);
  if (!act.length && !recent.length && !shown) rec.innerHTML = '<div class="meta" style="padding:8px 0">No runs yet.</div>';
  if (recent.length) rec.innerHTML = '<div class="thead">Recent runs</div>';
  for (const { r, home } of recent) {
    const el = document.createElement("div"); el.className = "run-recent";
    const c = {};
    const ents = runAllEntries(r, home);
    for (const e of ents) c[e.state] = (c[e.state] || 0) + 1;
    const sum = Object.entries(c).map(([k, v]) => `${RUN_ICON[k] || ""}${v} ${RUN_TEXT[k] || k}`).join(" · ");
    const machines = new Set(ents.map(e => e.node || ""));
    const where = home ? machineBadge(home) : machines.size > 1 ? ` <span class="badge machine">🖥 ${machines.size} machines</span>` : "";
    el.innerHTML = `<div class="grow"><b>${esc(r.name)}</b>${where} <span class="meta">${esc(r.started_iso)}</span>
        <div class="meta" style="margin-top:0">${esc(r.stop_reason || "")} · ${esc(sum)}</div></div>
      ${ents.some(e => (e.recordings || []).length || e.device_bytes)
        ? `<button class="sec" data-a="play" title="Play back every device's screen and log on one timeline">▶</button>` : ""}
      <a href="${runBase(r, home)}/zip" title="Download every log of this run"><button class="sec">⤓ Logs</button></a>
      ${home ? "" : `<button class="sec" data-a="rm" title="Delete this run and its logs">✕</button>`}`;
    el.querySelector(".grow").onclick = () => { lnShownRun = r.id; lnShownNode = home; lnLoadRuns(); };
    const pl = el.querySelector('[data-a="play"]');
    if (pl) pl.onclick = () => pbOpen(r.id, undefined, false, home);
    const rm = el.querySelector('[data-a="rm"]');
    if (rm) rm.onclick = async () => {
      if (!confirm(`Delete the run “${r.name}” (${r.started_iso}) and its logs?`)) return;
      try { await api("DELETE", `/api/launch-runs/${r.id}`); lnLoadRuns(); } catch(e) { alert("Delete failed: " + e.message); }
    };
    rec.appendChild(el);
  }
}
function lnShowRun(id, home) { lnShownRun = id; lnShownNode = home || ""; }

// ---- 📺 Screens: every running simulator / emulator at a glance ------------ //
// A tile per booted simulator / emulator with its screen, refreshed every few
// seconds, and what's running on it (run, launch args). For multiplayer
// tests: see whether the clients end up in the same match without opening
// each device. Refreshes only while the Launch tab is showing; one request
// per tile at a time.
const SCR = { paused: (() => { try { return localStorage.getItem("ubs_scr_paused") === "1"; } catch(e) { return false; } })(),
              tiles: new Map(), timer: null };
try { $("scrEvery").value = localStorage.getItem("ubs_scr_every") || "4000"; } catch(e) {}
$("scrEvery").onchange = () => { try { localStorage.setItem("ubs_scr_every", $("scrEvery").value); } catch(e) {} scrSchedule(true); };
$("scrToggle").onclick = () => {
  SCR.paused = !SCR.paused;
  try { localStorage.setItem("ubs_scr_paused", SCR.paused ? "1" : "0"); } catch(e) {}
  scrRender();
};
// What a run says about a device: "run name · profile / args".
function scrRunInfo(devId) {
  for (const r of (typeof LN_RUNS !== "undefined" && LN_RUNS && LN_RUNS.active) || []) {
    const e = (r.entries || []).find(x => x.device === devId && ["pending", "deploying", "running"].includes(x.state));
    if (e) return { run: r.name, runId: r.id, idx: e.idx, launch: e.profile || e.args || "plain launch",
                    state: e.state, note: e.note || "" };
  }
  return null;
}
function scrRender() {
  const grid = $("scrGrid");
  $("scrToggle").textContent = SCR.paused ? "▶ Resume" : "Pause";
  // Simulators / emulators that are up, plus physical Android devices (and
  // Quests) while they're in a run: those are captured over adb, on demand.
  const devs = DEVS.filter(d => (isVirt(d) && (d.booted || d.state === "booting"))
                                || (!isVirt(d) && d.platform === "android" && d.online && scrRunInfo(d.id))
                                || (isWinClient(d) && scrRunInfo(d.id)));
  // Devices in the same run sit together, in plan order.
  const order = d => { const i = scrRunInfo(d.id); return (i ? "0" + i.run : "1") + d.name; };
  devs.sort((a, b) => order(a).localeCompare(order(b)));
  $("scrSummary").textContent = devs.length
    ? `· ${devs.length} running${SCR.paused ? " · paused" : ""}` : "";
  const ids = new Set(devs.map(d => d.id));
  for (const [id, t] of SCR.tiles) if (!ids.has(id)) { t.el.remove(); SCR.tiles.delete(id); }
  if (!devs.length) {
    grid.innerHTML = '<div class="meta">No simulator or emulator is running, and no Android device is in a run. A launch run boots simulators / emulators; their screens (and the screens of Android devices in a run) show up here.</div>';
    SCR.tiles.clear();
  } else if (grid.querySelector(".meta")) grid.innerHTML = "";
  for (const d of devs) {
    let t = SCR.tiles.get(d.id);
    if (!t) {
      const el = document.createElement("div"); el.className = "scr-tile";
      el.innerHTML = `<div class="scr-name"></div><img alt=""><div class="scr-sub" data-k="run"></div>
        <div class="scr-sub" data-k="launch"></div>
        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px">
          <div class="scr-sub" data-k="age"></div>
          <button class="sec" data-k="log" style="padding:3px 8px; font-size:12px; display:none"
                  title="This device's log in the run (app console)">📜 Log</button></div>`;
      el.title = "Screen, run details and live log";
      el.onclick = () => openRunView(d.id);
      t = { el, busy: false, at: 0, url: "" };
      SCR.tiles.set(d.id, t);
    }
    grid.appendChild(t.el);                                    // keeps the sorted order
    const info = scrRunInfo(d.id);
    t.el.querySelector(".scr-name").textContent = d.name;
    t.el.querySelector('[data-k="run"]').textContent = info ? `▶ ${info.run}` : (d.booted ? "booted · not in a run" : d.state);
    t.el.querySelector('[data-k="launch"]').textContent = info ? `${info.launch}${info.state !== "running" ? " · " + (info.note || info.state) : ""}` : "";
    t.el.querySelector('[data-k="launch"]').title = info ? info.launch : "";
    const lb = t.el.querySelector('[data-k="log"]');
    lb.style.display = info ? "" : "none";
    lb.onclick = (ev) => {
      ev.stopPropagation();                       // not the device panel
      openRunView(d.id);
    };
  }
  scrSchedule(false);
}
function scrSchedule(now) {
  clearTimeout(SCR.timer);
  const live = !SCR.paused && lnVisible() && !document.hidden && SCR.tiles.size;
  if (!live) return;
  SCR.timer = setTimeout(scrTick, now ? 0 : Math.min(+$("scrEvery").value || 4000, 1000));
}
async function scrTick() {
  const every = +$("scrEvery").value || 4000;
  const due = [...SCR.tiles].filter(([, t]) => !t.busy && Date.now() - t.at >= every - 200);
  await Promise.all(due.map(async ([id, t]) => {
    const d = devById(id);
    if (!d || (isVirt(d) ? !d.booted : !d.online)) return;
    t.busy = true;
    try {
      const r = await fetch(`/api/devices/${encodeURIComponent(id)}/screenshot?t=${Date.now()}`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
      const url = URL.createObjectURL(await r.blob());
      const img = t.el.querySelector("img"), old = t.url;
      img.onload = () => {
        const w = img.naturalWidth, h = img.naturalHeight;
        if (w > 0 && h > 0) { t.el.style.setProperty("--ar", `${w} / ${h}`); t.el.classList.toggle("wide", w > h); }
      };
      img.src = url; t.url = url; t.at = Date.now();
      if (old) URL.revokeObjectURL(old);
      t.el.classList.remove("stale"); t.err = "";
    } catch(e) { t.el.classList.add("stale"); t.err = String(e.message || e); t.at = Date.now(); }
    finally { t.busy = false; }
  }));
  for (const [, t] of SCR.tiles) {
    const age = t.at ? Math.round((Date.now() - t.at) / 1000) : null;
    t.el.querySelector('[data-k="age"]').textContent = t.err ? `⚠ ${t.err}` : age == null ? "loading…" : age <= 1 ? "live" : `${age} s ago`;
  }
  scrSchedule(false);
}
document.addEventListener("visibilitychange", () => scrSchedule(true));

// ---- run view: one device's screen, run details / controls, live log ---------- //
// Opened from a Screens tile. Follows whichever run holds the device (a
// relaunch moves it to the new run). Screen refreshes every 2 s; the log is
// the live tail (last ~1500 lines) with show / hide filters on what's shown —
// ↗ opens the run's log viewer, whose filters search the whole file.
const RV = { dev: null, runId: "", idx: -1, es: null, lines: [], timer: null, shotBusy: false, url: "", seq: 0 };
const RV_MAX = 1500;
const rvTerms = id => $(id).value.split("|").map(t => t.trim().toLowerCase()).filter(Boolean);
function rvVisible(line) {
  const l = line.toLowerCase(), show = rvTerms("rvShow"), hide = rvTerms("rvHide");
  return (!show.length || show.some(t => l.includes(t))) && !hide.some(t => l.includes(t));
}
function rvRenderLog() {
  const pre = $("rvLog");
  const near = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 60;
  const shown = RV.lines.filter(rvVisible);
  pre.textContent = shown.join("\n") + (shown.length ? "\n" : "");
  if (near) pre.scrollTop = pre.scrollHeight;
  const hidden = RV.lines.length - shown.length;
  $("rvLogState").textContent = !RV.runId ? "Not in a run — nothing is being logged."
    : `live tail · ${RV.lines.length} lines` + (hidden ? ` · ${hidden} hidden by the filters` : "");
}
for (const id of ["rvShow", "rvHide"]) $(id).oninput = () => {
  if (id === "rvHide") try { localStorage.setItem("ubs_log_hide", $(id).value); } catch(e) {}
  rvRenderLog();
};
function rvFollowLog(runId, idx) {
  if (RV.es) { RV.es.close(); RV.es = null; }
  RV.lines = []; RV.runId = runId; RV.idx = idx;
  $("rvLogDl").removeAttribute("href");
  if (!runId) { rvRenderLog(); return; }
  $("rvLogDl").href = `/api/launch-runs/${runId}/logs/${idx}/raw?kind=device&download=1`;
  let pending = [], q = false;
  RV.es = new EventSource(`/api/launch-runs/${runId}/logs/${idx}?kind=device`);
  RV.es.onmessage = m => {
    pending.push(m.data);
    if (!q) { q = true; requestAnimationFrame(() => {
      q = false; RV.lines.push(...pending); pending = [];
      if (RV.lines.length > RV_MAX) RV.lines = RV.lines.slice(-RV_MAX);
      rvRenderLog(); }); }
  };
  RV.es.addEventListener("done", () => { if (RV.es) RV.es.close(); RV.es = null;
    $("rvLogState").textContent += " · log ended"; });
  rvRenderLog();
}
async function rvShot() {
  const id = RV.dev; if (!id || RV.shotBusy) return;
  const d = devById(id);
  if (!d || (isVirt(d) ? !d.booted : isWinClient(d) ? !scrRunInfo(d.id) : !(d.platform === "android" && d.online))) {
    $("rvShotAge").textContent = !d ? "" : !isVirt(d) && d.platform === "ios" ? "live screen isn't available for physical iOS devices" : devState(d);
    return;
  }
  RV.shotBusy = true;
  try {
    const r = await fetch(`/api/devices/${encodeURIComponent(id)}/screenshot?t=${Date.now()}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const url = URL.createObjectURL(await r.blob());
    if (RV.dev !== id) { URL.revokeObjectURL(url); return; }
    const old = RV.url; $("rvImg").src = url; RV.url = url; if (old) URL.revokeObjectURL(old);
    $("rvShotAge").textContent = "live · " + new Date().toLocaleTimeString();
  } catch(e) { $("rvShotAge").textContent = "⚠ " + e.message; }
  finally { RV.shotBusy = false; }
}
async function rvRefresh() {
  const id = RV.dev; if (!id) return;
  const d = devById(id) || { id, name: id };
  const info = scrRunInfo(id);
  // A relaunch (or any newer run) took the device: follow it.
  if ((info ? info.runId : "") !== RV.runId || (info && info.idx !== RV.idx)) rvFollowLog(info ? info.runId : "", info ? info.idx : -1);
  let run = null, e = null;
  if (info) {
    run = (LN_RUNS.active || []).find(r => r.id === info.runId);
    e = run && run.entries.find(x => x.idx === info.idx);
  }
  $("rvTitle").textContent = `${d.name} · ${d.kind_label || d.kind || ""}`;
  $("rvState").textContent = `${devState(d)}${e ? " · " + (e.note || e.state) : ""}`;
  const kv = [];
  if (run && e) {
    const left = run.remaining_s != null ? `${Math.floor(run.remaining_s / 60)} min left` : "";
    kv.push(["Run", `${run.name}${left ? " · " + left : ""}`], ["Project", e.project_name],
            ["Build", [e.version_label, e.commit_short].filter(Boolean).join(" · ") || e.build_id || "installed build"],
            ["Launch", e.profile ? `${e.profile}${e.args ? " → " + e.args : ""}` : (e.args || "plain launch")],
            ["Started", run.started_iso]);
  } else kv.push(["Run", "not in a run"]);
  if (d.os_version) kv.push(["OS", d.os_version]);
  $("rvInfo").innerHTML = kv.map(([k, v]) => `<b>${esc(k)}</b><span>${esc(String(v || ""))}</span>`).join("");
  const btn = (label, cls, fn, title) => { const b = document.createElement("button"); b.className = cls; b.textContent = label;
    if (title) b.title = title; b.onclick = async () => { b.disabled = true; try { await fn(); } finally { b.disabled = false; } }; return b; };
  const msg = t => { $("rvMsg").style.color = t.startsWith("✕") ? "#fca5a5" : ""; $("rvMsg").textContent = t; };
  const ctl = $("rvCtl"); ctl.innerHTML = "";
  if (run && e) {
    ctl.append(
      btn("↻ Relaunch", "sec", async () => {
        const plan = { name: run.name.replace(/ · relaunch$/, "") + " · relaunch", timeout_minutes: run.settings.timeout_minutes,
          install: false, capture_logs: true, stop_apps: true, record_screens: !!run.settings.record_screens,
          entries: [{ device: e.device, project_id: e.project_id, build: e.build_id || "",
                      profile: e.profile || "", args: e.profile ? "" : (e.args || "") }] };
        try { await api("POST", "/api/launch-runs", { plan }); msg("✓ Relaunching (fresh start, same build and args)"); await lnLoadRuns(); }
        catch(err) { msg("✕ " + err.message); }
      }, "Start the app again on this device with the same build and launch settings"),
      btn("■ Stop this device", "sec", async () => {
        try { await api("POST", `/api/launch-runs/${run.id}/entries/${e.idx}/stop`); msg("✓ Stopped on this device"); await lnLoadRuns(); }
        catch(err) { msg("✕ " + err.message); }
      }, "Stop the app and its log here; the run's other devices keep going"),
      btn("+15 min", "sec", async () => {
        try { await api("POST", `/api/launch-runs/${run.id}/extend`, { minutes: 15 }); msg("✓ Run extended"); await lnLoadRuns(); }
        catch(err) { msg("✕ " + err.message); }
      }),
      btn("■ Stop run", "danger", async () => {
        if (!confirm(`Stop the whole run “${run.name}” on all its devices?`)) return;
        try { await api("POST", `/api/launch-runs/${run.id}/stop`); msg("✓ Run stopping"); await lnLoadRuns(); }
        catch(err) { msg("✕ " + err.message); }
      }));
  }
  if (isVirt(d) && d.booted) ctl.append(btn("⏻ Shut down", "sec", async () => {
    if (!confirm(`Shut down ${d.name}?` + (run ? " Its app in this run stops." : ""))) return;
    try { await api("POST", `/api/devices/${encodeURIComponent(id)}/virtual`, { action: "shutdown", force: true });
          msg("✓ Shut down"); await loadDevices(); await lnLoadRuns(); }
    catch(err) { msg("✕ " + err.message); }
  }));
  ctl.append(btn("Install / device…", "sec", async () => { rvClose(); openDevicePanel(id); },
                 "The device panel: install another build, boot, erase, delete"));
}
function openRunView(devId) {
  rvClose();
  RV.dev = devId; RV.runId = "__none__"; RV.idx = -1;
  $("rvMsg").textContent = ""; $("rvImg").removeAttribute("src"); $("rvShotAge").textContent = "";
  try { $("rvHide").value = localStorage.getItem("ubs_log_hide") || ""; } catch(e) {}
  $("rvShow").value = "";
  $("runView").style.display = "flex";
  rvRefresh(); rvShot();
  const my = ++RV.seq;
  RV.timer = setInterval(async () => {
    if (RV.seq !== my) return;
    rvShot();
    if (Date.now() % 4000 < 2000) { await lnLoadRuns(); if (RV.seq === my) rvRefresh(); }
  }, 2000);
}
function rvClose() {
  RV.seq++; clearInterval(RV.timer); RV.timer = null;
  if (RV.es) { RV.es.close(); RV.es = null; }
  if (RV.url) { URL.revokeObjectURL(RV.url); RV.url = ""; }
  RV.dev = null;
  $("runView").style.display = "none";
}
$("rvClose").onclick = rvClose;
$("runView").onclick = (ev) => { if (ev.target === $("runView")) rvClose(); };
$("rvLogFull").onclick = () => {
  const runId = RV.runId, idx = RV.idx; if (!runId || runId === "__none__") return;
  rvClose(); lnOpenRunLink(runId, idx).then(() => $("lnLogCard").scrollIntoView({ behavior: "smooth" }));
};
// #run=<id>[&dev=<n>] (the project card's "Last deploy log"): open the run on
// the Launch tab and that device's log (the first device with one if no n).
async function lnOpenRunLink(id, idx) {
  switchMain("launch");
  let r;
  try { r = await api("GET", `/api/launch-runs/${id}`); }
  catch(e) { alert("That run's logs are gone (old runs are pruned): " + e.message); return; }
  lnLinkedRun = r; lnShownRun = id; lnShownNode = "";
  await lnLoadRuns();
  const e = idx != null ? r.entries.find(x => x.idx === idx)
    : (r.entries.find(x => x.device_bytes) || r.entries[0]);
  if (e) lnOpenLog(r, e, e.device_bytes || e.state === "running" ? "device" : "deploy");
}
function lnRunCard(r, home) {
  home = home || "";
  const el = document.createElement("div"); el.className = "card";
  const live = r.state !== "done";
  const left = r.remaining_s;
  const base = runBase(r, home);
  const parts = runParts(r, home);
  const cross = (r.remote || []).length > 0 || !!home;
  const par = r.parent && r.parent.node_id
    ? ` <span class="meta">· started by ${esc(r.parent.node_id === myNode() ? "this machine" : (r.parent.name || peerName(r.parent.node_id)))}</span>` : "";
  el.innerHTML = `
    <div class="run-head">
      <div style="min-width:0"><b>${esc(r.name)}</b>${home ? machineBadge(home) : ""}${par}${r.build_id && !home
          ? ` <a href="#build=${encodeURIComponent(r.build_id)}" class="hint" title="Open the build that deployed this">build log</a>` : ""}
        <span class="st-badge ${live ? (r.state === "stopping" ? "stopping" : "running") : ""}">${live ? (r.state === "stopping" ? "stopping…" : "● live") : "finished"}</span>
        <div class="meta">started ${esc(r.started_iso)}${live && left != null
          ? ` · auto-stop in <b>${fmtDur(left)}</b>${home ? "" : ` (${fmtClock(r.deadline)})`}`
          : r.finished_iso ? ` · ended ${esc(r.finished_iso.slice(11))} · ${esc(r.stop_reason || "")}` : ""}</div></div>
      <span>
        ${live ? `<button class="sec" data-a="ext" title="Push the auto-stop back 15 minutes${cross ? " (on every machine)" : ""}">+15 min</button>
                  <button class="danger" data-a="stop">■ Stop</button>` : `<button class="sec" data-a="hide">✕</button>`}
        ${runAllEntries(r, home).some(e => (e.recordings || []).length || e.device_bytes)
          ? `<button class="sec" data-a="play" title="Play back every device's screen and log on one timeline${cross ? ", across machines" : ""}">▶ Playback</button>` : ""}
        <a href="${base}/zip"><button class="sec" title="Download every log of this run${parts.length > 1 ? " on this machine" : ""}">⤓ Logs</button></a>
      </span>
    </div>`;
  for (const pt of parts) {
    if ((r.remote || []).length) {
      const h = document.createElement("div"); h.className = "run-machine";
      const rem = pt.rem;
      const st = rem ? (rem.state === "skipped" ? "not started" : rem.state === "done" ? (rem.stop_reason || "finished") : rem.state) : "";
      h.innerHTML = `🖥 <b>${esc(pt.node ? pt.name : (((PEER.list || {}).self || {}).name || "This machine"))}</b>`
        + (st ? ` · ${esc(st)}` : "") + (rem && rem.note ? ` · ${esc(rem.note)}` : "")
        + (rem && rem.error ? ` · <span style="color:#fca5a5">${esc(rem.error)}</span>` : "")
        + (rem && rem.run_id ? ` · <a href="${pt.base}/zip">⤓ its logs</a>` : "");
      el.appendChild(h);
    }
    for (const e0 of pt.entries) {
      const e = { ...e0, _base: pt.base };
      const elive = live || (pt.rem && pt.rem.state !== "done");
      const settings = r.settings || {};
      const d = document.createElement("div"); d.className = "run-dev";
      const plat = PLAT_LABEL[e.platform] || "";
      const launch = e.profile || (e.args ? "custom" : "no args");
      d.innerHTML = `
        <span class="st-badge ${e.state}">${RUN_ICON[e.state] || ""} ${RUN_TEXT[e.state] || e.state}</span>
        <div class="grow">
          <div><b>${esc(e.device_name)}</b> <span class="badge">${esc(e.kind_label || e.kind)}</span></div>
          <div class="ln-badges">
            <span class="badge proj">${esc(e.project_name)}</span>${plat ? `<span class="badge plat">${plat}</span>` : ""}
            <span class="badge build" title="${esc(e.commit_short || "")}">${esc(e.version_label || (settings.install ? "—" : "installed build"))}</span>
            <span class="badge" title="${esc(e.args || "")}">▶ ${esc(launch)}</span>
            ${e.keep_awake_minutes ? `<span class="badge awake">☀ ${e.keep_awake_minutes} min</span>` : ""}
          </div>
          ${e.note ? `<div class="meta">${esc(e.note)}</div>` : ""}
        </div>
        <span style="display:flex; flex-direction:column; gap:4px; flex:0 0 auto">
          ${pt.base && (e.device_bytes || (elive && e.state === "running" && settings.capture_logs))
            ? `<button class="sec" data-log="device">📜 Log${e.device_bytes ? ` · ${fmtBytes(e.device_bytes)}` : ""}</button>` : ""}
          ${pt.base && e.deploy_bytes ? `<button class="sec" data-log="deploy">Deploy log</button>` : ""}
          ${pt.base && e.crash_bytes ? `<button class="sec" data-log="crash" style="color:#fca5a5">Crash</button>` : ""}
          ${pt.base ? (e.recordings || []).map(g => `<a href="${pt.base}/recordings/${e.idx}/${g.n}" target="_blank"
               title="${g.complete === false ? "The recorder didn't finish this file cleanly; it may not play. " : ""}Opens the video (⤓ in the player to save)"><button class="sec">${
               e.recording && g === e.recordings[e.recordings.length - 1] ? "● Rec" : "🎥 Video"}${
               e.recordings.length > 1 ? ` ${g.n}` : ""}${g.bytes ? ` · ${fmtBytes(g.bytes)}` : ""}${g.complete === false ? " ⚠" : ""}</button></a>`).join("") : ""}
          ${pt.base && e.record_bytes ? `<button class="sec" data-log="record" title="${esc(e.rec_skipped || "The screen recorder's output")}">${e.rec_skipped && !(e.recordings || []).length ? "🎥 not recorded" : "Rec log"}</button>` : ""}
        </span>`;
      d.querySelectorAll("[data-log]").forEach(b => b.onclick = () => lnOpenLog(r, e, b.dataset.log));
      el.appendChild(d);
    }
  }
  const ext = el.querySelector('[data-a="ext"]');
  if (ext) ext.onclick = async () => {
    try {
      const res = await api("POST", `${home ? `/api/peers/${encodeURIComponent(home)}/launch-runs/${encodeURIComponent(r.id)}` : `/api/launch-runs/${r.id}`}/extend`, { minutes: 15 });
      if ((res.remote_problems || []).length) alert("Extended here, but not everywhere:\n" + res.remote_problems.join("\n"));
      lnLoadRuns();
    } catch(e) { alert("Couldn't extend: " + e.message); } };
  const stop = el.querySelector('[data-a="stop"]');
  if (stop) stop.onclick = async () => {
    if (!confirm(`Stop “${r.name}” now${cross ? " on every machine" : ""}?` + ((r.settings || {}).stop_apps ? " The apps are stopped too." : ""))) return;
    stop.disabled = true;
    try { await api("POST", `${base}/stop`); lnShowRun(r.id, home); lnLoadRuns(); }
    catch(e) { alert("Stop failed: " + e.message); stop.disabled = false; }
  };
  const play = el.querySelector('[data-a="play"]');
  if (play) play.onclick = () => pbOpen(r.id, undefined, false, home);
  const hide = el.querySelector('[data-a="hide"]');
  if (hide) hide.onclick = () => { lnShownRun = ""; lnShownNode = ""; lnLoadRuns(); };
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
// Show / hide filters search the WHOLE log file on the server (not just the
// lines the live view keeps); a filtered view is a snapshot — Filter again to
// refresh, ✕ Live to go back to following the log.
const LNF = { r: null, e: null, kind: "" };
async function lnApplyFilter() {
  const { r, e, kind } = LNF; if (!r) return;
  const show = $("lnLogShow").value.trim(), hide = $("lnLogHide").value.trim();
  try { localStorage.setItem("ubs_log_hide", hide); } catch(err) {}
  if (!show && !hide) return lnOpenLog(r, e, kind);
  if (lnEs) { lnEs.close(); lnEs = null; }
  $("lnLogState").textContent = "searching the whole log…";
  try {
    const q = new URLSearchParams({ kind, show, hide });
    const txt = await (await fetch(`${e._base || `/api/launch-runs/${r.id}`}/logs/${e.idx}/raw?${q}`)).text();
    const nl = txt.indexOf("\n");
    $("lnLogState").textContent = (nl > 0 ? txt.slice(2, nl) : "no matches") + " — a snapshot; Filter again to refresh, ✕ Live to follow the log";
    $("lnLog").textContent = nl > 0 ? txt.slice(nl + 1) : "";
    $("lnLog").scrollTop = $("lnLog").scrollHeight;
    $("lnLogClear").style.display = "";
  } catch(err) { $("lnLogState").textContent = "filter failed: " + err.message; }
}
$("lnLogFilter").onclick = lnApplyFilter;
for (const id of ["lnLogShow", "lnLogHide"]) $(id).addEventListener("keydown", ev => { if (ev.key === "Enter") lnApplyFilter(); });
$("lnLogClear").onclick = () => { $("lnLogShow").value = ""; $("lnLogHide").value = "";
  if (LNF.r) lnOpenLog(LNF.r, LNF.e, LNF.kind); };
try { $("lnLogHide").value = localStorage.getItem("ubs_log_hide") || ""; } catch(err) {}

function lnOpenLog(r, e, kind) {
  if (lnEs) lnEs.close();
  lnLines = []; lnPending = [];
  Object.assign(LNF, { r, e, kind });
  $("lnLogClear").style.display = "none";
  const lb = e._base || `/api/launch-runs/${r.id}`;
  $("lnLogDl").href = `${lb}/logs/${e.idx}/raw?kind=${kind}&download=1`;
  const what = { device: "device log", deploy: "deploy log", crash: "crash buffer", record: "screen recorder log" }[kind];
  $("lnLogTitle").textContent = `${e.device_name} · ${what} · ${r.name}`;
  $("lnLogRaw").href = `${lb}/logs/${e.idx}/raw?kind=${kind}`;
  $("lnLog").textContent = "";
  $("lnLogState").textContent = "connecting…";
  $("lnLogCard").style.display = "block";
  $("lnLogCard").scrollIntoView({ behavior: "smooth" });
  lnEs = new EventSource(`${lb}/logs/${e.idx}?kind=${kind}`);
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
  if (location.hash === "#launch" || location.hash.startsWith("#run=") || location.hash.startsWith("#play=")) tab = "launch";
  if (location.hash === "#storage") tab = "storage";
  if (location.hash === "#settings") tab = "settings";
  if (location.hash.startsWith("#build=")) tab = "builds";
  switchMain(tab);
  if (location.hash.startsWith("#run=") || location.hash.startsWith("#play=")) openBuildFromHash();
  lnLoadRuns();
}
let lnPollN = 0;   // every 3 s on the Launch tab, every 15 s elsewhere (tab badge)
setInterval(() => { if (lnVisible() || ++lnPollN % 5 === 0) lnLoadRuns(); }, 3000);
setInterval(() => { if (lnVisible() && $("lnModal").style.display === "none") lnResolve(); }, 15000);

function esc(s){ return (s||"").replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
loadLaunchProfiles().then(loadGroups).then(loadProjects).then(async () => { await loadDevices(); lnInit(); loadProjectStatus(false); openBuildFromHash(); });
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
// ---- Other build machines (app/peers.py) --------------------------------- //
// Paired machines' projects and targets, under this machine's, in the same
// Project → Branch → Target shape. Their status comes through this server
// (/api/peers/<id>/overview); Build / Cancel, Edit, ⚙ Project and + Target go
// through it too (/api/peers/<id>/api/…), with the token it saved when the
// machines were paired. Logs, artifacts and Install open on its own page.
const PEER = { list: null, ov: {}, msg: {} };
const OS_LABEL = { macos: "Mac", windows: "Windows", linux: "Linux" };
const repoKey = u => String(u || "").trim().toLowerCase().replace(/\.git$/, "").replace(/\/+$/, "");
const peerUrl = (base, path) => esc(String(base || "").replace(/\/+$/, "") + (path || "/"));
const peersVisible = () => !document.hidden && ($("paneBuilds").style.display !== "none" || $("paneLaunch").style.display !== "none");

async function loadPeers(force) {
  try { PEER.list = await (await fetch("/api/peers")).json(); } catch(e) { return; }
  const me = PEER.list.self || {};
  $("nodeName").textContent = me.name ? "· " + me.name : "";
  // The base the unlock countdown builds on, too — otherwise its next poll
  // resets the tab to the plain title captured at page load.
  UNLOCK.baseTitle = me.name ? `Unity Build · ${me.name}` : "Unity Build";
  if (!UNLOCK.waits.length) setTitle(UNLOCK.baseTitle);
  if (force || peersVisible()) {
    await Promise.all((PEER.list.paired || []).map(async p => {
      try {
        const r = await fetch(`/api/peers/${encodeURIComponent(p.node_id)}/overview`);
        if (r.ok) PEER.ov[p.node_id] = await r.json();
      } catch(e) {}
    }));
  }
  renderPeers();
  renderGlances();
  fillDevHost();
  // Copied launch profiles may now show "changed there" (not while one is being typed in).
  if (!$("lpSection").contains(document.activeElement)) renderLaunchProfiles();
  setUnlockWaits(null);        // their unlock countdowns, next to this machine's
  if ($("paneSettings").style.display !== "none") renderMachines();
  renderCurFloat();
}

// A machine's section with an editor open in it (Edit, ⚙ Project, + Target)
// isn't rebuilt by the 5 s refresh, so what's typed stays put; it catches up
// once the editor is closed or saved.
const peerEditing = sec => [...sec.querySelectorAll(".editArea, #groupPanel, #branchPanel")]
  .some(x => x.style.display === "block");

// Paired machines' targets are shown by project, not by machine: each
// project's section (same repo) gets a collapsible block per machine with that
// machine's targets in it, under this machine's own. A project that only a
// paired machine has gets a section of its own after this machine's. The list
// under the projects is just the machines: online or not, what they're building.
function renderPeers() {
  const wrap = $("peerProjects"), projWrap = $("projects"), hold = $("peerHold");
  if (!wrap || !PEER.list) return;
  const g = CUR_GROUP ? groupById(CUR_GROUP) : null;
  const want = g ? repoKey(g.repo_url) : "";
  // A machine's block with an editor open in it (Edit, ⚙ Project, + Target)
  // isn't rebuilt by the 5 s refresh, so what's typed stays put.
  const frozen = new Map([...projWrap.querySelectorAll(".peer-proj"), ...hold.querySelectorAll(".peer-proj")]
    .filter(peerEditing).map(e => [e.dataset.section, e]));
  // The shared ⚙ Project / + Target panels go back to their parking spot
  // unless they're open in a kept block.
  for (const pn of [$("groupPanel"), $("branchPanel")])
    if ((pn.closest(".peer-proj, .remote-only") || wrap.contains(pn)) && ![...frozen.values()].some(sec => sec.contains(pn))) {
      pn.style.display = "none"; $("groupBar").after(pn);
    }
  projWrap.querySelectorAll(".peer-proj, :scope > .remote-only").forEach(e => e.remove());
  hold.innerHTML = "";
  wrap.innerHTML = "";
  const sections = new Map([...projWrap.querySelectorAll(":scope > .proj-section")].map(s => [s.dataset.rkey, s]));
  const onlyThere = new Map();   // rkey -> { sec, targets for its glance }
  const paired = PEER.list.paired || [];
  if (paired.length) wrap.insertAdjacentHTML("beforeend", `<h2>Paired machines</h2>`);
  for (const p of paired) {
    const ov = PEER.ov[p.node_id] || { online: p.online, error: p.error, projects: [], groups: [], queued: [] };
    let projs = ov.projects || [];
    // One project picked: only the other machine's targets of the same repo.
    if (CUR_GROUP) projs = want ? projs.filter(t => repoKey(t.repo_url) === want) : [];
    wrap.appendChild(peerMachineRow(p, ov, projs));
    const groups = (ov.groups || []).filter(pg => !CUR_GROUP || projs.some(t => t.group === pg.id));
    const known = new Set(groups.map(pg => pg.id));
    const parts = groups.map(pg => [pg, projs.filter(t => t.group === pg.id)]);
    const loose = projs.filter(t => !known.has(t.group));
    if (loose.length) parts.push([null, loose]);
    const canEdit = !!ov.online && !ov.error;
    for (const [pg, items] of parts) {
      const rkey = groupRkey(pg);
      let host = sections.get(rkey);
      if (!host) {
        if (CUR_GROUP && rkey !== want) continue;
        let o = onlyThere.get(rkey);
        if (!o) { o = { sec: remoteOnlySection(pg, rkey), ts: [] }; onlyThere.set(rkey, o); projWrap.appendChild(o.sec); }
        o.ts.push(...peerGlanceTargets(p, ov, items));
        host = o.sec;
      }
      const sid = `${p.node_id}:${pg ? pg.id : "_loose"}`;
      host.querySelector(".remote-list").appendChild(frozen.get(sid) || peerProjectSection(p, ov, pg, items, canEdit));
    }
  }
  for (const o of onlyThere.values()) renderGlanceTargets(o.sec.querySelector("[data-remote-glance]"), o.ts);
  if (!CUR_GROUP) for (const f of PEER.list.found || []) {
    const el = document.createElement("div"); el.className = "card meta";
    el.innerHTML = `🖥 Found <b>${esc(f.name)}</b>${f.os ? ` (${esc(OS_LABEL[f.os] || f.os)})` : ""} on the network.
      <a href="#settings" data-pair>Pair it</a> to see its builds here.`;
    el.querySelector("[data-pair]").onclick = ev => { ev.preventDefault(); history.replaceState(null, "", "#settings");
      switchMain("settings"); $("machinesCard").scrollIntoView({ block: "start" }); };
    wrap.appendChild(el);
  }
}

// Fetch a paired machine's full records (targets, projects, devices, launch
// profiles) for an editor, with the button saying so meanwhile.
async function withPeerCtx(node, btn, fn) {
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = btn.classList.contains("icon-btn") ? "…" : "Loading…";
  try { fn(await peerCtx(node)); }
  catch(e) { alert(`Couldn't load ${peerName(node)}'s settings: ${e.message}`); }
  finally { btn.disabled = false; btn.textContent = label; }
}
// ⚙ Project / + Target on a paired machine's project. Tapping the open one again closes it.
function openPeerGroupPanel(node, gid, kind, preset, btn) {
  const pn = $(kind === "settings" ? "groupPanel" : "branchPanel");
  if (!preset && pn.style.display === "block" && pn.dataset.gid === `${node}:${gid}`) { pn.style.display = "none"; return; }
  withPeerCtx(node, btn, ctx => {
    const g = ctxGroup(ctx, gid);
    if (!g) { alert(`That project is no longer on ${ctx.where}.`); loadPeers(true); return; }
    openGroupPanel(kind, g, preset, ctx);
  });
}

const peerStateHtml = ov => ov.online === false ? `<span class="dot-off">○ offline</span>`
  : ov.error ? `<span class="dot-warn">● ${esc(ov.error.includes("token") ? "pair again" : "problem")}</span>`
  : ov.online ? `<span class="dot-on">● online</span>` : `<span class="dot-off">○ checking…</span>`;

// One paired machine in the list under the projects: whether it's answering,
// how its targets are doing, and its running build (its targets are in the
// projects above).
function peerMachineRow(p, ov, projs) {
  const el = document.createElement("div"); el.className = "card peer-machine"; el.dataset.node = p.node_id;
  const os = OS_LABEL[ov.os || p.os] || ov.os || p.os || "";
  // X / Y: targets whose newest finished build succeeded, of those with a build.
  const built = projs.filter(t => t.status && t.status.last && t.status.last.state !== "running");
  const green = built.filter(t => t.status.last.state === "success").length;
  const health = built.length ? ` <span class="badge ${green === built.length ? "ok" : green ? "amber" : "bad"}"
    title="Targets whose last build succeeded, of the ${built.length} with a build">✓ ${green}/${built.length} succeeding</span>` : "";
  el.innerHTML = `
    <div class="sec-head">
      <span><b>🖥 ${esc(ov.name || p.name)}</b>
        <span class="hint">${os ? esc(os) + " · " : ""}${plural(projs.length, "target")}</span>${health}</span>
      <span class="hint">${peerStateHtml(ov)} · <a href="${peerUrl(ov.url || p.url, "/")}" target="_blank" rel="noopener"
        title="Logs, Install, devices and Settings on that machine's own page">Open its page ↗</a></span>
    </div>
    ${ov.online !== false ? peerBusyHtml(p, ov) : ""}
    ${ov.error ? `<div class="meta" style="color:#fbbf24">${esc(ov.error)}</div>` : ""}`;
  return el;
}

// A project only paired machines have (no section of this machine's for its
// repo): a section like this machine's, holding just their targets.
function remoteOnlySection(g, rkey) {
  const key = "ronly_" + rkey;
  const sec = document.createElement("div"); sec.className = "proj-section remote-only"; sec.dataset.rkey = rkey;
  sec.innerHTML = `
    <div class="sec-head">
      <button class="sec collapser" data-act="sec" aria-expanded="true">
        <span class="caret">▸</span> ${esc(g ? g.name : "Other targets")}
        <span class="hint" style="font-weight:400">only on paired machines</span></button>
    </div>
    <div class="meta sec-repo">${g ? esc(g.repo_url) : "Adopted folders without a remote"}</div>
    <div class="sec-glance" data-remote-glance></div>
    <div class="sec-body"><div class="remote-list"></div></div>`;
  const body = sec.querySelector(".sec-body"), tog = sec.querySelector('[data-act="sec"]');
  const setOpen = o => { body.style.display = o ? "" : "none"; tog.setAttribute("aria-expanded", o ? "true" : "false"); };
  tog.onclick = () => {
    const o = body.style.display === "none";
    try { localStorage.setItem("ubs_sec_" + key, o ? "1" : "0"); } catch(e) {}
    setOpen(o);
  };
  setOpen(secOpen(key));
  return sec;
}

// One paired machine's targets in a project, inside that project's section:
// a collapsible block headed by the machine, with ⚙ Project / + Target for its
// copy of the project, then its branches and their targets. g = null: its
// targets outside any project.
function peerProjectSection(p, ov, g, items, canEdit) {
  const node = p.node_id, key = `peer_${node}_${g ? g.id : "_loose"}`;
  const sec = document.createElement("div"); sec.className = "proj-section peer-proj";
  sec.dataset.section = `${node}:${g ? g.id : "_loose"}`;
  const branches = [...new Set(items.map(t => t.branch || "?"))]
    .sort((a, b) => (b === "main") - (a === "main") || a.localeCompare(b));
  const nb = branches.length;
  const dis = canEdit ? "" : `disabled title="${esc(ov.name || p.name)} isn't answering"`;
  sec.innerHTML = `
    <div class="sec-head">
      <button class="sec collapser" data-act="sec" aria-expanded="true">
        <span class="caret">▸</span> 🖥 ${esc(ov.name || p.name)}
        <span class="hint" style="font-weight:400">${plural(items.length, "target")}${nb ? ` · ${nb} branch${nb === 1 ? "" : "es"}` : ""}</span></button>
      ${ov.online === false || ov.error ? `<span class="hint">${peerStateHtml(ov)}</span>` : ""}
      ${g ? `<span class="sec-tools">
        ${items.some(t => !t.onboard_state) ? `<button class="sec" data-act="launch" ${dis || `title="Launch ${esc(g.name)} on ${esc(ov.name || p.name)}'s devices"`}>▶ Launch</button>` : ""}
        <button class="sec" data-act="gset" ${dis || `title="${esc(g.name)}'s shared settings, debug-only defines and devices on ${esc(ov.name || p.name)}"`}>⚙ Project</button>
        <button class="sec" data-act="addt" ${dis || `title="Another build of this repo on ${esc(ov.name || p.name)}"`}>+ Target</button>
      </span>` : ""}
    </div>
    <div class="sec-glance" data-peer-glance></div>
    <div data-slot></div>
    <div class="sec-body"></div>`;
  renderGlanceTargets(sec.querySelector("[data-peer-glance]"), peerGlanceTargets(p, ov, items));
  const body = sec.querySelector(".sec-body");
  for (const b of branches) {
    const ts = items.filter(t => (t.branch || "?") === b);
    const merges = [...new Set(ts.map(t => t.merge_from).filter(Boolean))];
    const br = document.createElement("div"); br.className = "branch";
    br.innerHTML = `<div class="branch-head">⎇ <span class="bname">${esc(b)}</span>
        ${merges.length ? `<span class="hint" title="Before building, merges these branches into ${esc(b)}">⤵ merges ${merges.map(esc).join(", ")}</span>` : ""}
        <span class="hint">${plural(ts.length, "target")}</span>
        ${g ? `<button class="sec" data-addb ${dis || `title="Another configuration of ${esc(b)} on ${esc(ov.name || p.name)}"`}>+ Target on ${esc(b)}</button>` : ""}</div>`;
    for (const t of ts) br.appendChild(peerCard(p, ov, t, canEdit && !!g));
    const add = br.querySelector("[data-addb]");
    if (add) add.onclick = () => openPeerGroupPanel(node, g.id, "target", { branch: b }, add);
    body.appendChild(br);
  }
  if (!items.length) body.innerHTML = `<div class="meta" style="margin:6px 0 10px">No targets yet — + Target adds one.</div>`;
  const tog = sec.querySelector('[data-act="sec"]');
  const setOpen = o => { body.style.display = o ? "" : "none"; tog.setAttribute("aria-expanded", o ? "true" : "false"); };
  tog.onclick = () => {
    const o = body.style.display === "none";
    try { localStorage.setItem("ubs_sec_" + key, o ? "1" : "0"); } catch(e) {}
    setOpen(o);
  };
  setOpen(secOpen(key));
  if (g) {
    const gs = sec.querySelector('[data-act="gset"]'), at = sec.querySelector('[data-act="addt"]');
    gs.onclick = () => openPeerGroupPanel(node, g.id, "settings", undefined, gs);
    at.onclick = () => openPeerGroupPanel(node, g.id, "target", undefined, at);
    const lb = sec.querySelector('[data-act="launch"]');
    if (lb) lb.onclick = () => qlOpen({ node, group: g.id });
  }
  return sec;
}

// The machine's running build (and queue) under its header, so it shows
// with the section collapsed.
function peerBusyHtml(p, ov) {
  const cur = ov.current, q = (ov.queued || []).length, base = ov.url || p.url;
  if (!cur && !q) return "";
  if (!cur) return `<div class="tprog"><div class="tp-head"><span class="queued">…</span> ${plural(q, "build")} queued</div></div>`;
  return `<div class="tprog peer-busy">
    <div class="tp-head"><span class="running">●</span> <b>${cur.source === "install" ? "Installing" : "Building"} ${esc(cur.project_name || "")}</b>
      ${cur.version_label ? `<span class="hint">${esc(cur.version_label)}</span>` : ""}
      <a href="${peerUrl(base, "/#build=" + encodeURIComponent(cur.id))}" target="_blank" rel="noopener"
        title="Follow the live log on that machine">live log ↗</a>
      ${q ? `<span class="queued">· ${q} queued</span>` : ""}</div>
    ${cur.state === "running" ? rowProgHtml(cur) : ""}</div>`;
}

function peerBuildLine(base, b, label) {
  if (!b) return "";
  const icon = `<span class="${esc(b.state)}">${ICON[b.state] || "•"}</span>`;
  const bits = [ago(b.finished_at || b.created_at)];
  if (b.version_label) bits.push(esc(b.version_label));
  if (b.commit_short) bits.push(`<span class="sha">${esc(b.commit_short)}</span>`);
  return `<div>${label} ${icon} <a href="${peerUrl(base, "/#build=" + encodeURIComponent(b.id))}" target="_blank" rel="noopener"
    title="Open the log on that machine">${esc(b.state)} ↗</a> <span class="hint">· ${bits.join(" · ")}</span>${
    dlLinks(b, u => String(base || "").replace(/\/+$/, "") + u)}</div>`;
}

function peerCard(p, ov, t, inGroup) {
  const s = t.status || {};
  const base = ov.url || p.url;
  const queued = (ov.queued || []).filter(b => b.project_id === t.id);
  const run = s.running;
  const el = document.createElement("div"); el.className = "card peer-card"; el.dataset.card = `${p.node_id}:${t.id}`;
  const lines = [];
  // The machine's /status has the running build with its average: a live bar.
  const live = run && ov.current && ov.current.id === run.id ? ov.current : null;
  if (run) lines.push(`<div><span class="running">●</span> <b>${run.source === "install" ? "installing" : "building"}</b>${
    run.version_label ? " · " + esc(run.version_label) : ""}${live ? "" : " · " + fmtDur(run.elapsed || 0)} · <a href="${peerUrl(base, "/#build=" + encodeURIComponent(run.id))}"
    target="_blank" rel="noopener">live log ↗</a></div>${rowProgHtml(live || run)}`);
  if (queued.length) lines.push(`<div><span class="queued">…</span> ${plural(queued.length, "build")} queued</div>`);
  if (!run) lines.push(peerBuildLine(base, s.last, "Last:") || `<div class="hint">No builds yet</div>`);
  if (s.last_success && (!s.last || s.last_success.id !== s.last.id)) lines.push(peerBuildLine(base, s.last_success, "Last success:"));
  const rc = s.recent;
  if (rc && rc.total) lines.push(`<div class="hint" title="Of this target's last ${rc.total} finished builds on that machine">✓ ${rc.success}/${rc.total} recent builds succeeded</div>`);
  const why = !ov.online ? "That machine isn't answering" : t.onboard_state ? "Still being set up on that machine"
    : t.host_block || "";
  const msg = PEER.msg[p.node_id + "/" + t.id];
  el.innerHTML = `
    <div class="proj-head">
      <span class="proj-name">${esc(t.name)}</span>
      <span class="pc-btns">
        ${run || queued.length ? `<button class="danger" data-act="cancel" title="Cancel ${run ? "the running build" : "the queued build"} on that machine">Cancel</button>` : ""}
        <button class="sec icon-btn" data-act="edit" aria-label="Edit" ${!ov.online || ov.error ? `disabled title="That machine isn't answering"` : t.onboard_state ? `disabled title="Still being set up on that machine"`
          : `title="Edit this target's settings on ${esc(ov.name || p.name)}, saved there"`}>⚙</button>
        ${inGroup ? `<button class="sec icon-btn" data-act="dup" aria-label="Duplicate" ${t.onboard_state ? "disabled" : ""} title="Duplicate: a new target on ${esc(ov.name || p.name)} starting as a copy of this one">⧉</button>` : ""}
        <button class="sec" data-act="launch" ${!ov.online || ov.error ? `disabled title="That machine isn't answering"` : t.onboard_state ? `disabled title="Still being set up on that machine"`
          : `title="Launch it on ${esc(ov.name || p.name)}'s devices (an ad-hoc launch run)"`} aria-label="Launch">▶<span class="ql-lbl"> Launch</span></button>
        <button data-act="build" ${why ? `disabled title="${esc(why)}"` : `title="Build it on ${esc(ov.name || p.name)}, as its own Build button does"`}>Build</button>
      </span>
    </div>
    <div class="sum-badges"><span class="badge">${PLATFORM_LABEL[t.platform || "ios"] || esc(t.platform)}</span>
      <span class="badge">⎇ ${esc(t.branch || "")}</span>${t.channel === "release" ? ` <span class="badge ok">RELEASE</span>`
      : t.channel === "dev" ? ` <span class="badge amber">DEV</span>` : ""}</div>
    <div class="pc-lines">${lines.join("")}</div>
    ${msg ? `<div class="meta" style="color:${msg.ok ? "#86efac" : "#fca5a5"}">${esc(msg.text)}</div>` : ""}
    <div class="editArea" style="display:none"></div>`;
  const act = async (what, fn) => {
    const btns = el.querySelectorAll("button"); btns.forEach(b => b.disabled = true);
    const k = p.node_id + "/" + t.id;
    try { PEER.msg[k] = { ok: true, text: await fn() }; }
    catch(e) { PEER.msg[k] = { ok: false, text: `${what} failed: ${e.message}` }; }
    setTimeout(() => { delete PEER.msg[k]; renderPeers(); }, 8000);
    await loadPeers(true);
  };
  el.querySelector('[data-act="build"]').onclick = () => act("Build", async () => {
    const b = await api("POST", `/api/peers/${encodeURIComponent(p.node_id)}/build/${encodeURIComponent(t.id)}`, {});
    return b.state === "queued" && ov.current ? "Queued behind the build running there." : "Build started.";
  });
  el.querySelector('[data-act="launch"]').onclick = () => qlOpen({ node: p.node_id, group: t.group, target: t.id });
  const ed = el.querySelector('[data-act="edit"]'), area = el.querySelector(".editArea");
  ed.onclick = () => {
    if (area.style.display === "block") { area.style.display = "none"; renderPeers(); return; }
    withPeerCtx(p.node_id, ed, ctx => {
      const full = ctx.projects.find(x => x.id === t.id);
      if (!full) { alert(`${t.name} is no longer on ${ctx.where}.`); loadPeers(true); return; }
      toggleEdit(el, full, ctx);
    });
  };
  const dup = el.querySelector('[data-act="dup"]');
  if (dup) dup.onclick = () => openPeerGroupPanel(p.node_id, t.group, "target", { base: t.id, branch: t.branch }, dup);
  const c = el.querySelector('[data-act="cancel"]');
  if (c) c.onclick = () => {
    const id = run ? run.id : queued[queued.length - 1].id;
    if (!confirm(`Cancel the ${run ? "running" : "queued"} ${t.name} build on ${ov.name || p.name}?`)) return;
    act("Cancel", async () => { await api("POST", `/api/peers/${encodeURIComponent(p.node_id)}/cancel/${encodeURIComponent(id)}`); return "Cancelling."; });
  };
  return el;
}

// Settings → Other build machines
function renderMachines() {
  const L = PEER.list; if (!L) return;
  const card = $("machinesCard");
  if (card.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;   // don't wipe typing
  const me = L.self || {};
  const disc = L.discovery === "on" ? "looking for other machines on the network"
    : L.discovery === "off" ? "network discovery is off (Settings below); add machines by address"
    : "can't look on the network (" + esc(String(L.discovery).replace(/^unavailable: /, "")) + "); add machines by address";
  $("mcSelf").innerHTML = `This machine: <b>${esc(me.name || "?")}</b> (${esc(OS_LABEL[me.os] || me.os || "")}, port ${esc(String(me.port || ""))}) · ${disc}`;
  $("mcPaired").innerHTML = (L.paired || []).map(p => `
    <div class="mc-row" data-id="${esc(p.node_id)}">
      <span class="${p.online === false ? "dot-off" : p.error ? "dot-warn" : "dot-on"}">●</span>
      <span class="mc-grow"><span class="mc-name">${esc(p.name)}</span>
        <span class="hint">${esc(OS_LABEL[p.os] || p.os || "")} · ${esc(p.url)}${p.online === false ? " · not answering" : ""}</span>
        ${p.error ? `<div class="meta" style="color:#fbbf24">${esc(p.error)}</div>` : ""}</span>
      <a href="${peerUrl(p.url, "/")}" target="_blank" rel="noopener">Open ↗</a>
      <button class="sec" data-act="forget">Forget</button>
    </div>`).join("") || `<div class="meta">No paired machines yet.</div>`;
  $("mcFound").innerHTML = (L.found || []).map(f => `
    <div class="mc-row" data-id="${esc(f.node_id)}">
      <span class="dot-off">○</span>
      <span class="mc-grow"><span class="mc-name">${esc(f.name)}</span>
        <span class="hint">${esc(OS_LABEL[f.os] || f.os || "")} · ${esc(f.url)} · found on the network</span></span>
      <input type="password" data-tok placeholder="its access token (blank = same as this one)" autocomplete="off" style="flex:1; min-width:180px">
      <button data-act="pair">Pair</button>
    </div>`).join("");
  for (const row of $("mcPaired").querySelectorAll(".mc-row")) {
    row.querySelector('[data-act="forget"]').onclick = async () => {
      const p = L.paired.find(x => x.node_id === row.dataset.id);
      if (!confirm(`Forget ${p.name}? Its builds stop showing here, and it forgets this machine too.`)) return;
      try { await api("DELETE", `/api/peers/${encodeURIComponent(p.node_id)}`); delete PEER.ov[p.node_id]; mcSay(true, `Forgot ${p.name}.`); }
      catch(e) { mcSay(false, "Forget failed: " + e.message); }
      loadPeers(true);
    };
  }
  for (const row of $("mcFound").querySelectorAll(".mc-row")) {
    const go = () => mcPair({ node_id: row.dataset.id, token: row.querySelector("[data-tok]").value }, row.querySelector("button"));
    row.querySelector('[data-act="pair"]').onclick = go;
    row.querySelector("[data-tok]").addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  }
}
function mcSay(ok, text) { $("mcMsg").style.color = ok ? "#86efac" : "#fca5a5"; $("mcMsg").textContent = (ok ? "✓ " : "✕ ") + text; }
async function mcPair(body, btn) {
  if (btn) btn.disabled = true;
  $("mcMsg").style.color = ""; $("mcMsg").textContent = "Pairing…";
  try {
    const r = await api("POST", "/api/peers/pair", body);
    mcSay(true, `Paired with ${r.name}${r.paired_back ? "; it paired back with this machine too" : ""}. Its targets are on the Builds tab.`);
    $("mcAddr").value = $("mcAddrTok").value = "";
    if (document.activeElement) document.activeElement.blur();
  } catch(e) { mcSay(false, e.message); }
  finally { if (btn) btn.disabled = false; }
  loadPeers(true);
}
$("mcAddBtn").onclick = () => mcPair({ address: $("mcAddr").value.trim(), token: $("mcAddrTok").value }, $("mcAddBtn"));
$("mcAddrTok").addEventListener("keydown", e => { if (e.key === "Enter") $("mcAddBtn").click(); });
$("mtSettings").addEventListener("click", () => loadPeers());
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadPeers(); });
loadPeers(true);
// Off the Builds / Launch tabs, still look every 15 s: the floating bar shows
// the other machines' running builds on every tab.
let PEER_TICK = 0;
setInterval(() => { PEER_TICK++; loadPeers(!document.hidden && PEER_TICK % 3 === 0); }, 5000);

refreshHost();
setInterval(refreshHost, 3000);
refreshStatus();
setInterval(refreshStatus, 4000);  // keep the page live without a reload
setInterval(() => { if ($("picker").style.display === "none" && $("devPanel").style.display === "none"
                         && $("lnModal").style.display === "none" && $("qlModal").style.display === "none") loadDevices(); }, 15000);
setInterval(() => { if ($("runView").style.display !== "none") loadDevices(); }, 8000);

// ---- Playback: a run's screen recordings + device logs on one timeline ----- //
// One master clock (PB.t, wall-clock seconds) drives every device's video:
// each tile shows the recording segment covering PB.t, seeked to
// PB.t - segment.started_at. Log markers (errors, exceptions, crashes, with
// repeats collapsed server-side) sit on one lane per device; the log panel
// shows the selected device's log around PB.t via the log's offset<->time clock.
const PB = { run: null, tl: null, t: 0, playing: false, rate: 1, last: 0, raf: 0, sel: 0,
             chunk: null, chunkBusy: false, logAt: -1, logKey: "", mkSel: null };
const PB_SEV = { crash: 4, exception: 3, error: 2, warning: 1 };
const pbTerms = () => $("pbHide").value.split("|").map(s => s.trim().toLowerCase()).filter(Boolean);
function pbHidden(lines) {
  const terms = pbTerms(); if (!terms.length) return false;
  const txt = lines.join("\n").toLowerCase();
  return terms.some(t => txt.includes(t));
}
function pbMarkers(ent) {
  return (ent.markers || []).filter(m => ($("pbWarn").checked || m.kind !== "warning") && !pbHidden(m.lines || [m.head]));
}
function pbFmtT(t) {
  const d = new Date(t * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) + "." + Math.floor((t % 1) * 10);
}
function pbFmtRel(s) {
  const neg = s < 0; s = Math.abs(s);
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = Math.floor(s % 60);
  return (neg ? "−" : "") + (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(sec).padStart(2, "0")}`;
}
// Log byte offset <-> time (mirrors app/logtimeline.py Clock).
function pbTimeOf(ent, off) {
  const p = ent.clock || []; if (!p.length) return null;
  let lo = 0, hi = p.length;                       // first point with size > off
  while (lo < hi) { const mid = (lo + hi) >> 1; if (p[mid][1] > off) hi = mid; else lo = mid + 1; }
  if (ent.mode === "sampled") {
    if (lo >= p.length) return p[p.length - 1][0];
    const prev = lo ? p[lo - 1][0] : p[lo][0] - 0.5;
    return Math.max(prev, p[lo][0] - 0.25);
  }
  if (lo === 0) return p[0][0];
  if (lo >= p.length) return p[p.length - 1][0];
  const [t0, s0] = p[lo - 1], [t1, s1] = p[lo];
  return s1 === s0 ? t0 : t0 + (t1 - t0) * (off - s0) / (s1 - s0);
}
function pbOffsetAt(ent, t) {
  const p = ent.clock || []; if (!p.length) return 0;
  let lo = 0, hi = p.length;                       // first point with time > t
  while (lo < hi) { const mid = (lo + hi) >> 1; if (p[mid][0] > t) hi = mid; else lo = mid + 1; }
  if (ent.mode === "sampled") return lo ? p[lo - 1][1] : 0;
  if (lo === 0) return 0;
  if (lo >= p.length) return p[p.length - 1][1];
  const [t0, s0] = p[lo - 1], [t1, s1] = p[lo];
  return Math.round(t1 === t0 ? s1 : s0 + (s1 - s0) * (t - t0) / (t1 - t0));
}

// Where a timeline entry's logs and videos are. A timeline can merge several
// machines' parts of a run (node / run_id / src_idx per entry); the ones not
// on this machine are read through this server's peer proxy.
function pbOwner(e) {
  const n = e.node || PB.home || "";
  return n && n !== myNode() ? n : "";
}
function pbEntryBase(e) {
  const n = pbOwner(e), rid = encodeURIComponent(e.run_id || PB.tl.id);
  return n ? `/api/peers/${encodeURIComponent(n)}/launch-runs/${rid}` : `/api/launch-runs/${rid}`;
}
const pbSrcIdx = e => e.src_idx != null ? e.src_idx : e.idx;
const pbTimelineUrl = (runId, home) => home && home !== myNode()
  ? `/api/peers/${encodeURIComponent(home)}/launch-runs/${encodeURIComponent(runId)}/timeline`
  : `/api/launch-runs/${encodeURIComponent(runId)}/timeline`;
// "· pc" after a device's name when the timeline spans machines.
function pbMachine(e) {
  if (!PB.multi) return "";
  return e.node_name || (pbOwner(e) ? peerName(pbOwner(e)) : (((PEER.list || {}).self || {}).name || ""));
}

async function pbOpen(runId, at, quiet, home) {
  if (home !== undefined) PB.home = home || "";
  else if (!PB.tl || PB.tl.id !== runId) PB.home = "";
  // Show something right away: a big log takes a moment to index the first time.
  const fresh = !PB.tl || PB.tl.id !== runId;
  if (quiet && !fresh) return pbRefreshQuiet();
  $("pbView").style.display = "flex";
  if (fresh) { $("pbTitle").textContent = "Playback"; $("pbSub").textContent = ""; $("pbTiles").innerHTML = "";
               $("pbLabels").innerHTML = ""; $("pbLanes").innerHTML = ""; $("pbLog").textContent = ""; }
  $("pbLoadMsg").textContent = fresh ? "Loading the run…" : "Refreshing…";
  const slow = setTimeout(() => { $("pbLoadMsg").textContent += " (indexing a big log — only the first time)"; }, 2500);
  $("pbLoad").style.display = "flex"; $("pbReload").disabled = true;
  let tl;
  try { tl = await api("GET", pbTimelineUrl(runId, PB.home)); }
  catch(e) { $("pbLoad").style.display = "none"; $("pbReload").disabled = false; clearTimeout(slow);
             if (fresh) pbClose(); alert("Couldn't load the run: " + e.message); return; }
  finally { clearTimeout(slow); }
  $("pbLoad").style.display = "none"; $("pbReload").disabled = false;
  const first = PB.tl == null || PB.tl.id !== runId;
  PB.tl = tl; PB.chunk = null; PB.logKey = "";
  PB.multi = new Set(tl.entries.map(e => e.node || "")).size > 1 || tl.entries.some(e => pbOwner(e));
  PB.skew = (tl.now || tl.t1) - Date.now() / 1000;
  if (first) PB.live = !!tl.live && !at;
  if (first) {
    const starts = tl.entries.flatMap(e => [...e.recordings.map(g => g.started_at), e.launched_at].filter(Boolean));
    PB.t = at || (starts.length ? Math.min(...starts) : tl.t0);
    PB.sel = (tl.entries.find(e => e.log_bytes) || tl.entries[0] || { idx: 0 }).idx;
    PB.mkSel = null; $("pbMk").style.display = "none";
  }
  PB.t = Math.min(Math.max(PB.t, tl.t0), tl.t1);
  $("pbTitle").textContent = tl.name || "Run";
  $("pbSub").textContent = `${new Date(tl.t0 * 1000).toLocaleString()} · ${pbFmtRel(tl.t1 - tl.t0)}`
    + (tl.live ? " · ● live — ● Live follows it now; scrub back to watch finished recordings" : tl.stop_reason ? ` · ${tl.stop_reason}` : "")
    + pbClockNote(tl);
  $("pbView").style.display = "flex";
  pbBuildTiles(); pbBuildTrack(); pbBuildLogTabs(); pbLiveButton();
  if (!location.hash.startsWith("#play=")) history.replaceState(null, "", `#play=${runId}${PB.home ? "@" + PB.home : ""}`);
  clearInterval(PB.liveTimer);
  if (tl.live) PB.liveTimer = setInterval(pbRefreshQuiet, 5000);
  PB.last = performance.now();
  cancelAnimationFrame(PB.raf); PB.raf = requestAnimationFrame(pbFrame);
}
// A live run keeps growing: re-read its timeline every few seconds (lanes,
// markers, new / finished recordings) without the loading overlay.
async function pbRefreshQuiet() {
  if (!PB.tl || PB.refreshing) return;
  PB.refreshing = true;
  try {
    const tl = await (await fetch(pbTimelineUrl(PB.tl.id, PB.home), { headers: hdr() })).json();
    if (!PB.tl || tl.id !== PB.tl.id) return;
    const sel = PB.mkSel;
    PB.tl = tl; PB.skew = (tl.now || tl.t1) - Date.now() / 1000;
    const e = tl.entries.find(x => x.idx === PB.sel);
    if (PB.chunk && e && e.log_bytes > PB.chunk.end) PB.chunk = null;   // new log lines
    PB.logKey = "";
    pbBuildTrack(); pbLiveButton();
    if (sel) { const el = $("pbLanes").querySelector(`.pb-row[data-idx="${sel.idx}"] .pb-m[data-i="${sel.i}"]`); if (el) el.classList.add("sel"); }
    if (!tl.live) { clearInterval(PB.liveTimer); PB.live = false; pbLiveButton();
                    $("pbSub").textContent = $("pbSub").textContent.replace(/ · ● live.*$/, "") + " · run ended"; }
  } catch(err) {} finally { PB.refreshing = false; }
}
function pbLiveButton() {
  const b = $("pbLive"); if (!PB.tl) return;
  b.style.display = PB.tl.live ? "" : "none";
  b.classList.toggle("on", !!PB.live);
  b.textContent = PB.live ? "● Live" : "● Go live";
}
function pbSetLive(on) {
  PB.live = !!on && !!(PB.tl && PB.tl.live);
  if (PB.live) pbSetPlaying(false);
  PB.logKey = ""; pbLiveButton();
}
$("pbLive").onclick = () => pbSetLive(!PB.live);
function pbClose() {
  clearInterval(PB.liveTimer); PB.live = false;
  $("pbView").style.display = "none";
  pbSetPlaying(false); cancelAnimationFrame(PB.raf);
  $("pbTiles").querySelectorAll("video").forEach(v => { v.pause(); v.removeAttribute("src"); v.load(); });
  PB.tl = null;
  if (location.hash.startsWith("#play=")) history.replaceState(null, "", "#launch");
}
$("pbClose").onclick = pbClose;
$("pbReload").onclick = () => PB.tl && pbOpen(PB.tl.id, undefined, false, PB.home);

// How the other machines' clocks were lined up with this one's, and any
// machine whose part couldn't be loaded.
function pbClockNote(tl) {
  // machines[0] is the machine that started the run; the others' offsets are from its clock.
  const parts = (tl.machines || []).slice(1).map(m => m.offset == null ? `${m.name}: clock measured now`
    : `${m.name} clock ${m.offset >= 0 ? "+" : "−"}${Math.abs(m.offset).toFixed(2)} s${m.rtt != null ? ` (±${(m.rtt / 2).toFixed(2)})` : ""}`);
  return (parts.length ? ` · lined up: ${parts.join(", ")}` : "")
    + ((tl.remote_problems || []).length ? ` · ⚠ not loaded: ${tl.remote_problems.join("; ")}` : "");
}
$("pbView").addEventListener("click", ev => { if (ev.target.id === "pbView") pbClose(); });

function pbBuildTiles() {
  const box = $("pbTiles"); box.innerHTML = "";
  for (const e of PB.tl.entries) {
    const d = document.createElement("div"); d.className = "pb-tile"; d.dataset.idx = e.idx;
    const mach = pbMachine(e);
    d.innerHTML = `<div class="pb-tile-h"><b>${esc(e.device_name)}</b><span class="meta">${esc(e.kind_label)}${mach ? ` · 🖥 ${esc(mach)}` : ""}</span></div>
      <div class="pb-vid"><video muted playsinline preload="auto"></video><img alt=""><span class="pb-age"></span>
        <div class="pb-ov"></div><span class="spin big pb-spin"></span><div class="pb-hot"></div></div>`;
    d.onclick = () => pbSelect(e.idx);
    // Until a frame arrives, guess: Windows clients are windows (landscape), devices portrait.
    pbSetAspect(d, e.kind === "win-local" ? 16 : 9, e.kind === "win-local" ? 9 : 16);
    const v = d.querySelector("video"), img = d.querySelector("img");
    // "resize" fires when the frame size changes mid-recording (the phone rotated).
    const fromVid = () => pbSetAspect(d, v.videoWidth, v.videoHeight);
    v.addEventListener("loadedmetadata", fromVid); v.addEventListener("resize", fromVid);
    img.addEventListener("load", () => pbSetAspect(d, img.naturalWidth, img.naturalHeight));
    box.appendChild(d);
  }
}
// Size a tile to its video's shape (width:height); ignores a zero size (no frame yet).
function pbSetAspect(el, w, h) {
  if (!(w > 0 && h > 0)) return;
  const r = w / h;
  if (el.dataset.ar && Math.abs(+el.dataset.ar - r) < 0.01) return;
  el.dataset.ar = r;
  el.style.setProperty("--ar", `${w} / ${h}`);
  el.style.setProperty("--ar-n", r.toFixed(4));
}
function pbSelect(idx) {
  PB.sel = idx; PB.logKey = ""; PB.chunk = null;
  pbBuildLogTabs();
  $("pbLabels").querySelectorAll("div").forEach(el => el.classList.toggle("sel", +el.dataset.idx === idx));
}
function pbBuildTrack() {
  const tl = PB.tl, span = Math.max(1, tl.t1 - tl.t0);
  const pct = t => `${Math.max(0, Math.min(100, (t - tl.t0) / span * 100))}%`;
  const labels = $("pbLabels"), lanes = $("pbLanes");
  labels.innerHTML = `<div style="height:16px"></div>`; lanes.innerHTML = "";
  const axis = document.createElement("div"); axis.className = "pb-row pb-axis";
  const maxTicks = Math.max(3, Math.min(10, Math.floor((lanes.clientWidth || 600) / 55)));
  const step = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].find(s => span / s <= maxTicks) || 7200;
  for (let s = 0; s <= span; s += step) axis.innerHTML += `<span style="left:${pct(tl.t0 + s)}">${pbFmtRel(s)}</span>`;
  lanes.appendChild(axis);
  for (const e of tl.entries) {
    const lab = document.createElement("div"); lab.dataset.idx = e.idx;
    const mach = pbMachine(e);
    lab.textContent = e.device_name + (mach ? ` · ${mach}` : "");
    lab.title = `${e.device_name}${mach ? ` (on ${mach})` : ""} — ${e.note || e.state}`;
    lab.className = e.idx === PB.sel ? "sel" : ""; lab.onclick = () => pbSelect(e.idx);
    labels.appendChild(lab);
    const row = document.createElement("div"); row.className = "pb-row";
    let html = "";
    if (e.launched_at) html += `<div class="pb-alive" style="left:${pct(e.launched_at)}; width:calc(${pct(e.ended_at || tl.t1)} - ${pct(e.launched_at)})"></div>`;
    for (const g of e.recordings) if (g.started_at && g.ended_at)
      html += `<div class="pb-seg${g.complete === false ? " bad" : ""}" title="video ${g.n}${g.complete === false ? " (may not play)" : ""}"
                 style="left:${pct(g.started_at)}; width:calc(${pct(g.ended_at)} - ${pct(g.started_at)})"></div>`;
    pbMarkers(e).forEach((m, i) => {
      const w = m.t_end > m.t ? `width:calc(${pct(m.t_end)} - ${pct(m.t)});` : "";
      html += `<div class="pb-m ${m.kind}" data-i="${(e.markers || []).indexOf(m)}" style="left:${pct(m.t)}; ${w}"
                 title="${esc(m.kind)}${m.count > 1 ? ` ×${m.count}` : ""} · ${esc(m.head)}"></div>`;
    });
    if (e.ended_at && e.state !== "stopped") html += `<div class="pb-m end" style="left:${pct(e.ended_at)}" title="${esc(e.note || e.state)}"></div>`;
    row.innerHTML = html; row.dataset.idx = e.idx;
    lanes.appendChild(row);
  }
  const head = document.createElement("div"); head.className = "pb-head"; head.id = "pbHead";
  lanes.appendChild(head);
}
function pbBuildLogTabs() {
  const box = $("pbLogTabs"); box.innerHTML = "";
  for (const e of PB.tl.entries) {
    const b = document.createElement("button");
    const mach = pbMachine(e);
    b.className = "pb-tab" + (e.idx === PB.sel ? " sel" : ""); b.textContent = e.device_name + (mach ? ` · ${mach}` : "");
    b.title = e.log_bytes ? `${fmtBytes(e.log_bytes)} · ${({ sampled: "synced", logcat: "logcat timestamps (device clock)", approx: "approximate times (run from before log sync)" })[e.mode] || "no log"}` : "no log";
    b.onclick = () => pbSelect(e.idx);
    box.appendChild(b);
  }
}

// Scrubbing: tap / drag anywhere on the lanes; a marker tap also opens it.
(() => {
  const lanes = $("pbLanes"); let drag = false;
  const tAt = ev => { const r = lanes.getBoundingClientRect();
    return PB.tl.t0 + Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) * (PB.tl.t1 - PB.tl.t0); };
  lanes.addEventListener("pointerdown", ev => {
    if (!PB.tl) return;
    const mk = ev.target.closest(".pb-m[data-i]");
    if (mk) { pbShowMarker(+mk.closest(".pb-row").dataset.idx, +mk.dataset.i, true); return; }
    drag = true; lanes.setPointerCapture(ev.pointerId); pbSetLive(false); PB.t = tAt(ev); PB.logKey = "";
  });
  lanes.addEventListener("pointermove", ev => { if (drag) { PB.t = tAt(ev); } });
  const end = () => { drag = false; };
  lanes.addEventListener("pointerup", end); lanes.addEventListener("pointercancel", end);
})();
function pbShowMarker(idx, i, seek) {
  const e = PB.tl.entries.find(x => x.idx === idx); const m = e && e.markers[i]; if (!m) return;
  PB.mkSel = { idx, i };
  $("pbLanes").querySelectorAll(".pb-m.sel").forEach(el => el.classList.remove("sel"));
  const el = $("pbLanes").querySelector(`.pb-row[data-idx="${idx}"] .pb-m[data-i="${i}"]`); if (el) el.classList.add("sel");
  const box = $("pbMk"); box.style.display = "block";
  box.innerHTML = `<b>${esc(e.device_name)}</b> · ${esc(m.kind)} · ${pbFmtT(m.t)} (${pbFmtRel(m.t - PB.tl.t0)})`
    + (m.count > 1 ? ` · <b>×${m.count}</b> until ${pbFmtT(m.t_end)}` : "") + `\n${esc((m.lines || [m.head]).join("\n"))}`;
  if (seek) { pbSetLive(false); PB.t = Math.max(PB.tl.t0, m.t - 1.5); PB.logKey = ""; if (idx !== PB.sel) pbSelect(idx); }
}
function pbJump(dir) {
  if (!PB.tl) return;
  const all = [];
  for (const e of PB.tl.entries) for (const m of pbMarkers(e)) all.push([m.t, e.idx, e.markers.indexOf(m)]);
  all.sort((a, b) => a[0] - b[0]);
  const here = PB.t + 1.5;                       // markers are shown 1.5 s ahead
  const hit = dir > 0 ? all.find(x => x[0] > here + 0.05) : [...all].reverse().find(x => x[0] < here - 0.05);
  if (hit) pbShowMarker(hit[1], hit[2], true);
}
$("pbPrev").onclick = () => pbJump(-1);
$("pbNext").onclick = () => pbJump(1);
function pbSetPlaying(on) {
  if (on && PB.live) { PB.live = false; pbLiveButton(); }
  PB.playing = on && !!PB.tl;
  if (PB.playing && PB.t >= PB.tl.t1 - 0.05) PB.t = PB.tl.t0;
  $("pbPlay").textContent = PB.playing ? "❚❚" : "▶";
}
$("pbPlay").onclick = () => pbSetPlaying(!PB.playing);
$("pbRate").onchange = () => { PB.rate = parseFloat($("pbRate").value) || 1; };
$("pbWarn").onchange = () => { pbBuildTrack(); };
$("pbHide").oninput = () => {
  try { localStorage.setItem("ubs_pb_hide", $("pbHide").value); } catch(e) {}
  clearTimeout(PB.hideT); PB.hideT = setTimeout(() => { pbBuildTrack(); PB.logKey = ""; }, 250);
};
try { $("pbHide").value = localStorage.getItem("ubs_pb_hide") || ""; } catch(e) {}
document.addEventListener("keydown", ev => {
  if ($("pbView").style.display === "none" || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) return;
  if (ev.key === " ") { ev.preventDefault(); pbSetPlaying(!PB.playing); }
  else if (ev.key === ",") pbJump(-1);
  else if (ev.key === ".") pbJump(1);
  else if (ev.key.startsWith("Arrow") && PB.live) { pbSetLive(false); }
  if (ev.key === "ArrowLeft") { PB.t = Math.max(PB.tl.t0, PB.t - (ev.shiftKey ? 1 : 5)); PB.logKey = ""; }
  else if (ev.key === "ArrowRight") { PB.t = Math.min(PB.tl.t1, PB.t + (ev.shiftKey ? 1 : 5)); PB.logKey = ""; }
  else if (ev.key === "Escape") pbClose();
});

// The frame loop: advance the clock, line up every video, move the playhead.
function pbFrame(now) {
  if (!PB.tl) return;
  const dt = Math.min(0.25, (now - PB.last) / 1000); PB.last = now;
  if (PB.live) {                                    // follow the clock; lanes grow on refresh
    PB.t = Date.now() / 1000 + (PB.skew || 0);
    if (PB.t > PB.tl.t1) PB.tl.t1 = PB.t;
  } else if (PB.playing) {
    PB.t += dt * PB.rate;
    if (PB.t >= PB.tl.t1) { PB.t = PB.tl.t1; pbSetPlaying(false); }
  }
  pbSyncVideos();
  const tl = PB.tl, head = $("pbHead");
  if (head) head.style.left = `${(PB.t - tl.t0) / Math.max(1, tl.t1 - tl.t0) * 100}%`;
  $("pbTime").textContent = PB.live ? `● ${pbFmtT(PB.t)} · ${pbFmtRel(PB.t - tl.t0)} into the run`
    : `${pbFmtT(PB.t)} · ${pbFmtRel(PB.t - tl.t0)} / ${pbFmtRel(tl.t1 - tl.t0)}`;
  if (head) head.style.left = `${Math.min(100, (PB.t - tl.t0) / Math.max(1, tl.t1 - tl.t0) * 100)}%`;
  pbLogTick();
  PB.raf = requestAnimationFrame(pbFrame);
}
const PB_LIVE_EVERY = 2500;
function pbLiveTile(tile, e) {
  const v = tile.querySelector("video"), img = tile.querySelector("img"), ov = tile.querySelector(".pb-ov");
  const age = tile.querySelector(".pb-age"), spin = tile.querySelector(".pb-spin");
  if (!v.paused) v.pause();
  v.style.display = "none"; img.style.display = "block";
  const running = ["pending", "deploying", "running"].includes(e.state);
  let msg = "";
  if (e.platform === "ios" && e.kind !== "ios-sim") msg = "live screen isn't available for physical iOS devices — the log below is live";
  else if (!running) msg = `${e.note || e.state} — scrub back to watch the recording`;
  else if (tile.dataset.err) msg = tile.dataset.err;
  ov.textContent = msg; ov.style.display = msg ? "flex" : "none";
  const shotAge = tile.dataset.at ? (Date.now() - +tile.dataset.at) / 1000 : null;
  age.style.display = shotAge != null && !msg ? "block" : "none";
  age.textContent = shotAge == null ? "" : shotAge < 4 ? "● live" : `${Math.round(shotAge)} s ago`;
  spin.style.display = !tile.dataset.at && !msg && tile.dataset.busy ? "block" : "none";
  if (!running || (e.platform === "ios" && e.kind !== "ios-sim") || tile.dataset.busy) return;
  if (shotAge != null && shotAge * 1000 < PB_LIVE_EVERY) return;
  if (tile.dataset.errAt && Date.now() - +tile.dataset.errAt < 8000) return;
  tile.dataset.busy = "1";
  fetch(`${pbOwner(e) ? `/api/peers/${encodeURIComponent(pbOwner(e))}/devices` : "/api/devices"}/${encodeURIComponent(e.device)}/screenshot?t=${Date.now()}`)
    .then(async r => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status); return r.blob(); })
    .then(b => { const old = img.dataset.url; img.src = img.dataset.url = URL.createObjectURL(b); if (old) URL.revokeObjectURL(old);
                 tile.dataset.at = Date.now(); delete tile.dataset.err; delete tile.dataset.errAt; })
    .catch(err => { tile.dataset.err = `live screen: ${err.message}`; tile.dataset.errAt = Date.now(); })
    .finally(() => { delete tile.dataset.busy; });
}
function pbSyncVideos() {
  const t = PB.t;
  for (const tile of $("pbTiles").children) {
    const e = PB.tl.entries.find(x => x.idx === +tile.dataset.idx); if (!e) continue;
    const v = tile.querySelector("video"), ov = tile.querySelector(".pb-ov");
    if (PB.live) { pbLiveTile(tile, e); pbHotTile(tile, e, t); continue; }
    v.style.display = ""; tile.querySelector("img").style.display = "none"; tile.querySelector(".pb-age").style.display = "none";
    const seg = e.recordings.find(g => g.started_at && g.started_at <= t && t < (g.ended_at || 0) + 0.5);
    let msg = "";
    if (!e.recordings.length) msg = e.rec_skipped ? `not recorded — ${e.rec_skipped}`
      : PB.tl.record_screens ? "no recording"
      : PB.tl.origin === "deploy" ? "screen not recorded — deploy runs after a build only record with \"deploy_record_screens\": true in config.json"
      : "screen not recorded — tick “Record each device's screen” in the plan's run settings";
    else if (!seg) {
      const next = e.recordings.find(g => g.started_at > t);
      msg = next ? `no video yet — starts at ${pbFmtRel(next.started_at - PB.tl.t0)}` : "no video at this time";
    } else if (seg.live) msg = "still recording — this part plays once it stops; ● Live shows the screen now";
    if (msg || !seg) {
      if (!v.paused) v.pause();
      ov.textContent = msg; ov.style.display = "flex";
      tile.querySelector(".pb-spin").style.display = "none"; delete tile.dataset.loading;
    } else {
      const src = `${pbEntryBase(e)}/recordings/${pbSrcIdx(e)}/${seg.n}`;
      if (v.dataset.src !== src) { v.dataset.src = src; v.src = src; }
      const want = t - seg.started_at;
      const past = v.duration && want > v.duration + 0.25;
      ov.style.display = past ? "flex" : "none";
      ov.textContent = past ? "(no new frames — the screen didn't change)" : "";
      if (v.readyState >= 1 && !v.seeking && !past) {
        const drift = Math.abs(v.currentTime - want);
        if (drift > (PB.playing ? 0.4 : 0.04)) { try { v.currentTime = want; } catch(err) {} }
      }
      if (v.playbackRate !== PB.rate) v.playbackRate = PB.rate;
      if (PB.playing && !past && v.paused && v.readyState >= 2) v.play().catch(() => {});
      if ((!PB.playing || past) && !v.paused) v.pause();
      // Spinner while the video loads / seeks (only if it takes a moment, no flicker).
      const loading = !past && !v.error && (v.readyState < 2 || v.seeking);
      if (loading && !tile.dataset.loading) tile.dataset.loading = performance.now();
      if (!loading) delete tile.dataset.loading;
      tile.querySelector(".pb-spin").style.display =
        loading && performance.now() - tile.dataset.loading > 200 ? "block" : "none";
      if (v.error) { ov.style.display = "flex"; ov.textContent = "this video can't be played (the recorder may not have finished it)"; }
    }
    pbHotTile(tile, e, t);
  }
}
function pbHotTile(tile, e, t) {
  {
    // Light the tile up around a marker; name the newest one.
    let hot = null;
    for (const m of pbMarkers(e)) {
      if (m.t - 0.5 <= t && t <= m.t_end + 1.5 && (!hot || PB_SEV[m.kind] > PB_SEV[hot.kind])) hot = m;
      if (m.t > t + 1) break;
    }
    tile.classList.toggle("hot", !!hot && hot.kind !== "warning");
    tile.querySelector(".pb-hot").textContent = hot ? `${hot.kind}${hot.count > 1 ? ` ×${hot.count}` : ""}: ${hot.head}` : "";
  }
}

// The log panel: the selected device's log around PB.t, fetched in windows
// (byte ranges) so a 100 MB log is no problem.
const PB_BEFORE = 49152, PB_AFTER = 16384;
function pbLogTick() {
  const e = PB.tl.entries.find(x => x.idx === PB.sel);
  if (!e || !e.log_bytes) { if (PB.logKey !== "none") { PB.logKey = "none"; $("pbLog").textContent = "(no device log)"; $("pbLogState").textContent = ""; } return; }
  const off = pbOffsetAt(e, PB.t);
  const key = `${e.idx}:${off}:${$("pbFollow").checked}`;
  if (key === PB.logKey) return;
  const c = PB.chunk;
  if (c && c.idx === e.idx && off >= c.start + 4096 && (off <= c.end - 2048 || c.end >= e.log_bytes)) {
    PB.logKey = key; pbRenderLog(e, off); return;
  }
  if (PB.chunkBusy) return;
  PB.chunkBusy = true;
  const spinT = setTimeout(() => { $("pbLogState").innerHTML = '<span class="spin"></span> loading log…'; }, 200);
  const start = Math.max(0, off - PB_BEFORE), end = Math.min(e.log_bytes, off + PB_AFTER) - 1;
  fetch(`${pbEntryBase(e)}/logs/${pbSrcIdx(e)}/raw?kind=device&download=1`, { headers: { Range: `bytes=${start}-${Math.max(start, end)}` } })
    .then(r => r.arrayBuffer()).then(buf => {
      PB.chunk = { idx: e.idx, start, end: start + buf.byteLength, bytes: new Uint8Array(buf) };
      PB.logKey = key; pbRenderLog(e, off);
    }).catch(err => { $("pbLogState").textContent = "couldn't load the log: " + err.message; })
    .finally(() => { PB.chunkBusy = false; clearTimeout(spinT); });
}
function pbRenderLog(e, off) {
  const c = PB.chunk, b = c.bytes, dec = new TextDecoder();
  const lines = []; let s = 0;
  for (let i = 0; i <= b.length; i++) {
    if (i === b.length || b[i] === 10) {
      if (!(s === 0 && c.start > 0) || i === b.length) lines.push([c.start + s, dec.decode(b.subarray(s, i))]);
      s = i + 1;
    }
  }
  // Entries = blank-line separated blocks, so "hide" drops a whole entry.
  const blocks = []; let cur = [];
  for (const ln of lines) {
    if (!ln[1].trim()) { if (cur.length) blocks.push(cur); cur = []; blocks.push([ln]); }
    else cur.push(ln);
  }
  if (cur.length) blocks.push(cur);
  const kind = t => /SIGABRT|EXC_BAD|FATAL|Terminating app|Crashed:/i.test(t) ? "k-crash"
    : /Exception\b/.test(t) ? "k-exc" : /error|fail|not inside|invalid/i.test(t) || / E\//.test(t) ? "k-err" : "";
  let html = "", hidden = 0, nowSet = false;
  for (const blk of blocks) {
    if (blk.length > 1 || blk[0][1].trim()) {
      if (pbHidden(blk.map(l => l[1]))) { hidden++; continue; }
    }
    if (hidden) { html += `<div class="hid">… ${hidden} hidden entr${hidden > 1 ? "ies" : "y"}</div>`; hidden = 0; }
    for (const [o, txt] of blk) {
      let cls = kind(txt);
      if (o >= off) cls += " fut";
      if (!nowSet && o >= off) { nowSet = true; html += `<div id="pbNow" style="min-height:0"></div>`; }
      html += `<div data-o="${o}" class="${cls}">${esc(txt) || " "}</div>`;
    }
  }
  if (hidden) html += `<div class="hid">… ${hidden} hidden entr${hidden > 1 ? "ies" : "y"}</div>`;
  if (!nowSet) html += `<div id="pbNow" style="min-height:0"></div>`;
  const pre = $("pbLog"); pre.innerHTML = html;
  $("pbLogState").textContent = e.mode === "approx" ? "times approximate" : e.mode === "logcat" ? "device-clock times" : "";
  if ($("pbFollow").checked) {
    const mark = $("pbNow"); if (mark) pre.scrollTop = Math.max(0, mark.offsetTop - pre.clientHeight * 0.7);
  }
}
$("pbLog").addEventListener("click", ev => {
  const d = ev.target.closest("div[data-o]"); if (!d || !PB.tl) return;
  const e = PB.tl.entries.find(x => x.idx === PB.sel);
  const t = e && pbTimeOf(e, +d.dataset.o + 1);
  if (t != null) { PB.t = Math.max(PB.tl.t0, Math.min(PB.tl.t1, t)); PB.logKey = ""; }
});
$("pbFollow").onchange = () => { PB.logKey = ""; };
window.addEventListener("resize", () => { if (PB.tl) { clearTimeout(PB.rsT); PB.rsT = setTimeout(pbBuildTrack, 200); } });

// ---- Settings: config.json from the UI (app/settings.py) ------------------- //
// Rendered from the server's schema. Secrets never come back from the server
// (only whether they're set): typing in one replaces it, Clear empties it.
const ST = { data: null, ks: [] };
const stGen = () => Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2, "0")).join("");
async function stLoad() {
  try { ST.data = await api("GET", "/api/settings"); }
  catch(e) { $("stForm").innerHTML = `<div class="card meta">Couldn't load settings: ${esc(e.message)}${
      /401|token/i.test(e.message) ? " — enter this browser's access token above and tap Use." : ""}</div>`; return; }
  ST.ks = JSON.parse(JSON.stringify(ST.data.values.android_keystores || [])).map(r => ({ ...r, was: r.path }));
  $("stPath").textContent = ST.data.config_exists ? ST.data.config_path : `${ST.data.config_path} (created when you save)`;
  stRender(); stBanner(); cfLoadList();
}
function stField(f) {
  const v = ST.data.values[f.key], det = ST.data.detected || {};
  const id = `st_${f.key}`;
  const tag = f.live ? "" : `<span class="st-tag" title="Applies after the server restarts">restart</span>`;
  const help = f.help ? `<small class="hint">${esc(f.help)}</small>` : "";
  const auto = { adb_path: det.adb, scrcpy_path: det.scrcpy, java_home: det.java_home }[f.key];
  const ph = esc(auto ? `found: ${auto}` : f.placeholder || (f.default != null && typeof f.default !== "object" ? String(f.default) : ""));
  const lab = `<label for="${id}">${esc(f.label)} ${tag}<span class="st-tag dirty" data-dirty style="display:none">changed</span></label>`;
  if (f.type === "bool")
    return `<div class="st-check"><input type="checkbox" id="${id}" data-k="${f.key}" ${v ? "checked" : ""}>
      <div><label for="${id}" style="margin:0">${esc(f.label)} ${tag}<span class="st-tag dirty" data-dirty style="display:none">changed</span></label>${help}</div></div>`;
  if (f.type === "secret") {
    let note = "";
    if (f.key === "unity_service_account_id" || f.key === "unity_service_account_secret")
      note = det.env_unity_account ? " (the service's environment also has one)" : "";
    return `<div class="st-field">${lab.replace("</label>", ` <span class="st-tag ${v.set ? "set" : ""}">${v.set ? "set" : "not set"}</span></label>`)}
      <div class="row"><input type="password" id="${id}" data-k="${f.key}" autocomplete="new-password"
          placeholder="${v.set ? "•••••••• (leave empty to keep)" : "not set"}">
        ${f.generate ? `<button class="sec" data-gen="${id}">Generate</button>` : ""}
        <button class="sec" data-show="${id}" title="Show what you typed">👁</button>
        ${v.set && f.key !== "build_token" ? `<button class="sec" data-clear="${f.key}">Clear</button>` : ""}</div>${help}${note ? `<small class="hint">${esc(note)}</small>` : ""}</div>`;
  }
  if (f.type === "select")
    return `<div class="st-field">${lab}<select id="${id}" data-k="${f.key}">${f.options.map(o =>
      `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>${help}</div>`;
  if (f.type === "int" || f.type === "number")
    return `<div class="st-field">${lab}<input type="number" id="${id}" data-k="${f.key}" value="${v ?? ""}"
      ${f.min != null ? `min="${f.min}"` : ""} ${f.max != null ? `max="${f.max}"` : ""} step="${f.type === "int" ? 1 : "any"}" placeholder="${ph}">${help}</div>`;
  if (f.type === "keyfile")
    return `<div class="st-field">${lab}<div class="row"><input type="text" id="${id}" data-k="${f.key}" value="${esc(v || "")}" placeholder="${ph}">
      <button class="sec" data-up="${id}" data-accept="${esc(f.accept || "")}">⤒ Upload</button></div>${help}</div>`;
  if (f.type === "keystores")
    return `<div class="st-field"><label>${esc(f.label)} <span class="st-tag dirty" data-dirty style="display:none">changed</span></label>${help}
      <div id="stKs"></div><button class="sec" id="stKsAdd" style="margin-top:6px; padding:6px 10px; font-size:13px">+ Add a keystore</button></div>`;
  const val = f.type === "list" ? (v || []).join(" ") : (v ?? "");
  return `<div class="st-field">${lab}<input type="text" id="${id}" data-k="${f.key}" value="${esc(String(val))}" placeholder="${ph}" autocomplete="off">${help}</div>`;
}
function stRender() {
  const d = ST.data, box = $("stForm");
  let open = {}; try { open = JSON.parse(localStorage.getItem("ubs_st_open") || "{}"); } catch(e) {}
  box.innerHTML = d.groups.map((g, i) => `<details class="card st-group" data-g="${esc(g)}" ${open[g] ?? i < 2 ? "open" : ""}>
      <summary>${esc(g)}</summary>${d.schema.filter(f => f.group === g).map(stField).join("")}</details>`).join("");
  box.querySelectorAll("details").forEach(el => el.addEventListener("toggle", () => {
    open[el.dataset.g] = el.open; try { localStorage.setItem("ubs_st_open", JSON.stringify(open)); } catch(e) {} }));
  box.querySelectorAll("[data-k]").forEach(el => el.addEventListener("input", stDirty));
  box.querySelectorAll("[data-k]").forEach(el => el.addEventListener("change", stDirty));
  box.querySelectorAll("[data-gen]").forEach(b => b.onclick = () => { const i = $(b.dataset.gen); i.value = stGen(); i.type = "text"; stDirty(); });
  box.querySelectorAll("[data-show]").forEach(b => b.onclick = () => { const i = $(b.dataset.show); i.type = i.type === "password" ? "text" : "password"; });
  box.querySelectorAll("[data-clear]").forEach(b => b.onclick = () => {
    const k = b.dataset.clear;
    ST.clear = ST.clear || {}; ST.clear[k] = !ST.clear[k];
    b.textContent = ST.clear[k] ? "Undo clear" : "Clear"; stDirty();
  });
  box.querySelectorAll("[data-up]").forEach(b => b.onclick = () => stUpload(b.dataset.accept, path => { $(b.dataset.up).value = path; stDirty(); }));
  const ng = box.querySelector('details[data-g="Notifications"]');
  if (ng) {
    const row = document.createElement("div"); row.className = "row"; row.style.marginTop = "8px";
    row.innerHTML = `<button class="sec" data-ntest>Send a test</button><span class="hint" data-nmsg>Save first: the test uses the saved settings.</span>`;
    ng.appendChild(row);
    row.querySelector("[data-ntest]").onclick = async ev => {
      const b = ev.currentTarget, m = row.querySelector("[data-nmsg]");
      b.disabled = true; m.textContent = "Sending…";
      try { await api("POST", "/api/notify/test"); m.textContent = "✓ Sent — check your phone / inbox."; }
      catch(e) { m.textContent = "✕ " + e.message; }
      finally { b.disabled = false; }
    };
  }
  if ($("stKs")) { stRenderKs(); $("stKsAdd").onclick = () => { ST.ks.push({ path: "", store_pass_set: false, key_pass_set: false }); stRenderKs(); stDirty(); }; }
  ST.clear = {};
  stDirty();
}
function stRenderKs() {
  const box = $("stKs");
  box.innerHTML = ST.ks.map((r, i) => `<div class="st-ks" data-i="${i}">
      <input class="st-ks-path" type="text" data-ks="path" value="${esc(r.path)}" placeholder="~/keys/game.keystore or default">
      <input type="password" data-ks="store_pass" autocomplete="new-password" placeholder="${r.store_pass_set ? "store pw (set)" : "store password"}">
      <input type="password" data-ks="key_pass" autocomplete="new-password" placeholder="${r.key_pass_set ? "key pw (set)" : "key pw (= store)"}">
      <button class="sec" data-ksup title="Upload the keystore file to this machine">⤒</button>
      <button class="sec" data-ksrm title="Remove">✕</button></div>`).join("")
    || `<div class="meta">No keystores yet — only needed for release-signed Android builds.</div>`;
  box.querySelectorAll(".st-ks").forEach(row => {
    const r = ST.ks[+row.dataset.i];
    row.querySelectorAll("[data-ks]").forEach(inp => inp.oninput = () => { r[inp.dataset.ks] = inp.value; stDirty(); });
    row.querySelector("[data-ksrm]").onclick = () => { ST.ks.splice(+row.dataset.i, 1); stRenderKs(); stDirty(); };
    row.querySelector("[data-ksup]").onclick = () => stUpload("", path => {
      r.path = path; row.querySelector('[data-ks="path"]').value = path; stDirty();
      alert(`Uploaded to ${path}.\nUse this exact path as the project's “Keystore path”.`);
    });
  });
}
function stUpload(accept, done) {
  const inp = document.createElement("input"); inp.type = "file"; if (accept) inp.accept = accept;
  inp.onchange = async () => {
    const file = inp.files[0]; if (!file) return;
    $("stMsg").innerHTML = '<span class="spin"></span> uploading…';
    try {
      const r = await fetch(`/api/settings/keyfile?name=${encodeURIComponent(file.name)}`,
        { method: "PUT", headers: { "x-build-token": token() }, body: file });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
      done((await r.json()).path); $("stMsg").textContent = `uploaded ${file.name} — Save to use it`;
    } catch(e) { $("stMsg").textContent = "upload failed: " + e.message; }
  };
  inp.click();
}
function stChanges() {
  const out = {}, d = ST.data;
  for (const f of d.schema) {
    const el = $(`st_${f.key}`), v = d.values[f.key];
    if (f.type === "keystores") {
      const cur = JSON.stringify((v || []).map(r => r.path));
      const now = ST.ks.filter(r => (r.path || "").trim());
      if (JSON.stringify(now.map(r => r.path.trim())) !== cur || now.some(r => r.store_pass || r.key_pass))
        out[f.key] = now.map(r => ({ path: r.path.trim(), was: r.was, store_pass: r.store_pass || "", key_pass: r.key_pass || "" }));
      continue;
    }
    if (!el) continue;
    if (f.type === "secret") {
      if (ST.clear && ST.clear[f.key]) out[f.key] = { clear: true };
      else if (el.value.trim()) out[f.key] = { set: el.value.trim() };
      continue;
    }
    let nv = f.type === "bool" ? el.checked : el.value.trim();
    if (f.type === "list") { if (nv !== (v || []).join(" ")) out[f.key] = nv.split(/\s+/).filter(Boolean); continue; }
    if (f.type === "int" || f.type === "number") { if (nv === "" && v == null) continue; if (nv !== "" && +nv === v) continue; out[f.key] = nv; continue; }
    if (nv !== (f.type === "bool" ? !!v : (v ?? ""))) out[f.key] = nv;
  }
  return out;
}
function stDirty() {
  if (!ST.data) return;
  const ch = stChanges(), n = Object.keys(ch).length;
  $("stSave").disabled = !n; $("stDiscard").disabled = !n;
  $("stSave").textContent = n ? `Save ${n} change${n > 1 ? "s" : ""}` : "Save";
  for (const f of ST.data.schema) {
    const el = f.type === "keystores" ? $("stKs") : $(`st_${f.key}`);
    const wrap = el && el.closest(".st-field, .st-check");
    const tag = wrap && wrap.querySelector("[data-dirty]");
    if (tag) tag.style.display = f.key in ch ? "inline" : "none";
  }
}
$("stDiscard").onclick = () => { stRender(); ST.ks = JSON.parse(JSON.stringify(ST.data.values.android_keystores || [])).map(r => ({ ...r, was: r.path })); stRenderKs && $("stKs") && stRenderKs(); stDirty(); $("stMsg").textContent = ""; };
$("stSave").onclick = async () => {
  const ch = stChanges(); if (!Object.keys(ch).length) return;
  $("stSave").disabled = true; $("stMsg").innerHTML = '<span class="spin"></span> saving…';
  try {
    const r = await api("PUT", "/api/settings", ch);
    if (ch.build_token && ch.build_token.set) {        // keep this browser signed in
      $("token").value = ch.build_token.set; localStorage.setItem("ubs_token", ch.build_token.set);
      await renewSession();
    }
    const live = r.changed.filter(k => !r.restart_pending.includes(k)).length;
    $("stMsg").textContent = `✓ Saved${live ? ` · ${live} applied now` : ""}${r.restart_pending.length ? " · some need a restart (above)" : ""}`;
    await stLoad();
  } catch(e) { $("stMsg").textContent = "✕ " + e.message; $("stSave").disabled = false; }
};
function stBanner() {
  const d = ST.data, b = $("stRestart"), pend = d.restart_pending || [];
  $("mtSettingsBadge").style.display = pend.length ? "inline" : "none";
  if (!pend.length) { b.style.display = "none"; return; }
  const names = pend.map(k => (d.schema.find(f => f.key === k) || { label: k }).label);
  b.style.display = "block";
  b.innerHTML = `Restart the server to apply: <b>${esc(names.join(", "))}</b>.${d.busy
      ? " A build or launch run is going — it carries on through the restart." : ""}
    <button id="stRestartBtn">Restart now</button>`;
  $("stRestartBtn").onclick = stRestart;
}
async function stRestart() {
  const b = $("stRestart");
  try { await api("POST", "/api/server/restart"); }
  catch(e) { alert("Couldn't restart: " + e.message); return; }
  b.innerHTML = '<span class="spin"></span> Restarting… the page reloads when the server is back.';
  const until = Date.now() + 60000;
  await new Promise(r => setTimeout(r, 1500));
  while (Date.now() < until) {
    try {
      const s = await (await fetch("/api/settings", { headers: hdr() })).json();
      if (s && Array.isArray(s.restart_pending) && !s.restart_pending.length) { location.reload(); return; }
    } catch(e) {}
    await new Promise(r => setTimeout(r, 1000));
  }
  b.innerHTML = "The server hasn't come back after a minute. Check it on the build machine (dev/service.sh status, or dev\\windows\\service.ps1 status on Windows).";
}
// ---- Config files: edit the server's files as text (app/configfiles.py) ---- //
// Only shown once the server accepts this browser's token.
const CF = { files: [], cur: null, saved: "" };
const cfDirty = () => !!CF.cur && $("cfText").value !== CF.saved;
const cfSize = n => n < 1024 ? `${n} B` : `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
async function cfLoadList() {
  let r;
  try { r = await api("GET", "/api/config-files"); }
  catch(e) { $("cfCard").style.display = "none"; return; }       // no / wrong token: hide it
  CF.files = r.files || [];
  $("cfCard").style.display = "block";
  const dirs = [...new Set(CF.files.map(f => f.dir))];
  $("cfList").innerHTML = CF.files.length ? CF.files.map((f, i) => `<div class="cf-item${CF.cur && CF.cur.path === f.path ? " on" : ""}" data-i="${i}"
      title="${esc(f.path)}"><b>${esc(f.name)}</b>${dirs.length > 1 ? `<span class="meta">${esc(f.dir)}</span>` : ""}
      ${f.is_config ? '<span class="st-tag">secrets</span>' : ""}
      <span class="meta">${cfSize(f.size)} · ${new Date(f.mtime * 1000).toLocaleString()}</span></div>`).join("")
    : `<div class="meta">No config files found.</div>`;
  $("cfList").querySelectorAll(".cf-item").forEach(el => el.onclick = () => cfOpen(CF.files[+el.dataset.i]));
}
async function cfOpen(f, force) {
  if (!force && cfDirty() && !confirm(`Discard your unsaved changes to ${CF.cur.name}?`)) return;
  $("cfMsg").innerHTML = '<span class="spin"></span> loading…';
  try {
    const d = await api("GET", `/api/config-files/content?path=${encodeURIComponent(f.path)}`);
    CF.cur = d; CF.saved = d.content;
    $("cfText").value = d.content; $("cfName").textContent = d.name; $("cfPath").textContent = d.path;
    $("cfFormat").style.display = d.kind === "json" ? "" : "none";
    $("cfEd").style.display = "block"; $("cfMsg").textContent = "";
    $("cfList").querySelectorAll(".cf-item").forEach(el => el.classList.toggle("on", CF.files[+el.dataset.i].path === d.path));
    cfCheck();
  } catch(e) { $("cfMsg").textContent = "✕ " + e.message; }
}
function cfCheck() {
  const dirty = cfDirty();
  $("cfSave").disabled = !dirty; $("cfSave").textContent = dirty ? "Save" : "Saved";
  if (dirty && $("cfMsg").textContent.startsWith("✓")) $("cfMsg").textContent = "";
  let warn = "";
  if (CF.cur && CF.cur.kind === "json") {
    try { JSON.parse($("cfText").value); }
    catch(e) { warn = "⚠ Not valid JSON yet: " + e.message; }
  }
  $("cfWarn").textContent = warn;
}
$("cfText").addEventListener("input", cfCheck);
$("cfText").addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (cfDirty()) $("cfSave").click(); return; }
  if (e.key === "Tab" && !e.shiftKey) {                           // indent instead of leaving the box
    e.preventDefault();
    const t = e.target, a = t.selectionStart, b = t.selectionEnd;
    t.setRangeText("  ", a, b, "end"); cfCheck();
  }
});
$("cfFormat").onclick = () => {
  try { $("cfText").value = JSON.stringify(JSON.parse($("cfText").value), null, 2) + "\n"; cfCheck(); }
  catch(e) { $("cfMsg").textContent = "✕ Can't format: " + e.message; }
};
$("cfReload").onclick = () => CF.cur && cfOpen(CF.cur);
$("cfClose").onclick = () => {
  if (cfDirty() && !confirm(`Discard your unsaved changes to ${CF.cur.name}?`)) return;
  CF.cur = null; CF.saved = ""; $("cfEd").style.display = "none";
  $("cfList").querySelectorAll(".cf-item.on").forEach(el => el.classList.remove("on"));
};
$("cfSave").onclick = async () => {
  if (!CF.cur || !cfDirty()) return;
  const text = $("cfText").value;
  if (CF.cur.kind === "json") { try { JSON.parse(text); } catch(e) { $("cfMsg").textContent = "✕ Not valid JSON: " + e.message; return; } }
  $("cfSave").disabled = true; $("cfMsg").innerHTML = '<span class="spin"></span> saving…';
  try {
    const d = await api("PUT", "/api/config-files/content", { path: CF.cur.path, content: text, hash: CF.cur.hash });
    CF.cur = d; CF.saved = d.content;
    if ($("cfText").value === text) $("cfText").value = d.content;
    $("cfMsg").textContent = `✓ Saved ${new Date().toLocaleTimeString()}`;
    cfCheck();
    if (d.restart_pending !== undefined) {                    // config.json: refresh the form above
      try {
        const tok = JSON.parse(d.content).build_token;
        if (tok && tok !== token()) { $("token").value = tok; localStorage.setItem("ubs_token", tok); await renewSession(); }
      } catch(e) {}
      ST.data = await api("GET", "/api/settings"); stRender(); stBanner();
    }
    cfLoadList();
    if (typeof loadProjects === "function") loadProjects();
  } catch(e) { $("cfMsg").textContent = "✕ " + e.message; cfCheck(); }
};
window.addEventListener("beforeunload", e => { if (cfDirty()) { e.preventDefault(); e.returnValue = ""; } });

// First run: no access token yet.
$("setupGen").onclick = () => { $("setupToken").value = stGen(); };
$("setupSave").onclick = async () => {
  const t = $("setupToken").value.trim();
  if (t.length < 8) { $("setupMsg").textContent = "Use at least 8 characters (Generate makes a good one)."; return; }
  $("setupSave").disabled = true;
  try {
    await api("PUT", "/api/settings", { build_token: { set: t } });
    $("token").value = t; localStorage.setItem("ubs_token", t);
    await renewSession();
    $("setupCard").style.display = "none";
    $("setupMsg").textContent = "";
    window.UBS_SETUP = false;
    location.reload();                               // load everything with the new token
  } catch(e) { $("setupMsg").textContent = "✕ " + e.message; }
  finally { $("setupSave").disabled = false; }
};
async function stCheckSetup() {
  try {
    const s = await (await fetch("/api/server/status")).json();
    if (s.needs_setup) {
      window.UBS_SETUP = true; tokenNag(false);
      $("setupCard").style.display = "block"; $("setupToken").value = stGen();
      document.querySelectorAll("#paneSettings > :not(#setupCard)").forEach(el => el.style.display = "none");
      switchMain("settings");
    }
  } catch(e) {}
}
stCheckSetup();
</script>
</body>
</html>
"""
# Served at / to a browser that isn't signed in (see _AuthGate in server.py).
# Says nothing about the machine beyond the fact that it's a build server:
# no name, projects, devices or builds until the token is shown.
LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>Unity Build · sign in</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; font:16px/1.4 -apple-system,system-ui,sans-serif;
         background:#0f1115; color:#e6e8eb; padding:16px; max-width:420px; margin:12vh auto 0; }
  .card { background:#1a1d24; border:1px solid #2a2f3a; border-radius:12px; padding:18px; }
  h1 { font-size:18px; margin:0 0 6px; }
  .meta { font-size:13px; opacity:.7; }
  label { font-size:13px; opacity:.8; display:block; margin:14px 0 4px; }
  input { width:100%; background:#05070a; color:#e6e8eb; border:1px solid #2a2f3a;
          border-radius:8px; padding:10px 12px; font-size:15px; }
  .row { display:flex; gap:8px; margin-top:12px; }
  button { border:0; border-radius:10px; padding:10px 16px; font-size:15px; background:#2563eb; color:#fff; flex:1; }
  button.sec { background:#2a2f3a; flex:0 0 auto; }
  button:disabled { opacity:.5; }
  #msg { margin-top:10px; font-size:14px; min-height:1.2em; }
</style>
</head>
<body>
<div class="card">
  <h1>Unity build server</h1>
  <div class="meta">Enter this server's access token to see its projects, devices and builds.
    It's under ⚙ Settings → Access on a browser that's already signed in, or in config.json (<code>build_token</code>).</div>
  <form id="f">
    <label for="tok">Access token</label>
    <input id="tok" type="password" autocomplete="current-password" autofocus>
    <div class="row">
      <button type="submit" id="go">Sign in</button>
      <button type="button" class="sec" id="show">Show</button>
    </div>
  </form>
  <div id="msg"></div>
</div>
<script>
const $ = id => document.getElementById(id);
async function signIn(t, quiet) {
  $("go").disabled = true;
  if (!quiet) { $("msg").style.color = ""; $("msg").textContent = "Checking…"; }
  try {
    const r = await fetch("/api/session", { method: "POST", headers: { "x-build-token": t } });
    if (r.status === 401) { const e = new Error("This server doesn't accept that token."); e.rejected = true; throw e; }
    if (!r.ok) throw new Error("HTTP " + r.status);
    try { localStorage.setItem("ubs_token", t); } catch(e) {}
    location.reload();
    return "ok";
  } catch(e) {
    if (!quiet) { $("msg").style.color = "#fca5a5"; $("msg").textContent = "✕ " + e.message; }
    return e.rejected ? "rejected" : "error";
  } finally { $("go").disabled = false; }
}
$("f").onsubmit = ev => { ev.preventDefault(); const t = $("tok").value.trim(); if (t) signIn(t, false); };
$("show").onclick = () => { const i = $("tok"); i.type = i.type === "password" ? "text" : "password";
  $("show").textContent = i.type === "password" ? "Show" : "Hide"; };
// A browser that saved the token before sign-in existed signs straight back in.
(async () => {
  let saved = ""; try { saved = localStorage.getItem("ubs_token") || ""; } catch(e) {}
  // Forget it only when the server says it's wrong, not when it's unreachable.
  if (saved && (await signIn(saved, true)) === "rejected") {
    try { localStorage.removeItem("ubs_token"); } catch(e) {}
  }
})();
</script>
</body>
</html>
"""
