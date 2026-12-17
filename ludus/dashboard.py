"""Panel web de Ludus. Va embebido en un módulo Python para que viaje siempre con la función.

Todo el contenido de los personajes se pinta con textContent: las fichas pueden llegar
por MCP desde otros agentes y nunca se interpretan como HTML.
"""

HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ludus</title>
<style>
  :root {
    --bg:#0f0f13; --bg2:#16161c; --card:#1b1b22; --line:#2b2a33; --ink:#ece6d8; --muted:#9a968b; --faint:#6d6a63;
    --gold:#c9a227; --ok:#5fb889; --bad:#e0675c; --warn:#e3a843; --acc:#c9a227;
    --serif: "Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;
  }
  @media (prefers-color-scheme: light) {
    :root { --bg:#f4f0e6; --bg2:#ebe5d7; --card:#fffdf8; --line:#ddd5c4; --ink:#22201b; --muted:#6c675c; --faint:#8a8476; --ok:#2e7d55; --bad:#b3392f; --warn:#94620a; --gold:#8f6f0c; }
    .epi, .chapter .num { color:color-mix(in srgb, var(--c) 55%, #000) !important } body .mode.SHADOW { color:#6457b0 }
  }
  * { box-sizing:border-box }
  body { margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--ink) }
  a { color:inherit }
  header { position:sticky; top:0; z-index:5; display:flex; gap:18px; align-items:center; padding:12px 24px;
           background:color-mix(in srgb, var(--bg) 88%, transparent); backdrop-filter:blur(8px); border-bottom:1px solid var(--line); flex-wrap:wrap }
  .brand { font-family:var(--serif); letter-spacing:.32em; font-size:18px; text-decoration:none; color:var(--gold) }
  nav { display:flex; gap:2px; margin-right:auto; flex-wrap:wrap }
  nav a { text-decoration:none; color:var(--muted); padding:6px 12px; border-radius:8px; font-size:14px }
  nav a.on { color:var(--ink); background:var(--card) }
  main { max-width:1080px; margin:0 auto; padding:28px 24px 80px }
  button, select, input, textarea { font:inherit; color:var(--ink); background:var(--card); border:1px solid var(--line); border-radius:8px; padding:7px 12px }
  button { cursor:pointer } button:hover:not(:disabled) { border-color:var(--faint) } button:disabled { opacity:.35; cursor:not-allowed }
  button.primary { background:var(--acc); border-color:var(--acc); color:#16130a; font-weight:600 }
  button.danger { border-color:var(--bad); color:var(--bad) } button.on.danger { background:var(--bad); color:#fff }
  textarea { width:100%; min-height:90px; resize:vertical } input[type=text], input[type=url], input[type=password], textarea, select.full { width:100% }
  h1, h2, h3 { font-family:var(--serif); font-weight:500; margin:0 } h2 { font-size:28px } h3 { font-size:20px }
  .lede { color:var(--muted); margin:6px 0 24px; max-width:640px }
  .muted { color:var(--muted) } .faint { color:var(--faint); font-size:13px }
  .row { display:flex; gap:10px; flex-wrap:wrap; align-items:center }
  .card { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:18px }
  .banner { border:1px solid color-mix(in srgb, var(--warn) 55%, transparent); color:var(--warn); border-radius:10px; padding:8px 12px; margin-bottom:18px; font-size:13px }
  .banner ul { margin:0; padding-left:18px }
  .empty { color:var(--muted); text-align:center; padding:48px 0 }
  label.f { display:block; font-size:13px; color:var(--muted); margin:12px 0 4px }

  /* atrio */
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); gap:18px }
  .pcard { position:relative; overflow:hidden; display:flex; gap:16px; padding:18px; cursor:pointer; text-decoration:none; transition:transform .15s, border-color .15s }
  .pcard:hover { transform:translateY(-2px); border-color:var(--c) }
  .pcard::before { content:""; position:absolute; inset:0; background:radial-gradient(circle at 0% 0%, color-mix(in srgb, var(--c) 22%, transparent), transparent 60%); pointer-events:none }
  .pcard .name { font-family:var(--serif); font-size:21px; line-height:1.2 }
  .pcard .epi { font-family:var(--serif); font-style:italic; color:var(--c); font-size:14px; margin:2px 0 8px }
  .pcard .sum { color:var(--muted); font-size:14px; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden }
  .portrait { flex:none; width:84px; height:110px; border-radius:10px; background:color-mix(in srgb, var(--c) 14%, var(--bg2)); border:1px solid color-mix(in srgb, var(--c) 40%, var(--line)); display:grid; place-items:center; overflow:hidden }
  .portrait img { width:100%; height:100%; object-fit:cover; object-position:top }
  .portrait .glyph { font-family:var(--serif); font-size:40px; color:var(--c) }
  .portrait.big { width:200px; height:270px; border-radius:16px }
  .portrait.big .glyph { font-size:96px }
  .portrait.mini { width:36px; height:46px; border-radius:7px } .portrait.mini .glyph { font-size:18px }
  .mode { display:inline-flex; gap:6px; align-items:center; font-size:12px; border:1px solid var(--line); border-radius:999px; padding:2px 10px; color:var(--muted) }
  .mode i { width:7px; height:7px; border-radius:50%; background:currentColor }
  .mode.SHADOW { color:#a59ed6 } .mode.SUPERVISED { color:var(--warn) } .mode.AUTONOMOUS { color:var(--ok) } .mode.PAUSED { color:var(--faint) }
  .doors { display:flex; gap:5px; margin-top:10px; flex-wrap:wrap }
  .door { font-size:11px; padding:1px 7px; border-radius:5px; border:1px solid var(--line); color:var(--faint) }
  .door.live { color:var(--ok); border-color:color-mix(in srgb, var(--ok) 45%, transparent) }
  .door.half { color:var(--warn); border-color:color-mix(in srgb, var(--warn) 45%, transparent) }

  /* expediente */
  .hero { position:relative; display:flex; gap:28px; align-items:flex-start; padding:28px; border-radius:20px; overflow:hidden; flex-wrap:wrap }
  .hero::before { content:""; position:absolute; inset:0; background:radial-gradient(ellipse at 10% 0%, color-mix(in srgb, var(--c) 28%, transparent), transparent 65%); pointer-events:none }
  .hero > * { position:relative } .hero .info { flex:1; min-width:260px }
  .hero h2 { font-size:40px; line-height:1.1 } .hero .epi { font-family:var(--serif); font-style:italic; color:var(--c); font-size:19px; margin:4px 0 12px }
  .stats { display:flex; gap:22px; margin-top:18px; flex-wrap:wrap }
  .stat b { display:block; font-family:var(--serif); font-size:24px; font-weight:500 } .stat span { font-size:12px; color:var(--muted) }
  .tabs { display:flex; gap:4px; margin:26px 0 18px; border-bottom:1px solid var(--line); flex-wrap:wrap }
  .tabs button { border:none; background:none; color:var(--muted); border-bottom:2px solid transparent; border-radius:0; padding:8px 14px }
  .tabs button.on { color:var(--ink); border-bottom-color:var(--c) }
  .chapters { position:relative; margin-left:14px; padding-left:28px; border-left:1px solid color-mix(in srgb, var(--c) 45%, var(--line)) }
  .chapter { position:relative; margin-bottom:26px }
  .chapter .num { position:absolute; left:-46px; top:0; width:36px; height:36px; border-radius:50%; display:grid; place-items:center; font-family:var(--serif); background:var(--bg); border:1px solid var(--c); color:var(--c); font-size:14px }
  .chapter h3 { margin-bottom:6px } .chapter p { margin:0; max-width:680px }
  .quote { font-family:var(--serif); font-size:20px; line-height:1.4; border-left:3px solid var(--c); padding:4px 0 4px 18px; margin:0 0 18px }
  .tags { display:flex; gap:8px; flex-wrap:wrap } .tag { border:1px solid var(--line); border-radius:999px; padding:4px 12px; font-size:14px }
  .cols { display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:18px }
  .gate { display:grid; grid-template-columns:110px 1fr auto; gap:12px; align-items:center; padding:12px 0; border-bottom:1px solid var(--line) }
  .gate:last-child { border-bottom:none }
  .tl { border-left:1px solid var(--line); margin-left:8px; padding-left:20px }
  .tl .it { position:relative; margin-bottom:16px } .tl .it::before { content:""; position:absolute; left:-25px; top:8px; width:9px; height:9px; border-radius:50%; background:var(--c) }
  .ok { color:var(--ok) } .bad { color:var(--bad) } .warn { color:var(--warn) }
  .draft textarea { background:var(--bg2); margin:10px 0 }
  pre.code { background:var(--bg2); border:1px solid var(--line); border-radius:10px; padding:12px; overflow:auto; font-size:13px; white-space:pre-wrap; word-break:break-all }
  table { width:100%; border-collapse:collapse; font-size:14px } td, th { text-align:left; padding:10px 8px; border-bottom:1px solid var(--line); vertical-align:top } th { color:var(--muted); font-weight:500 }
  table.matrix th, table.matrix td { text-align:center; padding:8px 6px; font-size:13px } table.matrix th:first-child { text-align:left; min-width:150px }
  td.cell { cursor:pointer; border-radius:8px } td.cell:hover { background:var(--bg2) } td.cell .dot { font-size:18px; line-height:1 }
  details summary { cursor:pointer } details[open] summary { margin-bottom:8px }

  /* bots */
  body.wide main { max-width:1520px; padding-bottom:12px }
  .botshead { display:flex; align-items:baseline; gap:14px; flex-wrap:wrap; margin-bottom:10px }
  .botshead h2 { margin:0 } .botshead .lede { margin:0; font-size:14px; max-width:none }
  .botsview .banner { margin-bottom:10px }
  .bots { display:grid; grid-template-columns:220px minmax(0,1fr) 300px; gap:14px; align-items:stretch; min-height:420px }
  .bots > * { min-height:0 }
  .bots aside { display:flex; flex-direction:column; gap:4px; overflow:auto }
  .bots .ficha { overflow:auto }
  .botitem { display:flex; gap:10px; align-items:center; padding:8px; border-radius:12px; cursor:pointer; border:1px solid transparent; text-align:left; background:none; width:100% }
  .botitem.nuevo { justify-content:center; border:1px dashed var(--line); color:var(--muted); margin-bottom:6px }
  .botitem:hover { border-color:var(--line) } .botitem.on { background:var(--card); border-color:color-mix(in srgb, var(--c) 45%, var(--line)) }
  .botitem .portrait { width:38px; height:50px; border-radius:8px } .botitem .portrait .glyph { font-size:18px }
  .botitem .who { min-width:0 } .botitem .who b { font-family:var(--serif); font-weight:500; font-size:16px; display:block }
  .botitem .who small { color:var(--faint); display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
  .sdot { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--faint); margin-right:6px; vertical-align:middle }
  .sdot.trabajando { background:var(--ok); animation:pulse 1.2s infinite } .sdot.en_cola { background:var(--warn) }
  @keyframes pulse { 50% { opacity:.35 } }
  .chat { display:flex; flex-direction:column; padding:0; overflow:hidden }
  .chathead { padding:14px 18px; border-bottom:1px solid var(--line); display:flex; gap:12px; align-items:center }
  .chatlog { flex:1; overflow:auto; min-height:0; padding:16px 18px; display:flex; flex-direction:column; gap:10px }
  .toolgroup { align-self:flex-start; max-width:88%; font-size:12px; color:var(--faint); border-left:2px solid var(--line); padding-left:8px }
  .toolgroup > summary { cursor:pointer; list-style:none; padding:2px 0; user-select:none }
  .toolgroup > summary::-webkit-details-marker, .tool > summary::-webkit-details-marker { display:none }
  .toolgroup > summary::before { content:"▸ "; } .toolgroup[open] > summary::before { content:"▾ "; }
  .toolgroup .bad { color:var(--bad) }
  .tool { margin:4px 0 4px 10px } .tool > summary { cursor:pointer; list-style:none; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
  .tool > summary::before { content:"› "; } .tool[open] > summary::before { content:"⌄ "; }
  .tool pre { margin:4px 0 6px; padding:8px 10px; background:var(--bg2); border-radius:8px; white-space:pre-wrap; overflow-wrap:anywhere; max-height:300px; overflow:auto; font-size:12px; color:var(--muted) }
  .tool .k { color:var(--muted); font-weight:600; margin-top:4px }
  .msg { max-width:82%; padding:9px 13px; border-radius:14px; white-space:pre-wrap; overflow-wrap:anywhere }
  .msg.user { align-self:flex-end; background:color-mix(in srgb, var(--gold) 16%, var(--card)); border-bottom-right-radius:4px }
  .msg.bot { align-self:flex-start; background:var(--bg2); border-bottom-left-radius:4px }
  .msg.peer { align-self:flex-start; border:1px dashed var(--line); background:none }
  .msg.herramienta { align-self:flex-start; font-size:12px; color:var(--faint); padding:0 4px }
  .msg.sistema { align-self:center; color:var(--warn); font-size:13px; text-align:center }
  .msg.opciones { align-self:flex-start; background:var(--bg2); border:1px solid color-mix(in srgb, var(--gold) 45%, var(--line)) }
  .msg.permiso { align-self:flex-start; background:var(--bg2); border:1px solid color-mix(in srgb, var(--warn) 60%, var(--line)); max-width:88% }
  .msg.permiso pre { margin:8px 0; padding:8px 10px; background:var(--card); border-radius:8px; white-space:pre-wrap; overflow-wrap:anywhere; max-height:220px; overflow:auto; font-size:12.5px }
  .msg.radar { align-self:flex-start; background:var(--bg2); border:1px solid var(--line); max-width:92% }
  .msg.radar .ritem { margin-top:10px; padding-top:10px; border-top:1px solid var(--line) }
  .msg.radar .ritem.hecho, .msg.radar .ritem.saltado { opacity:.55 }
  .msg.radar pre { margin:6px 0; padding:8px 10px; background:var(--card); border-radius:8px; white-space:pre-wrap; overflow-wrap:anywhere; font-size:12.5px }
  .msg.radar .row { margin-top:6px; gap:6px; flex-wrap:wrap } .msg.radar button { padding:4px 10px; font-size:13px }
  .msg.permiso .row { margin-top:6px; gap:6px } .msg.permiso button { padding:4px 10px; font-size:13px }
  .msg.reanudar { align-self:center; font-size:12px; color:var(--faint); padding:0 }
  .msg.rutina { align-self:flex-end; border:1px dashed color-mix(in srgb, var(--gold) 60%, var(--line)); background:none }
  .msg.rutina .rtag { display:block; font-size:12px; color:var(--gold); margin-bottom:3px }
  .ficha h4 { margin:18px 0 6px; font-family:var(--serif); font-weight:500; font-size:17px; display:flex; justify-content:space-between; align-items:baseline }
  .ficha .item { border-top:1px solid var(--line); padding:8px 0; font-size:14px }
  .ficha .item b { font-weight:600 } .ficha .item .row { gap:6px; margin-top:6px } .ficha .item button { padding:3px 9px; font-size:12px }
  .ficha .item.propuesta { border-left:3px solid var(--warn); padding-left:8px }
  .ficha .file { display:flex; justify-content:space-between; gap:8px; align-items:center; font-size:13px; border-top:1px solid var(--line); padding:5px 0 }
  .ficha .file a { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; cursor:pointer }
  .ficha .file button { padding:2px 7px; font-size:12px }
  dialog.nuevo { width:min(640px, 94vw); max-height:90vh; border:1px solid var(--line); border-radius:14px; background:var(--card); color:inherit; padding:18px 22px }
  dialog.nuevo::backdrop { background:rgba(0,0,0,.55) }
  .gate .conectar { margin:12px 0 4px; padding:10px 12px; border:1px solid var(--line); border-radius:10px; background:rgba(255,255,255,.4) }
  .gate details.cfg { grid-column:1 / -1; margin-top:4px } .gate details.cfg .two { display:grid; grid-template-columns:1fr 1fr; gap:0 14px }
  pre.secret { background:var(--bg2); padding:8px 10px; border-radius:8px; font-size:12.5px; white-space:pre-wrap; overflow-wrap:anywhere }
  dialog.visor { width:min(860px, 92vw); max-height:86vh; border:1px solid var(--line); border-radius:14px; background:var(--card); color:inherit; padding:0 }
  dialog.visor::backdrop { background:rgba(0,0,0,.55) }
  dialog.visor header { display:flex; justify-content:space-between; gap:10px; align-items:center; padding:12px 16px; border-bottom:1px solid var(--line) }
  dialog.visor pre { margin:0; padding:16px; overflow:auto; max-height:70vh; white-space:pre-wrap; overflow-wrap:anywhere; font-size:13px }
  .msg .meta { display:block; font-size:11px; color:var(--faint); margin-top:4px }
  .msg.opciones .row { margin-top:8px } .msg.opciones button.on { background:var(--acc); color:#16130a; border-color:var(--acc) }
  .composer { border-top:1px solid var(--line); padding:12px; display:flex; gap:8px; align-items:flex-end }
  .composer textarea { min-height:46px; max-height:200px }
  .typing { font-size:13px; color:var(--muted); padding:0 18px 8px; min-height:20px }
  .ficha .kv { display:flex; justify-content:space-between; gap:8px; font-size:14px; padding:3px 0 } .ficha .kv span:first-child { color:var(--muted) }
  .meter { height:6px; border-radius:4px; background:var(--bg2); overflow:hidden; margin:4px 0 10px } .meter i { display:block; height:100%; background:var(--ok) }
  .meter i.warn { background:var(--warn) } .meter i.bad { background:var(--bad) }
  @media (max-width:980px) { .bots { grid-template-columns:1fr; height:auto !important } .chat { height:72vh } .bots .ficha { overflow:visible } .bots aside { flex-direction:row; overflow-x:auto } .botitem { width:auto; flex:none } .botitem .who small { display:none } }
  @media (max-width:640px) { header { position:static; padding:12px 16px; gap:10px } main { padding:18px 14px 60px } .hero { padding:18px } .hero h2 { font-size:30px } .portrait.big { width:140px; height:190px } .gate { grid-template-columns:1fr } }
</style>
</head>
<body>
<header>
  <a class="brand" href="#/">LUDUS</a>
  <nav id="nav">
    <a href="#/" data-r="">Atrio</a>
    <a href="#/bots" data-r="bots">Bots</a>
    <a href="#/borradores" data-r="borradores">Borradores <span id="npend" class="faint"></span></a>
    <a href="#/conexiones" data-r="conexiones">Conexiones</a>
    <a href="#/plan" data-r="plan">Plan</a>
    <a href="#/computer" data-r="computer">Computer</a>
    <a href="#/auditoria" data-r="auditoria">Auditoría</a>
    <a href="#/sistema" data-r="sistema">Sistema</a>
  </nav>
  <button id="kill" class="danger" title="Detiene toda generación y publicación">Kill switch</button>
  <button id="token">Token</button>
</header>
<main>
  <div id="banners"></div>
  <div id="view"></div>
</main>
<script>
const $ = s => document.querySelector(s);
const tok = () => localStorage.getItem("ludus_token") || "";
const MODES = { SHADOW: "En las sombras", SUPERVISED: "Bajo tutela", AUTONOMOUS: "Por su cuenta", PAUSED: "En reposo" };
const MODE_HELP = { SHADOW: "Escribe y se autoevalúa, pero nunca publica.", SUPERVISED: "Cada borrador espera tu aprobación.",
  AUTONOMOUS: "Publica solo si pasa reglas y auditor; si duda, te pregunta.", PAUSED: "No hace nada." };
const STATUS = { pending_review: "Pendiente", shadowed: "En las sombras", ready_manual: "Listo para publicar a mano", published: "Publicado",
  rejected: "Rechazado", expired: "Caducado", failed: "Falló", retracted: "Retirado" };
const ROMAN = ["I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII"];
let state = { personas: [], status: {} };

async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", Authorization: "Bearer " + tok() } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : (j.detail ? JSON.stringify(j.detail) : "HTTP " + r.status));
  return j;
}
// append/replaceChildren nativos escriben «null» si les llega un hueco: acá se ignoran, como en el().
for (const P of [Element.prototype, DocumentFragment.prototype]) for (const m of ["append", "prepend", "replaceChildren"]) {
  const orig = P[m]; P[m] = function (...k) { return orig.apply(this, k.filter(x => x !== null && x !== undefined && x !== false)); };
}
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else if (k.startsWith("--")) e.style.setProperty(k, v);
    else if (k === "class") e.className = v;
    else e[k] = v;
  }
  e.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return e;
}
const color = p => (p.appearance && /^#[0-9a-f]{3,8}$/i.test(p.appearance.color)) ? p.appearance.color : "#c9a227";
function portrait(p, size = "") {
  const a = p.appearance || {}, box = el("div", { class: "portrait " + size, "--c": color(p) });
  let src = "";
  if (a.portrait && /^https:\/\//.test(a.portrait)) src = a.portrait;
  else if (a.portrait && /^[a-z0-9_]+$/.test(a.portrait)) src = "/retratos/" + a.portrait + ".svg";
  if (src) { const img = el("img", { src, alt: p.name }); img.onerror = () => img.replaceWith(glyph(p)); box.append(img); }
  else box.append(glyph(p));
  return box;
}
const glyph = p => el("span", { class: "glyph", textContent: (p.appearance && p.appearance.glyph) || p.name.split(/\s+/).map(w => w[0]).slice(0, 2).join("") });
const modeBadge = m => el("span", { class: "mode " + m, title: MODE_HELP[m] || "" }, el("i"), MODES[m] || m);
function doors(p) {
  return el("div", { class: "doors" }, Object.entries(p.channels).filter(([, c]) => c.enabled).map(([ch, c]) =>
    el("span", { class: "door " + (c.profile_disclosed ? "live" : "half"), title: c.profile_disclosed ? "bio declarada" : "falta declarar la ficción en la bio: queda en las sombras", textContent: ch })));
}
const fail = e => el("p", { class: "empty", textContent: "Error: " + e.message });
function mediaImg(src) {
  if (!/^(https:\/\/|\/media\/[a-f0-9]+\.jpg$)/.test(src)) return null;
  return el("img", { src, alt: "Imagen de la publicación", loading: "lazy", style: { width: "220px", maxWidth: "100%", borderRadius: "10px", border: "1px solid var(--line)", margin: "8px 0", display: "block" } });
}
const imageOf = d => d.media ? (d.media.image_url || (d.media.card ? `/media/${d.id}.jpg` : null)) : null;

async function loadStatus() {
  try {
    const st = state.status = await api("/status");
    $("#kill").classList.toggle("on", st.kill_switch);
    $("#kill").textContent = st.kill_switch ? "Kill switch ACTIVO" : "Kill switch";
    $("#npend").textContent = st.pending ? "· " + st.pending : "";
    const b = [];
    if (st.mudado) b.push("Este Ludus se mudó a tu compu (" + st.mudado.slice(0, 16).replace("T", " ") + " UTC) y quedó apagado. Si querés volver a usarlo acá, apagá el kill switch.");
    else if (st.kill_switch) b.push("Kill switch activo: ningún personaje genera ni publica.");
    if (st.llm === "simulado") b.push("LLM simulado: los textos son de demostración. Configurá LUDUS_LLM_BASE_URL para usar un modelo real.");
    if (st.storage_ephemeral) b.push("Almacenamiento temporal: la base está en /tmp y se borra con cada reinicio (chats, rutinas, archivos y borradores). En NaN, montá un disco en /data. La ficha permanente de cada personaje vive en tenants/*.json.");
    if (!st.auth) b.push("Sin LUDUS_ADMIN_TOKEN: cualquiera con la URL puede operar este panel y el MCP.");
    $("#banners").replaceChildren(...(b.length ? [el("div", { class: "banner" }, el("ul", {}, b.map(t => el("li", { textContent: t }))))] : []));
  } catch (e) { $("#banners").replaceChildren(el("div", { class: "banner", textContent: "Sin acceso: " + e.message + ". Usá el botón Token." })); }
}

/* ---------- Atrio ---------- */
async function viewAtrio(v) {
  let ps; try { ps = state.personas = await api("/personas"); } catch (e) { return v.append(fail(e)); }
  v.append(el("h2", { textContent: "Los personajes" }),
    el("p", { class: "lede", textContent: "Cada uno con su historia, su voz y sus puertas al mundo. Entrá a su expediente para leerlo, encargarle algo o ver qué escribió." }));
  v.append(el("button", { textContent: "+ Nuevo Bot", style: { marginBottom: "16px" }, onclick: nuevoBot }));
  if (!ps.length) return v.append(el("p", { class: "empty", textContent: "No hay personajes: creá uno, o sincronizá tenants/ desde Sistema." }));
  v.append(el("div", { class: "grid" }, ps.map(p => el("a", { class: "card pcard", href: "#/p/" + p.id, "--c": color(p) },
    portrait(p),
    el("div", {}, el("div", { class: "name", textContent: p.name }), p.epithet ? el("div", { class: "epi", textContent: p.epithet }) : null,
      modeBadge(p.mode), el("p", { class: "sum", textContent: p.summary || "Sin resumen todavía." }), doors(p))))));
}

/* ---------- Expediente ---------- */
async function viewPersona(v, pid, tab = "historia") {
  let f; try { f = await api("/personas/" + pid); } catch (e) { return v.append(fail(e)); }
  const p = f.persona, c = color(p);
  const modeSel = el("select", {}, Object.keys(MODES).map(m => el("option", { value: m, textContent: MODES[m] + " · " + m, selected: m === p.mode })));
  modeSel.onchange = async () => {
    try { await api(`/personas/${pid}/mode`, { method: "POST", body: JSON.stringify({ mode: modeSel.value, actor: "panel" }) }); }
    catch (e) { alert("No se puede: " + e.message); }
    route();
  };
  let drafts = []; try { drafts = await api("/personas/" + pid + "/diario?limit=200"); } catch {}
  const count = s => drafts.filter(d => d.estado === s).length;
  v.append(el("div", { class: "card hero", "--c": c },
    portrait(p, "big"),
    el("div", { class: "info" },
      el("h2", { textContent: p.name }), p.epithet ? el("div", { class: "epi", textContent: p.epithet }) : null,
      el("div", { class: "row" }, modeBadge(p.mode), modeSel,
        p.bot && p.bot.activo ? el("a", { href: "#/bots/" + p.id, textContent: "Su Bot →" })
          : el("button", { textContent: "Activar su Bot", onclick: async e => {
              e.target.disabled = true;
              try { const np = (await api("/personas/" + pid)).persona; np.bot = { ...np.bot, activo: true };
                    await api("/personas/" + pid, { method: "PUT", body: JSON.stringify(np) }); location.hash = "#/bots/" + pid; }
              catch (err) { alert(err.message); e.target.disabled = false; } } })),
      el("p", { class: "faint", textContent: MODE_HELP[p.mode] }),
      el("p", { textContent: p.summary || "" }),
      p.origin ? el("p", { class: "muted", textContent: "Origen · " + p.origin }) : null,
      el("div", { class: "stats" },
        el("div", { class: "stat" }, el("b", { textContent: drafts.length }), el("span", { textContent: "borradores" })),
        el("div", { class: "stat" }, el("b", { textContent: count("published") + count("ready_manual") }), el("span", { textContent: "publicados" })),
        el("div", { class: "stat" }, el("b", { textContent: count("pending_review") }), el("span", { textContent: "esperan tu firma" })),
        el("div", { class: "stat" }, el("b", { textContent: f.agreement.labeled ? Math.round(f.agreement.agreement * 100) + "%" : "—" }), el("span", { textContent: `acuerdo con el auditor (${f.agreement.labeled})` })),
        el("div", { class: "stat" }, el("b", { textContent: f.tokens_today }), el("span", { textContent: "tokens hoy / " + p.llm_daily_token_budget }))))));

  const TABS = { historia: "Historia", voz: "Voz", memoria: "Memoria", puertas: "Puertas", diario: "Diario", encargo: "Encargar", ficha: "Ficha y fuentes" };
  const body = el("div");
  v.append(el("div", { class: "tabs", "--c": c }, Object.entries(TABS).map(([k, t]) =>
    el("button", { class: k === tab ? "on" : "", textContent: t, onclick: () => { location.hash = `#/p/${pid}/${k}`; } }))), body);
  ({ historia: tabHistoria, voz: tabVoz, memoria: tabMemoria, puertas: tabPuertas, diario: tabDiario, encargo: tabEncargo, ficha: tabFicha })[tab](body, p, f, drafts);
}

function tabHistoria(b, p) {
  if (!p.backstory.length) b.append(el("p", { class: "empty", textContent: "Su historia todavía no está escrita. Agregá capítulos en «backstory» de su ficha." }));
  else b.append(el("div", { class: "chapters", "--c": color(p) }, p.backstory.map((ch, i) =>
    el("div", { class: "chapter" }, el("span", { class: "num", textContent: ROMAN[i] || i + 1 }), el("h3", { textContent: ch.title }), el("p", { textContent: ch.text })))));
  if (p.relationships.length) {
    const names = Object.fromEntries(state.personas.map(x => [x.id, x.name]));
    b.append(el("h3", { textContent: "Vínculos", style: { margin: "18px 0 10px" } }),
      el("div", { class: "cols" }, p.relationships.map(r => el("a", { class: "card", href: "#/p/" + r.persona_id, style: { textDecoration: "none" } },
        el("div", { class: "faint", textContent: r.kind }), el("b", { textContent: names[r.persona_id] || r.persona_id }), r.note ? el("p", { class: "muted", textContent: r.note }) : null))),
      el("p", { class: "faint", textContent: "Los vínculos existen en la ficción. En redes, los personajes no se responden ni se amplifican entre sí." }));
  }
}

function tabVoz(b, p) {
  const c = color(p);
  if (p.quotes.length) b.append(el("div", { "--c": c, style: { marginBottom: "26px" } }, p.quotes.map(q => el("blockquote", { class: "quote", textContent: "«" + q + "»" }))));
  b.append(el("div", { class: "cols" },
    el("div", { class: "card" }, el("h3", { textContent: "Cómo habla" }), el("p", { class: "muted", textContent: p.voice || "Sin definir." })),
    el("div", { class: "card" }, el("h3", { textContent: "Rasgos" }), p.traits.length ? el("div", { class: "tags", style: { marginTop: "10px" } }, p.traits.map(t => el("span", { class: "tag", textContent: t }))) : el("p", { class: "muted", textContent: "Sin definir." })),
    el("div", { class: "card" }, el("h3", { textContent: "Qué busca" }), p.goals.length ? el("ul", {}, p.goals.map(g => el("li", { textContent: g }))) : el("p", { class: "muted", textContent: "Pendiente de definir." })),
    el("div", { class: "card" }, el("h3", { textContent: "Límites" }),
      el("p", { class: "muted", textContent: "Temas vedados: " + (p.taboo_topics.join(", ") || "ninguno") }),
      el("p", { class: "muted", textContent: "Se declara así: " + p.disclosure }))));
}

async function tabMemoria(b, p) {
  b.append(el("p", { class: "lede", textContent: `Su memoria vive en su propia cuenta de Deprocast, con su tope diario de tokens. Ahí entra cada cosa que publica y cada decisión tuya sobre sus borradores; de eso sale su perfil vivo, que lee antes de escribir. Orienta su voz y sus temas: los hechos siguen saliendo solo de las fuentes del encargo.` }));
  let m; try { m = await api(`/personas/${p.id}/memoria`); } catch (e) { return b.append(fail(e)); }
  const res = el("span", { class: "faint" });
  const probar = el("button", { textContent: "Probar cuenta", disabled: !m.conectada, onclick: async () => {
    res.className = "faint"; res.textContent = "Probando…";
    try { const r = await api(`/personas/${p.id}/memoria/probar`, { method: "POST" });
          res.className = r.ok ? (r.aviso ? "warn" : "ok") : "bad";
          res.textContent = r.ok ? `Conectada: app «${r.app}» con ${r.permisos.join(", ")}` + (r.aviso ? ". Ojo: " + r.aviso : "") : r.error; }
    catch (e) { res.className = "bad"; res.textContent = e.message; } } });
  const sinc = el("button", { class: "primary", textContent: m.pensando ? "Pensando…" : "Sincronizar perfil", disabled: !m.conectada || m.pensando, onclick: async () => {
    sinc.disabled = true; res.className = "faint"; res.textContent = "Su Mastropiero está leyendo las lecciones nuevas (puede tardar hasta un minuto y medio)…";
    try { const r = await api(`/personas/${p.id}/memoria/sincronizar`, { method: "POST" });
          res.textContent = r.pensando ? "Sigue pensando: volvé a esta pestaña en un rato." : "Perfil actualizado."; }
    catch (e) { res.className = "bad"; res.textContent = e.message; }
    setTimeout(route, 900); } });
  b.append(el("div", { class: "card" },
    el("div", { class: "row" },
      el("b", { class: m.conectada ? "ok" : "bad", textContent: m.conectada ? "● Cuenta de Deprocast conectada" : "○ Sin cuenta de Deprocast" }),
      m.ref ? el("span", { class: "faint", textContent: `deprocast_ref «${m.ref}» · ${m.env_var}` }) : null),
    el("div", { class: "stats" },
      el("div", { class: "stat" }, el("b", { textContent: m.lecciones_enviadas }), el("span", { textContent: "lecciones enviadas" })),
      el("div", { class: "stat" }, el("b", { textContent: m.publicaciones_enviadas }), el("span", { textContent: "publicaciones enviadas" })),
      el("div", { class: "stat" }, el("b", { textContent: m.actualizado ? new Date(m.actualizado).toLocaleString() : "—" }), el("span", { textContent: "perfil actualizado" }))),
    m.ultimo_error ? el("p", { class: "bad", textContent: "Último error: " + m.ultimo_error }) : null,
    el("div", { class: "row", style: { marginTop: "12px" } }, probar, sinc, res)));
  b.append(el("div", { class: "card", style: { marginTop: "14px" } },
    el("h3", { textContent: "Perfil vivo" }),
    m.perfil ? el("p", { style: { whiteSpace: "pre-wrap" }, textContent: m.perfil })
             : el("p", { class: "muted", textContent: m.conectada ? "Todavía no hay perfil: decidí sobre algunos borradores y tocá «Sincronizar perfil»." : "Aparece cuando conectes su cuenta." }),
    el("p", { class: "faint", textContent: "Es una copia de trabajo: el original vive en su Deprocast, así que sobrevive a cualquier reinicio de Ludus." })));
  if (m.conectada) b.append(el("div", { class: "card", style: { marginTop: "14px" } },
    el("h3", { textContent: "Lo que anota su memoria" }),
    m.recuerdos === null
      ? el("p", { class: "muted", textContent: "Para leerla directo y sin gastar tokens, sumale el permiso «memoria» a su app «Ludus» en Deprocast (Apps conectadas)." })
      : m.recuerdos.length
        ? el("ul", {}, m.recuerdos.slice(0, 40).map(r => el("li", {}, el("span", { class: "faint", textContent: `${r.tipo}${r.horizonte ? " · " + r.horizonte : ""} · ${r.fecha} — ` }), el("span", { textContent: r.texto }))))
        : el("p", { class: "muted", textContent: "Todavía no anotó nada: se llena con lo que su Mastropiero va aprendiendo de lo que publica y de tus decisiones." }),
    el("p", { class: "faint", textContent: "Lee los más nuevos antes de escribir. Orientan su voz; nunca son fuente de hechos." })));
  if (!m.conectada) b.append(el("div", { class: "card", style: { marginTop: "14px" } },
    el("h3", { textContent: "Vincularle su memoria" }),
    p.bot && p.bot.activo ? el("p", {}, el("b", { textContent: "Lo más fácil: " }), "en ", el("a", { href: "#/bots/" + p.id, textContent: "Bots → su ficha" }), " tocá «Crear su cuenta». Ludus le crea su cuenta de Deprocast desde la tuya y guarda el token cifrado.") : null,
    el("details", {}, el("summary", { textContent: "O conectarla a mano (una cuenta que ya existe)" }),
      el("ol", {}, m.pasos.map(x => el("li", { class: "muted", textContent: x }))), refForm(p))));
}

function refForm(p) {
  const ref = el("input", { type: "text", value: p.deprocast_ref || "", placeholder: p.id.split("_").pop() + "_deprocast" });
  const env = el("pre", { class: "secret" }), paint = () => { env.textContent = `LUDUS_SECRET_${(ref.value.trim() || ref.placeholder).toUpperCase()} = {"base": "https://…", "token": "…"}`; };
  ref.oninput = paint; paint();
  return el("div", {}, el("label", { class: "f", textContent: "Nombre de la credencial (deprocast_ref)" }), ref,
    el("label", { class: "f", textContent: "Y en el servidor, como variable «Sensitive»:" }), env,
    el("button", { class: "primary", textContent: "Guardar", style: { marginTop: "8px" }, onclick: async e => {
      e.target.disabled = true;
      try { const np = (await api("/personas/" + p.id)).persona; np.deprocast_ref = ref.value.trim() || ref.placeholder;
            await api("/personas/" + p.id, { method: "PUT", body: JSON.stringify(np) }); route(); }
      catch (err) { alert(err.message); e.target.disabled = false; } } }));
}

function tabPuertas(b, p, f) {
  b.append(el("p", { class: "lede", textContent: "Las redes por las que sale al mundo. Una puerta publica sola cuando hay driver, credencial y la bio declara que es un personaje de ficción." }));
  const box = el("div", { class: "card" });
  for (const g of f.connections) {
    const cfg = p.channels[g.channel] || { enabled: false, profile_disclosed: false };
    const en = el("input", { type: "checkbox", checked: g.enabled }), dis = el("input", { type: "checkbox", checked: g.profile_disclosed });
    const save = async () => {
      const np = structuredClone(p); np.channels[g.channel] = { ...cfg, enabled: en.checked, profile_disclosed: dis.checked };
      try { await api("/personas/" + p.id, { method: "PUT", body: JSON.stringify(np) }); } catch (e) { alert(e.message); }
      route();
    };
    en.onchange = save; dis.onchange = save;
    const res = el("span", { class: "faint" });
    const test = g.status !== "api" ? el("span", { class: "faint", textContent: "sin driver todavía" }) : el("button", { textContent: "Probar conexión", disabled: !g.configured || !g.credential_ref, onclick: async () => {
      res.textContent = "Probando…";
      try { const r = await api(`/personas/${p.id}/connections/${g.channel}/check`, { method: "POST" });
            res.className = r.ok ? "ok" : "bad"; res.textContent = r.ok ? "Conectada como " + r.account : r.error; }
      catch (e) { res.className = "bad"; res.textContent = e.message; } } });
    const kind = { api: "publica por API", manual: "se publica a mano", planned: "planificada" }[g.status];
    box.append(el("div", { class: "gate" },
      el("div", {}, el("b", { textContent: g.label }), el("div", { class: "faint", textContent: kind })),
      el("div", {},
        el("div", { class: "row" }, el("label", { class: "row" }, en, "activa"), el("label", { class: "row" }, dis, "bio declarada"),
          g.handle ? el("span", { class: "muted", textContent: "@" + g.handle.replace(/^@/, "") }) : null),
        el("div", { class: "faint", textContent: g.credential_ref ? `Credencial «${g.credential_ref}»: ${g.credential_present ? (g.credential_source === "panel" ? "guardada en Ludus (cifrada)" : "en el servidor") : "falta: cargala en «Editar» → Conectar"}` : "Sin credencial: cargala en «Configurar» → Conectar" }),
        rodajeInfo(f.rodaje && f.rodaje[g.channel]), res),
      test, puertaForm(p, g, cfg, f.rodaje && f.rodaje[g.channel])));
  }
  b.append(box);
}

// El rodaje lo decide el código (ludus/rodaje.py): acá solo se muestra en qué fase está y qué le toca.
function rodajeInfo(e) {
  if (!e || !e.rodaje) return null;
  const fase = e.sin_fecha ? "Rodaje: sin fecha de alta (se toma como rodada)"
    : `Rodaje: ${e.fase_nombre}` + (e.hasta_dia ? `, día ${e.dia} de ${e.hasta_dia}` : "");
  const hoy = ` · hoy ${e.posts_hoy}/${e.tope_posts} posteos, ${e.respuestas_hoy}/${e.tope_respuestas} respuestas`;
  return el("div", {},
    el("div", { class: "faint", textContent: fase + hoy }),
    e.falta_etiqueta ? el("div", { class: "bad", textContent: "Falta la etiqueta de cuenta automatizada: no publica hasta que la actives. " + e.etiqueta }) : null,
    e.tareas.length > 0 && e.fase !== "en_marcha" ? el("details", {}, el("summary", { class: "faint", textContent: "Qué le toca en esta fase" }),
      el("ul", { style: { margin: "4px 0", paddingLeft: "20px" } }, e.tareas.map(t => el("li", { class: "faint", textContent: t })))) : null);
}

// Configurar una red sin tocar JSON. El secreto nunca pasa por acá: va en una variable del servidor.
function puertaForm(p, g, cfg, rod) {
  const txt = (v, ph) => el("input", { type: "text", value: v || "", placeholder: ph || "" });
  const f = { handle: txt(cfg.handle, "@usuario"), ref: txt(cfg.credential_ref, g.suggested_ref),
    via: el("select", {}, el("option", { value: "api", textContent: "por API (driver de Ludus)" }), el("option", { value: "computer", textContent: "por el Computer (navegador, siempre supervisado)" })),
    page: el("input", { type: "url", value: cfg.page_url || "", placeholder: "https://… (dónde empieza el Computer)" }),
    lim: el("input", { type: "number", min: 0, max: 50, value: cfg.daily_limit ?? 3 }), tone: txt(cfg.tone, "más corto y directo que en otras redes…"),
    // Sin fecha, la cuenta se toma como rodada: al configurarla por primera vez se propone hoy (cuenta nueva).
    alta: el("input", { type: "date", value: cfg.alta || (cfg.handle || cfg.credential_ref ? "" : new Date().toISOString().slice(0, 10)) }),
    eti: el("input", { type: "checkbox", checked: !!cfg.etiquetada }) };
  f.via.value = cfg.via || "api";
  const envName = () => "LUDUS_SECRET_" + (f.ref.value.trim() || g.suggested_ref).toUpperCase();
  const envBox = el("pre", { class: "secret" });
  const paint = () => { envBox.textContent = f.via.value === "computer" ? "Por el Computer no hace falta credencial: el login lo hacés vos en la estación (takeover)."
    : `${envName()} = ${JSON.stringify(Object.fromEntries(Object.keys(g.secret_example || {}).map(k => [k, "…"])))}`; };
  const con = g.status === "api" ? conectarForm(p, g, f) : null;
  f.ref.oninput = paint; f.via.onchange = () => { paint(); if (con) con.style.display = f.via.value === "computer" ? "none" : ""; }; paint();
  if (con && f.via.value === "computer") con.style.display = "none";
  const msg = el("span", { class: "faint" });
  return el("details", { class: "cfg" }, el("summary", { class: "faint", textContent: cfg.handle || cfg.credential_ref ? "Editar" : "Configurar" }),
    el("div", { class: "two" },
      el("div", {}, el("label", { class: "f", textContent: "Usuario en la red" }), f.handle),
      el("div", {}, el("label", { class: "f", textContent: "Nombre de su credencial" }), f.ref),
      el("div", {}, el("label", { class: "f", textContent: "Cómo publica" }), f.via),
      el("div", {}, el("label", { class: "f", textContent: "Máximo por día (ya rodada)" }), f.lim),
      el("div", {}, el("label", { class: "f", textContent: "Alta de la cuenta (para el rodaje; vacío = ya rodada)" }), f.alta),
      rod && rod.etiqueta_obligatoria ? el("div", {}, el("label", { class: "f", textContent: "Declarada como automatizada" }),
        el("label", { class: "row faint" }, f.eti, rod.etiqueta)) : null),
    el("label", { class: "f", textContent: "Página del personaje (para el Computer)" }), f.page,
    el("label", { class: "f", textContent: "Tono en esta red (opcional)" }), f.tone,
    con,
    el("label", { class: "f", textContent: "O como variable del servidor (en NaN, «Sensitive»; gana sobre la del panel)" }), envBox,
    g.status === "api" ? el("p", { class: "faint" }, "Cómo sacar la llave: ", el("a", { href: "#/conexiones", textContent: "guía de Conexiones →" })) : null,
    el("div", { class: "row", style: { marginTop: "10px" } }, el("button", { class: "primary", textContent: "Guardar", onclick: async e => {
      e.target.disabled = true; msg.textContent = "";
      try {
        const np = (await api("/personas/" + p.id)).persona;
        const prev = np.channels[g.channel] || { enabled: false, profile_disclosed: false };
        np.channels[g.channel] = { ...prev, handle: f.handle.value.trim().replace(/^@/, ""), credential_ref: f.ref.value.trim() || g.suggested_ref,
          via: f.via.value, page_url: f.page.value.trim(), daily_limit: Math.max(0, Number(f.lim.value) || 0), tone: f.tone.value.trim(),
          alta: f.alta.value, etiquetada: f.eti.checked };
        await api("/personas/" + p.id, { method: "PUT", body: JSON.stringify(np) });
        route();
      } catch (err) { msg.className = "bad"; msg.textContent = err.message; e.target.disabled = false; } } }), msg));
}

// «Conectar»: la llave se guarda cifrada en Ludus y nunca vuelve al panel (PUT /llaves/{ref}, solo escritura).
function conectarForm(p, g, f) {
  const campos = Object.keys(g.secret_example || {});
  if (!campos.length) return null;
  const oculto = k => /token|password|secret|key|webhook/.test(k);
  const ins = Object.fromEntries(campos.map(k => [k, el("input", { type: oculto(k) ? "password" : "text", autocomplete: "off",
    placeholder: oculto(k) ? (g.credential_present ? "(guardada: escribila de nuevo para cambiarla)" : "") : String(g.secret_example[k]) })]));
  const msg = el("span", { class: "faint" });
  const estado = g.credential_source === "servidor" ? "La llave está en una variable del servidor (esa gana)."
    : g.credential_source === "panel" ? "Llave guardada en Ludus, cifrada." : "Todavía sin llave.";
  const guardar = el("button", { class: "primary", textContent: "Guardar llave y probar", onclick: async () => {
    const datos = Object.fromEntries(campos.map(k => [k, ins[k].value.trim()]).filter(([, v]) => v));
    if (!datos || !Object.keys(datos).length) { msg.className = "bad"; msg.textContent = "Completá los campos."; return; }
    const ref = f.ref.value.trim() || g.suggested_ref;
    guardar.disabled = true; msg.className = "faint"; msg.textContent = "Guardando…";
    try {
      await api("/llaves/" + encodeURIComponent(ref), { method: "PUT", body: JSON.stringify({ datos }) });
      for (const k of campos) ins[k].value = "";
      const np = (await api("/personas/" + p.id)).persona;
      const prev = np.channels[g.channel] || { enabled: false, profile_disclosed: false };
      if (prev.credential_ref !== ref) { np.channels[g.channel] = { ...prev, credential_ref: ref }; await api("/personas/" + p.id, { method: "PUT", body: JSON.stringify(np) }); }
      msg.textContent = "Guardada. Probando…";
      const r = await api(`/personas/${p.id}/connections/${g.channel}/check`, { method: "POST" });
      msg.className = r.ok ? "ok" : "bad"; msg.textContent = r.ok ? "Conectada como " + r.account : "Guardada, pero la red dijo: " + r.error;
    } catch (e) { msg.className = "bad"; msg.textContent = e.message; }
    guardar.disabled = false; } });
  const borrar = g.credential_source === "panel" ? el("button", { textContent: "Borrar llave", onclick: async () => {
    if (!confirm("¿Borrar la llave guardada? La red deja de publicar hasta que cargues otra.")) return;
    try { await api("/llaves/" + encodeURIComponent(g.credential_ref), { method: "DELETE" }); route(); } catch (e) { alert(e.message); } } }) : null;
  return el("div", { class: "conectar" },
    el("label", { class: "f", textContent: "Conectar: la llave de la API (se guarda cifrada y nunca se vuelve a mostrar)" }),
    el("p", { class: "faint", textContent: estado + " Contraseñas de inicio de sesión no: para eso, el login a mano en su Computer." }),
    el("div", { class: "two" }, campos.map(k => el("div", {}, el("label", { class: "f", textContent: k }), ins[k]))),
    el("div", { class: "row", style: { marginTop: "8px" } }, guardar, borrar, msg));
}

function tabDiario(b, p, f, drafts) {
  if (!drafts.length) return b.append(el("p", { class: "empty", textContent: "Todavía no escribió nada. Encargale algo." }));
  b.append(el("div", { class: "tl", "--c": color(p) }, drafts.map(d => el("div", { class: "it" },
    el("div", { class: "row faint" }, el("span", { textContent: new Date(d.ts).toLocaleString() }), el("span", { textContent: d.canal }),
      el("span", { textContent: STATUS[d.estado] || d.estado }), d.decidido_por ? el("span", { textContent: "por " + d.decidido_por }) : null),
    d.imagen ? mediaImg(d.imagen) : null,
    el("p", { style: { margin: "4px 0", whiteSpace: "pre-wrap" }, textContent: d.texto.join("\n— ") }),
    d.veredicto.violations.length ? el("div", { class: "faint bad", textContent: "Observaciones: " + d.veredicto.violations.join(", ") }) : null))));
}

function tabEncargo(b, p) {
  const chans = Object.entries(p.channels).filter(([, c]) => c.enabled).map(([ch]) =>
    el("label", { class: "door live row", style: { cursor: "pointer" } }, el("input", { type: "checkbox", checked: true, value: ch }), ch));
  const idea = el("textarea", { placeholder: `¿Qué querés que ${p.name} cuente?` }), url = el("input", { type: "url", placeholder: "https://…" }), fact = el("input", { type: "text" });
  const img = el("input", { type: "url", placeholder: "https://… (JPEG pública; si la dejás vacía, Ludus genera una tarjeta)" });
  const msg = el("span", { class: "faint" });
  const go = el("button", { class: "primary", textContent: "Encargar", onclick: async () => {
    if (!idea.value.trim()) { msg.textContent = "Escribí una idea."; return; }
    const channels = chans.map(l => l.querySelector("input")).filter(i => i.checked).map(i => i.value);
    msg.textContent = "Escribiendo…"; go.disabled = true;
    try {
      const out = await api("/events", { method: "POST", body: JSON.stringify({ persona_id: p.id, idea: idea.value.trim(), channels,
        ...(img.value.trim() ? { media_url: img.value.trim() } : {}),
        sources: url.value.trim() ? [{ url: url.value.trim(), title: "", facts: fact.value.trim() ? [fact.value.trim()] : [] }] : [] }) });
      msg.textContent = out.length ? `${out.length} borrador(es). Mirá el diario.` : "No se generó nada (kill switch, pausa o presupuesto).";
      if (out.length) setTimeout(() => { location.hash = `#/p/${p.id}/diario`; }, 700);
    } catch (e) { msg.textContent = "Error: " + e.message; }
    go.disabled = false;
  } });
  b.append(el("div", { class: "card", "--acc": color(p) },
    el("label", { class: "f", textContent: "Idea o evento" }), idea,
    el("label", { class: "f", textContent: "Fuente (opcional): los datos sin fuente se descartan" }), url,
    el("label", { class: "f", textContent: "Dato concreto de esa fuente (opcional)" }), fact,
    el("label", { class: "f", textContent: "Imagen para Instagram (opcional)" }), img,
    el("label", { class: "f", textContent: "Puertas" }), el("div", { class: "doors" }, chans),
    el("div", { class: "row", style: { marginTop: "16px" } }, go, msg)));
}

function tabFicha(b, p) {
  b.append(el("div", { class: "cols" },
    el("div", { class: "card" }, el("h3", { textContent: "Fuentes" }), p.sources.length ? el("ul", {}, p.sources.map(s => el("li", { class: "muted", textContent: s }))) : el("p", { class: "muted", textContent: "Sin fuentes anotadas." })),
    el("div", { class: "card" }, el("h3", { textContent: "Aspecto" }), el("p", { class: "muted", textContent: (p.appearance && p.appearance.description) || "Sin describir." })),
    el("div", { class: "card" }, el("h3", { textContent: "System Profile (Deprocast)" }), el("p", { class: "muted", style: { whiteSpace: "pre-wrap" }, textContent: p.lore || "Vacío." }))),
    el("h3", { textContent: "Ficha completa", style: { margin: "22px 0 8px" } }));
  const ta = el("textarea", { class: "code", spellcheck: false, style: { minHeight: "420px", fontFamily: "ui-monospace, monospace", fontSize: "12.5px" } });
  ta.value = JSON.stringify(p, null, 2);
  const msg = el("span", { class: "faint" });
  b.append(el("p", { class: "faint", textContent: "Se guarda en la base de Ludus (en NaN, en el disco /data). El modo no se cambia desde acá, y los secretos nunca van en la ficha: solo el nombre de la credencial. Descargala como respaldo o para tenants/." }),
    ta, el("div", { class: "row", style: { marginTop: "10px" } },
      el("button", { class: "primary", textContent: "Guardar ficha", onclick: async e => {
        let np; try { np = JSON.parse(ta.value); } catch (err) { msg.className = "bad"; msg.textContent = "No es un JSON válido: " + err.message; return; }
        if (np.id !== p.id) { msg.className = "bad"; msg.textContent = "El id no se cambia: creá otro Bot."; return; }
        e.target.disabled = true;
        try { await api("/personas/" + p.id, { method: "PUT", body: JSON.stringify(np) }); msg.className = "ok"; msg.textContent = "Guardada."; setTimeout(route, 600); }
        catch (err) { msg.className = "bad"; msg.textContent = err.message; e.target.disabled = false; } } }),
      el("button", { textContent: "Descargar JSON", onclick: () => {
        const a = el("a", { href: URL.createObjectURL(new Blob([ta.value + "\n"], { type: "application/json" })), download: p.id + ".json" });
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } }), msg));
}

// Crear un personaje-Bot nuevo desde el panel. Entra en SHADOW y sin redes: después se le vinculan memoria y puertas.
const slug = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);
function nuevoBot() {
  const txt = ph => el("input", { type: "text", placeholder: ph });
  const f = { name: txt("Nombre del personaje"), id: txt("se arma solo"), epi: txt("«el cronista del puerto»"),
    sum: el("textarea", { placeholder: "Quién es, en una o dos frases" }), voice: el("textarea", { placeholder: "Cómo habla: registro, ritmo, muletillas…" }),
    trabajo: el("textarea", { placeholder: "Qué hace para vos, en una o dos frases" }),
    tz: txt("America/Argentina/Buenos_Aires"), disc: el("textarea"), prim: el("input", { type: "checkbox" }),
    propia: el("input", { type: "checkbox" }) };
  f.tz.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  let idTocado = false;
  f.id.oninput = () => { idTocado = true; };
  const discDefecto = () => f.propia.checked
    ? `Cuenta de ${f.name.value.trim() || "su dueño"}. Borradores asistidos por IA, aprobados uno por uno.`
    : `${f.name.value.trim() || "Este personaje"} es un personaje de ficción operado con IA.`;
  f.name.oninput = () => { if (!idTocado) f.id.value = slug(f.name.value); f.disc.value = discDefecto(); };
  f.propia.onchange = () => { f.disc.value = discDefecto(); f.name.placeholder = f.propia.checked ? "Tu nombre" : "Nombre del personaje"; };
  f.name.oninput(); f.id.value = "";
  const msg = el("p", { class: "bad" });
  const dlg = el("dialog", { class: "nuevo" },
    el("h3", { textContent: "Nuevo Bot" }),
    el("p", { class: "faint", textContent: "Nace en SHADOW (no publica nada) y sin redes. Después le creás su cuenta de Deprocast y le configurás sus puertas." }),
    el("label", { class: "f" }, f.propia, " Es mi cuenta (no un personaje): todo lo que salga lo firmo yo, nunca pasa de SUPERVISED"),
    el("label", { class: "f", textContent: "Nombre" }), f.name,
    el("label", { class: "f", textContent: "Id (minúsculas, números y _; no se cambia después)" }), f.id,
    el("label", { class: "f", textContent: "Epíteto (opcional)" }), f.epi,
    el("label", { class: "f", textContent: "Quién es" }), f.sum,
    el("label", { class: "f", textContent: "Su trabajo para vos" }), f.trabajo,
    el("label", { class: "f", textContent: "Voz (opcional)" }), f.voice,
    el("label", { class: "f", textContent: "Zona horaria" }), f.tz,
    el("label", { class: "f", textContent: "Cómo se declara (ficción, o cuenta propia asistida por IA)" }), f.disc,
    el("label", { class: "f" }, f.prim, " Primario (coordina y delega en los demás)"),
    msg,
    el("div", { class: "row", style: { marginTop: "14px", justifyContent: "flex-end" } },
      el("button", { textContent: "Cancelar", onclick: () => dlg.close() }),
      el("button", { class: "primary", textContent: "Crear", onclick: async e => {
        const id = f.id.value.trim() || slug(f.name.value), name = f.name.value.trim();
        if (!name) return msg.textContent = "Ponele un nombre.";
        if (!/^[a-z0-9_]+$/.test(id)) return msg.textContent = "El id solo lleva minúsculas, números y _.";
        if (!f.disc.value.trim()) return msg.textContent = "Falta cómo declara que es ficción.";
        e.target.disabled = true; msg.textContent = "";
        try {
          let existe = true; try { await api("/personas/" + id); } catch { existe = false; }
          if (existe) throw new Error(`Ya hay un personaje con el id «${id}».`);
          await api("/personas/" + id, { method: "PUT", body: JSON.stringify({ id, name, epithet: f.epi.value.trim(), summary: f.sum.value.trim(),
            voice: f.voice.value.trim(), disclosure: f.disc.value.trim(), timezone: f.tz.value.trim() || "UTC", propia: f.propia.checked,
            sources: ["Creado desde el panel de Ludus"],
            bot: { activo: true, primario: f.prim.checked, trabajo: f.trabajo.value.trim() } }) });
          dlg.close(); location.hash = "#/bots/" + id;
        } catch (err) { msg.textContent = err.message; e.target.disabled = false; } } })));
  dlg.onclose = () => dlg.remove();
  document.body.append(dlg); dlg.showModal(); f.name.focus();
}

/* ---------- Borradores ---------- */
async function viewBorradores(v) {
  const sel = el("select", {}, [["pending_review", "Pendientes"], ["", "Todos"], ["shadowed", "En las sombras"], ["ready_manual", "Listos para publicar a mano"], ["published", "Publicados"], ["rejected", "Rechazados"], ["expired", "Caducados"]].map(([k, t]) => el("option", { value: k, textContent: t })));
  sel.value = sessionStorage.getItem("ludus_filtro") ?? "pending_review";
  const list = el("div");
  v.append(el("h2", { textContent: "Borradores" }), el("p", { class: "lede", textContent: "Lo que escribieron los personajes. Los pendientes esperan tu firma; los de las sombras, tu opinión." }),
    el("div", { class: "row", style: { marginBottom: "16px" } }, sel), list);
  const load = async () => {
    sessionStorage.setItem("ludus_filtro", sel.value);
    list.replaceChildren();
    let ds, ps; try { [ds, ps] = await Promise.all([api("/drafts?status=" + sel.value), api("/personas")]); } catch (e) { return list.append(fail(e)); }
    const byId = Object.fromEntries(ps.map(p => [p.id, p]));
    if (!ds.length) return list.append(el("p", { class: "empty", textContent: "Nada por aquí." }));
    for (const d of ds) {
      const p = byId[d.persona_id] || { id: d.persona_id, name: d.persona_id, channels: {}, appearance: {} };
      const v = d.verdict, ta = el("textarea", { value: d.body.join("\n---\n"), readOnly: d.status !== "pending_review" });
      const send = async (decision, withBody) => {
        const body = { decision, actor: "panel" };
        if (withBody) body.body = ta.value.split("\n---\n");
        if (decision === "reject" && d.status === "pending_review") body.feedback = prompt("Motivo (opcional):") || "";
        try { await api(`/reviews/${d.id}/decision`, { method: "POST", body: JSON.stringify(body) }); load(); loadStatus(); } catch (e) { alert(e.message); }
      };
      const acts = el("div", { class: "row" });
      if (d.status === "pending_review") {
        const edited = () => ta.value !== d.body.join("\n---\n");
        acts.append(el("button", { class: "primary", textContent: "Firmar y publicar", onclick: () => send(edited() ? "edit" : "approve", edited()) }),
          el("button", { textContent: "Rechazar", onclick: () => send("reject") }));
      } else if (d.status === "shadowed") {
        acts.append(el("span", { class: "faint", textContent: d.human_label ? "Tu opinión: " + (d.human_label === "approve" ? "lo habrías publicado" : "no") + " · cambiar:" : "¿Lo habrías publicado?" }),
          el("button", { textContent: "Sí", onclick: () => send("approve") }), el("button", { textContent: "No", onclick: () => send("reject") }));
      }
      list.append(el("div", { class: "card draft", style: { marginBottom: "14px" }, "--c": color(p) },
        el("div", { class: "row" }, portrait(p, "mini"),
          el("div", {}, el("a", { href: "#/p/" + p.id, textContent: p.name, style: { fontFamily: "var(--serif)", fontSize: "17px" } }),
            el("div", { class: "row faint" }, el("span", { textContent: d.channel }), modeBadge(d.mode), el("span", { textContent: STATUS[d.status] || d.status }))),
          el("span", { class: v.passed ? "ok" : "bad", style: { marginLeft: "auto", fontSize: "13px" }, textContent: `${v.by === "auditor" ? "Auditor" : "Reglas"}: ${v.passed ? "conforme" : "objeta"} · ${v.score.toFixed(2)}` })),
        v.violations.length ? el("div", { class: "faint bad", textContent: v.violations.join(", ") }) : null,
        imageOf(d) ? mediaImg(imageOf(d)) : null,
        ta, acts));
    }
  };
  sel.onchange = load; load();
}

/* ---------- Conexiones (centro de mando) ---------- */
const CELL = { lista: ["●", "ok", "Lista"], falta_bio: ["◐", "warn", "Falta bio"], falta_credencial: ["○", "bad", "Falta llave"],
  por_computer: ["◆", "ok", "Computer"], computer_no: ["✕", "bad", "No permitido"],
  sin_driver: ["·", "faint", "Sin driver"], apagada: ["–", "faint", "Apagada"], sin_puerta: ["□", "faint", "No está"] };
// Las reglas de cada red (ludus/rodaje.py): cumplirlas, no esquivarlas.
function reglasRed(r) {
  if (!r) return null;
  const lista = xs => el("ul", { style: { margin: "0 0 6px", paddingLeft: "20px" } }, xs.map(t => el("li", { class: "faint", textContent: t })));
  return el("details", { style: { marginTop: "10px" } }, el("summary", { textContent: "Reglas de la red y rodaje de una cuenta nueva" }),
    r.etiqueta ? el("p", { class: "muted", textContent: (r.etiqueta_obligatoria ? "Obligatorio: " : "") + r.etiqueta }) : null,
    r.limites.length ? [el("label", { class: "f", textContent: "Límites" }), lista(r.limites)] : null,
    r.rodaje ? [el("label", { class: "f", textContent: "Rodaje (lo aplica Ludus solo, según la fecha de alta)" }),
      lista(r.fases.map(f => `${f.nombre} (día ${f.desde}${f.hasta ? "–" + (f.hasta - 1) : " en adelante"}): ` +
        (f.posts === null ? "su máximo por día" : `${f.posts} posteo${f.posts === 1 ? "" : "s"}`) + ` y ${f.posts === null ? "hasta " : ""}${f.respuestas} respuestas por día (nunca más que su máximo)`))] : null,
    el("label", { class: "f", textContent: "Nunca" }), lista(r.prohibido),
    r.fuentes.length ? [el("label", { class: "f", textContent: "Fuentes" }), el("ul", { style: { margin: "0", paddingLeft: "20px" } },
      r.fuentes.map(u => el("li", {}, el("a", { href: u, target: "_blank", rel: "noopener", textContent: u }))))] : null);
}

async function viewConexiones(v) {
  let m, cs; try { [m, cs] = await Promise.all([api("/connections/matrix"), api("/connections")]); } catch (e) { return v.append(fail(e)); }
  const byCh = Object.fromEntries(cs.map(c => [c.channel, c]));
  const detail = el("div", { class: "card", style: { marginTop: "18px", display: "none" } });
  const showCell = (p, g) => {
    const con = byCh[g.channel], res = el("div", { class: "faint" });
    const canTest = con.status === "api" && (g.state === "lista" || g.state === "falta_bio");
    detail.style.display = "";
    detail.replaceChildren(...[
      el("div", { class: "row" }, el("h3", { textContent: `${p.nombre} · ${con.label}` }), el("span", { class: CELL[g.state][1], textContent: g.state_label })),
      ...(g.via === "computer" ? [
        el("label", { class: "f", textContent: "Vía Computer: un navegador en tu máquina, sin API ni contraseñas guardadas" }),
        el("p", { class: "muted", textContent: con.computer ? con.computer.note : "" }),
        el("label", { class: "f", textContent: "Iniciar sesión una vez (en tu máquina)" }),
        el("pre", { class: "code", textContent: `python -m ludus.computer login ${p.id} ${g.channel === "forum" ? "forocoches" : g.channel}` }),
        el("label", { class: "f", textContent: "Publicar lo aprobado (te pide confirmación en cada envío)" }),
        el("pre", { class: "code", textContent: `LUDUS_ADMIN_TOKEN=… python -m ludus.computer cola --ludus ${location.origin}` }),
      ] : [
        el("label", { class: "f", textContent: "Variable de entorno del servidor (en NaN, marcala como Sensitive)" }),
        el("pre", { class: "code", textContent: g.env_var }),
        el("label", { class: "f", textContent: "Valor: un JSON con esta forma" }),
        el("pre", { class: "code", textContent: JSON.stringify(con.secret_example) }),
        el("label", { class: "f", textContent: "Pasos" }),
        el("ol", { style: { margin: "0", paddingLeft: "20px" } }, con.steps.map(t => el("li", { textContent: t, style: { marginBottom: "4px" } }))),
      ]),
      reglasRed(con.reglas),
      g.state === "sin_puerta" || g.state === "apagada" ? el("p", { class: "warn", textContent: `Para usarla, activala en la ficha del personaje (tenants/*.json → channels.${g.channel}.enabled) o en su pestaña Puertas.` }) : null,
      g.state === "falta_bio" ? el("p", { class: "warn", textContent: "La llave está. Cuando la bio declare la ficción, marcá «bio declarada» en Puertas (y en tenants/*.json para que sobreviva a los reinicios)." }) : null,
      el("div", { class: "row", style: { marginTop: "12px" } },
        canTest ? el("button", { class: "primary", textContent: "Probar conexión", onclick: async () => {
          res.textContent = "Probando…";
          try { const r = await api(`/personas/${p.id}/connections/${g.channel}/check`, { method: "POST" });
                res.className = r.ok ? "ok" : "bad"; res.textContent = r.ok ? `Conectada como ${r.account}` + (r.cuota ? ` · ${r.cuota}` : "") : r.error; }
          catch (e) { res.className = "bad"; res.textContent = e.message; } } }) : null,
        el("a", { href: "#/p/" + p.id + "/puertas", textContent: "Ir a sus puertas" }),
        con.docs ? el("a", { href: con.docs, target: "_blank", rel: "noopener", class: "faint", textContent: "documentación oficial" }) : null),
      res].filter(Boolean));
    detail.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  v.append(el("h2", { textContent: "Conexiones" }),
    el("p", { class: "lede", textContent: "El centro de mando: cada personaje frente a cada red. Tocá un cruce para ver qué falta, qué variable cargar y probar la llave sin publicar nada." }),
    el("div", { class: "card", style: { overflowX: "auto" } }, el("table", { class: "matrix" },
      el("tr", {}, el("th", { textContent: "" }), m.redes.map(r => el("th", { title: { api: "publica por API", manual: "a mano", planned: "planificada" }[r.status], textContent: r.label.replace(" (Discourse)", ""), class: r.status === "api" ? "" : "faint" }))),
      m.personajes.map(p => el("tr", {},
        el("th", {}, el("a", { href: "#/p/" + p.id, textContent: p.nombre }), el("div", {}, modeBadge(p.modo))),
        m.redes.map(r => { const g = p.puertas[r.channel], k = CELL[g.state];
          return el("td", { class: "cell " + k[1], title: g.state_label, onclick: () => showCell(p, g) }, el("span", { class: "dot", textContent: k[0] }), el("div", { class: "faint", textContent: k[2] })); }))))),
    el("p", { class: "faint", style: { marginTop: "10px" } }, Object.entries(m.estados).map(([k, t]) => el("span", { style: { marginRight: "14px" } }, el("span", { class: CELL[k][1], textContent: (CELL[k][0] || "□") + " " }), t))),
    detail,
    el("h3", { textContent: "Guía por red", style: { margin: "30px 0 12px" } }),
    ...cs.map(c => el("details", { class: "card", style: { marginBottom: "10px" } },
      el("summary", {}, el("b", { textContent: c.label }), " ", el("span", { class: { api: "ok", manual: "warn", planned: "faint" }[c.status], textContent: { api: "· publica por API", manual: "· a mano", planned: "· planificada" }[c.status] + (c.floor ? " · tope " + c.floor : "") })),
      el("p", { class: "muted", textContent: (c.account ? c.account + ". " : "") + c.notes }),
      c.computer ? el("p", { class: "faint", textContent: "Computer: " + ({ tu_cuenta: "solo con tu propia sesión", permitido: "permitido", usar_api: "no, se usa la API", prohibido: "no, la red lo prohíbe" }[c.computer.policy] || c.computer.policy) + ". " + c.computer.note }) : null,
      el("ol", {}, c.steps.map(t => el("li", { textContent: t }))),
      el("div", { class: "faint" }, "Credencial: ", c.auth, " · campos: ", c.credential_fields.join(", "), c.max_chars ? " · " + c.max_chars + " caracteres" : "",
        c.next_step ? el("div", { textContent: "Siguiente paso de Ludus: " + c.next_step }) : null,
        c.docs ? el("div", {}, el("a", { href: c.docs, target: "_blank", rel: "noopener", textContent: "documentación" })) : null))));
}

/* ---------- Plan ---------- */
async function viewPlan(v) {
  let pl; try { pl = await api("/plan"); } catch (e) { return v.append(fail(e)); }
  const EST = { "hecho": "ok", "en curso": "warn", "siguiente": "warn", "pendiente": "faint" };
  const item = x => el("li", { style: { marginBottom: "10px" } }, el("b", { textContent: x.titulo }),
    x.detalle ? el("div", { class: "muted", textContent: x.detalle }) : null,
    x.personaje && x.canal ? el("a", { class: "faint", href: "#/conexiones", textContent: "abrir en Conexiones" }) : null);
  const vos = pl.pendientes.filter(x => x.quien === "vos"), ludus = pl.pendientes.filter(x => x.quien !== "vos");
  v.append(el("h2", { textContent: "Plan" }),
    el("p", { class: "lede", textContent: "Seis fases para que los personajes vivan solos, y la lista viva de lo que falta: se recalcula con el estado real de Ludus." }),
    el("div", { class: "grid", style: { gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" } }, pl.fases.map(f => el("div", { class: "card" },
      el("div", { class: "row" }, el("span", { class: "glyph", style: { fontFamily: "var(--serif)", fontSize: "26px", color: "var(--gold)" }, textContent: ROMAN[f.n - 1] }),
        el("h3", { textContent: f.nombre }), el("span", { class: EST[f.estado] || "faint", textContent: f.estado })),
      el("p", { class: "muted", style: { margin: "8px 0 0" }, textContent: f.que })))),
    el("div", { class: "cols", style: { marginTop: "24px" } },
      el("div", { class: "card" }, el("h3", { textContent: `Te toca a vos (${vos.length})` }),
        vos.length ? el("ol", { style: { paddingLeft: "20px" } }, vos.map(item)) : el("p", { class: "ok", textContent: "Nada pendiente de tu lado." })),
      el("div", { class: "card" }, el("h3", { textContent: `Le toca a Ludus (${ludus.length})` }),
        ludus.length ? el("ol", { style: { paddingLeft: "20px" } }, ludus.map(item)) : el("p", { class: "ok", textContent: "Nada pendiente en el código." }))));
}

/* ---------- Auditoría ---------- */
async function viewAuditoria(v) {
  let a; try { a = await api("/audit?limit=150"); } catch (e) { return v.append(fail(e)); }
  v.append(el("h2", { textContent: "Auditoría" }),
    el("p", { class: a.chain_ok ? "ok" : "bad", textContent: a.chain_ok ? "La cadena de registros verifica: nada se modificó ni se borró." : "¡La cadena de auditoría no verifica!" }),
    el("div", { class: "tl" }, a.entries.map(e => el("div", { class: "it", "--c": "var(--faint)" },
      el("div", { class: "row faint" }, el("b", { textContent: e.action, style: { color: "var(--ink)" } }), el("span", { textContent: e.actor }), el("span", { textContent: new Date(e.ts).toLocaleString() }), e.ref ? el("span", { textContent: e.ref }) : null),
      el("pre", { class: "faint", style: { margin: "2px 0 0", whiteSpace: "pre-wrap" }, textContent: JSON.stringify(e.payload) })))));
}

/* ---------- Computer ---------- */
function estacionURL(raw) {
  try { const u = new URL(raw); return /^https?:$/.test(u.protocol) && u.hash.includes("t=") ? u.href : null; } catch { return null; }
}
async function viewComputer(v) {
  let st = state.status || {};
  if (!("computer_url" in st)) { try { st = await api("/status"); } catch {} }
  let acc = null; try { acc = await api("/computer/acceso"); } catch {}
  if (acc && acc.casa) {
    v.append(el("h2", { textContent: "Computer" }),
      el("p", { class: "lede", textContent: "Tu Computer de casa está prendido: los navegadores corren en tu compu, con tu conexión, y los ves también acá. Cuando lo cierres (Ctrl+C), Ludus vuelve a usar el de adentro." }),
      el("iframe", { src: acc.url, title: "Computer de casa", allow: "clipboard-read; clipboard-write",
        style: { width: "100%", height: "82vh", border: "1px solid var(--line)", borderRadius: "14px", background: "#14120f" } }));
    return;
  }
  if (st.computer_integrado && acc) {
    v.append(el("h2", { textContent: "Computer" }),
      el("p", { class: "lede", textContent: `Un navegador por personaje, acá mismo en Ludus. Elegí de quién arriba (o abrilo desde la ficha de cada Bot), abrí el sitio, tomá el control e iniciá sesión: la contraseña va directo a ese navegador y no se guarda; queda solo su sesión, en el disco del servidor. Hasta ${acc.max} navegadores abiertos a la vez.` + (acc.agente ? "" : " Sin LLM (LUDUS_LLM_BASE_URL) el agente no lee ni publica: solo vos.") }),
      el("iframe", { src: acc.url, title: "Computer de Ludus", allow: "clipboard-read; clipboard-write",
        style: { width: "100%", height: "82vh", border: "1px solid var(--line)", borderRadius: "14px", background: "#14120f" } }));
    return;
  }
  const server = st.computer_url || "";
  const saved = localStorage.getItem("ludus_estacion") || "";
  const input = el("input", { type: "url", value: saved || (server ? server + "/#t=" : ""), placeholder: "https://computer.tu-dominio/#t=…", style: { flex: "1", minWidth: "260px" } });
  const frameBox = el("div");
  const online = el("span", { class: "faint" });
  if (server) {
    online.textContent = "Consultando la estación…";
    fetch(server + "/salud", { mode: "cors" }).then(r => r.json()).then(j => { online.className = j.ok ? "ok" : "bad"; online.textContent = j.ok ? "● Estación en línea" : "Respuesta rara de la estación"; })
      .catch(() => { online.className = "bad"; online.textContent = "○ La estación no responde"; });
  }
  const show = () => {
    const url = estacionURL(input.value.trim());
    frameBox.replaceChildren();
    if (!url) return frameBox.append(el("p", { class: "muted", textContent: input.value.trim() ? "Esa dirección no parece la de una estación: tiene que terminar en #t=… (la imprime la estación al arrancar)." : "" }));
    localStorage.setItem("ludus_estacion", input.value.trim());
    frameBox.append(
      el("iframe", { src: url, title: "Computer de Ludus", allow: "local-network-access; clipboard-read; clipboard-write",
        style: { width: "100%", height: "82vh", border: "1px solid var(--line)", borderRadius: "14px", background: "#14120f" } }),
      el("p", { class: "faint" }, "¿No carga? Puede que tu navegador bloquee embeber una dirección local: ",
        el("a", { href: url, target: "_blank", rel: "noopener", textContent: "abrila en otra pestaña" }), " (es la misma vista)."));
  };
  const cmd = `LUDUS_ADMIN_TOKEN=… LUDUS_LLM_BASE_URL=… LUDUS_LLM_API_KEY=… python -m ludus.computer estacion --ludus ${location.origin}`;
  v.append(el("div", { class: "row" }, el("h2", { textContent: "Computer" }), online),
    el("p", { class: "lede", textContent: "El navegador de los personajes, en vivo. Mirás lo que hace el agente, respondés sus preguntas antes de cada envío y tomás el control cuando hace falta: login, 2FA, captcha o lo que quieras hacer vos." }),
    el("div", { class: "card", style: { marginBottom: "14px" } },
      server ? el("p", { class: "muted", textContent: `La estación vive en un servidor (${server}). Completá la dirección con tu LUDUS_COMPUTER_TOKEN después de #t= y conectá: queda guardado solo en este navegador.` }) : el("div", {},
        el("label", { class: "f", textContent: "1 · En tu máquina, arrancá la estación (o montala en un servidor: deploy/estacion/README.md)" }),
        el("pre", { class: "code", textContent: cmd })),
      el("label", { class: "f", textContent: server ? "Dirección de la estación" : "2 · Pegá la dirección que imprime (con su #t=…)" }),
      el("div", { class: "row" }, input, el("button", { class: "primary", textContent: "Conectar", onclick: show }),
        el("button", { textContent: "Olvidar", onclick: () => { localStorage.removeItem("ludus_estacion"); input.value = ""; show(); } })),
      el("p", { class: "faint", textContent: "La estación corre donde está el navegador, no en Vercel. La contraseña que escribas en un login va directo a ese navegador y no se guarda en ningún lado: queda solo la sesión, en tu máquina." })),
    frameBox);
  if (saved) show();
}

// El Computer de un Bot, embebido: la estación abre solo el suyo (#p=…&fijo=1).
async function estacionBase() {
  // La de este Ludus si la trae (NaN, Docker); si no, la que conectaste en la vista Computer.
  try { const r = await api("/computer/acceso"); return new URL(r.url, location.origin).href; }
  catch { return estacionURL(localStorage.getItem("ludus_estacion") || ""); }
}
async function suComputer(b, abrir) {
  const base = await estacionBase();
  if (!base) { location.hash = "#/computer"; return; }
  const u = new URL(base);
  const t = new URLSearchParams(u.hash.slice(1)).get("t") || "";
  u.hash = new URLSearchParams({ t, p: b.id, fijo: "1", ...(abrir ? { u: abrir } : {}) }).toString();
  const dlg = el("dialog", { class: "visor", style: { width: "min(1400px, 96vw)" } },
    el("header", {}, el("b", { textContent: `Computer de ${b.nombre}` }), el("div", { class: "row" },
      el("a", { href: u.href, target: "_blank", rel: "noopener", textContent: "Abrir en otra pestaña" }),
      el("button", { textContent: "Cerrar", onclick: () => dlg.close() }))),
    el("iframe", { src: u.href, title: `Computer de ${b.nombre}`, allow: "local-network-access; clipboard-read; clipboard-write",
      style: { width: "100%", height: "80vh", border: "0", display: "block", background: "#14120f" } }));
  dlg.onclose = () => dlg.remove();
  document.body.append(dlg); dlg.showModal();
}

/* ---------- Sistema ---------- */
async function viewSistema(v) {
  let m; try { m = await api("/mcp/info"); } catch (e) { return v.append(fail(e)); }
  const hdr = m.auth ? ' --header "Authorization: Bearer TU_TOKEN"' : "";
  const json = { mcpServers: { ludus: { type: "http", url: m.url, ...(m.auth ? { headers: { Authorization: "Bearer TU_TOKEN" } } : {}) } } };
  v.append(el("h2", { textContent: "Sistema" }),
    el("p", { class: "lede", textContent: "Cómo hablan otros agentes con Ludus, y las palancas generales." }),
    el("div", { class: "cols" },
      el("div", { class: "card" }, el("h3", { textContent: "Servidor MCP" }),
        el("p", { class: "muted", textContent: "Cualquier agente compatible con MCP (Claude, Cursor, Grok vía cliente MCP…) puede operar Ludus con las mismas reglas que este panel." }),
        el("label", { class: "f", textContent: "URL" }), el("pre", { class: "code", textContent: m.url }),
        el("label", { class: "f", textContent: "Claude Code" }), el("pre", { class: "code", textContent: `claude mcp add --transport http ludus ${m.url}${hdr}` }),
        el("label", { class: "f", textContent: "Otros clientes (JSON)" }), el("pre", { class: "code", textContent: JSON.stringify(json, null, 2) }),
        el("p", { class: "faint", textContent: m.auth ? "El token es LUDUS_MCP_TOKEN o, si no existe, LUDUS_ADMIN_TOKEN." : "Sin token configurado: el MCP está abierto." }),
        el("p", { class: m.puede_aprobar ? "warn" : "faint", textContent: m.puede_aprobar ? "Los agentes pueden aprobar borradores pendientes (LUDUS_MCP_PUEDE_APROBAR=1)." : "Los agentes encargan, leen, etiquetan y rechazan; aprobar queda para vos (LUDUS_MCP_PUEDE_APROBAR)." })),
      el("div", { class: "card" }, el("h3", { textContent: `Herramientas (${m.tools.length})` }),
        el("ul", { style: { paddingLeft: "18px" } }, m.tools.map(t => el("li", { style: { marginBottom: "6px" } }, el("code", { textContent: t.name }), el("div", { class: "faint", textContent: t.description })))))),
    el("div", { class: "card", style: { marginTop: "18px" } }, el("h3", { textContent: "Personajes" }),
      el("p", { class: "muted", textContent: "Vuelve a leer las fichas de tenants/ (los modos no cambian al sincronizar)." }),
      el("button", { textContent: "Sincronizar tenants/", onclick: async () => {
        try { const r = await api("/personas/sync", { method: "POST" }); alert("Cargados: " + r.loaded.join(", ") + (Object.keys(r.errors).length ? "\nErrores: " + JSON.stringify(r.errors) : "")); } catch (e) { alert(e.message); } } })));
}

/* ---------- Bots ---------- */
let botLive = null;  // el stream en vivo de la vista Bots (se corta al salir)
const ESTADOS_BOT = { libre: "libre", trabajando: "trabajando", en_cola: "en cola" };
const miles = n => Number(n || 0).toLocaleString("es-AR");
function meter(used, cap) {
  const pct = cap ? Math.min(100, Math.round(100 * used / cap)) : 0;
  return el("div", { class: "meter" }, el("i", { class: pct >= 100 ? "bad" : pct >= 80 ? "warn" : "", style: { width: pct + "%" } }));
}
async function viewBots(v, pid) {
  let data; try { data = await api("/bots"); } catch (e) { return v.append(fail(e)); }
  if (!data.bots.length) return v.append(el("h2", { textContent: "Bots" }), el("p", { class: "empty", textContent: "No hay personajes con el Bot activo." }),
    el("button", { class: "primary", textContent: "+ Nuevo Bot", onclick: nuevoBot }));
  const cur = data.bots.find(b => b.id === pid) || data.bots.find(b => b.primario) || data.bots[0];
  const asP = b => ({ name: b.nombre, appearance: b.apariencia });
  const warns = [];
  if (!data.listo.nan) warns.push("Falta la API de NaN: definí LUDUS_NAN_API_KEY en el servidor (Sensitive). Sin ella los Bots no contestan.");
  if (data.listo.kill_switch) warns.push("El kill switch está encendido: los Bots no trabajan.");
  if (!data.listo.cuentas.dueno || !data.listo.cuentas.clave) warns.push("Alta automática de cuentas de Deprocast: falta " + [!data.listo.cuentas.dueno && data.listo.cuentas.env_dueno, data.listo.cuentas.dueno && !data.listo.cuentas.clave && data.listo.cuentas.env_clave].filter(Boolean).join(" y ") + ". Mientras tanto, los Bots trabajan sin memoria.");
  const side = el("aside", {}, el("button", { class: "botitem nuevo", textContent: "+ Nuevo Bot", onclick: nuevoBot }), data.bots.map(b => el("button", { class: "botitem" + (b.id === cur.id ? " on" : ""), "--c": color(asP(b)), onclick: () => { location.hash = "#/bots/" + b.id; } },
    portrait(asP(b)), el("span", { class: "who" }, el("b", { textContent: b.nombre }),
      el("small", {}, el("i", { class: "sdot " + b.estado, id: "sdot-" + b.id }), (b.primario ? "primario · " : "") + (b.trabajo || b.epiteto || ""))))));
  const log = el("div", { class: "chatlog", id: "chatlog" });
  const typing = el("div", { class: "typing", id: "typing" });
  const input = el("textarea", { placeholder: `Escribile a ${cur.nombre}… (Enter envía, Shift+Enter salta de línea)` });
  const stopBtn = el("button", { class: "danger", textContent: "Detener", title: "Cancela la cola y frena lo que está haciendo", onclick: async () => { try { await api(`/bots/${cur.id}/detener`, { method: "POST" }); } catch (e) { alert(e.message); } } });
  const send = async () => {
    const texto = input.value.trim(); if (!texto) return;
    input.value = ""; input.focus();
    try {
      if (data.listo.esperar) typing.textContent = `${cur.nombre} está trabajando…`;
      const r = await api(`/bots/${cur.id}/mensajes`, { method: "POST", body: JSON.stringify({ texto, actor: "panel", esperar: data.listo.esperar }) });
      addMsg(r.mensaje); if (data.listo.esperar) { await refresh(); loadFicha(); loadRutinas(); loadArchivos(); } else poll();
    } catch (e) { input.value = texto; alert(e.message); }
  };
  input.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } };
  const chat = el("div", { class: "card chat", "--c": color(asP(cur)) },
    el("div", { class: "chathead" }, el("div", {}, el("h3", { textContent: cur.nombre }), el("div", { class: "faint", textContent: cur.trabajo || "Sin trabajo definido: ponéselo en su ficha (bot.trabajo)." }))),
    log, typing, el("div", { class: "composer" }, input, el("button", { class: "primary", textContent: "Enviar", onclick: send }), stopBtn));
  const fichaMain = el("div", {}, el("p", { class: "faint", textContent: "Cargando su ficha…" }));
  const rutBox = el("div", { id: "rutinas" }), fileBox = el("div", { id: "archivos" }), permBox = el("div", { id: "permisos" });
  const ficha = el("div", { class: "card ficha" }, fichaMain, permBox, rutBox, fileBox);
  const grid = el("div", { class: "bots" }, side, chat, ficha);
  v.classList.add("botsview");
  v.append(el("div", { class: "botshead" }, el("h2", { textContent: "Bots" }),
      el("p", { class: "lede", textContent: "Tus personajes trabajando para vos: créditos de NaN con tope propio, su cuenta de Deprocast con su memoria, y nada sale sin pasar por la puerta de Ludus." })),
    warns.length ? el("div", { class: "banner" }, el("ul", {}, warns.map(w => el("li", { textContent: w })))) : null,
    grid);
  // Todo a la vista sin scrollear la página: la grilla ocupa lo que queda de la ventana y cada columna scrollea sola.
  const fit = () => { if (!grid.isConnected) return removeEventListener("resize", fit); if (innerWidth <= 980) { grid.style.height = ""; return; }
    grid.style.height = Math.max(420, innerHeight - (grid.getBoundingClientRect().top + scrollY) - 14) + "px"; };
  addEventListener("resize", fit); requestAnimationFrame(fit);

  let last = 0; const seen = new Map();
  function render(m) {
    const d = m.datos || {};
    if (m.rol === "herramienta") {
      const args = d.args || {}, resumen = Object.values(args).map(x => typeof x === "string" ? x : JSON.stringify(x)).join(" · ");
      const node = el("details", { class: "tool" + (d.ok === false ? " bad" : "") },
        el("summary", { textContent: `${d.ok === false ? "⚠" : "✓"} ${m.texto}${resumen ? " · " + resumen.slice(0, 90) : ""}` }),
        Object.keys(args).length ? [el("div", { class: "k", textContent: "Con" }), el("pre", { textContent: Object.entries(args).map(([k, x]) => `${k}: ${typeof x === "string" ? x : JSON.stringify(x, null, 2)}`).join("\n") })] : null,
        el("div", { class: "k", textContent: "Resultado" }), el("pre", { textContent: d.resultado || "(nada)" }));
      node.dataset.tool = m.texto; node.dataset.ok = d.ok === false ? "0" : "1";
      return node;
    }
    if (m.rol === "opciones") return el("div", { class: "msg opciones" }, el("div", { textContent: m.texto }),
      el("div", { class: "row" }, (d.opciones || []).map(o => el("button", { textContent: o, class: d.elegida === o ? "on" : "", disabled: !!d.elegida, onclick: async () => {
        try { const r = await api(`/bots/${cur.id}/opciones/${m.id}`, { method: "POST", body: JSON.stringify({ opcion: o, actor: "panel", esperar: data.listo.esperar }) }); addMsg(r.mensaje); if (data.listo.esperar) await refresh(); else poll(); } catch (e) { alert(e.message); } } }))));
    if (m.rol === "permiso") {
      const args = d.args || {}, dec = d.decision;
      const shown = Object.entries(args).filter(([k]) => k !== "para_que").map(([k, x]) => (Object.keys(args).length > 1 ? k + ": " : "") + (typeof x === "string" ? x : JSON.stringify(x, null, 2))).join("\n");
      const LBL = { una_vez: "✓ Permitido una vez", siempre: "✓ Permitido siempre (solo esto)", negar: "✕ Negado" };
      const decide = async (decision, btn) => {
        btn.parentElement.querySelectorAll("button").forEach(b => b.disabled = true);
        try { const r = await api(`/bots/${cur.id}/permisos/${m.id}`, { method: "POST", body: JSON.stringify({ decision, actor: "panel", esperar: data.listo.esperar }) });
              addMsg(r.permiso); addMsg(r.mensaje); if (data.listo.esperar) { await refresh(); loadPermisos(); } else poll(); }
        catch (e) { alert(e.message); btn.parentElement.querySelectorAll("button").forEach(b => b.disabled = false); } };
      return el("div", { class: "msg permiso" }, el("div", {}, el("b", { textContent: "🔐 Pide permiso · " }), el("span", { textContent: m.texto })),
        shown ? el("pre", { textContent: shown }) : null,
        el("div", { class: "faint", textContent: "Por qué pregunta: " + (d.motivo || "") }),
        dec ? el("div", { class: dec === "negar" ? "bad" : "ok", textContent: `${LBL[dec] || dec}${d.decidido_por ? " · " + d.decidido_por : ""}` })
            : el("div", { class: "row" },
                el("button", { class: "primary", textContent: "Permitir una vez", onclick: e => decide("una_vez", e.target) }),
                el("button", { textContent: "Siempre (solo esto)", title: d.herramienta === "shell" ? "Este comando exacto, sin preguntar más" : "Sin preguntar más para esto", onclick: e => decide("siempre", e.target) }),
                el("button", { class: "danger", textContent: "Negar", onclick: e => decide("negar", e.target) })));
    }
    if (m.rol === "radar") return radarCard(m, d);
    if (m.rol === "reanudar") return el("div", { class: "msg reanudar", textContent: (d.decision === "negar" ? `✕ Le negaste «${d.herramienta}»` : `✓ Le permitiste «${d.herramienta}»`) });
    if (m.rol === "rutina") return el("div", { class: "msg rutina" }, el("span", { class: "rtag", textContent: `⏰ Rutina «${d.nombre || "?"}»` + (d.manual ? " · probada a mano" : "") }),
      el("span", { textContent: m.texto }), el("span", { class: "meta", textContent: new Date(m.creado).toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" }) + (m.estado !== "hecho" ? ` · ${m.estado.replace("_", " ")}` : "") }));
    const who = m.rol === "peer" ? `de ${d.de || "otro Bot"} · ` : "";
    const st = m.rol === "user" && m.estado !== "hecho" ? ` · ${m.estado.replace("_", " ")}` : "";
    return el("div", { class: "msg " + m.rol }, el("span", { textContent: m.texto }), el("span", { class: "meta", textContent: who + new Date(m.creado).toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" }) + st }));
  }
  // Radar de LinkedIn: el Bot sugiere, vos hacés el clic (en su Computer o en tu navegador).
  let radarEst = null;
  const estadosRadar = () => radarEst ||= api(`/bots/${cur.id}/radar?limite=200`)
    .then(r => Object.fromEntries(r.sugerencias.map(s => [s.id, s.estado]))).catch(() => ({}));
  function radarCard(m, d) {
    const personas = d.que === "personas";
    const items = (d.items || []).map(it => {
      const est = el("span", { class: "faint" });
      const row = el("div", { class: "ritem" });
      const pintar = e => { row.className = "ritem " + e; est.textContent = { hecho: "✓ Hecho", saltado: "Saltado", sugerido: "" }[e] || "";
        row.querySelectorAll("button.marca").forEach(b => b.disabled = e !== "sugerido"); };
      const marcar = async e => { try { await api(`/bots/${cur.id}/radar/${it.id}`, { method: "POST", body: JSON.stringify({ estado: e, actor: "panel" }) }); pintar(e); radarEst = null; } catch (err) { alert(err.message); } };
      const copiar = el("button", { textContent: "Copiar", onclick: async () => { try { await navigator.clipboard.writeText(it.sugerencia); copiar.textContent = "Copiado"; } catch { prompt("Copialo de acá:", it.sugerencia); } } });
      row.append(
        el("div", {}, el("b", { textContent: it.quien || "(sin nombre)" })),
        it.texto ? el("div", { class: "faint", textContent: it.texto.length > 260 ? it.texto.slice(0, 260) + "…" : it.texto }) : null,
        el("div", { textContent: "Por qué: " + (it.por_que || "—") }),
        ...(it.sugerencia ? [el("label", { class: "f", textContent: personas ? "Nota de invitación sugerida" : "Comentario sugerido" }), el("pre", { textContent: it.sugerencia }), el("div", { class: "row" }, copiar)] : []),
        el("div", { class: "row" },
          el("button", { class: "primary", textContent: personas ? "Abrir el perfil en su Computer" : "Abrir el posteo en su Computer", onclick: () => suComputer(cur, it.url) }),
          el("a", { href: it.url, target: "_blank", rel: "noopener noreferrer", textContent: "o en tu navegador ↗" }),
          el("button", { class: "marca", textContent: "Hecho", onclick: () => marcar("hecho") }),
          el("button", { class: "marca", textContent: "Saltar", onclick: () => marcar("saltado") }), est));
      estadosRadar().then(e => pintar(e[it.id] || it.estado || "sugerido"));
      return row;
    });
    return el("div", { class: "msg radar" },
      el("div", {}, el("b", { textContent: "🛰 Radar de LinkedIn · " }), el("span", { textContent: m.texto })),
      el("div", { class: "faint", textContent: personas ? "El Bot no conecta: abrís el perfil, tocás «Conectar» y, si querés, pegás la nota."
        : "El Bot no da «Me gusta» ni comenta: abrís el posteo y lo hacés vos." }), items);
  }
  // Las herramientas seguidas van juntas en un grupo plegado: el chat se lee limpio y se abre si querés el detalle.
  function groupSummary(g) {
    const ts = [...g.querySelectorAll(":scope > .tool")], bad = ts.filter(t => t.dataset.ok === "0").length;
    const names = [...new Set(ts.map(t => t.dataset.tool))];
    g.firstChild.replaceChildren(`⚙ ${ts.length === 1 ? "usó" : `${ts.length} pasos:`} ${names.join(", ")}`, bad ? el("span", { class: "bad", textContent: ` · ${bad} con error` }) : "");
  }
  function addMsg(m) {
    const hint = document.getElementById("chat-vacio"); if (hint) hint.remove();
    const node = render(m), old = seen.get(m.id);
    if (old) { const g = old.parentElement; old.replaceWith(node); if (g && g.classList.contains("toolgroup")) groupSummary(g); }
    else {
      const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
      if (m.rol === "herramienta") {
        let g = log.lastElementChild;
        if (!g || !g.classList.contains("toolgroup")) { g = el("details", { class: "toolgroup" }, el("summary")); log.append(g); }
        g.append(node); groupSummary(g);
      } else log.append(node);
      if (stick) log.scrollTop = log.scrollHeight;
    }
    seen.set(m.id, node); last = Math.max(last, m.id);
  }
  async function refresh(all = false) {
    try {
      const r = await api(`/bots/${cur.id}/mensajes?despues=${all ? 0 : last}`);
      r.mensajes.forEach(addMsg);
      typing.textContent = r.estado === "trabajando" ? `${cur.nombre} está ${r.detalle || "trabajando"}…` : r.estado === "en_cola" ? `${r.en_cola} en cola` : "";
      return r.estado;
    } catch { return "libre"; }
  }
  let polling = null;
  function poll() { if (polling || botLive) return; polling = setInterval(async () => { if ((await refresh()) === "libre") { clearInterval(polling); polling = null; } }, 2000); }
  async function loadFicha() {
    let b; try { b = await api(`/bots/${cur.id}`); } catch (e) { return fichaMain.replaceChildren(fail(e)); }
    const g = b.gasto, c = b.cuenta, dg = c.gasto || {};
    const acct = c.conectada
      ? [el("div", { class: "kv" }, el("span", { textContent: "Cuenta" }), el("span", { textContent: c.fuente === "manual" ? "a mano" : `automática · #${(c.automatica || {}).cuenta_id}` })),
         dg.tope_dia !== undefined ? [el("div", { class: "kv" }, el("span", { textContent: "Tokens hoy en Deprocast" }), el("span", { textContent: `${miles(dg.tokens_hoy)} / ${dg.tope_dia ? miles(dg.tope_dia) : "∞"}` })), meter(dg.tokens_hoy, dg.tope_dia)] : null,
         c.error ? el("p", { class: "faint", textContent: "No contestó: " + c.error }) : null]
      : [el("p", { class: "muted", textContent: "Todavía sin cuenta de Deprocast: trabaja sin memoria." })];
    fichaMain.replaceChildren(
      el("h3", { textContent: "Créditos de NaN" }), el("p", { class: "faint", textContent: `API directa · ${b.modelo}` }),
      el("div", { class: "kv" }, el("span", { textContent: "Tokens hoy" }), el("span", { textContent: `${miles(g.tokens_hoy)} / ${g.tope_dia ? miles(g.tope_dia) : "∞"}` })), meter(g.tokens_hoy, g.tope_dia),
      el("div", { class: "kv" }, el("span", { textContent: "Créditos hoy" }), el("span", { textContent: g.creditos_hoy.toLocaleString("es-AR") })),
      el("div", { class: "kv" }, el("span", { textContent: "Créditos del mes" }), el("span", { textContent: g.creditos_mes.toLocaleString("es-AR") })),
      el("div", { class: "kv" }, el("span", { textContent: "Llamadas hoy" }), el("span", { textContent: miles(g.llamadas_hoy) })),
      el("h3", { textContent: "Su Deprocast", style: { marginTop: "18px" } }), el("p", { class: "faint", textContent: `Memoria y gastos adentro de Deprocast (tope ${miles(c.tope_deprocast)} por día)` }),
      ...acct.flat(),
      c.fuente !== "manual" ? el("button", { textContent: c.conectada ? "Rotar su token" : "Crear su cuenta", disabled: !(data.listo.cuentas.dueno && data.listo.cuentas.clave), title: "Desde tu cuenta, con el permiso «cuentas»", onclick: async e => {
        e.target.disabled = true; try { await api(`/bots/${cur.id}/cuenta`, { method: "POST" }); loadFicha(); } catch (err) { alert(err.message); e.target.disabled = false; } } }) : null,
      el("h3", { textContent: "Su Computer", style: { marginTop: "18px" } }),
      el("p", { class: "faint", textContent: "Su navegador en la estación, con sus sesiones. Lo ves en vivo, tomás el control y le contestás antes de cada envío." }),
      data.listo.computer || estacionURL(localStorage.getItem("ludus_estacion") || "")
        ? el("button", { textContent: "Abrir su Computer", onclick: () => suComputer(cur) })
        : el("p", { class: "faint" }, "Primero conectá la estación en ", el("a", { href: "#/computer", textContent: "Computer →" })),
      el("details", { style: { marginTop: "16px" } }, el("summary", { textContent: "Su trabajo y sus topes" }), editBot()),
      el("p", { style: { marginTop: "12px" } }, el("a", { href: `#/p/${cur.id}/memoria`, textContent: "Su memoria →" }), " ", el("a", { href: `#/p/${cur.id}`, textContent: "Su expediente →" })));
  }
  const cuando = iso => iso ? new Date(iso).toLocaleString("es-AR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
  const TIPO_REGLA = { preguntar: "Preguntame antes", permitir: "Permitir sin preguntar", bloquear: "No permitir nunca" };
  async function loadPermisos() {
    let r; try { r = await api(`/bots/${cur.id}/reglas`); } catch (e) { return permBox.replaceChildren(fail(e)); }
    const f = { tipo: el("select", {}, Object.entries(TIPO_REGLA).map(([k, t]) => el("option", { value: k, textContent: t }))),
      herr: el("select", {}, el("option", { value: "*", textContent: "cualquier herramienta" }), r.herramientas.map(h => el("option", { value: h, textContent: h }))),
      patron: el("input", { type: "text", placeholder: "si contiene… (opcional; * comodín)", maxLength: 200 }),
      texto: el("input", { type: "text", placeholder: "en tus palabras (opcional)", maxLength: 300 }) };
    const defs = Object.entries(r.defecto).filter(([k, v]) => v === "preguntar" && r.herramientas.includes(k)).map(([k]) => k);
    permBox.replaceChildren(
      el("h4", {}, el("span", { textContent: "Permisos" }), el("small", { class: "faint", textContent: `${r.reglas.length} ${r.reglas.length === 1 ? "regla" : "reglas"}` })),
      el("p", { class: "faint", textContent: `Sin reglas, preguntan: ${defs.join(", ")}. Lo demás lo hace solo. Si dos reglas chocan, gana la más estricta.` + (r.shell ? "" : " La shell no está disponible en este servidor.") }),
      ...r.reglas.map(x => el("div", { class: "item" },
        el("div", {}, el("b", { class: x.tipo === "bloquear" ? "bad" : x.tipo === "preguntar" ? "warn" : "ok", textContent: x.descripcion })),
        x.texto ? el("div", { class: "faint", textContent: x.texto }) : null,
        el("div", { class: "row" }, el("button", { class: "danger", textContent: "Borrar", onclick: async e => {
          if (!confirm(`¿Borrar «${x.descripcion}»?`)) return; e.target.disabled = true;
          try { await api(`/bots/${cur.id}/reglas/${x.id}`, { method: "DELETE" }); } catch (err) { alert(err.message); } loadPermisos(); } })))),
      el("details", {}, el("summary", { textContent: "Nueva regla" }), f.tipo, f.herr, f.patron, f.texto,
        el("button", { class: "primary", textContent: "Guardar regla", style: { marginTop: "8px" }, onclick: async e => {
          e.target.disabled = true;
          try { await api(`/bots/${cur.id}/reglas`, { method: "POST", body: JSON.stringify({ tipo: f.tipo.value, herramienta: f.herr.value, patron: f.patron.value.trim(), texto: f.texto.value.trim(), actor: "panel" }) }); }
          catch (err) { alert(err.message); } loadPermisos(); } })));
  }
  async function loadRutinas() {
    let r; try { r = (await api(`/bots/${cur.id}/rutinas`)).rutinas; } catch (e) { return rutBox.replaceChildren(fail(e)); }
    const act = async (fn, btn) => { if (btn) btn.disabled = true; try { await fn(); } catch (e) { alert(e.message); } loadRutinas(); };
    const items = r.map(x => el("div", { class: "item" + (!x.activa && x.propuesta_por ? " propuesta" : "") },
      el("div", {}, el("b", { textContent: x.nombre }), " · ", el("span", { class: "muted", textContent: x.horario, title: "Hora de " + x.zona })),
      el("div", { class: "faint", textContent: x.tarea.length > 160 ? x.tarea.slice(0, 160) + "…" : x.tarea, title: x.tarea }),
      el("div", { class: "faint", textContent: x.activa ? `Próxima: ${cuando(x.proxima)} (tu hora) · corrió ${x.corridas} ${x.corridas === 1 ? "vez" : "veces"}`
        : x.propuesta_por ? `La propuso ${x.propuesta_por === cur.id ? cur.nombre : x.propuesta_por}: no corre hasta que la actives.` : "En pausa." }),
      el("div", { class: "row" },
        el("button", { class: x.activa ? "" : "primary", textContent: x.activa ? "Pausar" : "Activar", onclick: e => act(() => api(`/bots/${cur.id}/rutinas/${x.id}`, { method: "POST", body: JSON.stringify({ activa: !x.activa, actor: "panel" }) }), e.target) }),
        el("button", { textContent: "Probar ahora", title: "La corre ya, sin cambiar su horario", onclick: e => act(async () => {
          const out = await api(`/bots/${cur.id}/rutinas/${x.id}/probar?esperar=${data.listo.esperar}`, { method: "POST" });
          addMsg(out.mensaje); if (data.listo.esperar) await refresh(); else poll(); }, e.target) }),
        el("button", { class: "danger", textContent: "Borrar", onclick: e => { if (confirm(`¿Borrar la rutina «${x.nombre}»?`)) act(() => api(`/bots/${cur.id}/rutinas/${x.id}`, { method: "DELETE" }), e.target); } }))));
    const f = { nombre: el("input", { placeholder: "Nombre (ej.: Ronda de la mañana)", maxLength: 80 }),
      cron: el("input", { placeholder: "0 9 * * 1-5", value: "0 9 * * 1-5" }),
      tarea: el("textarea", { placeholder: "Qué tiene que hacer cada vez, como se lo pedirías en el chat" }) };
    rutBox.replaceChildren(
      el("h4", {}, el("span", { textContent: "Rutinas" }), el("small", { class: "faint", textContent: `${r.filter(x => x.activa).length} activas` })),
      ...(r.length ? items : [el("p", { class: "faint", textContent: "Tareas que hace solo, con horario. También puede proponerte una: queda en pausa hasta que la actives." })]),
      el("details", {}, el("summary", { textContent: "Nueva rutina" }),
        el("label", { class: "f", textContent: "Nombre" }), f.nombre,
        el("label", { class: "f", textContent: `Horario (cron: minuto hora día mes día-de-semana, hora de ${cur.zona || "su zona"})` }), f.cron,
        el("p", { class: "faint", textContent: "0 9 * * 1-5 = lunes a viernes 9:00 · 30 8 * * * = todos los días 8:30 · 0 10 * * 1 = lunes 10:00. Cada 10 minutos como mucho." }),
        el("label", { class: "f", textContent: "Tarea" }), f.tarea,
        el("button", { class: "primary", textContent: "Guardar rutina", style: { marginTop: "8px" }, onclick: e => act(() =>
          api(`/bots/${cur.id}/rutinas`, { method: "POST", body: JSON.stringify({ nombre: f.nombre.value.trim(), cron: f.cron.value.trim(), tarea: f.tarea.value.trim(), actor: "panel" }) }), e.target) })));
  }
  const rutaUrl = ruta => `/bots/${cur.id}/archivos/` + ruta.split("/").map(encodeURIComponent).join("/");
  const peso = n => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
  async function bajar(ruta) {
    try {
      const r = await fetch(rutaUrl(ruta) + "?descargar=true", { headers: { Authorization: "Bearer " + tok() } });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const a = el("a", { href: URL.createObjectURL(await r.blob()), download: ruta.split("/").pop() });
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (e) { alert(e.message); }
  }
  async function ver(ruta) {
    let r; try { r = await api(rutaUrl(ruta)); } catch (e) { return alert(e.message); }
    const dlg = el("dialog", { class: "visor" },
      el("header", {}, el("b", { textContent: r.ruta }), el("div", { class: "row" },
        el("button", { textContent: "Descargar", onclick: () => bajar(r.ruta) }),
        el("button", { textContent: "Cerrar", onclick: () => dlg.close() }))),
      r.sigue ? el("p", { class: "faint", style: { padding: "8px 16px 0" }, textContent: `Muestra ${miles(r.contenido.length)} de ${miles(r.total)} caracteres: descargalo para verlo entero.` }) : null,
      el("pre", { textContent: r.contenido }));
    dlg.onclose = () => dlg.remove();
    document.body.append(dlg); dlg.showModal();
  }
  async function loadArchivos() {
    let r; try { r = await api(`/bots/${cur.id}/archivos`); } catch (e) { return fileBox.replaceChildren(fail(e)); }
    const up = el("input", { type: "file", style: { display: "none" }, onchange: async () => {
      const file = up.files[0]; up.value = ""; if (!file) return;
      if (file.size > 1048576) return alert("Hasta 1 MB por archivo.");
      try { await api(rutaUrl(file.name), { method: "PUT", body: JSON.stringify({ contenido: await file.text(), actor: "panel" }) }); } catch (e) { alert(e.message); }
      loadArchivos(); } });
    const u = r.uso;
    fileBox.replaceChildren(
      el("h4", {}, el("span", { textContent: "Su carpeta" }), el("small", { class: "faint", textContent: `${u.archivos} · ${peso(u.bytes)}` })),
      ...(r.archivos.length ? r.archivos.map(x => el("div", { class: "file" },
        el("a", { textContent: x.ruta, title: `${x.ruta} · ${peso(x.bytes)} · ${cuando(x.modificado)}`, onclick: () => ver(x.ruta) }),
        el("span", { class: "row", style: { flexWrap: "nowrap", gap: "4px" } }, el("small", { class: "faint", textContent: peso(x.bytes) }),
          el("button", { textContent: "↓", title: "Descargar", onclick: () => bajar(x.ruta) }),
          el("button", { class: "danger", textContent: "×", title: "Borrar", onclick: async () => {
            if (!confirm(`¿Borrar «${x.ruta}»?`)) return;
            try { await api(rutaUrl(x.ruta), { method: "DELETE" }); } catch (e) { alert(e.message); } loadArchivos(); } }))))
        : [el("p", { class: "faint", textContent: "Vacía. Acá guarda borradores, informes y notas de su trabajo (solo texto)." })]),
      up, el("button", { textContent: "Subirle un archivo de texto", style: { marginTop: "8px" }, onclick: () => up.click() }));
  }
  function editBot() {
    const f = { trabajo: el("textarea", { value: cur.trabajo || "", placeholder: "Qué hace para vos, en una o dos frases" }),
      tope: el("input", { type: "number", min: 0, step: 10000, value: cur.gasto.tope_dia }),
      topeD: el("input", { type: "number", min: 0, step: 10000, value: 0 }),
      prim: el("input", { type: "checkbox", checked: cur.primario }), activo: el("input", { type: "checkbox", checked: true }),
      modelo: el("input", { type: "text", placeholder: "vacío = el de Ludus (" + (cur.modelo || "LUDUS_BOT_MODEL") + ")" }) };
    api(`/personas/${cur.id}`).then(r => { f.topeD.value = r.persona.bot.tope_deprocast; f.prim.checked = !!r.persona.bot.primario; f.modelo.value = r.persona.bot.modelo || ""; }).catch(() => {});
    return el("div", {}, el("label", { class: "f", textContent: "Trabajo" }), f.trabajo,
      el("label", { class: "f", textContent: "Tope de NaN por día (tokens, API directa; 0 = sin tope)" }), f.tope,
      el("label", { class: "f", textContent: "Tope en Deprocast por día (se aplica en su cuenta al guardar; 0 = sin tope)" }), f.topeD,
      el("label", { class: "f", textContent: "Modelo de NaN (opcional)" }), f.modelo,
      el("label", { class: "f" }, f.prim, " Primario (coordina y delega en los demás)"),
      el("label", { class: "f", title: "Apagado, desaparece de Bots; se vuelve a prender desde su expediente → Ficha" }, f.activo, " Bot activo"),
      el("button", { class: "primary", textContent: "Guardar", style: { marginTop: "10px" }, onclick: async e => {
        e.target.disabled = true;
        try {
          const p = (await api(`/personas/${cur.id}`)).persona;
          if (!f.activo.checked && !confirm(`¿Apagar el Bot de ${cur.nombre}? Deja de trabajar y sale de esta lista. El personaje y su chat quedan.`)) { e.target.disabled = false; return; }
          p.bot = { ...p.bot, trabajo: f.trabajo.value.trim(), tope_dia: Number(f.tope.value) || 0, tope_deprocast: Number(f.topeD.value) || 0, primario: f.prim.checked,
                    modelo: f.modelo.value.trim(), activo: f.activo.checked };
          await api(`/personas/${cur.id}`, { method: "PUT", body: JSON.stringify(p) });
          route();
        } catch (err) { alert(err.message); e.target.disabled = false; } } }));
  }
  await refresh(true);
  if (!seen.size) log.append(el("p", { class: "empty", id: "chat-vacio", textContent: `Todavía no hablaron. Pedile algo de su trabajo: ${cur.nombre} recuerda con su memoria de Deprocast, consulta a los demás Bots y te propone publicaciones que pasan por tu aprobación.` }));
  log.scrollTop = log.scrollHeight; loadFicha(); loadPermisos(); loadRutinas(); loadArchivos(); input.focus();
  // En vivo: SSE leído con fetch (lleva el token). Si se corta, queda el sondeo mientras trabaja.
  if (botLive) botLive.abort();
  const ctl = new AbortController(); botLive = ctl;
  (async () => {
    try {
      const r = await fetch("/bots/eventos", { headers: { Authorization: "Bearer " + tok() }, signal: ctl.signal });
      if (!r.ok || !r.body) throw new Error();
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { value, done } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i; while ((i = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
          const line = chunk.split("\n").find(l => l.startsWith("data: ")); if (!line) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.tipo === "estado") { const dot = document.getElementById("sdot-" + ev.persona_id); if (dot) dot.className = "sdot " + (ev.estado === "libre" ? "libre" : "trabajando"); }
          if (ev.persona_id !== cur.id) continue;
          if (ev.tipo === "mensaje") addMsg(ev.mensaje);
          if (ev.tipo === "estado") { typing.textContent = ev.estado === "trabajando" ? `${cur.nombre} está ${ev.detalle || "trabajando"}…` : ""; if (ev.estado === "libre") loadFicha(); }
          if (ev.tipo === "resync") refresh(true);
          if (ev.tipo === "rutinas") loadRutinas();
          if (ev.tipo === "reglas") loadPermisos();
          if (ev.tipo === "archivos") loadArchivos();
        }
      }
    } catch {}
    if (botLive === ctl) { botLive = null; poll(); }
  })();
}

/* ---------- router ---------- */
async function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const v = $("#view"); v.replaceChildren(); v.className = "";
  document.body.classList.toggle("wide", parts[0] === "bots");
  for (const a of document.querySelectorAll("#nav a")) a.classList.toggle("on", a.dataset.r === (parts[0] === "p" ? "" : parts[0] || ""));
  loadStatus();
  if (!state.personas.length) { try { state.personas = await api("/personas"); } catch {} }
  if (botLive && parts[0] !== "bots") { botLive.abort(); botLive = null; }
  if (parts[0] === "p" && parts[1]) return viewPersona(v, parts[1], parts[2]);
  if (parts[0] === "bots") return viewBots(v, parts[1]);
  ({ borradores: viewBorradores, conexiones: viewConexiones, plan: viewPlan, computer: viewComputer, auditoria: viewAuditoria, sistema: viewSistema }[parts[0]] || viewAtrio)(v);
  window.scrollTo(0, 0);
}
$("#kill").onclick = async () => {
  const on = !$("#kill").classList.contains("on");
  if (!confirm(on ? "¿Detener toda generación y publicación de todos los personajes?" : "¿Reactivar Ludus?")) return;
  try { await api("/killswitch", { method: "POST", body: JSON.stringify({ on, actor: "panel" }) }); } catch (e) { alert(e.message); }
  loadStatus();
};
$("#token").onclick = () => { const t = prompt("LUDUS_ADMIN_TOKEN", tok()); if (t !== null) { localStorage.setItem("ludus_token", t); route(); } };
window.addEventListener("hashchange", route);
route();
</script>
</body>
</html>
"""
