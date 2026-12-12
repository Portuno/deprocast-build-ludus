"""Panel web de Ludus. Va embebido en un módulo Python para que viaje siempre con la función."""

HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ludus</title>
<style>
  :root { --bg:#f6f5f2; --card:#fff; --ink:#1d1d1b; --muted:#6b6a66; --line:#e3e1dc; --ok:#1f7a4d; --bad:#b3261e; --warn:#8a5a00; --accent:#3b4cca; }
  @media (prefers-color-scheme: dark) { :root { --bg:#161615; --card:#201f1d; --ink:#eceae5; --muted:#9a988f; --line:#34332f; --warn:#e0a537; --accent:#8b97ff; } }
  * { box-sizing:border-box } body { margin:0; font:15px/1.5 system-ui, sans-serif; background:var(--bg); color:var(--ink) }
  header { display:flex; gap:10px; align-items:center; padding:12px 20px; border-bottom:1px solid var(--line); flex-wrap:wrap }
  h1 { font-size:18px; margin:0 } nav { display:flex; gap:4px; margin-right:auto; flex-wrap:wrap }
  nav button { border:none; background:none; color:var(--muted) } nav button.on { color:var(--ink); background:var(--card); border:1px solid var(--line) }
  main { max-width:900px; margin:0 auto; padding:20px }
  button, select, input, textarea { font:inherit; padding:6px 12px; border-radius:8px; border:1px solid var(--line); background:var(--card); color:var(--ink) }
  button { cursor:pointer } button.primary { background:var(--accent); border-color:var(--accent); color:#fff }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:14px }
  .meta { color:var(--muted); font-size:13px; display:flex; gap:10px; flex-wrap:wrap; align-items:center }
  .ok { color:var(--ok) } .bad { color:var(--bad) }
  textarea { width:100%; min-height:90px; margin:8px 0; background:var(--bg) }
  .row { display:flex; gap:8px; flex-wrap:wrap; align-items:center } .approve { border-color:var(--ok) } .reject { border-color:var(--bad) }
  #kill.on { background:var(--bad); color:#fff; border-color:var(--bad) } .empty { color:var(--muted); text-align:center; padding:40px }
  .banner { background:var(--card); border:1px solid var(--warn); color:var(--warn); border-radius:10px; padding:8px 12px; margin-bottom:14px; font-size:13px }
  .chip { display:inline-flex; gap:6px; align-items:center; border:1px solid var(--line); border-radius:999px; padding:3px 10px; font-size:13px }
  label { display:block; font-size:13px; color:var(--muted); margin-top:10px } input[type=text], input[type=url], select.full { width:100% }
  pre { white-space:pre-wrap; font-size:12px; color:var(--muted); margin:4px 0 0 }
</style>
</head>
<body>
<header>
  <h1>🏛 Ludus</h1>
  <nav id="tabs">
    <button data-tab="drafts" class="on">Borradores</button>
    <button data-tab="idea">Nueva idea</button>
    <button data-tab="personas">Personajes</button>
    <button data-tab="audit">Auditoría</button>
  </nav>
  <button id="kill">Kill switch</button>
  <button id="token">Token</button>
</header>
<main>
  <div id="banners"></div>
  <section id="drafts">
    <div class="row" style="margin-bottom:14px">
      <select id="view"><option value="">Todos</option><option value="pending_review">Pendientes</option><option value="shadowed">Shadow</option>
        <option value="ready_manual">Listos para publicar a mano</option><option value="published">Publicados</option>
        <option value="rejected">Rechazados</option><option value="expired">Caducados</option></select>
      <button id="reload">Actualizar</button>
    </div>
    <div id="list"></div>
  </section>
  <section id="idea" hidden>
    <div class="card">
      <label>Personaje</label><select id="ev-persona" class="full"></select>
      <label>Idea o evento</label><textarea id="ev-idea" placeholder="Qué querés que el personaje cuente"></textarea>
      <label>Fuente (URL, opcional)</label><input id="ev-url" type="url" placeholder="https://…">
      <label>Dato de la fuente (opcional)</label><input id="ev-fact" type="text">
      <label>Canales</label><div id="ev-channels" class="row"></div>
      <div class="row" style="margin-top:14px"><button class="primary" id="ev-send">Generar borradores</button><span id="ev-msg" class="meta"></span></div>
    </div>
  </section>
  <section id="personas" hidden><div id="plist"></div></section>
  <section id="audit" hidden><div id="alist"></div></section>
</main>
<script>
const $ = s => document.querySelector(s);
const tok = () => localStorage.getItem("ludus_token") || "";
const MODES = ["SHADOW", "SUPERVISED", "AUTONOMOUS", "PAUSED"];
let personas = [];
async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: "Bearer " + tok() } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : (JSON.stringify(j.detail) || r.status));
  return j;
}
function el(tag, props = {}, ...kids) { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; }
function show(tab) {
  for (const b of document.querySelectorAll("#tabs button")) b.classList.toggle("on", b.dataset.tab === tab);
  for (const s of document.querySelectorAll("main section")) s.hidden = s.id !== tab;
  ({ drafts: loadDrafts, idea: loadIdea, personas: loadPersonas, audit: loadAudit })[tab]();
}
const fail = (box, e) => box.replaceChildren(el("p", { className: "empty", textContent: "Error: " + e.message }));

async function loadStatus() {
  try {
    const st = await api("/status");
    $("#kill").classList.toggle("on", st.kill_switch);
    const b = [];
    if (st.llm === "simulado") b.push("LLM simulado: los textos son de demostración. Configurá LUDUS_LLM_BASE_URL para usar un modelo real.");
    if (st.storage_ephemeral) b.push("Almacenamiento temporal: los datos viven en /tmp y se borran cuando Vercel reinicia la función.");
    if (!st.auth) b.push("Sin LUDUS_ADMIN_TOKEN: cualquiera con la URL puede operar este panel.");
    $("#banners").replaceChildren(...b.map(t => el("div", { className: "banner", textContent: t })));
  } catch (e) { $("#banners").replaceChildren(el("div", { className: "banner", textContent: "Sin acceso: " + e.message + ". Usá el botón Token." })); }
}

async function loadDrafts() {
  const list = $("#list"); list.replaceChildren();
  let drafts;
  try { drafts = await api("/drafts?status=" + $("#view").value); } catch (e) { return fail(list, e); }
  if (!drafts.length) { list.append(el("p", { className: "empty", textContent: "Todavía no hay borradores. Probá en «Nueva idea»." })); return; }
  for (const d of drafts) {
    const v = d.verdict;
    const ta = el("textarea", { value: d.body.join("\n---\n"), readOnly: d.status !== "pending_review" });
    const meta = el("div", { className: "meta" },
      el("b", { textContent: d.persona_id }), el("span", { className: "chip", textContent: d.channel }), el("span", { textContent: d.mode }),
      el("span", { className: v.passed ? "ok" : "bad", textContent: `${v.by}: ${v.passed ? "OK" : "FALLA"} ${v.score.toFixed(2)}` }),
      el("span", { textContent: v.violations.join(", ") }), el("span", { className: "chip", textContent: d.status }));
    const send = async (decision, withBody) => {
      const body = { decision, actor: "panel" };
      if (withBody) body.body = ta.value.split("\n---\n");
      if (decision === "reject" && d.status === "pending_review") body.feedback = prompt("Motivo (opcional):") || "";
      try { await api(`/reviews/${d.id}/decision`, { method: "POST", body: JSON.stringify(body) }); loadDrafts(); loadStatus(); }
      catch (e) { alert(e.message); }
    };
    const actions = el("div", { className: "row" });
    if (d.status === "pending_review") {
      const edited = () => ta.value !== d.body.join("\n---\n");
      actions.append(el("button", { className: "approve", textContent: "Aprobar", onclick: () => send(edited() ? "edit" : "approve", edited()) }),
                     el("button", { className: "reject", textContent: "Rechazar", onclick: () => send("reject") }));
    } else if (d.status === "shadowed") {
      actions.append(el("span", { className: "meta", textContent: d.human_label ? "Etiqueta: " + d.human_label + " · cambiar:" : "¿Lo habrías publicado?" }),
                     el("button", { className: "approve", textContent: "Sí", onclick: () => send("approve") }),
                     el("button", { className: "reject", textContent: "No", onclick: () => send("reject") }));
    }
    if (v.rationale) actions.append(el("span", { className: "meta", textContent: "Auditor: " + v.rationale }));
    list.append(el("div", { className: "card" }, meta, ta, actions));
  }
}

async function fetchPersonas() { personas = await api("/personas"); return personas; }

async function loadIdea() {
  try { await fetchPersonas(); } catch (e) { $("#ev-msg").textContent = e.message; return; }
  const sel = $("#ev-persona"); const prev = sel.value;
  sel.replaceChildren(...personas.map(p => el("option", { value: p.id, textContent: `${p.name} (${p.mode})` })));
  if (prev) sel.value = prev;
  renderChannels();
}
function renderChannels() {
  const p = personas.find(x => x.id === $("#ev-persona").value);
  const box = $("#ev-channels"); box.replaceChildren();
  if (!p) return;
  for (const [ch, c] of Object.entries(p.channels).filter(([, c]) => c.enabled)) {
    box.append(el("label", { className: "chip" }, el("input", { type: "checkbox", checked: true, value: ch }), ch));
  }
}
$("#ev-persona").onchange = renderChannels;
$("#ev-send").onclick = async () => {
  const idea = $("#ev-idea").value.trim();
  if (!idea) { $("#ev-msg").textContent = "Escribí una idea."; return; }
  const url = $("#ev-url").value.trim(), fact = $("#ev-fact").value.trim();
  const channels = [...document.querySelectorAll("#ev-channels input:checked")].map(i => i.value);
  const body = { persona_id: $("#ev-persona").value, idea, channels, sources: url ? [{ url, title: "", facts: fact ? [fact] : [] }] : [] };
  $("#ev-msg").textContent = "Generando…";
  try {
    const out = await api("/events", { method: "POST", body: JSON.stringify(body) });
    $("#ev-msg").textContent = out.length ? `${out.length} borrador(es) creados.` : "No se generó nada (kill switch, personaje en pausa o presupuesto agotado).";
    if (out.length) { $("#ev-idea").value = ""; $("#view").value = ""; setTimeout(() => show("drafts"), 600); }
  } catch (e) { $("#ev-msg").textContent = "Error: " + e.message; }
};

async function loadPersonas() {
  const box = $("#plist"); box.replaceChildren();
  try { await fetchPersonas(); } catch (e) { return fail(box, e); }
  box.append(el("div", { className: "row", style: "margin-bottom:14px" },
    el("button", { textContent: "Sincronizar carpeta tenants/", onclick: async () => { try { const r = await api("/personas/sync", { method: "POST" }); alert("Cargados: " + r.loaded.join(", ") + (Object.keys(r.errors).length ? "\nErrores: " + JSON.stringify(r.errors) : "")); loadPersonas(); } catch (e) { alert(e.message); } } })));
  for (const p of personas) {
    let ag = {};
    try { ag = await api(`/personas/${p.id}/agreement`); } catch {}
    const mode = el("select", {}, ...MODES.map(m => el("option", { value: m, textContent: m, selected: m === p.mode })));
    mode.onchange = async () => {
      try { await api(`/personas/${p.id}/mode`, { method: "POST", body: JSON.stringify({ mode: mode.value, actor: "panel" }) }); }
      catch (e) { alert("No se puede: " + e.message); }
      loadPersonas();
    };
    const chans = el("div", { className: "row" });
    for (const [ch, c] of Object.entries(p.channels)) {
      const en = el("input", { type: "checkbox", checked: c.enabled, title: "habilitado" });
      const dis = el("input", { type: "checkbox", checked: c.profile_disclosed, title: "perfil declarado como ficción/IA" });
      const save = async () => {
        const np = structuredClone(p); np.channels[ch].enabled = en.checked; np.channels[ch].profile_disclosed = dis.checked;
        try { await api(`/personas/${p.id}`, { method: "PUT", body: JSON.stringify(np) }); } catch (e) { alert(e.message); }
        loadPersonas();
      };
      en.onchange = save; dis.onchange = save;
      chans.append(el("span", { className: "chip" }, el("b", { textContent: ch }), en, "activo", dis, "bio declarada"));
    }
    box.append(el("div", { className: "card" },
      el("div", { className: "row" }, el("h3", { textContent: p.name, style: "margin:0" }), el("span", { className: "meta", textContent: p.id }), mode),
      el("p", { className: "meta", textContent: `Acuerdo auditor/humano: ${ag.labeled ?? 0} etiquetados, ${Math.round((ag.agreement ?? 0) * 100)}% · tokens hoy: ${ag.tokens_today ?? 0}/${p.llm_daily_token_budget}` }),
      el("p", { className: "meta", textContent: "Sin «bio declarada», el canal queda en SHADOW aunque el personaje esté en otro modo. Reddit y foros nunca pasan de SUPERVISED." }),
      chans));
  }
}

async function loadAudit() {
  const box = $("#alist"); box.replaceChildren();
  let a; try { a = await api("/audit?limit=100"); } catch (e) { return fail(box, e); }
  box.append(el("p", { className: a.chain_ok ? "ok" : "bad", textContent: a.chain_ok ? "Cadena de auditoría íntegra." : "¡La cadena de auditoría no verifica!" }));
  for (const e of a.entries) {
    box.append(el("div", { className: "card", style: "padding:10px 14px" },
      el("div", { className: "meta" }, el("b", { textContent: e.action }), el("span", { textContent: e.actor }), el("span", { textContent: e.ts }), el("span", { textContent: e.ref || "" })),
      el("pre", { textContent: JSON.stringify(e.payload) })));
  }
}

$("#kill").onclick = async () => { const on = !$("#kill").classList.contains("on");
  if (!confirm(on ? "¿Detener toda generación y publicación?" : "¿Reactivar?")) return;
  try { await api("/killswitch", { method: "POST", body: JSON.stringify({ on, actor: "panel" }) }); } catch (e) { alert(e.message); }
  loadStatus(); };
$("#token").onclick = () => { const t = prompt("LUDUS_ADMIN_TOKEN", tok()); if (t !== null) { localStorage.setItem("ludus_token", t); loadStatus(); show("drafts"); } };
$("#view").onchange = loadDrafts; $("#reload").onclick = loadDrafts;
for (const b of document.querySelectorAll("#tabs button")) b.onclick = () => show(b.dataset.tab);
loadStatus(); show("drafts");
</script>
</body>
</html>
"""
