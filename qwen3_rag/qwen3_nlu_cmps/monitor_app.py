# monitor_app.py
import time
import uvicorn  # type: ignore
import httpx  # type: ignore
from fastapi import FastAPI # type: ignore
from fastapi.responses import HTMLResponse, JSONResponse  # type: ignore

MONITOR_PORT = 8006
NLU_BASE = "http://localhost:8000"
COMP_BASE = "http://localhost:8002"

def now_ms() -> int:
    return int(time.time() * 1000)

app = FastAPI(title="Qwen3 Monitor", description="Dashboard for NLU & Composer (ms timestamps)")


@app.get("/api/summary")
async def summary():
    async with httpx.AsyncClient(timeout=4.0) as client:
        out = {"generated_at": now_ms(), "services": {}}
        for key, base in [("nlu_api", NLU_BASE), ("composer_api", COMP_BASE)]:
            svc = {"reachable": True, "health": None, "stats": None, "error": None}
            try:
                h = await client.get(f"{base}/health")
                # Ensure we get a 200 OK even if model is loading
                if h.status_code == 200:
                    svc["health"] = h.json()
                else:
                    # Handle 503 during startup if any
                    svc["reachable"] = True 
                    svc["health"] = {"model_loaded": False, "ok": False}
            except Exception as e:
                svc["reachable"] = False
                svc["error"] = f"health error: {e}"
            
            # Only try stats if health was reachable
            if svc["reachable"]:
                try:
                    s = await client.get(f"{base}/stats")
                    if s.status_code == 200:
                        svc["stats"] = s.json()
                except Exception as e:
                    svc["error"] = f"stats error: {e}"
            
            out["services"][key] = svc
        return JSONResponse(out)


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse("""
<!doctype html>
<html>
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Qwen3 Monitor</title>
  <style>
    :root{
      --bg:#0b1220; --card:#111827; --ok:#16a34a; --bad:#ef4444; --warn:#f59e0b; --txt:#e5e7eb; --muted:#9ca3af; --line:#1f2937;
    }
    *{box-sizing:border-box}
    body{margin:0;background:var(--bg);color:var(--txt);font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,Inter,sans-serif}
    .wrap{max-width:1200px;margin:24px auto;padding:0 16px}
    header{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}
    h1{margin:0;font-size:28px}
    .sub{color:var(--muted);font-size:14px}
    .actions{display:flex;gap:8px}
    button{background:#1f2937;color:var(--txt);border:none;border-radius:10px;padding:8px 12px;cursor:pointer}
    button:hover{filter:brightness(1.1)}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
    @media(max-width: 900px){ .grid{grid-template-columns:1fr} }
    .card{background:var(--card);border-radius:14px;padding:16px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
    .row{display:flex;justify-content:space-between;align-items:center}
    .title{font-size:22px;margin:0}
    .tag{padding:4px 10px;border-radius:999px;font-size:12px}
    .ok{background:rgba(22,163,74,.18);color:var(--ok)}
    .bad{background:rgba(239,68,68,.18);color:var(--bad)}
    .warn{background:rgba(245,158,11,.18);color:var(--warn)}
    .kvs{margin-top:8px;font-size:14px;line-height:1.6}
    .kvs .mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#cbd5e1}
    .kvs .sub-text{color:var(--muted);font-size:0.9em}
    .hr{height:1px;background:var(--line);margin:12px 0}
    table{width:100%;border-collapse:collapse;font-size:13px;table-layout:fixed;}
    th,td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top;text-align:left;word-wrap:break-word;}
    th{color:#cbd5e1}
    th:nth-child(1), td:nth-child(1) { width: 15%; } /* Time */
    th:nth-child(2), td:nth-child(2) { width: 10%; } /* Status */
    th:nth-child(3), td:nth-child(3) { width: 18%; } /* Latency */
    th:nth-child(4) { width: 20%; } /* Callback (if NLU) */
    th:nth-child(5) { width: 37%; } /* Details (if NLU) */
    .status-ok{color:var(--ok);font-weight:600}
    .status-error{color:var(--bad);font-weight:600}
    .status-neutral{color:var(--muted);font-weight:400}
    details{background:#0f172a;border-radius:10px;padding:8px;margin:6px 0}
    summary{cursor:pointer;color:#cbd5e1}
    pre{white-space:pre-wrap;word-break:break-word;margin:6px 0;font-size:12px;}
    footer{margin-top:20px;color:var(--muted);font-size:12px}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Qwen3 Monitor</h1>
        <div class="sub">Status for NLU (8000) & Composer (8002) — this page on 8006 (timestamps in ms)</div>
      </div>
      <div class="actions">
        <button id="btnRefresh">Refresh</button>
        <button id="btnAuto" data-on="1">Stop Auto</button>
      </div>
    </header>

    <div class="grid">
      <section class="card" id="card-nlu">
        <div class="row">
          <h2 class="title">NLU API</h2>
        <span id="nlu-badge" class="tag warn">loading…</span>
        </div>
        <div class="kvs" id="nlu-kv"></div>
        <div class="hr"></div>
        <div>
          <h3 style="margin:0 0 8px">Recent Requests</h3>
          <div id="nlu-req" style="overflow-x:auto;"></div>
        </div>
      </section>

      <section class="card" id="card-comp">
        <div class="row">
          <h2 class="title">Composer API</h2>
          <span id="comp-badge" class="tag warn">loading…</span>
        </div>
        <div class="kvs" id="comp-kv"></div>
        <div class="hr"></div>
        <div>
          <h3 style="margin:0 0 8px">Recent Requests</h3>
          <div id="comp-req" style="overflow-x:auto;"></div>
        </div>
      </section>
    </div>

    <footer>Last update: <span id="ts">-</span> • Auto-refresh every 5s</footer>
  </div>

<script>
let timer=null;

/** ✅ 1. Udpated badge logic */
function badge(el, health, reachable){
  if(!reachable){ 
    el.className="tag bad"; 
    el.textContent="DOWN"; 
    return; 
  }
  if (!health) {
    el.className="tag bad"; 
    el.textContent="ERROR"; 
    return;
  }
  // health is present
  if (health.model_loaded === true) {
     el.className="tag ok"; 
     el.textContent="OK";
  } else if (health.model_loaded === false) {
     el.className="tag warn"; 
     el.textContent="LOADING...";
  } else {
     // Fallback for older health check
     el.className = "tag " + (health.ok ? "ok" : "bad");
     el.textContent = health.ok ? "OK" : "ERROR";
  }
}

function kv(el, health){
  if(!health){ el.textContent = "No health data"; return; }
  
  /** ✅ 4. Uptime in seconds */
  let upt = "-";
  if (health.uptime_ms) {
    const s = (health.uptime_ms / 1000).toFixed(1);
    upt = `${s} s <span class="sub-text">(${health.uptime_ms} ms)</span>`;
  }
  
  const lat = health.latency_ms || {};
  const html = `
    <div><b>model</b>: <span class="mono">${health.model_name||"-"}</span></div>
    ${health.callback_set !== undefined ? `<div><b>callback</b>: <span class="mono">${health.callback_set ? "set" : "not set"}</span></div>` : ""}
    <div><b>uptime</b>: <span class="mono">${upt}</span></div>
    <div><b>requests</b>: <span class="mono">${(health.counters&&health.counters.requests)||0}</span>
        • <b>errors</b>: <span class="mono">${(health.counters&&health.counters.errors)||0}</span></div>
    <div><b>latency</b>: <span class="mono">avg ${lat.avg||0} ms</span>
        • <span class="mono">min ${lat.min||0} ms</span>
        • <span class="mono">max ${lat.max||0} ms</span></div>
    ${health.last_error ? `<div><b>last error</b>: <span class="mono">${health.last_error}</span></div>` : ""}
  `;
  el.innerHTML = html;
}

function renderRequests(el, stats, isNLU){
  const items = (stats && stats.recent_requests) ? stats.recent_requests : [];
  if(!items.length){ el.innerHTML = "<div class='sub'>No recent requests</div>"; return; }

  let html = `<table>
    <thead>
      <tr>
        <th>Time</th>
        <th>Status</th>
        <th>Latency</th>
        ${isNLU ? "<th>Callback</th>" : ""}
        <th>Input / Response (JSON)</th>
      </tr>
    </thead>
    <tbody>`;

  for(const it of items){
    const t = it.start_ms || 0;
    
    /** ✅ 2. Readable time */
    const timeStr = new Date(t).toLocaleTimeString('en-US', { hour12: false });
    
    const st = it.status === "ok" ? `<span class="status-ok">ok</span>` : `<span class="status-error">${it.status||"error"}</span>`;
    
    /** ✅ 3. Latency in seconds */
    let lat = "-";
    if (it.latency_ms != null) {
      const s = (it.latency_ms / 1000).toFixed(2);
      lat = `${s} s <span class="sub-text">(${it.latency_ms} ms)</span>`;
    }

    let cb = "";
    if(isNLU){
      const c = it.callback || {};
      const s = c.status || "pending";
      
      /** ✅ 5. Callback 'skipped' fix */
      let tone = "status-error"; // default red
      if (s === "sent") { tone = "status-ok"; } // green
      else if (s === "pending") { tone = ""; } // neutral
      else if (s === "skipped") { tone = "status-neutral"; } // gray
      // "failed" and "error" remain red
      
      cb = `<td><span class="${tone}">${s}</span>${c.status_code?` • ${c.status_code}`:""}${c.reason?`<details><summary>Reason</summary>${c.reason}</details>`:""}</td>`;
    }
    
    const inputJson = JSON.stringify(it.input, null, 2);
    const respJson  = JSON.stringify(it.response, null, 2);

    html += `<tr>
      <td><span class="mono" title="${t}">${timeStr}</span></td>
      <td>${st}</td>
      <td><span class="mono">${lat}</span></td>
      ${isNLU ? cb : ""}
      <td>
        <details><summary>Input</summary><pre>${inputJson}</pre></details>
        <details><summary>Response</summary><pre>${respJson}</pre></details>
      </td>
    </tr>`;
  }
  html += `</tbody></table>`;
  el.innerHTML = html;
}

async function load(){
  try{
    const res = await fetch("/api/summary");
    const data = await res.json();

    const nlu = data.services.nlu_api;
    const comp = data.services.composer_api;

    /** ✅ 1. Pass full health object to badge */
    badge(document.getElementById("nlu-badge"), nlu.health, nlu.reachable);
    kv(document.getElementById("nlu-kv"), nlu.health);
    renderRequests(document.getElementById("nlu-req"), nlu.stats, true);

    badge(document.getElementById("comp-badge"), comp.health, comp.reachable);
    kv(document.getElementById("comp-kv"), comp.health);
    renderRequests(document.getElementById("comp-req"), comp.stats, false);

    // generated_at now already ms; no *1000
    document.getElementById("ts").textContent = new Date(data.generated_at).toLocaleString();
  }catch(e){
    console.error(e);
  }
}

function startAuto(){
  if(timer) clearInterval(timer);
  timer = setInterval(load, 5000);
}

document.getElementById("btnRefresh").addEventListener("click", load);
document.getElementById("btnAuto").addEventListener("click", (ev)=>{
  const on = ev.target.getAttribute("data-on")==="1";
  if(on){ clearInterval(timer); ev.target.textContent="Start Auto"; ev.target.setAttribute("data-on","0"); }
  else { startAuto(); ev.target.textContent="Stop Auto"; ev.target.setAttribute("data-on","1"); }
});

load(); startAuto();
</script>
</body></html>
    """)

if __name__ == "__main__":
    # Note: reload=True is fine for the monitor, 
    # as it loads no models and starts instantly.
    uvicorn.run("monitor_app:app", host="0.0.0.0", port=MONITOR_PORT, log_level="info", reload=True)