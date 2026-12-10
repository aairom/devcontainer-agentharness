/* LLM backend selector for the CUGA web UI. Served at /harness/selector.js and injected into every page.
   Plain JavaScript, no external requests. Talks only to GET/POST /harness/backend on the same origin. */
(function () {
  "use strict";
  if (document.getElementById("harness-llm-selector")) return;

  var API = "/harness/backend";
  var state = { data: null, busy: false };

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    if (text) node.textContent = text;
    return node;
  }

  var root = el("section", { id: "harness-llm-selector", "aria-label": "LLM backend" });
  root.style.cssText = "position:fixed;right:12px;bottom:12px;z-index:2147483000;max-width:320px;" +
    "font:13px/1.4 system-ui,-apple-system,'Segoe UI',sans-serif;color:#161616;background:#fff;" +
    "border:1px solid #8d8d8d;border-radius:4px;box-shadow:0 2px 8px rgba(0,0,0,.25)";

  var toggle = el("button", { type: "button", "aria-expanded": "false", "aria-controls": "harness-llm-body" }, "LLM: …");
  toggle.style.cssText = "display:block;width:100%;padding:6px 10px;border:0;background:transparent;" +
    "text-align:left;font:inherit;font-weight:600;color:inherit;cursor:pointer";

  var body = el("div", { id: "harness-llm-body" });
  body.hidden = true;
  body.style.cssText = "padding:4px 10px 10px";

  function field(id, label) {
    var wrap = el("div");
    wrap.style.cssText = "margin:6px 0";
    var lab = el("label", { "for": id }, label);
    lab.style.cssText = "display:block;margin-bottom:2px";
    var select = el("select", { id: id });
    select.style.cssText = "width:100%;padding:4px;font:inherit;color:inherit;background:#fff;border:1px solid #8d8d8d;border-radius:2px";
    wrap.appendChild(lab);
    wrap.appendChild(select);
    body.appendChild(wrap);
    return select;
  }

  var backendSelect = field("harness-llm-backend", "Backend");
  var modelSelect = field("harness-llm-model", "Model");
  var apply = el("button", { type: "button" }, "Apply");
  apply.style.cssText = "padding:5px 14px;font:inherit;color:#fff;background:#0f62fe;border:0;border-radius:2px;cursor:pointer";
  var note = el("p", { role: "status", "aria-live": "polite" });
  note.style.cssText = "margin:8px 0 0;white-space:pre-wrap";
  body.appendChild(apply);
  body.appendChild(note);
  root.appendChild(toggle);
  root.appendChild(body);

  function say(message, isError) {
    note.textContent = message || "";
    note.style.color = isError ? "#a2191f" : "#161616";
  }

  function backendById(id) {
    var list = (state.data && state.data.backends) || [];
    for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }

  function fillModels(keep) {
    var backend = backendById(backendSelect.value);
    modelSelect.textContent = "";
    var models = (backend && backend.models) || [];
    models.forEach(function (name) { modelSelect.appendChild(el("option", { value: name }, name)); });
    var selected = state.data && state.data.selected;
    var wanted = keep || (selected && selected.backend === backendSelect.value ? selected.model : "") ||
      (backend && backend.defaultModel) || "";
    if (wanted && models.indexOf(wanted) >= 0) modelSelect.value = wanted;
    modelSelect.disabled = state.busy || !models.length;
    apply.disabled = state.busy || !models.length;
  }

  /* adopt=true: show the server's saved choice (first load, after Apply). Otherwise keep what the user picked,
     so a status refresh that finishes late cannot undo a selection. */
  function render(data, keepNote, adopt) {
    var pickedBackend = adopt ? "" : backendSelect.value;
    var pickedModel = adopt ? "" : modelSelect.value;
    state.data = data;
    var selected = data.selected || {};
    backendSelect.textContent = "";
    data.backends.forEach(function (b) {
      var suffix = !b.configured ? " (not configured)" : (b.reachable ? "" : " (not reachable)");
      backendSelect.appendChild(el("option", { value: b.id }, b.label + suffix));
    });
    if (pickedBackend && backendById(pickedBackend)) backendSelect.value = pickedBackend;
    else if (selected.backend) backendSelect.value = selected.backend;
    fillModels(pickedBackend === backendSelect.value ? pickedModel : "");
    var current = selected.backend ? (backendById(selected.backend) || {}).label : "custom URL";
    toggle.textContent = "LLM: " + (current || "custom URL") + " / " + (selected.model || "default");
    if (keepNote) return;
    if (!data.inSync) say("The running agent differs from the saved setting. Press Apply to align them.", true);
    var chosen = backendById(backendSelect.value);
    if (chosen && chosen.error && !chosen.reachable) say(chosen.error, true);
  }

  function request(method, payload) {
    var init = { method: method, headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (payload) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(payload);
    }
    return fetch(API, init).then(function (res) {
      return res.json().catch(function () { return { message: "HTTP " + res.status }; })
        .then(function (json) { json.httpStatus = res.status; return json; });
    });
  }

  function refresh(keepNote, adopt) {
    return request("GET").then(function (json) {
      if (json.httpStatus !== 200) { say(json.detail || json.message || "Could not read the LLM backends.", true); return; }
      render(json, keepNote, adopt);
    }).catch(function () { say("Could not reach the server.", true); });
  }

  function setBusy(flag) {
    state.busy = flag;
    backendSelect.disabled = flag;
    apply.disabled = flag;
    modelSelect.disabled = flag;
    apply.textContent = flag ? "Switching…" : "Apply";
    root.setAttribute("aria-busy", flag ? "true" : "false");
  }

  backendSelect.addEventListener("change", function () {
    var chosen = backendById(backendSelect.value);
    say(chosen && !chosen.reachable ? chosen.error : "", true);
    fillModels();
  });

  toggle.addEventListener("click", function () {
    var open = body.hidden;
    body.hidden = !open;
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) refresh();
  });

  root.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !body.hidden) { body.hidden = true; toggle.setAttribute("aria-expanded", "false"); toggle.focus(); }
  });

  apply.addEventListener("click", function () {
    setBusy(true);
    say("Checking the backend and rebuilding the agent…", false);
    request("POST", { backend: backendSelect.value, model: modelSelect.value }).then(function (json) {
      say(json.message || "Done.", !json.ok);
    }).catch(function () {
      say("Could not reach the server.", true);
    }).then(function () { setBusy(false); return refresh(true, true); });
  });

  function mount() { document.body.appendChild(root); refresh(false, true); }
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);
})();
