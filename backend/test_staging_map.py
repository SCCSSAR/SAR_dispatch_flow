"""
test_staging_map.py — choosing staging on a map.

Everything here RUNS production code. The page's JavaScript is cut out of
index.html as one block (override helpers + staging map) and run under node with
a small stand-in for the DOM and for Leaflet; the endpoints and the lookup
limiter are cut out of main.py / rate_limit.py with `ast` and executed with
stand-ins for what they call. Nothing is a hand-written copy, so a change to
production changes the result here.

Node is needed for the page tests; they skip without it (the build machine has
it, same as TestEverbridgeBodyGender).
"""

import ast
import asyncio
import hashlib
import json
import math
import re
import shutil
import subprocess
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

_BACKEND = Path(__file__).resolve().parent
_ROOT = _BACKEND.parent
_HTML = (_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
_MAIN = (_BACKEND / "main.py").read_text(encoding="utf-8")
_RATE = (_BACKEND / "rate_limit.py").read_text(encoding="utf-8")

# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

_DOM = r"""
class El {
  constructor(tag, id) {
    this.tagName = tag; this.id = id || ""; this.children = []; this.dataset = {}; this.style = {};
    this.attrs = {}; this.on = {}; this.value = ""; this._text = ""; this.scrollTop = 0; this._c = new Set();
    this.disabled = false; this.hidden = false; this.open = false; this.checked = false;
    const c = this._c;
    this.classList = { add: (...x) => x.forEach((k) => c.add(k)), remove: (...x) => x.forEach((k) => c.delete(k)),
      contains: (k) => c.has(k), toggle: (k, f) => { const w = f === undefined ? !c.has(k) : f; if (w) c.add(k); else c.delete(k); return w; } };
  }
  get className() { return [...this._c].join(" "); }
  set className(v) { this._c.clear(); String(v).split(/\s+/).filter(Boolean).forEach((k) => this._c.add(k)); }
  get textContent() { return this._text + this.children.map((k) => typeof k === "string" ? k : k.textContent).join(""); }
  set textContent(v) { this._text = String(v); this.children = []; }
  get firstChild() { return this.children[0]; }
  append(...k) { this.children.push(...k); k.forEach((x) => { if (x instanceof El) x.parent = this; }); }
  remove() { const p = this.parent; if (p) p.children = p.children.filter((x) => x !== this); }
  appendChild(k) { this.children.push(k); return k; }
  replaceChildren(...k) { this._text = ""; this.children = k; }
  setAttribute(k, v) { this.attrs[k] = v; }
  removeAttribute(k) { delete this.attrs[k]; }
  hasAttribute(k) { return k in this.attrs; }
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
  fire(t, e) { return Promise.all((this.on[t] || []).map((f) => f(Object.assign({ preventDefault() {} }, e)))); }
  click() { return this.disabled ? undefined : this.fire("click"); }
  all() { return this.children.flatMap((k) => typeof k === "string" ? [] : [k, ...k.all()]); }
  contains(x) { return this.all().includes(x); }
  querySelectorAll(sel) { const s = sel.split(/\s+/).pop();
    return this.all().filter((e) => s.startsWith(".") ? e._c.has(s.slice(1)) : e.tagName === s); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  getBoundingClientRect() { return { top: 100 }; }
  focus() {} blur() {} scrollIntoView() {}
}
const _els = {};
const document = {
  body: new El("body"), head: new El("head"), activeElement: null, on: {},
  createElement: (t) => new El(t),
  getElementById: (id) => _IDS.has(id) ? (_els[id] = _els[id] || new El("div", id))
    : Object.values(_els).flatMap((e) => e.all()).find((e) => e.id === id) || null,
  querySelectorAll: () => [], querySelector: () => null,
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); },
};
const navigator = { platform: "MacIntel" };
const window = { matchMedia: () => ({ matches: false }), scrollY: 0, scrollTo(x, y) { scrolls.push(y); window.scrollY = y; } };
const scrolls = [];
const BACKEND_URL = "";
let idToken = "t"; const _oidcNonce = "n";
let _rawOcrText = "", _rawMapData = null, _dispatcherStagingOverride = null, _stagingOverrideBackup = null;
const alerts = []; const alert = (m) => alerts.push(m);
const _clearStaleLocalityBanner = () => {};
const calls = []; let reply = () => ({ ok: true, status: 200, body: {} });
const fetch = async (url, opt) => {
  const c = { url, body: opt && opt.body ? JSON.parse(opt.body) : null }; calls.push(c);
  const gaveUp = opt && opt.signal && opt.signal.addEventListener && new Promise((_, no) => opt.signal.addEventListener("abort", () => no(opt.signal.reason)));
  const r = await (gaveUp ? Promise.race([reply(c), gaveUp]) : reply(c));
  return { ok: r.ok !== false && (r.status || 200) < 400, status: r.status || 200,
           headers: { get: (h) => (r.headers || {})[h] || null }, json: async () => r.body };
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Leaflet stand-in: records pins, layers and handlers; the view is a fixed box.
const mapLog = { layers: [], frames: 0 };
let zoom = 15;
let view = { s: 37.30, n: 37.40, w: -121.95, e: -121.85 };
function fakeLeaflet() {
  const bounds = { contains: ([a, b]) => a > view.s && a < view.n && b > view.w && b < view.e,
    pad: () => bounds, getNorth: () => view.n, getSouth: () => view.s, getEast: () => view.e, getWest: () => view.w };
  const m = { handlers: {}, attributionControl: { setPrefix() {} }, dragging: { enable() {}, disable() {}, enabled: () => true },
    scrollWheelZoom: { enable() {}, disable() {} }, setView(at, z) { mapLog.at = [at, z]; return m; }, invalidateSize(o) { mapLog.sized = o; },
    fitBounds(pts) { mapLog.frames += 1; mapLog.fit = pts; }, getBounds: () => bounds, getZoom: () => zoom,
    getBoundsZoom: () => 16, mouseEventToLayerPoint: (e) => ({ x: e.x, y: e.y }),
    getCenter: () => ({ lat: (view.n + view.s) / 2, lng: (view.e + view.w) / 2 }),
    latLngToLayerPoint: ([a, b]) => ({ x: b * 1e5, y: -a * 1e5 }),
    on(t, f) { m.handlers[t] = f; } };
  mapLog.map = m;
  return { map: () => m, Browser: { retina: !!globalThis.dense }, divIcon: (o) => o,
    layerGroup: (kids = []) => { const g = { pins: [], clearLayers() { g.pins = []; },
      addTo(m) { kids.forEach((k) => k.addTo(m)); return g; }, remove() { kids.forEach((k) => k.remove()); } }; mapLog.group = g; return g; },
    GridLayer: { extend: (methods) => function Layer(options) {
      Object.assign(this, methods, { options, h: {}, shown: false, on(t, f) { this.h[t] = f; },
        addTo() { this.shown = true; }, remove() { this.shown = false; } }); mapLog.county = this; } },
    Util: { emptyImageUrl: "data:empty" },
    marker: (at, o) => ({ at, o, h: {}, on(t, f) { this.h[t] = f; }, getElement: () => null, addTo(g) { g.pins.push(this); return this; } }),
    tileLayer: (url, options) => { const l = { url, options, h: {}, on(t, f) { l.h[t] = f; }, shown: false,
      addTo() { l.shown = true; }, remove() { l.shown = false; } }; mapLog.layers.push(l); return l; } };
}
"""


def _fn(name, kind="function"):
    m = re.search(rf"^  (?:async )?function {name}\(.*?\n  \}}$", _HTML, re.M | re.S)
    assert m, f"{name} not found in index.html"
    return m.group(0)


def _page_program(run):
    start = _HTML.index("  const _DISPATCHER_OVERRIDE_LABEL =")
    end = _HTML.index("  // ---------------------------------------------------------------------------\n"
                      "  // Local visual-mockup mode")
    ids = sorted(set(re.findall(r'\bid="([\w-]+)"', _HTML)))
    guard = _HTML[_HTML.index("  let _stagingWrittenByTurbo = null;"):
                  _HTML.index("  // Tracks the dispatch lockout")]
    parts = [
        f"const _IDS = new Set({json.dumps(ids)});",
        _DOM,
        _HTML[start:end], guard,
        "let _overrideLocked = false;",
        "  const _PRE_TS_PATTERN = /^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2} - /;",
    ]
    parts += [_fn(n) for n in (
        "_formatEventLogTs", "_insertEventLogEntries", "parseOcrResult", "_httpError",
        "_nextUtcMidnightPacific", "_turnedAwayMessage", "_overrideSetLocked")]
    return "\n".join(parts) + "\n" + _HELPERS + "\n(async () => {" + run + "})()" \
        ".then((r) => { console.log(JSON.stringify(r === undefined ? null : r)); process.exit(0); })" \
        ".catch((e) => { console.error(e); process.exit(1); });"


# Made-up incident at public addresses.
_HELPERS = r"""
const TEXT = [
  "Event Name: 2026-12-21 TEST EXAMPLE", "Agency: TEST",
  "Last Known Position: 200 E Santa Clara St, San Jose, CA",
  "Staging Area for Resources: 260 E Santa Clara St, San Jose — Sandwich Shop",
  "---", "Staging Area Recommendations:",
  "1. 260 E Santa Clara St, San Jose — Sandwich Shop. 0.9 mi from LKP; parking ~10–20 vehicles; restrooms likely; well-lit.",
  "2. 55 N 7th St, San Jose — Example Elementary School. 0.1 mi from LKP; parking ~20–40 vehicles; restrooms likely.",
  "3. Example Park, San Jose — City park. 0.4 mi from LKP; parking ~15 vehicles.",
  "4. 901 E Santa Clara St, San Jose — Officer-designated staging location (not among top recommendations — dispatcher discretion).",
  "---", "LPB Range Ring Analysis", "---", "Event Log:", "2026-12-21 20:30 - Request received by dispatcher", "---", "",
].join("\n");
const DATA = () => ({
  event_name: "2026-12-21 TEST EXAMPLE", residence: null, rings: [],
  lkp: { lat: 37.33803, lng: -121.88532, label: "LKP — 200 E Santa Clara St" },
  staging: [
    { lat: 37.33842, lng: -121.88481, label: "1. 260 E Santa Clara St, San Jose — Sandwich Shop. 0.9 mi from", type: "alt" },
    { lat: 37.33945, lng: -121.88511, label: "2. 55 N 7th St, San Jose — Example Elementary School. 0.1 mi f", type: "alt" },
    { lat: 37.34200, lng: -121.88200, label: "3. Example Park, San Jose — City park. 0.4 mi from LKP; parki", type: "alt" },
    { lat: 37.34500, lng: -121.87100, label: "4. 901 E Santa Clara St, San Jose — Officer-designated stagin", type: "officer" },
  ],
});
const ta = () => document.getElementById("result-text");
async function open(over = {}) {
  if (over.map !== false) window.L = globalThis.L = fakeLeaflet();
  else document.head.append = (n) => setTimeout(() => n.onerror && n.onerror(new Error("no file")), 0);
  _smapWire();
  ta().value = over.text || TEXT; _rawOcrText = ta().value; _rawMapData = over.data || DATA();
  _stagingSnapshotRecord();
  await _smapShow();
  calls.length = 0;
}
const rows = () => document.getElementById("smap-list").querySelectorAll(".smap-row");
const pick = (id) => rows().find((r) => r.dataset.id === id).click();
const use = () => document.getElementById("smap-use").click();
const said = () => document.getElementById("smap-status").textContent;
const card = () => document.getElementById("smap-card").textContent;
const links = () => Object.fromEntries(document.getElementById("smap-card").querySelectorAll("a").map((a) => [a.textContent, a.href]));
const state = () => ({
  line: ta().value.match(/^Staging Area for Resources: (.*)$/m)[1],
  slack: parseOcrResult(ta().value).stagingRec,
  first: _rawMapData.staging[0],
  event: ta().value.match(/^Event Name: (.*)$/m)[1],
  log: ta().value.split("\n").filter((l) => /Staging override/.test(l)),
  blocked: _stagingGuardBlocks(),
});
// The middle of each pin as drawn, by place, in the same units as at().
const at = (p) => mapLog.map.latLngToLayerPoint([p.lat, p.lng]);
const faces = () => { const shown = _smapPlaces().filter(_smapHasPos);
  return mapLog.group.pins.filter((p) => p.h.click).map((p, i) => {
    const moved = p.o.icon.html.all().map((e) => (e.style.transform || "").match(/^translate\((-?[\d.]+)px, (-?[\d.]+)px\)/)).find(Boolean);
    const o = at(shown[i]); return { id: shown[i].id, x: o.x + Number(moved[1]), y: o.y + Number(moved[2]) - 23, dx: Number(moved[1]), dy: Number(moved[2]) }; }); };
const search = async (q) => { document.getElementById("smap-query").value = q; await document.getElementById("smap-search").fire("submit"); await sleep(5); };
const answer = (primary, nearby = [], extra = {}) => () => ({ body: Object.assign(
  { primary, nearby, outcome: nearby.length ? "ok" : "no_candidates", resolved_locality: "San Jose", search_radius_m: 300 }, extra) });
"""


def _page(run):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    out = subprocess.run([node, "-e", _page_program(run)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-3000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


class TestStagingMapPlaces:
    def test_every_kind_of_place_is_listed_and_pinned(self):
        r = _page("""await open(); return { rows: rows().map((x) => x.dataset.id),
          pins: mapLog.group.pins.map((p) => p.o.alt || p.o.title), text: rows().map((x) => x.textContent) };""")
        assert r["rows"] == ["rec-1", "rec-2", "rec-3", "rec-4", "site-R", "site-S"]
        assert "Last known position" in r["pins"]
        assert len(r["pins"]) == 7
        assert "Staging now" in r["text"][0] and "Officer's choice" in r["text"][3]

    def test_names_come_from_the_line_and_the_models_distance_is_dropped(self):
        r = _page("""await open(); const a = card(); pick("rec-4"); return [a, card(),
          _smapDescribe("Joseph D. Grant County Park, San Jose — County park. 9.3 mi from LKP; parking ~40 vehicles."),
          _smapDescribe("Example Park, Milpitas — City park. 0.5 mi from LKP; lighting unverified. — Officer-designated staging location (not among top recommendations — dispatcher discretion).")];""")
        assert r[0].startswith("Sandwich Shop260 E Santa Clara St, San Jose")
        assert "0.9 mi" not in r[0] and "0.04 mi (0.06 km) from the LKP" in r[0]
        assert r[1].startswith("901 E Santa Clara St, San Jose") and "discretion" not in r[1]
        assert r[2] == {"title": "Joseph D. Grant County Park, San Jose", "sub": "County park",
                        "details": "parking ~40 vehicles"}
        assert r[3] == {"title": "Example Park, Milpitas", "sub": "City park", "details": "lighting unverified"}

    def test_one_unlocated_recommendation_loses_only_its_own_pin(self):
        """The old picker compared list lengths and emptied itself here."""
        r = _page("""const d = DATA(); d.staging.splice(1, 1); await open({ data: d });
          const p = _smapPlaces(); pick("rec-2");
          return { p: p.map((x) => [x.id, x.lat]), card: card(), use: document.getElementById("smap-use") };""")
        at = dict(r["p"])
        assert at["rec-2"] is None and at["rec-3"] == 37.342 and at["rec-4"] == 37.345
        assert "Find on the map" in r["card"] and r["use"] is None

    def test_a_place_typed_over_by_hand_is_not_put_at_the_old_coordinates(self):
        r = _page("""await open(); ta().value = ta().value.replace("2. 55 N 7th St", "2. 1 Other Rd");
          _smapRefresh(); return _smapPlaces().map((x) => [x.id, x.lat, x.title]);""")
        assert r[1][1] is None and r[2][1] == 37.342

    def test_no_lkp_means_no_distance_not_a_wrong_one(self):
        r = _page("""const d = DATA(); d.lkp = null; await open({ data: d }); return [card(), _smapPlaces()[0].distM];""")
        assert "Distance unknown" in r[0] and r[1] is None

    def test_distance_is_miles_first_and_correct(self):
        r = _page("""return [_smapDistanceText(1609.344), _smapDistanceText(20116.8),
          _smapDistanceM({ lat: 37, lng: -122 }, { lat: 38, lng: -122 })];""")
        assert r[0] == "1.00 mi (1.61 km)" and r[1] == "12.5 mi (20.1 km)"
        assert abs(r[2] - 111195) < 5

    def test_pins_that_overlap_are_spread_but_never_down(self):
        r = _page("""const p = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => ({ x: 100 + i, y: 100 }));
          const o = _smapSpread(p); return { o, far: _smapSpread([{ x: 0, y: 0 }, { x: 90, y: 0 }]),
            at: p.map((a, i) => [a.x + o[i].x, a.y + o[i].y]) };""")
        assert r["far"] == [{"x": 0, "y": 0}, {"x": 0, "y": 0}]
        assert all(o["y"] <= 0 for o in r["o"])
        at = r["at"]
        gaps = [((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for i, a in enumerate(at) for b in at[i + 1:]]
        assert min(gaps) >= 27


class TestStagingMapCommit:
    """One click must move the summary, the Slack link and CalTopo together."""

    def test_using_a_recommendation_moves_all_three(self):
        r = _page("""await open(); pick("rec-2"); use(); return Object.assign(state(), { said: said(),
          now: document.getElementById("smap-now").textContent });""")
        assert r["line"] == "55 N 7th St, San Jose — Example Elementary School"
        assert r["slack"] == "55 N 7th St, San Jose"
        assert (r["first"]["lat"], r["first"]["lng"], r["first"]["type"]) == (37.33945, -121.88511, "dispatcher")
        assert r["event"] == "2026-12-21 TEST EXAMPLE"
        assert len(r["log"]) == 1 and "recommendation #2" in r["log"][0]
        assert r["blocked"] is False
        assert "Staging: Example Elementary School" in r["now"]

    def test_undo_restores_the_summary_exactly(self):
        r = _page("""await open(); const was = JSON.stringify(_rawMapData.staging);
          pick("rec-2"); use(); pick("site-R"); use(); pick("rec-3"); use();
          const log = state().log.length;
          await document.getElementById("smap-undo").click();
          return { same: ta().value === TEXT, map: JSON.stringify(_rawMapData.staging) === was, log,
                   now: _smapPlaces().find((p) => p.inUse).id, undo: document.getElementById("smap-undo") };""")
        assert r == {"same": True, "map": True, "log": 1, "now": "rec-1", "undo": None}

    def test_ranking_numbers_do_not_move_after_a_choice(self):
        r = _page("""await open(); pick("rec-3"); use();
          return _smapPlaces().filter((p) => p.id.startsWith("rec")).map((p) => [p.badge, p.title, p.inUse]);""")
        assert [x[0] for x in r] == ["1", "2", "3", "4"]
        assert r[2] == ["3", "Example Park, San Jose", True]

    @pytest.mark.parametrize("site,slack", [
        ("site-R", "Richey Training Center, 155 W Hedding St, San Jose, CA"),
        ("site-S", "Sheriff's Office, 55 W Younger Ave, San Jose, CA"),
    ])
    def test_sar_sites_commit_their_street_address_without_a_lookup(self, site, slack):
        r = _page(f"""await open(); pick("{site}"); use(); return Object.assign(state(), {{ calls: calls.length }});""")
        assert r["slack"] == slack and r["calls"] == 0
        assert "known facility" in r["log"][0]

    def test_the_google_link_is_the_link_slack_posts(self):
        r = _page("""await open(); const out = [];
          for (const id of ["rec-1"]) { pick(id); out.push([links()["Google Maps"], `https://www.google.com/maps/search/${encodeURIComponent(state().slack)}`]); }
          for (const id of ["rec-2", "rec-3", "rec-4", "site-R"]) { pick(id); const l = links(); use();
            out.push([l["Google Maps"], `https://www.google.com/maps/search/${encodeURIComponent(state().slack)}`]); }
          return out;""")
        for shown, sent in r:
            assert shown == sent

    def test_links_go_only_to_google_maps(self):
        r = _page("""await open(); return Object.values(links());""")
        assert len(r) == 3
        assert all(u.startswith("https://www.google.com/maps/") for u in r)

    def test_officer_words_that_are_not_an_address_use_the_lkp_address(self):
        r = _page("""const d = DATA(); d.staging[3].lat = d.lkp.lat; d.staging[3].lng = d.lkp.lng;
          await open({ data: d, text: TEXT.replace("4. 901 E Santa Clara St, San Jose", "4. OUTSIDE OF HOME ADDRESS") });
          pick("rec-4"); const c = card(), l = links()["Google Maps"]; use(); return { c, l, s: state(), said: said() };""")
        assert "not an address" in r["c"]
        assert r["s"]["slack"] == "200 E Santa Clara St, San Jose, CA"
        assert r["l"].endswith("200%20E%20Santa%20Clara%20St%2C%20San%20Jose%2C%20CA")
        assert "OUTSIDE OF HOME" not in r["said"]

    # The sole-officer case: nothing was ranked, and the officer wrote words.
    SOLE = """const T = TEXT.replace(/1\\. 260[^\\n]*\\n2\\.[^\\n]*\\n3\\.[^\\n]*\\n4\\. 901 E Santa Clara St, San Jose/, "1. OUTSIDE OF HOME ADDRESS")
        .replace(/^Staging Area for Resources:.*$/m, "Staging Area for Resources: OUTSIDE OF HOME ADDRESS");
      const d = DATA(); d.staging = [Object.assign({}, d.staging[3], { lat: d.lkp.lat, lng: d.lkp.lng, label: "1. OUTSIDE OF HOME ADDRESS" })];
      await open({ text: T, data: d });"""

    def test_officer_words_in_force_are_shown_as_what_slack_will_send(self):
        r = _page(self.SOLE + """return { slack: state().slack, link: links()["Google Maps"], card: card(),
          now: document.getElementById("smap-now").textContent, use: document.getElementById("smap-use").textContent };""")
        assert r["slack"] == "OUTSIDE OF HOME ADDRESS"
        assert r["link"].endswith("OUTSIDE%20OF%20HOME%20ADDRESS")
        assert "Staging: OUTSIDE OF HOME ADDRESS" in r["now"] and "not an address" in r["now"]
        assert "as written" in r["card"] and r["use"] == "Use the LKP address"

    def test_one_click_replaces_them_with_the_lkp_address(self):
        r = _page(self.SOLE + """use(); return { s: state(), link: links()["Google Maps"], said: said(),
          again: document.getElementById("smap-use"), now: document.getElementById("smap-now").textContent };""")
        assert r["s"]["slack"] == "200 E Santa Clara St, San Jose, CA"
        assert "Staging is now 200 E Santa Clara St" in r["said"]
        assert r["s"]["line"].startswith("200 E Santa Clara St")
        assert r["link"].endswith("200%20E%20Santa%20Clara%20St%2C%20San%20Jose%2C%20CA")
        assert "Staging: 200 E Santa Clara St" in r["now"] and r["again"] is None

    def test_an_unlocated_first_recommendation_can_be_found(self):
        r = _page("""const d = DATA(); d.staging.splice(0, 1); await open({ data: d });
          reply = answer({ address: "260 E Santa Clara St, San Jose", lat: 37.33842, lng: -121.88481 });
          const now = document.getElementById("smap-now").textContent;
          await document.getElementById("smap-card").querySelectorAll("button")[0].click(); await sleep(5);
          return { now, sent: calls[0].body.address, found: _smap.found.length };""")
        assert "CalTopo will not mark it" in r["now"]
        assert r["sent"] == "260 E Santa Clara St, San Jose" and r["found"] == 1

    @pytest.mark.parametrize("a,b", [
        ("1. 260 E Santa Clara St", "1. 999 Typed Rd"),
        ("Staging Area for Resources: 260 E Santa Clara St", "Staging Area for Resources: 999 Typed Rd"),
    ])
    def test_staging_typed_over_by_hand_is_called_out(self, a, b):
        r = _page(f"""await open(); ta().value = ta().value.replace({json.dumps(a)}, {json.dumps(b)});
          await ta().fire("change"); const now = document.getElementById("smap-now").textContent;
          pick("rec-2"); use(); return [now, state(), document.getElementById("smap-now").textContent];""")
        assert "typed over in the summary" in r[0]
        assert r[1]["blocked"] is False and r[1]["slack"] == "55 N 7th St, San Jose"
        assert "typed over" not in r[2]

    def test_undo_keeps_corrections_made_after_the_choice(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, San Jose", lat: 37.35, lng: -121.90 }, [],
            { city_correction_note: "Staging override address re-geocoded: example" });
          await search("1 A St, San Jose"); use();
          ta().value = ta().value.replace("Agency: TEST", () => "Agency: FIXED $& PD"); await ta().fire("change");
          document.getElementById("smap-undo").click();
          return { ok: ta().value === TEXT.replace("Agency: TEST", () => "Agency: FIXED $& PD"), s: state(), raw: _rawOcrText === ta().value };""")
        assert r["ok"] is True, "undo must put back staging and nothing else"
        assert r["s"]["blocked"] is False and r["s"]["log"] == [] and r["raw"] is True

    def test_undo_keeps_corrections_made_between_two_choices(self):
        r = _page("""await open(); pick("rec-2"); use();
          ta().value = ta().value.replace("Agency: TEST", "Agency: FIXED PD"); await ta().fire("change");
          pick("rec-3"); use(); const mid = state(); document.getElementById("smap-undo").click();
          return { mid, ok: ta().value === TEXT.replace("Agency: TEST", "Agency: FIXED PD"), s: state() };""")
        assert r["mid"]["slack"] == "Example Park, San Jose" and len(r["mid"]["log"]) == 1
        assert r["ok"] is True and r["s"]["blocked"] is False

    @pytest.mark.parametrize("a,b,left", [
        ("\n3. 55 N", "\n\n3. 55 N", ""), ("\n3. ", "\ngate code 1234\n3. ", "gate code 1234"),
        ("Recommendations:\n1.", "Recommendations:\n\n\n1.", ""),
    ])
    @pytest.mark.parametrize("again", ["", 'pick("site-R"); use();'])
    def test_undo_never_leaves_two_lists(self, a, b, left, again):
        r = _page(f"""await open(); pick("rec-3"); use(); ta().value = ta().value.replace({json.dumps(a)}, {json.dumps(b)});
          await ta().fire("change"); {again} document.getElementById("smap-undo").click(); return ta().value;""")
        nums = re.findall(r"^(\d+)\. ", r, re.M)
        assert nums == ["1", "2", "3", "4"], r
        assert "Dispatcher-specified" not in r and left in r

    def test_a_note_typed_inside_the_list_is_kept_once_and_breaks_nothing(self):
        r = _page("""await open(); ta().value = ta().value.replace("\\n3. ", "\\ngate code 1234\\n3. "); await ta().fire("change");
          const before = _smapPlaces().filter((p) => p.kind !== "site").length;
          pick("site-R"); use(); const a = ta().value; pick("rec-3"); use(); const b = ta().value;
          ta().value = ta().value.replace("Agency: TEST", "Agency: FIXED PD"); await ta().fire("change");
          document.getElementById("smap-undo").click(); return { before, texts: [a, b, ta().value] };""")
        assert r["before"] == 4
        for text, n in zip(r["texts"], (5, 4, 4)):
            assert re.findall(r"^(\d+)\. ", text, re.M) == [str(i + 1) for i in range(n)], text
            assert text.count("gate code 1234") == 1, text
        assert "Agency: FIXED PD" in r["texts"][2]
        direct = _page("""await open(); return _applyStagingOverrideToTextareaText(
          TEXT.replace("\\n3. ", "\\ngate code 1234\\n3. "), { address: "1 A St" }, null, null);""")
        assert direct.count("gate code 1234") == 1

    BLOCKED = """const e = async (a, b) => { ta().value = ta().value.replace(a, b); await ta().fire("change"); };
      const undo = () => document.getElementById("smap-undo").click(); await open();"""

    @pytest.mark.parametrize("a,b,sent,fix", [
        ("Agency:", "1. Call RP before rolling\nAgency:", "Call RP before rolling", ("1. Call RP", "Call RP")),
        ("Staging Area Recommendations:\n", "", "260 E Santa Clara St, San Jose", ("1. 260", "260")),
    ])
    def test_says_so_when_slack_would_send_another_line(self, a, b, sent, fix):
        """Two lines starting "1.": Slack reads the first, whichever it is."""
        r = _page(self.BLOCKED + f"""await e({json.dumps(a)}, {json.dumps(b)}); pick("site-R"); use();
          const bad = [state().slack, said(), state().blocked, alerts.at(-1), document.getElementById("smap-now").textContent]; await e({json.dumps(fix[0])}, {json.dumps(fix[1])});
          return {{ bad, good: [state().slack, said(), state().blocked] }};""")
        assert r["bad"][0] == sent and f'Slack would send "{sent}"' in r["bad"][1] and r["bad"][2] is True
        assert r["bad"][3] == r["bad"][1] and "Undo that edit" not in r["bad"][4]
        assert r["good"][0].startswith("Richey Training Center") and r["good"][2] is False
        assert "Staging is now" in r["good"][1]

    @pytest.mark.parametrize("a,b", [
        ("Staging Area Recommendations:\n", ""), ("Staging Area Recommendations:", "Staging picks"),
        ("\n3. ", "\n---\n3. "), ("\n3. ", "\nGate codes:\n3. "),
        ("Richey Training Center, 155 W Hedding St, San Jose, CA — D", "Richey Training Center,\n155 W Hedding St — D"),
        ("1. Richey", "Richey"), ("---\nLPB Range Ring Analysis\n", "1. Subject Category: Hiker\n2. Koester: 1 mi\n"),
    ])
    @pytest.mark.parametrize("end", ["undo()", 'pick("site-S"); use()'])
    def test_damage_to_the_list_never_costs_other_corrections(self, a, b, end):
        r = _page(self.BLOCKED + f"""pick("site-R"); use(); await e("Agency: TEST", "Agency: FIXED PD");
          await e({json.dumps(a)}, {json.dumps(b)}); {end}; return {{ s: state(), t: ta().value }};""")
        text, rings = r["t"], "Koester: 1 mi" in b
        assert "Agency: FIXED PD" in text and r["s"]["blocked"] is False
        assert "Richey" not in text, text
        want = "260 E Santa Clara St, San Jose" if end == "undo()" else "Sheriff's Office"
        assert r["s"]["slack"].startswith(want)
        nums = [int(n) for n in re.findall(r"^(\d+)\. ", text, re.M)]
        n = 4 if end == "undo()" else 5
        assert nums == list(range(1, n + 1)) + ([1, 2] if rings else []), text
        assert "---\n---" not in text, text

    def test_a_retyped_first_line_and_a_deleted_heading_together(self):
        r = _page(self.BLOCKED + """pick("site-R"); use(); await e("1. Richey", "1. THE Richey");
          await e("Staging Area Recommendations:\\n", ""); undo(); return { s: state(), t: ta().value };""")
        assert r["s"]["slack"] == "260 E Santa Clara St, San Jose" and "Richey" not in r["t"], r["t"]

    def test_undo_puts_a_deleted_staging_line_back(self):
        r = _page(self.BLOCKED + """pick("site-R"); use(); await e(/^Staging Area for Resources:.*\\n/m, ""); undo();
          return [ta().value.match(/^Staging Area for Resources:.*$/gm), state().blocked];""")
        assert r == [["Staging Area for Resources: 260 E Santa Clara St, San Jose — Sandwich Shop"], False]

    def test_the_old_panel_cannot_change_staging_after_the_lock(self):
        r = _page(self.BLOCKED + """_smapFail(new Error("x")); const t = ta().value, d = JSON.stringify(_rawMapData.staging);
          const place = { address: "1 A St, San Jose", lat: 37.33, lng: -121.88 };
          _overrideSetLocked(true); _overrideRenderResults(place, [{ display: "2 B St", lat: 37.33, lng: -121.88 }], "address");
          const off = document.getElementById("override-results").children.map((c) => c.children[1].disabled);
          _overrideCommit(place, null, "address");
          return [off, ta().value === t, JSON.stringify(_rawMapData.staging) === d];""")
        assert r == [[True, True], True, True]

    def test_the_old_panel_does_not_offer_a_retyped_place_at_the_old_coordinates(self):
        r = _page(self.BLOCKED + """const n = () => _overrideParseRankedRecs().map((x) => x.n); const a = n();
          await e("55 N 7th St", "1 Other Rd"); _smapFail(new Error("x")); return [a, n()];""")
        assert r == [[1, 2, 3, 4], [1, 3, 4]]

    def test_undo_empties_caltopo_when_the_form_gave_no_map_data(self):
        r = _page("""await open({ data: {} }); pick("site-R"); use(); document.getElementById("smap-undo").click();
          return _rawMapData.staging;""")
        assert r == []

    def test_a_recommendation_with_trailing_spaces_is_not_listed_twice(self):
        r = _page("""await open({ text: TEXT.replace("restrooms likely.\\n3.", "restrooms likely.  \\n3.") });
          pick("rec-2"); use(); return ta().value;""")
        assert re.findall(r"^(\d+)\. ", r, re.M) == ["1", "2", "3", "4"], r

    def test_the_message_stops_claiming_a_place_that_was_typed_over(self):
        r = _page(self.BLOCKED + """pick("site-R"); use(); const a = said(); await e("1. Richey", "1. Other");
          const card = document.getElementById("smap-card").textContent; return [a, said(), card];""")
        assert "Staging is now" in r[0] and "Staging is now" not in r[1] and "use this place" not in r[2]

    def test_a_new_form_does_not_inherit_the_slack_warning(self):
        r = _page(self.BLOCKED + """await e("Agency:", "1. Call RP\\nAgency:"); pick("site-R"); use(); const a = _smap.clash;
          await _smapShow(); return [a, _smap.clash];""")
        assert r == [True, False]

    def test_no_map_means_no_tap_the_map(self):
        r = _page("""await open({ map: false }); await sleep(5); _smapSay(""); const a = said();
          return [a, _smapTap("yes", "no")];""")
        assert "tap" not in r[0] and r[1] == "no"

    @pytest.mark.parametrize("edit", [
        '/^Staging Area for Resources:.*$/m, "Staging Area for Resources: the old firehouse"',
        '/^1\\. .*$/m, "1. 1 Typed St, San Jose — Typed."',
        '/^Staging Area for Resources:.*\\n/m, ""',
    ])
    def test_undo_does_not_call_typed_over_staging_the_original(self, edit):
        r = _page("await open(); ta().value = ta().value.replace(" + edit + """); pick("site-R"); use();
          document.getElementById("smap-undo").click(); return [said(), _stagingGuardBlocks(), document.getElementById("smap-status").className];""")
        assert "original" not in r[0].lower() and "edited" in r[0] and "dispatch buttons stop" in r[0]
        assert r[1] is True and "is-warn" in r[2]

    def test_undo_back_to_deleted_staging_does_not_say_it_was_typed(self):
        r = _page("""await open(); ta().value = ta().value.replace(/^Staging Area for Resources:.*\\n/m, "").replace(/^\\d\\. .*\\n/gm, "");
          pick("site-R"); use(); document.getElementById("smap-undo").click(); return said();""")
        assert "there is no staging yet" in r

    @pytest.mark.parametrize("line,sent", [
        ("Example Elementary School. 0.25 mi from LKP; parking ~15 vehicles.", "Example Elementary School"),
        ("Joseph D. Example County Park. ~9.3 mi from LKP; parking ~40 vehicles.", "Joseph D. Example County Park"),
        ("600 St. James St. 1 mi from LKP.", "600 St. James St"),
        ("260 E Santa Clara St, San Jose — Shop. 0.9 mi from LKP.", "260 E Santa Clara St, San Jose"),
        ("37.33842, -121.88481 — Officer-designated staging location", "37.33842, -121.88481"),
        ("Mt. 5 Mile House Rd, San Jose", "Mt. 5 Mile House Rd, San Jose"),
        ("Example School. <0.1 mi from LKP; parking ~15 vehicles.", "Example School"),
        ("Example School. 4+ mi from LKP; parking ~15 vehicles.", "Example School"),
        # An officer's own directions are the place.
        ("Hwy 9 and Skyline Blvd. 2 mi north of the summit — Officer-designated staging location", "Hwy 9 and Skyline Blvd. 2 mi north of the summit"),
        ("Hwy 9 and Skyline Blvd. 2 mi from the summit", "Hwy 9 and Skyline Blvd. 2 mi from the summit"),
    ])
    def test_a_recommendation_with_no_dash_sends_the_place_not_the_sentence(self, line, sent):
        r = _page(f"""const put = (n) => TEXT.replace(new RegExp("^" + n + "\\\\. .*$", "m"), () => n + ". " + {json.dumps(line)});
          await open({{ text: put(1) }}); const out = [state().slack, decodeURIComponent(links()["Google Maps"].split("/search/")[1])];
          await open({{ text: put(2) }}); pick("rec-2"); use(); return out.concat(state().slack);""")
        assert r == [sent] * 3

    def test_a_recommendation_with_no_dash_is_named_by_its_place(self):
        assert _page("""return _smapDescribe("Example Elementary School. 0.25 mi from LKP; parking ~15 vehicles; well-lit.");""") == {
            "title": "Example Elementary School", "sub": "", "details": "parking ~15 vehicles; well-lit"}

    def test_undo_on_a_form_with_no_staging_says_so(self):
        r = _page("const SEP = '', RINGS = '';" + self.NO_LIST + """ta().value = ta().value.replace(/^Staging Area for Resources:.*$/m, "Staging Area for Resources: ");
          _stagingSnapshotRecord(); pick("site-R"); use(); document.getElementById("smap-undo").click(); return said();""")
        assert "there is no staging yet" in r

    def test_choosing_writes_a_deleted_staging_line_again(self):
        r = _page(self.BLOCKED + """await e(/^Staging Area for Resources:.*\\n/m, ""); const t = ta().value;
          pick("site-R"); use(); const s = state(); undo(); const exact = ta().value === t;
          pick("site-R"); use(); await e("Agency: TEST", "Agency: FIXED PD"); undo();
          return [s.line, s.blocked, exact, ta().value === t.replace("Agency: TEST", "Agency: FIXED PD")];""")
        assert r[0].startswith("Richey Training Center") and r[1:] == [False, True, True]

    @pytest.mark.parametrize("end", ["undo()", 'pick("site-S"); use()'])
    def test_says_when_a_retyped_recommendation_is_rebuilt(self, end):
        r = _page(self.BLOCKED + f"""pick("site-R"); use(); await e("55 N 7th St", "LOCKED 55 N 7th St"); {end}; return said();""")
        assert "changes typed in it are gone" in r

    def test_a_dollar_sign_in_a_name_is_just_a_dollar_sign(self):
        r = _page(self.BLOCKED.replace("await open()", """const T = TEXT.replace("55 N 7th St, San Jose — Example Elementary School.", () => "55 N 7th St $&$1 — Garage, $10 per car.");
          const d = DATA(); d.staging[1].label = "2. 55 N 7th St $&$1 — Garage, $10 per car."; await open({ text: T, data: d })""") + """
          pick("rec-2"); use(); return { t: ta().value, s: state(), n: T.split("\\n").length };""")
        assert r["t"].count("Request received by dispatcher") == 1 and len(r["t"].split("\n")) == r["n"] + 1
        assert r["s"]["slack"] == "55 N 7th St $&$1" and r["s"]["line"].startswith("55 N 7th St $&$1")

    NO_LIST = """const T = TEXT.replace(/---\\nStaging Area Recommendations:[\\s\\S]*?---\\nLPB Range/, "---\\nLPB Range")
        .replace(SEP + "LPB Range Ring Analysis\\n", RINGS); const d = DATA(); d.lkp = null; d.staging = [];
      const btn = document.getElementById("incident-map-btn"); btn.style.display = "none"; await open({ text: T, data: d });"""

    @pytest.mark.parametrize("sep,rings", [("", "LPB Range Ring Analysis\n1. Subject Category: Hiker\n"), ("", ""),
                                           ("---\n", "LPB Range Ring Analysis\n1. Subject Category: Hiker\n")])
    def test_a_form_with_no_list_still_sends_the_choice_everywhere(self, sep, rings):
        """No LKP means no recommendations section. Slack reads the first "1."."""
        r = _page(f"const SEP = {json.dumps(sep)}, RINGS = {json.dumps(rings)};" + self.NO_LIST + """
          pick("site-R"); use(); const one = state(), shown = btn.style.display; pick("site-S"); use(); const two = state();
          ta().value = ta().value.replace("Agency: TEST", "Agency: FIXED PD"); await ta().fire("change");
          document.getElementById("smap-undo").click();
          return { one, two, shown, after: btn.style.display, same: ta().value === T.replace("Agency: TEST", "Agency: FIXED PD"), text: ta().value };""")
        assert r["one"]["slack"] == "Richey Training Center, 155 W Hedding St, San Jose, CA"
        assert r["two"]["slack"].startswith("Sheriff's Office, 55 W Younger")
        assert "Richey" in r["one"]["first"]["label"] and r["shown"] == "inline-flex" and r["after"] == "none"
        assert r["same"] is True, r["text"]

    def test_editing_the_lkp_later_does_not_change_what_the_bar_says_was_sent(self):
        r = _page(self.SOLE + """use(); ta().value = ta().value.replace(/^Last Known Position:.*$/m, "Last Known Position: 1 Other St, Gilroy");
          await ta().fire("change"); return [state().slack, document.getElementById("smap-now").textContent, links()["Google Maps"]];""")
        assert r[0] == "200 E Santa Clara St, San Jose, CA"
        assert "Staging: 200 E Santa Clara St" in r[1] and "200%20E%20Santa" in r[2]

    def test_undo_still_works_when_the_list_was_deleted_by_hand(self):
        r = _page("""await open(); pick("rec-2"); use();
          ta().value = ta().value.replace(/^Staging Area Recommendations:$/m, ""); document.getElementById("smap-undo").click();
          return [ta().value.replace(/\\n---\\n---\\n/g, "\\n---\\n") === TEXT, state().slack, said(), ta().value];""")
        assert r[1] == "260 E Santa Clara St, San Jose" and "are gone" in r[2], r[3]

    def test_dispatch_lock_stops_every_way_to_change_staging(self):
        r = _page("""await open(); pick("rec-2"); use(); pick("rec-3"); const was = ta().value;
          _overrideSetLocked(true);
          const dis = [document.getElementById("smap-use").disabled, document.getElementById("smap-undo").disabled,
            document.getElementById("smap-query").disabled, document.getElementById("smap-find").disabled];
          _smapUse(_smapPlaces()[0]); _smapUndo(); await search("1 Main St");
          mapLog.map.handlers.click({ latlng: { wrap: () => ({ lat: 37.33, lng: -121.88 }) } }); await sleep(350);
          const kept = ta().value === was; _overrideSetLocked(false);
          return { dis, kept, calls: calls.length, open: !document.getElementById("smap-use").disabled };""")
        assert r == {"dis": [True] * 4, "kept": True, "calls": 0, "open": True}


class TestStagingMapSearch:
    @pytest.mark.parametrize("typed,payload", [
        ("37.33520, -121.88110", {"lat_lng": {"lat": 37.3352, "lng": -121.8811}}),
        ("(37.33520,-121.88110)", {"lat_lng": {"lat": 37.3352, "lng": -121.8811}}),
        ("37.33520 -121.88110", {"lat_lng": {"lat": 37.3352, "lng": -121.8811}}),
        ("10S 598000E 4132500N", {"utm": "10S 598000E 4132500N"}),
        ("10s 598000 4132500", {"utm": "10S 598000E 4132500N"}),
        ("10S 598000mE, 4132500mN", {"utm": "10S 598000E 4132500N"}),
        ("37°20'10\"N 121°53'05\"W", {"lat_lng": {"lat": 37.336111, "lng": -121.884722}}),
        ("37° 20.17' N, 121° 53.08' W", {"lat_lng": {"lat": 37.336167, "lng": -121.884667}}),
        ("37.33 N 121.88 W", {"lat_lng": {"lat": 37.33, "lng": -121.88}}),
        ("N37.33 W121.88", {"lat_lng": {"lat": 37.33, "lng": -121.88}}),
        ("33.9 S 151.2 E", {"lat_lng": {"lat": -33.9, "lng": 151.2}}),
        ("37 20 10 N 121 53 05 W", {"lat_lng": {"lat": 37.336111, "lng": -121.884722}}),
        ("50 N 100 W", {"address": "50 N 100 W"}),
        ("100 N 1st St", {"address": "100 N 1st St"}),
        ("12 N 4th St, San Jose", {"address": "12 N 4th St, San Jose"}),
        ("10.30 11.45", {"address": "10.30 11.45"}),
        ("1000 S 7th St", {"address": "1000 S 7th St"}),
    ])
    def test_one_box_reads_all_three_forms(self, typed, payload):
        assert _page(f"return _smapParseQuery({json.dumps(typed)}).payload;") == payload

    @pytest.mark.parametrize("typed", ["", "   ", "95.2, -121.9", "-121.88110, 37.33520", "10S 598000", "10S 598000E", "37 70 10 N 121 53 05 W", "95.1 N 121.2 W"])
    def test_input_that_cannot_be_right_costs_no_lookup(self, typed):
        r = _page(f"await open(); await search({json.dumps(typed)}); return [calls.length, said()];")
        assert r[0] == 0 and r[1]

    def test_results_become_pins_and_can_be_used(self):
        r = _page("""await open(); reply = answer({ address: "1000 S 7th St, San Jose", lat: 37.32, lng: -121.872 },
            [{ display: "Example Market, 222 Keyes St, San Jose", lat: 37.321, lng: -121.873, amenity: "supermarket" }]);
          await search("1000 S 7th St, San Jose");
          const before = ta().value === TEXT, sent = calls[0];
          const listed = rows().slice(0, 2).map((x) => x.textContent), pins = mapLog.group.pins.length;
          rows()[1].click(); use(); const s = state();
          return { before, sent, listed, pins, s, still: rows().length };""")
        assert r["before"] is True, "a search on its own must not change staging"
        assert r["sent"]["url"] == "/apply-staging-override"
        assert r["sent"]["body"] == {"address": "1000 S 7th St, San Jose",
                                     "lkp": {"lat": 37.33803, "lng": -121.88532}}
        assert "Example Market" in r["listed"][1] and r["pins"] == 9
        assert r["s"]["slack"] == "Example Market, 222 Keyes St, San Jose"
        assert r["s"]["first"]["lat"] == 37.321
        assert r["still"] == 8, "the options must stay on the map after one is used"

    def test_a_used_result_stays_on_the_map_after_the_next_search(self):
        r = _page("""await open(); reply = answer({ address: "1000 S 7th St, San Jose", lat: 37.32, lng: -121.872 });
          await search("1000 S 7th St, San Jose"); use();
          reply = answer({ address: "5 Other St, San Jose", lat: 37.35, lng: -121.90 }); await search("5 Other St, San Jose");
          return _smapPlaces().filter((p) => p.kind === "found").map((p) => [p.badge, p.title, p.inUse]);""")
        assert sorted(r) == [["A", "5 Other St, San Jose", False], ["✓", "1000 S 7th St, San Jose", True]]

    def test_a_result_already_recommended_is_not_pinned_twice(self):
        r = _page("""await open(); reply = answer({ address: "9 X St, San Jose", lat: 37.35, lng: -121.88 },
            [{ display: "Example Elementary School, 55 N 7th St, San Jose", lat: 37.33945, lng: -121.88511 }]);
          await search("9 X St, San Jose"); return [_smap.found.length, said()];""")
        assert r[0] == 1 and "1 already in the list" in r[1]

    @pytest.mark.parametrize("display,lat,new", [
        ("Example Elementary School, 55 N 7th St, San Jose", 37.3398, 0),           # 39 m away
        ("Example Elementary School, 55 North 7th Street, San Jose", 37.3398, 0),
        ("55 n. 7th st., San Jose", 37.3398, 0),
        ("Example Cafe, 57 N 7th St, San Jose", 37.3398, 1),
        ("Example Cafe, 55 S 7th St, San Jose", 37.3398, 1),
        ("Example Cafe, 55 N 7th Ave, San Jose", 37.3398, 1),
        ("Example Elementary School, 55 N 7th St, San Jose", 37.3460, 1),           # 730 m: one position is wrong
    ])
    def test_the_same_address_is_a_repeat_even_when_its_pin_is_a_little_off(self, display, lat, new):
        r = _page(f"""await open(); reply = answer({{ address: "37.34, -121.885", lat: 37.34, lng: -121.885 }},
            [{{ display: {json.dumps(display)}, lat: {lat}, lng: -121.88511 }}]);
          document.getElementById("smap-area").click(); await sleep(5); return [_smap.found.length, said()];""")
        assert r[0] == new and ("1 already in the list" in r[1]) == (not new)

    def test_a_park_with_no_address_is_a_repeat_at_the_same_spot(self):
        r = _page("""await open(); reply = answer({ address: "37.34, -121.885", lat: 37.34, lng: -121.885 },
            [{ display: "Example Park, San Jose", lat: 37.34205, lng: -121.88200 }]);
          document.getElementById("smap-area").click(); await sleep(5); return [_smap.found.length, said()];""")
        assert r[0] == 0 and "1 already in the list" in r[1]

    def test_two_places_with_no_address_are_not_the_same_place(self):
        r = _page("""await open(); reply = answer({ address: "37.34, -121.885", lat: 37.34, lng: -121.885 },
            [{ display: "Other Park, San Jose", lat: 37.3423, lng: -121.8820 }]);
          document.getElementById("smap-area").click(); await sleep(5); return _smap.found.length;""")
        assert r == 1

    def test_typing_a_site_name_selects_the_site(self):
        """'Richey Center' as TEXT sends phones 24 km away (#646)."""
        r = _page("""await open(); reply = answer({ address: "Richey Center", lat: 37.3525148, lng: -121.906472 });
          await search("Richey Center"); const sel = _smap.selectedId; use(); return [sel, state().slack];""")
        assert r == ["site-R", "Richey Training Center, 155 W Hedding St, San Jose, CA"]

    def test_a_tap_looks_up_the_spot_and_a_double_tap_does_not(self):
        r = _page("""await open(); reply = answer({ address: "37.33000, -121.88000", lat: 37.33, lng: -121.88 });
          const tap = () => mapLog.map.handlers.click({ latlng: { wrap: () => ({ lat: 37.33, lng: -121.88 }) } });
          tap(); tap(); mapLog.map.handlers.dblclick(); await sleep(350); const dbl = calls.length;
          const f = mapLog.frames; tap(); await sleep(350); const moved = mapLog.frames - f; use();
          return { dbl, sent: calls.map((c) => c.body.lat_lng), moved, s: state() };""")
        assert r["dbl"] == 0 and r["sent"] == [{"lat": 37.33, "lng": -121.88}]
        assert r["moved"] == 0, "the map must not jump away from the tapped spot"
        assert r["s"]["slack"] == "37.33000, -121.88000"
        assert "map pin" in r["s"]["log"][0]

    def test_area_search_sends_a_radius_the_server_accepts_and_lists_only_places(self):
        r = _page("""await open(); const out = [];
          reply = answer({ address: "37.35000, -121.90000", lat: 37.35, lng: -121.90 },
            [{ display: "Example Hall, 7 A St, San Jose", lat: 37.351, lng: -121.901 }], { search_radius_m: 1200 });
          for (const h of [0.05, 0.004, 0.0004]) { view = { s: 37.35 - h, n: 37.35 + h, w: -121.9 - h, e: -121.9 + h };
            await document.getElementById("smap-area").click(); await sleep(5); out.push(calls[calls.length - 1].body.radius_m); }
          return { out, titles: _smap.found.map((p) => p.title) };""")
        lo, mid, hi = r["out"][2], r["out"][1], r["out"][0]
        assert (lo, hi) == (300, 1200) and 300 < mid < 1200 and isinstance(mid, int)
        assert r["titles"] == ["Example Hall"]

    def test_far_result_warns_and_can_still_be_used(self):
        r = _page("""await open(); reply = answer({ address: "1 Far Rd, Gilroy", lat: 37.0, lng: -121.57 }, [],
            { resolved_locality: "Gilroy", lkp_divergence: { distance_mi: 29.1, distance_km: 46.8 } });
          await search("1 Far Rd, Gilroy"); return [said(), document.getElementById("smap-use").disabled, card()];""")
        assert "Gilroy" in r[0] and "29.1 mi (46.8 km)" in r[0] and "You can still use it" in r[0]
        assert r[1] is False and "⚠" in r[2]

    def test_city_correction_reaches_the_event_log(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, Milpitas", lat: 37.43, lng: -121.90 }, [],
            { city_correction_note: "Staging override address re-geocoded: example" });
          await search("1 A St, Milpitas"); use(); return ta().value;""")
        assert "Staging override address re-geocoded: example" in r

    @pytest.mark.parametrize("status,headers,expect", [
        (422, {}, "not found"), (400, {}, "could not be read"), (500, {}, "had a problem"),
        (401, {}, "sign-in"), (429, {"Retry-After": "60"}, "one minute"),
    ])
    def test_a_failed_search_says_what_to_do_and_keeps_the_list(self, status, headers, expect):
        r = _page(f"""await open(); reply = () => ({{ status: {status}, headers: {json.dumps(headers)}, body: {{}} }});
          await search("1 Main St"); return [said(), _smap.busy, rows().length, ta().value === TEXT];""")
        assert expect in r[0] and r[1:] == [False, 6, True]

    def test_utm_the_page_sends_is_utm_the_server_reads(self):
        """The server wants the E and N, and radio readouts leave them out."""
        pattern = re.search(r'r"(\^\\s\*\(\\d\{1,2\}\)[^"]+)"', _MAIN).group(1)
        for typed in ("10s 598000 4132500", "10S598000E 4132500N", "10 S 598000 4132500"):
            sent = _page(f"return _smapParseQuery({json.dumps(typed)}).payload.utm;")
            assert re.match(pattern, sent), sent

    @pytest.mark.parametrize("do", ['pick("site-R")', 'pick("rec-2"); use()'])
    def test_a_search_that_finishes_late_does_not_replace_what_was_picked(self, do):
        r = _page("""await open(); reply = async () => { await sleep(40);
            return answer({ address: "9 X St, Reno", lat: 39.5, lng: -119.8 })(); };
          const p = search("9 X St, Reno"); await sleep(5); """ + do + """; const sel = _smap.selectedId, f = mapLog.frames;
          await p; await sleep(60); return [_smap.selectedId === sel, mapLog.frames === f, _smap.found.length];""")
        assert r == [True, True, 1]

    def test_a_failed_search_does_not_leave_the_last_answer_one_click_from_use(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, San Jose", lat: 37.35, lng: -121.90 });
          await search("1 A St"); const was = _smap.selectedId; reply = () => ({ status: 422, body: { detail: "Address could not be geocoded" } });
          await search("nonsense"); return [was, _smap.selectedId, document.getElementById("smap-use"), _smap.found.length];""")
        assert r[0].startswith("found-") and r[1] == "rec-1" and r[2] is None and r[3] == 1

    def test_the_view_comes_back_after_a_far_search_but_stays_put_for_a_tap(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, San Jose", lat: 37.35, lng: -121.90 });
          let f = mapLog.frames; await search("1 A St"); const near = mapLog.frames - f;
          zoom = 6; f = mapLog.frames; await search("1 A St"); const wide = mapLog.frames - f;
          f = mapLog.frames; mapLog.map.handlers.click({ latlng: { wrap: () => ({ lat: 37.33, lng: -121.88 }) } });
          await sleep(350); return [near, wide, mapLog.frames - f];""")
        assert r == [0, 1, 0]

    def test_show_all_frames_every_nearby_place_and_not_a_distant_site(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, Los Gatos", lat: 37.22, lng: -121.98 });
          await search("1 A St, Los Gatos"); document.getElementById("smap-fit").click(); const near = mapLog.fit.map(String);
          _rawMapData.lkp = { lat: 36.79, lng: -118.91 }; document.getElementById("smap-fit").click();
          return { near, far: mapLog.fit.map(String), site: String([_smapSites()[0].lat, _smapSites()[0].lng]) };""")
        assert "37.22,-121.98" in r["near"] and r["site"] in r["near"] and len(r["near"]) == 8
        assert r["site"] not in r["far"]

    FAR = "const d = DATA(); Object.assign(d.staging[3], { lat: 39.5, lng: -123.8 }); const FAR = '39.5,-123.8';"

    def test_a_far_recommendation_does_not_shrink_the_opening_view(self):
        r = _page(self.FAR + """await open({ data: d }); const opened = mapLog.fit.map(String);
          document.getElementById("smap-fit").click();
          return { opened: opened.includes(FAR), n: opened.length, all: mapLog.fit.map(String).includes(FAR), rows: rows().map((x) => x.dataset.id),
            pins: mapLog.group.pins.length };""")
        assert r["opened"] is False and r["n"] == 4      # three recommendations and the LKP
        assert r["all"] is True and "rec-4" in r["rows"] and r["pins"] == 7

    def test_a_far_place_in_force_is_still_in_the_opening_view(self):
        assert _page("""const d = DATA(); Object.assign(d.staging[0], { lat: 39.5, lng: -123.8 });
          await open({ data: d }); return mapLog.fit.map(String).includes("39.5,-123.8");""") is True

    def test_with_no_lkp_nothing_is_left_out_of_the_opening_view(self):
        assert _page(self.FAR + """d.lkp = null; await open({ data: d }); return mapLog.fit.map(String).includes(FAR);""") is True

    def test_nothing_here_is_not_said_when_the_lookup_failed(self):
        r = _page("""await open(); const out = [], at = { address: "37.35, -121.9", lat: 37.35, lng: -121.90 };
          reply = answer(at, [], { nearby_ok: false }); await search("1 A St"); out.push(said());
          await document.getElementById("smap-area").click(); await sleep(5); out.push(said());
          reply = answer(at, [], { nearby_ok: true, nearby_without_address: 2 });
          await document.getElementById("smap-area").click(); await sleep(5); out.push(said()); return out;""")
        for said in r[:2]:
            assert "could not be looked up" in said and "no other" not in said and "No new" not in said
        assert "2 more have no street address" in r[2]

    def test_a_place_with_no_number_says_what_phones_will_search_for(self):
        r = _page("""await open(); reply = answer({ address: "9 X St, San Jose", lat: 37.35, lng: -121.90 },
            [{ display: "Example Cafe, North Example Avenue, Los Gatos", lat: 37.351, lng: -121.901 }]);
          await search("9 X St"); const one = card(); pick(_smap.found[1].id); return [one, card()];""")
        assert "No street number" not in r[0]
        assert 'search for "Example Cafe, North Example Avenue, Los Gatos"' in r[1]

    @pytest.mark.parametrize("text,exact", [
        ("260 E Santa Clara St, San Jose", True), ("Example Hall, 7 A St, San Jose", True), ("12B Main St", True),
        ("37.34260, -121.71650", True), ("5th Street Cafe, San Jose", False), ("Rose Garden, San Jose", False),
        ("Hume", False), ("Example Cafe, North Example Avenue", False),
    ])
    def test_what_counts_as_an_exact_place(self, text, exact):
        assert _page(f"return _smapIsExact({json.dumps(text)});") is exact

    def test_the_locked_message_goes_when_the_lock_does(self):
        r = _page("await open(); _overrideSetLocked(true); const a = said(); _overrideSetLocked(false); return [a, said()];")
        assert "locked" in r[0] and "locked" not in r[1]

    def test_a_slow_search_does_not_stop_a_choice_or_the_undo(self):
        r = _page("""await open(); reply = async () => { await sleep(60);
            return answer({ address: "9 X St, San Jose", lat: 37.35, lng: -121.88 })(); };
          const p = search("9 X St, San Jose"); await sleep(5);
          pick("site-R"); const free = !document.getElementById("smap-use").disabled; use();
          const one = state().slack; document.getElementById("smap-undo").click(); const two = state().slack;
          pick("rec-2"); use(); await p; await sleep(80);
          return { free, one, two, end: state().slack, found: _smap.found.length };""")
        assert r["free"] is True and r["one"].startswith("Richey Training Center, 155")
        assert r["two"] == "260 E Santa Clara St, San Jose"
        assert r["end"] == "55 N 7th St, San Jose" and r["found"] == 1

    def test_a_search_with_no_answer_gives_up(self):
        r = _page("""AbortSignal.timeout = (ms) => ({ ms }); let sig = null; const real = fetch;
          await open(); reply = () => { const e = new Error("t"); e.name = "TimeoutError"; throw e; };
          await search("9 X St"); return [_SMAP_LOOKUP_MS, said(), _smap.busy];""")
        assert r[0] == 30000 and "no answer after 30 seconds" in r[1] and r[2] is False
        assert "signal: AbortSignal.timeout ? AbortSignal.timeout(_SMAP_LOOKUP_MS)" in _HTML

    def test_an_error_page_that_is_not_json_is_reported_as_an_app_problem(self):
        r = _page("""await open(); const f = reply; reply = () => ({ status: 502, get body() { throw new Error("html"); } });
          await search("9 X St"); return said();""")
        assert "had a problem" in r

    def test_no_connection_is_not_a_dead_end(self):
        r = _page("""await open(); reply = () => { throw new Error("offline"); }; await search("1 Main St");
          pick("rec-2"); use(); return [said(), state().slack];""")
        assert r[1] == "55 N 7th St, San Jose"

    def test_an_answer_that_arrives_after_a_new_form_is_dropped(self):
        r = _page("""await open(); reply = async () => { await sleep(40);
            return answer({ address: "9 Old St", lat: 37.35, lng: -121.88 })(); };
          const p = search("9 Old St"); await sleep(10); _smapReset(); await p; await sleep(60);
          return [_smap.found.length, _smap.busy, _smap.on];""")
        assert r == [0, False, False]


class TestStagingMapSearchFormats:
    """What dispatchers copy from a radio log, a GPS, CalTopo or a Google Maps link."""

    @staticmethod
    def _parse(typed, lkp="DATA().lkp"):
        return _page(f"return _smapParseQuery({json.dumps(typed)}, {lkp});")

    @pytest.mark.parametrize("typed", [
        "UTM 10S 590309E 4142188N", "utm: 10S 590309 4142188", "10S 590,309E 4,142,188N", "10S E590309 N4142188",
        "10S E 590309, N 4142188", "10S 590309mE 4142188mN", "10S 0590309E 4142188N", "Zone 10S 590309E 4142188N",
        # the same place as a grid
        "10SEG9030942188", "10S EG 90309 42188", "10s eg 90309 42188", "MGRS 10S EG 90309 42188", "USNG: 10SEG 90309 42188",
    ])
    def test_utm_and_grid_reach_the_server_as_plain_utm(self, typed):
        r = self._parse(typed)
        assert r["mode"] == "utm" and "note" not in r
        assert re.sub(r" 0(?=\d{6}E)", " ", r["payload"]["utm"]) == "10S 590309E 4142188N"

    # Expected values from the Python `mgrs` package (NGA's GEOTRANS), run once.
    @pytest.mark.parametrize("grid,utm", [
        ("10SEG9865432917", "10S 598654E 4132917N"),    # San Jose City Hall
        ("11SKB7680880644", "11S 276808E 4180644N"),    # Half Dome
        ("11SLA8440848903", "11S 384408E 4048903N"),    # Mt Whitney
        ("10TEL6728984496", "10T 567289E 4584496N"),    # Mt Shasta
        ("10SEG4591585961", "10S 545915E 4185961N"),    # Golden Gate Bridge
        ("11SNA1630711260", "11S 516307E 4011260N"),    # Badwater Basin
        ("10SGF6607299052", "10S 766072E 4099052N"),    # just west of 120 W
        ("11SKA3392799052", "11S 233927E 4099052N"),    # just east of it
        ("10SFE6244274353", "10S 662442E 3974353N"),
        ("10TGK1325536301", "10T 713255E 4436301N"),
    ])
    def test_grid_matches_reference(self, grid, utm):
        assert self._parse(grid)["payload"] == {"utm": utm}

    @pytest.mark.parametrize("typed,utm,square", [
        ("10S EG 9030 4218", "10S 590305E 4142185N", None),
        ("10SEG903421", "10S 590350E 4142150N", "100 m"),
        ("10S EG 90 42", "10S 590500E 4142500N", "1,000 m"),
    ])
    def test_a_short_grid_is_a_square_and_says_so(self, typed, utm, square):
        """Same middle-of-the-square answer as the reference tool."""
        r = self._parse(typed)
        assert r["payload"] == {"utm": utm}
        assert (square in r["note"]) if square else ("note" not in r)

    @pytest.mark.parametrize("typed", ["10S EG 903 42188", "10S EG 9030942", "10S SG 90309 42188", "61S EG 90309 42188", "10S ER 90309 42188", "MGRS 10S", "UTM somewhere"])
    def test_a_grid_that_cannot_be_right_costs_no_lookup(self, typed):
        r = _page(f"await open(); await search({json.dumps(typed)}); return [calls.length, said()];")
        assert r[0] == 0 and "Example: 10S" in r[1]

    ASK = "Add the zone. Example: 10S 590309E 4142188N"

    @pytest.mark.parametrize("typed,lat,lng,zone", [
        ("590309E 4142188N", 37.338, -121.885, "10S"), ("E590309 N4142188", 37.338, -121.885, "10S"),
        ("590,309E 4,142,188N", 37.338, -121.885, "10S"), ("UTM 590309 4142188", 37.338, -121.885, "10S"),
        ("384408E 4048903N", 36.6, -118.3, "11S"), ("567289E 4584496N", 41.3, -122.3, "10T"),
    ])
    def test_a_missing_zone_comes_from_the_lkp_and_is_named(self, typed, lat, lng, zone):
        r = self._parse(typed, f"{{ lat: {lat}, lng: {lng} }}")
        assert r["payload"]["utm"].startswith(zone + " ")
        assert r["note"] == f"Zone {zone[:2]} assumed from the LKP."

    @pytest.mark.parametrize("east,zone", [(766072, "10S"), (233927, "11S"), (590309, None), (400000, None)])
    @pytest.mark.parametrize("lng", [-120.02, -120.0, -119.98])
    def test_zone_is_not_guessed_near_the_line(self, lng, east, zone):
        """The wrong zone is 330 miles off. The same numbers can never be near the
        LKP in both zones, so on the line the easting itself decides, and one that
        fits neither is asked about."""
        r = self._parse(f"{east}E 4099052N", f"{{ lat: 36.99, lng: {lng} }}")
        if zone:
            assert r["payload"] == {"utm": f"{zone} {east}E 4099052N"} and "assumed from the LKP" in r["note"]
        else:
            assert r == {"error": self.ASK}

    @pytest.mark.parametrize("typed,lkp", [
        ("590309E 4142188N", "null"), ("590309E 4142188N", "{ lat: 36.8, lng: -119.7 }"),
        ("590309E 4190000N", "DATA().lkp"), ("10 590309E 4142188N", "DATA().lkp"),
    ])
    def test_a_zone_that_cannot_be_worked_out_is_asked_for(self, typed, lkp):
        assert self._parse(typed, lkp) == {"error": self.ASK}

    @pytest.mark.parametrize("typed", [
        "lat 37.3394 long -121.8850", "Lat: 37.3394, Long: -121.8850", "latitude 37.3394 longitude -121.8850",
        "LAT=37.3394 LNG=-121.885", "lat 37.3394; lon -121.885", "Lat 37.3394 N, Long 121.8850 W",
    ])
    def test_labelled_latitude_and_longitude(self, typed):
        assert self._parse(typed) == {"payload": {"lat_lng": {"lat": 37.3394, "lng": -121.885}}, "mode": "lat_lng"}

    @pytest.mark.parametrize("typed", ["37.3394, 121.8850", "(37.3394, 121.8850)", "37.3394 121.8850", "lat 37.3394 long 121.8850",
                                       "https://www.google.com/maps?q=37.3394,121.8850"])
    def test_a_missing_minus_sign_is_not_a_place_in_china(self, typed):
        assert self._parse(typed) == {"error": "Longitude needs a minus sign here. Did you mean 37.3394, -121.8850?"}

    def test_a_refused_search_does_not_leave_the_last_answer_one_click_from_use(self):
        r = _page("""await open(); reply = answer({ address: "1 A St, San Jose", lat: 37.35, lng: -121.90 });
          await search("1 A St"); const was = _smap.selectedId; await search("37.3394, 121.8850");
          return [was, _smap.selectedId, document.getElementById("smap-use"), said()];""")
        assert r[0].startswith("found-") and r[1] == "rec-1" and r[2] is None and "minus sign" in r[3]

    def test_a_missing_minus_sign_costs_no_lookup_from_the_find_button_either(self):
        r = _page("""const t = TEXT.replace("3. Example Park, San Jose", "3. 37.3394, 121.8850"), d = DATA(); d.staging.splice(2, 1);
          await open({ text: t, data: d }); pick("rec-3"); calls.length = 0;
          document.getElementById("smap-card").querySelectorAll("button").find((b) => b.textContent === "Find on the map").click();
          await sleep(5); return [calls.length, said(), _smap.busy];""")
        assert r[0] == 0 and "minus sign" in r[1] and r[2] is False

    def test_east_is_fine_when_the_lkp_is_east(self):
        """Another team may run this in Guam."""
        assert self._parse("13.4443, 144.7937", "{ lat: 13.5, lng: 144.8 }")["payload"] == {"lat_lng": {"lat": 13.4443, "lng": 144.7937}}

    PIN = {"lat_lng": {"lat": 37.3394, "lng": -121.885}}

    @pytest.mark.parametrize("url", [
        "https://www.google.com/maps?q=37.3394,-121.8850",
        "https://maps.google.com/?q=37.3394%2C-121.8850&z=17",
        "https://maps.google.com/maps?q=loc:37.3394,-121.8850",
        "https://www.google.com/maps/search/?api=1&query=37.3394%2C-121.8850",
        "https://www.google.com/maps/search/37.3394,+-121.8850?entry=tts",
        "www.google.com/maps/place/Example+Lot/@37.5001,-121.5001,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d37.3394!4d-121.8850!16s",
        "https://www.google.com/maps/place/37%C2%B020'21.8%22N+121%C2%B053'06.0%22W/@37.5,-121.5,17z/data=!4m4!3m3!8m2!3d37.3394!4d-121.8850",
    ])
    def test_a_google_link_gives_the_pin_not_the_middle_of_the_screen(self, url):
        assert self._parse(url) == {"payload": self.PIN, "mode": "lat_lng"}

    @pytest.mark.parametrize("url", [
        "https://maps.app.goo.gl/abcDEF123", "https://goo.gl/maps/abc", "maps.app.goo.gl/abcDEF123",
        "https://www.google.com/maps/@37.3394,-121.8850,17z",
        "https://www.google.com/maps/dir/37.1,-121.1/37.2,-121.2/@37.15,-121.15,12z",
        "https://www.google.com/maps/dir/A/B/data=!3d37.1!4d-121.1!5m2!3d37.2!4d-121.2",
        "https://caltopo.com/m/ABC12",
    ])
    def test_a_link_without_one_clear_pin_asks_for_the_place(self, url):
        assert self._parse(url) == {"error": "No pin position in that link. Paste the address or coordinates instead."}

    @pytest.mark.parametrize("typed", [
        "1000 S 7th St, San Jose", "10 S Main St", "12 N 4th St, San Jose", "500 E Santa Clara St 95112", "Latham St & Rengstorff Ave",
        "5500 N Example Rd, Fresno", "100 Long St", "Grid Iron Park", "10S", "1 Infinite Loop 95014", "95112 95113", "Zone 7 Water District, Livermore",
    ])
    def test_addresses_and_names_are_still_addresses(self, typed):
        assert self._parse(typed) == {"payload": {"address": typed}, "mode": "address"}

    def test_a_whole_google_link_fits_in_the_box(self):
        """They run past 300 characters with the pin near the end, and a box that
        is too short cuts the paste without a word."""
        assert int(re.search(r'id="smap-query" maxlength="(\d+)"', _HTML).group(1)) >= 1000

    @pytest.mark.parametrize("lat,lng,zone,east,north", [   # from the Python `utm` package
        (37.3377, -121.8863, 10, 598654, 4132917), (37.0, -120.01, 10, 766072, 4099053), (37.0, -119.99, 11, 233928, 4099053)])
    def test_the_lkp_is_placed_in_a_zone_correctly(self, lat, lng, zone, east, north):
        r = _page(f"return _smapUtm({{ lat: {lat}, lng: {lng} }}, {zone});")
        assert abs(r["e"] - east) < 5 and abs(r["n"] - north) < 5

    def test_the_note_is_on_screen_with_the_result(self):
        r = _page("""await open(); reply = answer({ address: "37.42210, -121.97936 — 10S 590309E 4142188N", lat: 37.4221, lng: -121.97936 });
          await search("590309E 4142188N"); const near = said();
          reply = answer({ address: "x", lat: 37.4221, lng: -121.97936 }, [], { lkp_divergence: { distance_mi: 8, distance_km: 13 } });
          await search("10S EG 90 42"); return [near, said(), calls.map((c) => c.body.utm)];""")
        assert "Zone 10 assumed from the LKP." in r[0] and "1,000 m" in r[1] and "8 mi" in r[1]
        assert r[2] == ["10S 590309E 4142188N", "10S 590500E 4142500N"]


class TestFormWithNoLkp:
    """The app then anchors on the home address, so the officer's words sit on
    an "LKP" whose text is only a placeholder. It must never become staging."""

    @staticmethod
    def _run(blank, home, label, run):
        return _page(f"""const d = DATA(); d.lkp.label = {json.dumps(label)}; d.staging = [{{ lat: d.lkp.lat, lng: d.lkp.lng, label: "1. OUTSIDE OF HOME", type: "officer" }}];
          const t = TEXT.replace(/^Last Known Position:.*$/m, {json.dumps("Last Known Position: " + blank)} + {json.dumps(home)})
            .replace(/^1\\. [^]*?\\n---/m, "1. OUTSIDE OF HOME — Officer-designated staging location.\\n---").replace(/^Staging Area for Resources:.*$/m, "Staging Area for Resources: OUTSIDE OF HOME");
          await open({{ text: t, data: d }}); const before = card(); {run}""")

    BLANKS = ["", "[not recorded]", "Not recorded", "UNKNOWN", "n/a", "[Not Recorded]"]

    @pytest.mark.parametrize("blank", BLANKS)
    def test_the_home_address_is_offered(self, blank):
        r = self._run(blank, "\nResidence Address: 12 Example Way, San Jose, CA", "LKP — " + blank,
                      'use(); return { before, slack: state().slack, line: state().line, log: state().log };')
        assert "The home address is 12 Example Way, San Jose, CA" in r["before"] and "Use the home address" in r["before"]
        assert r["slack"] == r["line"] == "12 Example Way, San Jose, CA"
        assert "using the home address" in r["log"][0]

    @pytest.mark.parametrize("blank", BLANKS)
    @pytest.mark.parametrize("home", ["", "\nResidence Address: Not recorded", "\nResidence Address: [not recorded]"])
    def test_with_no_address_at_all_none_is_offered(self, blank, home):
        r = self._run(blank, home, "LKP — " + blank, 'return { before, use: !!document.getElementById("smap-use"), slack: state().slack };')
        assert "Use the" not in r["before"] and r["use"] is False and r["slack"] == "OUTSIDE OF HOME"
        assert "No street number" in r["before"]

    def test_a_real_lkp_still_wins_over_the_home(self):
        r = self._run("200 E Santa Clara St, San Jose, CA", "\nResidence Address: 12 Example Way, San Jose, CA", "LKP — x",
                      'use(); return { before, slack: state().slack, log: state().log };')
        assert "Use the LKP address" in r["before"] and r["slack"] == "200 E Santa Clara St, San Jose, CA" and "using the LKP address" in r["log"][0]


class TestStagingMapFailsSoft:
    def test_without_the_map_library_the_list_still_sets_staging(self):
        r = _page("""await open({ map: false }); const cls = document.getElementById("smap").classList.contains("smap-nomap");
          const s0 = said(); pick("rec-2"); use(); return [cls, s0, state().slack, document.getElementById("staging-override-panel").classList.contains("smap-on")];""")
        assert r[0] is True and "did not load" in r[1]
        assert r[2] == "55 N 7th St, San Jose" and r[3] is True

    def test_a_crash_in_the_map_code_brings_back_the_text_controls(self):
        r = _page("""console.error = () => {}; await open(); mapLog.group.clearLayers = () => { throw new Error("boom"); };
          _smapRefresh(); return [_smap.on, document.getElementById("staging-override-panel").classList.contains("smap-on"),
            document.getElementById("override-pick-list").children.length];""")
        assert r[:2] == [False, False] and r[2] > 2

    def test_the_fallback_never_throws_into_the_dispatch_lock(self):
        r = _page("""console.error = () => {}; await open(); _rawMapData.staging = null;
          _overrideRenderPickList = () => { throw new Error("also broken"); };
          Object.defineProperty(_rawMapData, "lkp", { get() { throw new Error("boom"); } });
          let threw = false; try { _overrideSetLocked(true); } catch (e) { threw = true; }
          return [threw, _smap.on, document.getElementById("staging-override-panel").classList.contains("smap-on")];""")
        assert r == [False, False, False]

    def test_starting_over_never_throws_on_a_broken_form(self):
        r = _page("""await open(); Object.defineProperty(_rawMapData, "lkp", { get() { throw new Error("boom"); } });
          _smapReset(); return _smap.on;""")
        assert r is False

    def test_the_keyless_maps_open_when_the_app_does_not_answer(self):
        r = _page("""let asked = null; const real = AbortSignal.timeout.bind(AbortSignal); AbortSignal.timeout = (ms) => { asked = ms; return real(20); };
          reply = () => new Promise(() => {}); const done = await Promise.race([open().then(() => true), sleep(1500).then(() => false)]);
          return [done, asked, mapLog.layers.filter((l) => l.shown).length, document.getElementById("smap").classList.contains("smap-nomap")];""")
        assert r[0] is True and 2000 <= r[1] <= 10000 and r[2] >= 1 and r[3] is False

    # Leaving the summary box fires "change" between the press and the release.
    PRESS = """await open(); const box = document.getElementById("smap"), $ = (id) => document.getElementById(id);
      const edit = (a, b) => { ta().value = ta().value.replace(a, b); return ta().fire("change"); };
      const release = async () => { (document.on.mouseup || []).forEach((f) => f({})); await sleep(5); };"""

    def test_the_first_click_after_typing_in_the_summary_counts(self):
        r = _page(self.PRESS + """pick("rec-3"); const b = $("smap-use"), row = rows()[1], pins = mapLog.group.pins[1];
          await box.fire("mousedown"); await edit("Agency: TEST", "Agency: FIXED PD");
          const kept = [$("smap-use") === b, rows()[1] === row, mapLog.group.pins[1] === pins]; b.click(); await release();
          return { kept, slack: state().slack, fixed: ta().value.includes("Agency: FIXED PD") };""")
        assert r == {"kept": [True, True, True], "slack": "Example Park, San Jose", "fixed": True}

    def test_an_edit_made_before_the_click_is_still_drawn_after_it(self):
        r = _page(self.PRESS + """pick("rec-3"); await box.fire("mousedown"); await edit("2. 55 N 7th St", "2. 1 Other Rd"); await release();
          const after = rows()[1].textContent; await edit("2. 1 Other Rd", "2. 9 Last Rd"); return [after, rows()[1].textContent];""")
        assert "1 Other Rd" in r[0] and "9 Last Rd" in r[1]

    def test_a_place_typed_over_just_before_the_click_is_not_used_at_its_old_position(self):
        r = _page(self.PRESS + """pick("rec-2"); const b = $("smap-use"); await box.fire("mousedown"); await edit("2. 55 N 7th St", "2. 1 Other Rd");
          b.click(); await release(); return [state().slack, _dispatcherStagingOverride, card()];""")
        assert r[0] == "260 E Santa Clara St, San Jose" and r[1] is None and "Find on the map" in r[2]

    BOTH = """console.warn = () => {}; reply = () => ({ body: { streets_url: "https://streets.example/{z}/{y}/{x}?token=k",
        aerial_url: "https://esri.example/{z}/{y}/{x}?token=k" } });
      await open(); const by = (u) => mapLog.layers.find((l) => l.url.includes(u));
      const streets = by("streets.example"), photo = by("esri.example"), flip = () => document.getElementById("smap-layer").click();
      const shown = () => mapLog.layers.filter((l) => l.shown).map((l) => l.url.split("/")[2] + (/USGS\\w+/.exec(l.url) || [""])[0])
        .concat(mapLog.county && mapLog.county.shown ? ["county"] : []);
      const kill = (l) => { for (let i = 0; i < 4; i += 1) l.h.tileerror(); };"""

    @pytest.mark.parametrize("dense", [False, True])
    def test_esri_streets_use_big_tiles(self, dense):
        """Its tiles are 512 pixels, one level up from a 256-pixel map's. With
        only one of the two settings the streets draw at half or double size and
        every pin sits on the wrong street."""
        o = _page(f"globalThis.dense = {json.dumps(dense)};" + self.BOTH + "return streets.options;")
        assert (o["tileSize"], o["zoomOffset"], o["maxZoom"]) == (512, -1, 20)
        assert "maxNativeZoom" not in o, "it has real tiles at every zoom this map reaches"

    def test_a_dead_key_swaps_both_views(self):
        r = _page(self.BOTH + """const a = shown(); kill(streets); const b = shown(); flip(); const c = shown(); kill(photo);
          return { a, b, c, d: shown(), alerts };""")
        assert r["a"] == ["streets.example"]
        assert r["b"] == ["basemap.nationalmap.govUSGSTopo"]
        assert r["c"] == ["basemap.nationalmap.govUSGSImageryOnly", "esri.example"]
        assert r["d"] == ["basemap.nationalmap.govUSGSImageryOnly", "county"]
        assert r["alerts"] == []

    def test_a_dead_key_does_not_move_the_dispatcher_to_the_other_view(self):
        r = _page(self.BOTH + """flip(); kill(streets); const a = [shown(), _smap.layer]; flip(); kill(photo);
          return [a, [shown(), _smap.layer]];""")
        assert r[0] == [["basemap.nationalmap.govUSGSImageryOnly", "esri.example"], "aerial"]
        assert r[1] == [["basemap.nationalmap.govUSGSTopo"], "streets"]

    def test_streets_that_die_after_working_are_still_replaced(self):
        """Nothing lies under the street map, so a hole in it is a blank square."""
        r = _page(self.BOTH + "if (streets.h.tileload) streets.h.tileload(); kill(streets); return shown();")
        assert r == ["basemap.nationalmap.govUSGSTopo"]

    @pytest.mark.parametrize("dense", [False, True])
    @pytest.mark.parametrize("z", [11, 16, 18, 19, 20])
    @pytest.mark.parametrize("lat,lng", [(37.4152, -121.8985), (37.0845, -121.7930), (37.3424, -121.7155)])
    def test_the_county_photo_lands_on_the_right_ground(self, lat, lng, z, dense):
        """The county numbers its tiles from its own corner. Worked out here from
        the county's published origin, not from the page's arithmetic."""
        radius, world = 6378137, 2 * math.pi * 6378137
        east, north = math.radians(lng) * radius, math.asinh(math.tan(math.radians(lat))) * radius
        px = world / 256 / 2 ** z
        gx, gy = (east + world / 2) / px, (world / 2 - north) / px
        got = _page(f"return _smapCountyTiles({{ x: {int(gx // 256)}, y: {int(gy // 256)}, z: {z} }}, {json.dumps(dense)});")
        x, y = gx % 256, gy % 256
        under = [t for t in got if t["x"] <= x < t["x"] + t["size"] and t["y"] <= y < t["y"] + t["size"]]
        assert len(under) == 1, "exactly one piece must cover any point"
        cz, row, col = map(int, under[0]["url"].split("/tile/")[1].split("/"))
        assert cz == min(20, z + dense)
        cpx = world / 256 / 2 ** cz
        cx, cy = (east + 115860600) / cpx, (151575000 - north) / cpx
        assert (col, row) == (int(cx // 256), int(cy // 256))
        scale = 256 / under[0]["size"]
        assert abs((x - under[0]["x"]) * scale - cx % 256) <= scale and abs((y - under[0]["y"]) * scale - cy % 256) <= scale
        for a in (0, 255.9):
            for b in (0, 255.9):
                assert any(t["x"] <= a < t["x"] + t["size"] and t["y"] <= b < t["y"] + t["size"] for t in got), "hole in the square"
        assert all(-t["size"] < t["x"] < 256 and -t["size"] < t["y"] < 256 for t in got), "a piece that cannot be seen"

    def test_aerial_shows_the_county_photo_over_usgs(self):
        r = _page("""reply = () => ({ body: { streets_url: null } }); await open(); const c = mapLog.county, before = c.shown;
          document.getElementById("smap-layer").click();
          const u = mapLog.layers.find((l) => l.url.includes("USGSImageryOnly")), on = [c.shown, u.shown];
          document.getElementById("smap-layer").click();
          return { before, on, off: [c.shown, u.shown], o: c.options };""")
        assert r["before"] is False and r["on"] == [True, True] and r["off"] == [False, False]
        assert r["o"]["zIndex"] > 1, "Leaflet draws grid layers at 1 unless told otherwise"
        (s, w), (n, e) = r["o"]["bounds"]
        assert s < 36.9 and n > 37.48 and w < -122.2 and e > -121.21, "the county must be inside"
        assert not (s < 36.80 < n), "the county server must not be asked about Hollister or Fresno"
        assert "Santa Clara" in r["o"]["attribution"] and "Sanborn" in r["o"]["attribution"]

    def test_a_missing_county_tile_leaves_usgs_showing(self):
        r = _page("""await open(); let ready = 0;
          const t = mapLog.county.createTile({ x: 84616, y: 50827, z: 18 }, () => { ready += 1; });
          const n = t.children.length, imgs = [...t.children], early = ready;
          imgs[0].onerror(); imgs.slice(1).forEach((i) => i.onload());
          return [n, early, t.children.length, ready, imgs.every((i) => i.alt === "")];""")
        assert r[0] >= 4 and r[1] == 0 and r[2] == r[0] - 1 and r[3] == 1 and r[4] is True

    def test_leaving_a_spot_stops_its_downloads(self):
        r = _page("""await open(); const t = mapLog.county.createTile({ x: 84616, y: 50827, z: 18 }, () => {});
          t.children[0].complete = true; const was = t.children[0].src; mapLog.county.h.tileunload({ tile: t });
          return [t.children[0].src === was, [...t.children].slice(1).every((i) => i.src === "data:empty")];""")
        assert r == [True, True]

    def test_the_close_up_goes_nearer_where_the_photo_is_sharp(self):
        r = _page("""await open(); _smapCloseUp({ lat: 37.3424, lng: -121.7155 }); const a = mapLog.at[1];
          _smapCloseUp({ lat: 36.8, lng: -118.9 }); return [a, mapLog.at[1]];""")
        assert r == [18, 17]

    ESRI = """console.warn = () => {}; reply = () => ({ body: { streets_url: null, aerial_url: "https://esri.example/{z}/{y}/{x}?token=k" } });
      await open(); document.getElementById("smap-layer").click();
      const esri = mapLog.layers.find((l) => l.url.includes("esri.example")), usgs = mapLog.layers.find((l) => l.url.includes("USGSImageryOnly"));
      const on = () => [esri.shown, usgs.shown, !!(mapLog.county && mapLog.county.shown)];"""

    def test_with_an_esri_key_its_photo_is_used_everywhere(self):
        """Esri carries the county's own newer photo, so both would be paying twice."""
        r = _page(self.ESRI + """const a = on(); _smapCloseUp({ lat: 36.787, lng: -118.913 }); const z = mapLog.at[1];
          document.getElementById("smap-layer").click(); return { a, z, off: on(), o: esri.options };""")
        assert r["a"] == [True, True, False] and r["off"] == [False, False, False]
        assert r["z"] == 18, "sharp outside the county too"
        assert r["o"]["zIndex"] > 1 and "Powered by" in r["o"]["attribution"] and "esri.com" in r["o"]["attribution"]
        assert "Vantor, Earthstar Geographics, and the GIS User Community" in r["o"]["attribution"]

    @pytest.mark.parametrize("dense", [False, True])
    def test_esri_is_never_asked_past_its_last_common_level(self, dense):
        """On a dense screen Leaflet asks one level finer than it draws, and
        subtracts one from maxZoom, so both limits have to move together."""
        o = _page(f"globalThis.dense = {json.dumps(dense)};" + self.ESRI + "return esri.options;")
        assert o["detectRetina"] is True
        assert o["maxNativeZoom"] + dense == 19
        assert o["maxZoom"] - dense == 20, "the photo must not vanish at the closest zoom"

    def test_a_dead_esri_key_brings_back_the_county_photo(self):
        r = _page(self.ESRI + """for (let i = 0; i < 3; i += 1) esri.h.tileerror(); const three = on(); esri.h.tileerror(); const four = on();
          _smapCloseUp({ lat: 36.787, lng: -118.913 }); const far = mapLog.at[1];
          _smapCloseUp({ lat: 37.3424, lng: -121.7155 }); return { three, four, far, near: mapLog.at[1], alerts };""")
        assert r["three"] == [True, True, False] and r["four"] == [False, True, True]
        assert r["far"] == 17 and r["near"] == 18 and r["alerts"] == []

    def test_a_dead_esri_key_does_not_drag_the_map_off_streets(self):
        r = _page(self.ESRI + """document.getElementById("smap-layer").click(); for (let i = 0; i < 5; i += 1) esri.h.tileerror();
          const a = on(); document.getElementById("smap-layer").click(); return [a, on()];""")
        assert r == [[False, False, False], [False, True, True]]

    def test_holes_in_esris_photo_do_not_switch_it_off(self):
        """It has no close view in parts of Alaska. That is not a dead key."""
        r = _page(self.ESRI + "esri.h.tileload(); for (let i = 0; i < 9; i += 1) esri.h.tileerror(); return on();")
        assert r == [True, True, False]

    def test_without_a_tiles_key_the_street_map_is_usgs(self):
        r = _page("""reply = () => ({ body: { streets_url: null } }); await open();
          return mapLog.layers.filter((l) => l.shown).map((l) => l.url);""")
        assert len(r) == 1 and "USGSTopo" in r[0]

    def test_a_new_form_starts_clean(self):
        r = _page("""await open(); reply = answer({ address: "9 X St", lat: 37.35, lng: -121.88 }); await search("9 X St"); use();
          _overrideResetAll(); const off = _smap.on;
          ta().value = TEXT; _rawOcrText = TEXT; _rawMapData = DATA(); _stagingSnapshotRecord(); await _smapShow();
          return [off, _smap.found.length, _smapPlaces().find((p) => p.inUse).id, document.getElementById("smap-query").value];""")
        assert r == [False, 0, "rec-1", ""]


class TestPinTaps:
    def test_a_tap_opens_the_pin_that_was_seen(self):
        """Pins are drawn aside from each other, so the boxes that take the tap
        overlap and the top one is often a neighbour."""
        r = _page("""await open();   // zoomed out until the pins crowd and are drawn apart
          mapLog.map.latLngToLayerPoint = ([a, b]) => ({ x: b * 100, y: -a * 100 }); _smapRefresh();
          const pins = mapLog.group.pins.filter((p) => p.h.click);
          const drawn = faces(), out = [];
          drawn.forEach((f) => {   // every pin's own marker is given a tap on this pin's middle
            const seen = f.id;
            for (let k = 0; k < pins.length; k += 1) {
              mapLog.group.pins.filter((p) => p.h.click)[k].h.click({ originalEvent: { x: f.x, y: f.y } });
              if (_smap.selectedId !== seen) out.push([seen, k, _smap.selectedId]);
            }
          });
          return { wrong: out, pins: pins.length, moved: drawn.filter((f) => f.dx || f.dy).length };""")
        assert r["pins"] >= 6 and r["moved"] >= 2 and r["wrong"] == []


class TestLkpStaysVisible:
    # Screen distance from the middle of a pin to the LKP's dot and its label.
    GAP = """const box = (f, l, t, r, b) => { const o = at(_rawMapData.lkp);
          return Math.hypot(Math.max(o.x + l - f.x, 0, f.x - o.x - r), Math.max(o.y + t - f.y, 0, f.y - o.y - b)); };
        const clear = (half) => faces().map((f) => Math.min(box(f, -6, -6, 6, 6), box(f, -half, 11, half, 33)));"""

    @pytest.mark.parametrize("south,east", [(20, 0), (35, 0), (50, 0), (45, 15), (55, -20), (25, 30)])
    def test_a_pin_never_covers_the_dot_or_the_label(self, south, east):
        """A pin stands above its point, so one just south of the LKP lands on it."""
        r = _page(self.GAP + f"""const d = DATA(); Object.assign(d.staging[1], {{ lat: d.lkp.lat - {south} / 1e5, lng: d.lkp.lng + {east} / 1e5 }});
          await open({{ data: d }}); return {{ clear: clear(20), faces: faces() }};""")
        assert min(r["clear"]) >= 15
        assert all(f["dy"] <= 0 for f in r["faces"])

    def test_a_pin_exactly_on_the_lkp_is_not_moved(self):
        r = _page("""const d = DATA(); Object.assign(d.staging[1], { lat: d.lkp.lat, lng: d.lkp.lng });
          await open({ data: d }); return faces().find((f) => f.id === "rec-2");""")
        assert (r["dx"], r["dy"]) == (0, 0)

    def test_the_line_from_a_moved_pin_goes_behind_the_label(self):
        r = _page("""await open(); pick("rec-2"); const flag = mapLog.group.pins.find((p) => !p.h.click);
          return { flag: flag.o.zIndexOffset, taps: flag.o.interactive, top: Math.max(...mapLog.group.pins.filter((p) => p.h.click).map((p) => p.o.zIndexOffset)) };""")
        assert r["flag"] > r["top"] == 2000 and r["taps"] is False

    def test_the_longer_label_and_the_home_label_are_kept_clear_too(self):
        r = _page(self.GAP + """const d = DATA(); Object.assign(d.staging[1], { lat: d.lkp.lat - 45 / 1e5, lng: d.lkp.lng + 45 / 1e5 });
          d.residence = { lat: d.lkp.lat, lng: d.lkp.lng }; await open({ data: d }); const both = Math.min(...clear(45));
          const h = DATA(); h.residence = { lat: 37.33, lng: -121.88 }; Object.assign(h.staging[1], { lat: 37.33 - 45 / 1e5, lng: -121.88 });
          _rawMapData = h; _smap.ocr = _smapPairOcr(TEXT, h.staging); _smapRefresh(); _rawMapData = Object.assign({}, h, { lkp: h.residence });
          const home = Math.min(...clear(20)); return [both, home];""")
        assert min(r) >= 15


class TestHomeIsNeverGuessed:
    """CalTopo needs the home marker somewhere, so with no home position the server
    puts it on the LKP. The map must not repeat that as a fact."""

    LABELS = """return mapLog.group.pins.filter((p) => !p.h.click).map((p) => p.o.icon.html.textContent);"""

    @pytest.mark.parametrize("home,labels", [
        ("{ ...d.lkp, at_lkp: true }", ["LKP"]),             # no home on the form, or it was not found
        ("{ ...d.lkp }", ["LKP and home"]),                  # last seen at home
        ("{ lat: 37.33, lng: -121.88 }", ["LKP", "Home"]),
        ("null", ["LKP"]),
    ])
    def test_the_label_says_home_only_when_home_was_found(self, home, labels):
        assert _page(f"const d = DATA(); d.residence = {home}; await open({{ data: d }}); " + self.LABELS) == labels

    @pytest.mark.parametrize("found,at_lkp", [((37.33, -121.88), None), ((None, None), True)])
    def test_the_server_says_when_it_put_the_home_marker_on_the_lkp(self, found, at_lkp):
        """Runs the real block of main.py that places the marker."""
        src = (_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
        start = src.index("        res_label_match = re.search(")
        block = textwrap.dedent(src[start:src.index("        # --- Staging locations: match surviving", start)])
        env = {"re": re, "summary": "Residence Address: Not recorded\n", "_residence_marker_description_lines": lambda s: ["MP: Test"],
               "res_lat": found[0], "res_lng": found[1], "map_data": {"lkp": {"lat": 37.34, "lng": -121.89}}}
        exec(block, env)
        home = env["map_data"]["residence"]
        assert home.get("at_lkp") is at_lkp
        assert (home["lat"], home["lng"]) == (found if found[0] else (37.34, -121.89))


class TestFullScreen:
    def test_the_map_and_the_page_stay_where_they_were(self):
        r = _page("""await open(); const full = document.getElementById("smap-expand"), f = mapLog.frames, at0 = mapLog.at;
          window.scrollY = 1142; mapLog.sized = null; full.click(); const big = mapLog.sized; mapLog.sized = null; window.scrollY = 688;   // the page got shorter behind the map
          full.click(); return { sized: [big, mapLog.sized], frames: mapLog.frames - f, moved: mapLog.at !== at0, y: window.scrollY, label: full.textContent };""")
        # Without pan: false, Leaflet keeps the middle of the map in the middle.
        assert r == {"sized": [{"animate": False}] * 2, "frames": 0, "moved": False, "y": 1142, "label": "Full screen"}

    def test_escape_does_the_same(self):
        assert _page("""await open(); window.scrollY = 900; document.getElementById("smap-expand").click(); window.scrollY = 10;
          document.on.keydown.forEach((f) => f({ key: "Escape" })); return window.scrollY;""") == 900

    def test_the_page_is_not_moved_when_full_screen_was_never_open(self):
        assert _page("""await open(); window.scrollY = 300; _smapReset(); return [scrolls, window.scrollY];""") == [[], 300]


class TestExtractAgain:
    def test_a_second_extraction_does_not_inherit_the_first_forms_override(self):
        """Extract can be pressed again without Clear & Start Over."""
        a = _HTML.index("      // /ocr now returns JSON:")
        b = _HTML.index('      document.getElementById("results-card").style.display = "block";', a)
        r = _page("""const _ebApplyOceanToSummary = (t) => t, _formSeq = 0, form = 0; await open(); pick("rec-2"); use();
          const NEW = TEXT.replace("260 E Santa Clara St", "777 New Form St").replace("260 E Santa Clara St", "777 New Form St");
          const resp = { json: async () => ({ text: NEW, map_data: DATA() }) };
          await (async () => {""" + _HTML[a:b] + """})(); await _smapShow();
          const p = _smapPlaces(); pick("rec-3"); use(); document.getElementById("smap-undo").click();
          return { first: p[0].title + "|" + p[0].address, used: p[0].inUse, back: ta().value === NEW, blocked: _stagingGuardBlocks() };""")
        assert "777 New Form St" in r["first"] and r["used"] is True
        assert r["back"] is True and r["blocked"] is False


# --------------------------------------------------------------------------
# Clear & Start Over: the whole page script, with the real buttons
# --------------------------------------------------------------------------

_WHOLE = r"""
class HTMLTextAreaElement { get value() { return this._v || ""; } set value(v) { this._v = v; } }
window.location = { origin: "", protocol: "https:", search: "" };
window.addEventListener = () => {};
const location = window.location, requestAnimationFrame = (f) => setTimeout(f, 0);
const alerts = [], alert = (m) => alerts.push(m), opened = [];
window.open = (u) => { opened.push(u); return { closed: false, close() { this.closed = true; }, document, location: { set href(v) { opened.push(v); } } }; };
const google = { accounts: { id: { disableAutoSelect() {} }, oauth2: { initTokenClient: (o) => ({ requestAccessToken: () => held("token", () => o.callback({ access_token: "made-up" })) }) } } };
console.error = console.warn = console.info = () => {};
// An answer whose path is in `hold` waits for release(); "<path> body" holds
// only the body, after the status has arrived.
const calls = [], hold = new Set(), waiting = [], answers = {};
const held = (path, f) => hold.has(path) ? waiting.push(f) : f();
const release = async () => { hold.clear(); waiting.splice(0).forEach((f) => f()); await sleep(25); };
const fetch = (url, opt = {}) => new Promise((done, fail) => {
  const path = url.replace(/(status|notification)\/.*/, "$1"), nth = calls.filter((c) => c.path === path).length;
  calls.push({ path, url, body: typeof opt.body === "string" ? JSON.parse(opt.body) : null });
  const a = answers[path] || { body: {} }, r = Array.isArray(a) ? a[Math.min(nth, a.length - 1)] : a, code = r.status || 200;
  held(path, () => r.drop ? fail(new Error("no network")) : done({ ok: code < 400, status: code, headers: { get: () => null },
    json: () => new Promise((give) => held(path + " body", () => give(r.body))), text: async () => JSON.stringify(r.body) }));
});
"""

_CLEAR = r"""
const el = (id) => document.getElementById(id), press = (id) => { el(id).fire("click"); return sleep(25); };
const FIRST = TEXT.replace("Agency: TEST", "Agency: FIRSTAGENCY\nMissing Person: Firstname, Test\nDOB: 1/1/1950 (76 years old)");
const OTHER = { event_name: "2026-12-22 TEST SECOND", lkp: { lat: 37.40, lng: -121.90, label: "LKP" }, residence: null, rings: [],
  staging: [{ lat: 37.401, lng: -121.901, label: "1. 1 Second St", type: "alt" }, { lat: 37.402, lng: -121.902, label: "2. 2 Second St", type: "alt" }] };
const SECOND = ["Event Name: 2026-12-22 TEST SECOND", "Agency: TEST", "Last Known Position: 9 Second Ave, Milpitas, CA", "Staging Area for Resources: 1 Second St, Milpitas",
  "CalTopo Map ID:", "---", "Staging Area Recommendations:", "1. 1 Second St, Milpitas — Shop.", "2. 2 Second St, Milpitas — Shop.", "---", "Event Log:", "2026-12-22 09:00 - Request received", "---", ""].join("\n");
el("followup-send-btn").textContent = "Send Follow-Up";   // as in the markup
Object.assign(answers, {
  "/ocr": [{ body: { text: FIRST, map_data: DATA() } }, { body: { text: SECOND, map_data: OTHER } }],
  "/apply-staging-override": { body: { primary: { address: "500 Firstchoice St, San Jose, CA", lat: 37.335, lng: -121.88 }, nearby: [], resolved_locality: "San Jose", search_radius_m: 300 } },
  "/create-map": [{ body: { map_url: "https://caltopo.com/m/FIRSTMAP" } }, { body: { map_url: "https://caltopo.com/m/SECOND" } }],
  "/create-doc": [{ body: { doc_url: "https://docs.google.com/document/d/FIRSTDOC" } }, { body: { doc_url: "https://docs.google.com/document/d/SECOND" } }],
  "/send-notification": [["first-event", 1], ["second-event", 2]].map(([id, n]) => ({ body: { action: "send_live", event_id: id, d4h_activity_id: n, slack_status: "done",
    slack_channel_id: "C", deep_link_url: "https://manager.everbridge.net/" + id, d4h_event_log: ["2026-12-22 09:01 - sent for " + id] } })),
  "/dispatch-status": { body: { d4h_status: "done", d4h_event_log: ["2026-12-22 09:01 - sent", "2026-12-22 09:02 - D4H incident created for first-event"] } },
  "/incident-status": { body: { status: "stopped_idle", manual_confirm_offered: true } },
  "/send-followup-notification": { body: { recipient_count: 3 } },
});
answers["/send-followup"] = answers["/send-followup-notification"];
const load = async () => { setFile(new File(["x"], "made-up.pdf", { type: "application/pdf" })); await press("submit-btn"); };
const send = async () => { _ebSelectedGroups.set("g1", "K9"); el("eb-title-input").value = "t"; el("eb-body-textarea").value = "b"; el("everbridge-slack-btn").disabled = false; await press("everbridge-slack-btn"); };
const choose = async (id) => { pick(id); use(); await sleep(1); };
const followup = async () => { el("followup-body-input").value = "b"; el("followup-title-input").value = "t"; await press("followup-send-btn"); };
// Everything Clear must have emptied. Returns only what is wrong.
const left = () => { const bad = {}, want = (n, got, exp) => { if (JSON.stringify(got) !== JSON.stringify(exp)) bad[n] = got; };
  want("text box", ta().value, ""); want("_rawOcrText", _rawOcrText, ""); want("_rawMapData", _rawMapData, null);
  want("override", _dispatcherStagingOverride, null); want("backup", _stagingOverrideBackup, null); want("snapshot", _stagingWrittenByTurbo, null);
  want("found", _smap.found, []); want("list", _smap.ocr, []); want("used", _smap.used, null); want("search box", el("smap-query").value, "");
  want("text search", [el("override-results").children.length, el("override-status").textContent, el("override-apply-btn").textContent, el("override-apply-btn").disabled, el("override-address-input").value], [0, "", "Apply Override", false, ""]);
  want("follow-up button", el("followup-send-btn").textContent, "Send Follow-Up"); want("alerts from the page", alerts.filter((a) => !/you cleared|edited|staging/i.test(a)), []);
  want("locked", [_overrideLocked, ta().hasAttribute("readonly")], [false, false]);
  want("links", [_docUrl, el("incident-map-btn")._mapUrl || null, el("d4h-btn")._d4hUrl || null], [null, null, null]);
  want("events", [_followupEventId, _manualConfirmEventId, _ebNotificationSent], [null, null, false]);
  want("timers", [_manualConfirmPollTimer, _dispatchStatusTimer], [null, null]);
  want("map button", [el("incident-map-btn").textContent, el("incident-map-btn").disabled, el("incident-map-btn").style.display], ["🗺 Create Incident Map", false, "none"]);
  want("doc button", [el("gdoc-btn").textContent, el("gdoc-btn").disabled], ["📄 Google Incident Log", false]);
  want("send button", [el("everbridge-slack-btn").textContent, el("everbridge-slack-btn").disabled], ["🔔 Everbridge + Slack + D4H", true]);
  want("D4H button", el("d4h-btn").textContent, "📋 View in D4H");
  want("dots", ["eb-indicator", "slack-indicator", "d4h-indicator"].map((i) => el(i).textContent), ["⚪ EB", "⚪ Slack", "⚪ D4H"]);
  want("results", el("results-card").style.display, "none"); want("extract button", el("submit-btn").disabled, true); want("status", el("status").style.display, "none");
  return bad; };
"""


def _whole_page(run):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    at = _HTML.index("  const BACKEND_URL = window.location.origin;")
    script = _HTML[_HTML.rindex("<script>", 0, at) + len("<script>"):_HTML.index("</script>", at)]
    ids = sorted(set(re.findall(r'\bid="([\w-]+)"', _HTML)))
    program = "\n".join([
        f"const _IDS = new Set({json.dumps(ids)});",
        _DOM[:_DOM.index('const BACKEND_URL = "";')], _DOM[_DOM.index("const sleep ="):],
        _WHOLE, script, _HELPERS, _CLEAR,
        "(async () => { window.L = globalThis.L = fakeLeaflet(); idToken = 't'; await sleep(5); " + run + "})()"
        ".then((r) => { console.log(JSON.stringify(r)); process.exit(0); })"
        ".catch((e) => { console.log(String(e && e.stack)); process.exit(1); });"])
    out = subprocess.run([node, "-e", program], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, (out.stdout + out.stderr)[-3000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


class TestClearAndStartOver:
    """Every start point the dispatcher can press Clear & Start Over from."""

    IN_FORCE = {
        "nothing chosen": "",
        "recommendation chosen": 'await choose("rec-2");',
        "searched address in force": 'await search("500 Firstchoice St"); use();',
        "tapped spot in force": 'mapLog.map.handlers.click({ latlng: { wrap: () => ({ lat: 37.335, lng: -121.88 }) } }); await sleep(320); use();',
        "hand edit blocking dispatch": 'ta().value = ta().value.replace(/^Staging Area for Resources:.*$/m, "Staging Area for Resources: 1 Else St"); await press("d4h-btn"); if (!alerts.length) throw new Error("not blocked");',
        "edited after choosing": 'await choose("rec-2"); ta().value = ta().value.replace("Firstname", "Firstnamed");',
        "after Create Map": 'await choose("rec-2"); await press("incident-map-btn");',
        "after Google Doc": 'await press("gdoc-btn");',
        "after Send": 'await choose("rec-2"); await press("incident-map-btn"); await send();',
    }
    # What is still waiting for its answer when Clear is pressed.
    RUNNING = {
        "search": ("/apply-staging-override", 'search("500 Firstchoice St"); await sleep(5);', ""),
        "text search": ("/apply-staging-override", 'el("override-address-input").value = "500 Firstchoice St"; await press("override-apply-btn");', ""),
        "text search that fails": ("/apply-staging-override", 'el("override-address-input").value = "500 Firstchoice St"; await press("override-apply-btn");', 'answers["/apply-staging-override"] = { status: 502, body: {} };'),
        "extract": ("/ocr", "await load();", ""),
        "extract that fails": ("/ocr", "await load();", 'answers["/ocr"] = { status: 502, body: {} };'),
        "Create Map": ("/create-map", 'await press("incident-map-btn");', ""),
        "Create Map that fails": ("/create-map", 'await press("incident-map-btn");', 'answers["/create-map"] = [{ status: 502, body: {} }, answers["/create-map"][1]];'),
        "Google sign-in for the doc": ("token", 'await press("gdoc-btn");', ""),
        "Google Doc": ("/create-doc", 'await press("gdoc-btn");', ""),
        "Google Doc that fails": ("/create-doc", 'await press("gdoc-btn");', 'answers["/create-doc"] = [{ status: 500, body: {} }, answers["/create-doc"][1]];'),
        "Send": ("/send-notification", "await send();", ""),
        "Send that fails": ("/send-notification", "await send();", 'answers["/send-notification"] = [{ status: 500, body: {} }, answers["/send-notification"][1]];'),
        "D4H status": ("/dispatch-status", "await send();", ""),
        "Everbridge status": ("/incident-status", "await send();", ""),
        "follow-up": ("/send-followup-notification", "await send(); await followup();", ""),
        "text search, no network": ("/apply-staging-override", 'el("override-address-input").value = "500 Firstchoice St"; await press("override-apply-btn");', 'answers["/apply-staging-override"] = { drop: true };'),
        "extract, no network": ("/ocr", "await load();", 'answers["/ocr"] = { drop: true };'),
        "extract, slow body": ("/ocr body", "await load();", ""),
        "D4H status, slow body": ("/dispatch-status body", "await send();", ""),
        "Everbridge status, slow body": ("/incident-status body", "await send();", ""),
        "follow-up, no network": ("/send-followup-notification", "await send(); await followup();", 'answers["/send-followup-notification"] = { drop: true };'),
        "follow-up that fails": ("/send-followup-notification", "await send(); await followup();", 'answers["/send-followup-notification"] = { status: 500, body: {} };'),
    }

    @pytest.mark.parametrize("name", IN_FORCE)
    def test_clear_empties_everything(self, name):
        r = _whole_page("await load(); " + self.IN_FORCE[name] + """
          if (!ta().value.includes("FIRSTAGENCY")) throw new Error("the first form never loaded");
          await press("clear-btn"); return left();""")
        assert r == {}

    @pytest.mark.parametrize("name", RUNNING)
    def test_a_late_answer_adds_nothing(self, name):
        path, start, setup = self.RUNNING[name]
        r = _whole_page(f"""{setup} {'' if path.startswith('/ocr') else 'await load();'} hold.add("{path}"); {start}
          const waited = waiting.length; await press("clear-btn"); const now = left(); await release();
          return {{ waited, now, late: left() }};""")
        assert r["waited"] >= 1, "nothing was running, so this proves nothing"
        assert r["now"] == {} and r["late"] == {}

    @pytest.mark.parametrize("name", RUNNING)
    def test_a_late_answer_does_not_reach_the_next_form(self, name):
        """The next form is already open when the first one's answer arrives."""
        path, start, setup = self.RUNNING[name]
        page = """const page = () => JSON.stringify([ta().value, _rawOcrText, _rawMapData, _smap.found, _smap.used, _docUrl, _followupEventId, _manualConfirmEventId, _ebNotificationSent,
              _overrideLocked, ...["incident-map-btn", "gdoc-btn", "d4h-btn", "everbridge-slack-btn", "submit-btn", "eb-indicator", "slack-indicator", "d4h-indicator", "status-text", "followup-send-btn", "override-results", "override-status", "override-apply-btn", "smap-status"]
              .map((i) => [i, el(i).textContent, el(i).disabled, el(i)._mapUrl || el(i)._d4hUrl || null]), el("followup-status").style.display]);"""
        r = _whole_page(f"""{page} {setup} {'' if path.startswith('/ocr') else 'await load();'} hold.add("{path}"); {start}
          const waited = waiting.length; hold.clear(); answers["/ocr"] = {{ body: {{ text: SECOND, map_data: OTHER }} }};
          await press("clear-btn"); await load(); const before = page(); await release();
          return {{ waited, before, after: page() }};""")
        assert r["waited"] >= 1 and "TEST SECOND" in r["before"]
        assert r["after"] == r["before"]

    @pytest.mark.parametrize("name,says", [
        ("Send", "The callout you cleared was sent"), ("Send that fails", "The callout you cleared may have been sent"),
        ("follow-up", "The follow-up for the callout you cleared was sent."),
        ("follow-up, no network", "The follow-up for the callout you cleared may have been sent"),
        ("follow-up that fails", "The follow-up for the callout you cleared may have been sent")])
    def test_the_dispatcher_still_hears_what_happened_to_a_cleared_callout(self, name, says):
        path, start, setup = self.RUNNING[name]
        r = _whole_page(f"""{setup} await load(); hold.add("{path}"); {start} await press("clear-btn"); await release(); return alerts;""")
        assert len(r) == 1 and r[0].startswith(says)

    @pytest.mark.parametrize("path,start,what", [
        ("/send-notification", "await send();", "The callout you cleared"),
        ("/send-followup-notification", "await send(); await followup();", "The follow-up for the callout you cleared")])
    @pytest.mark.parametrize("answer,sure", [
        ("status: 400, body: { detail: 'Missing title or body' }", True), ("status: 401, body: {}", True), ("status: 422, body: { detail: [] }", True),
        ("status: 429, body: { detail: 'Too many' }", True), ("status: 503, body: { detail: 'Service temporarily unavailable' }", True),
        ("drop: true", False), ("status: 409, body: { detail: 'Dispatch already in progress' }", False), ("status: 500, body: {}", False),
        ("status: 502, body: {}", False), ("status: 503, body: {}", False), ("status: 504, body: {}", False)])
    def test_not_sent_is_said_only_when_the_app_refused(self, path, start, what, answer, sure):
        """A lost answer or a crash can come after Everbridge has paged the team.
        "Not sent" would then make the dispatcher page everyone twice."""
        first, last = start.rsplit("await ", 1)
        r = _whole_page(f"""await load(); {first} answers["{path}"] = {{ {answer} }}; hold.add("{path}"); await {last}
          await press("clear-btn"); await release(); return alerts;""")
        double_click = "409" in answer and path == "/send-notification"   # has its own message, from before Clear was a case
        assert len(r) == 1 and r[0].startswith("Dispatch already in progress" if double_click else what)
        assert ("not sent" in r[0].lower()) is sure and ("check Everbridge" in r[0]) is not sure

    def test_signing_out_during_an_extract_leaves_a_page_that_works(self):
        r = _whole_page("""hold.add("/ocr"); await load(); const waited = waiting.length; el("file-input").value = "made-up.pdf"; await press("sign-out-btn");
          const now = left(); await release(); const late = left(), file = [selectedFile, el("file-input").value]; idToken = "t";
          answers["/ocr"] = { body: { text: SECOND, map_data: OTHER } }; await load(); return { waited, now, late, file, text: ta().value.includes("TEST SECOND") };""")
        assert r == {"waited": 1, "now": {}, "late": {}, "file": [None, ""], "text": True}

    def test_a_cleared_send_stopped_by_the_city_check_says_so(self):
        r = _whole_page("""answers["/send-notification"] = { status: 422, body: { detail: { code: "stale_locality", message: "m" } } };
          await load(); hold.add("/send-notification"); await send(); await press("clear-btn"); await release(); return alerts;""")
        assert len(r) == 1 and r[0].startswith("The callout you cleared was NOT sent")

    def test_a_cleared_draft_is_not_called_sent(self):
        r = _whole_page("""answers["/send-notification"] = { body: { action: "draft", event_id: "first-event", deep_link_url: "https://manager.everbridge.net/first" } };
          await load(); hold.add("/send-notification"); await send(); await press("clear-btn"); await release(); return { alerts, opened };""")
        assert len(r["alerts"]) == 1 and "draft" in r["alerts"][0] and "was sent" not in r["alerts"][0]
        assert r["opened"][-1] == "https://manager.everbridge.net/first"

    @pytest.mark.parametrize("path,button,extra", [
        ("/create-map", "incident-map-btn", "stale_locality_map"), ("/send-notification", "everbridge-slack-btn", "stale_locality")])
    def test_yes_to_the_city_question_of_a_cleared_form_does_nothing(self, path, button, extra):
        r = _whole_page(f"""answers["{path}"] = {{ status: 422, body: {{ detail: {{ code: "{extra}", message: "m" }} }} }}; await load();
          let yes; _staleLocalityConfirm = () => new Promise((d) => {{ yes = d; }});
          _ebSelectedGroups.set("g1", "K9"); el("{button}").disabled = false; await press("{button}"); await press("clear-btn"); yes(true); await sleep(25);
          return {{ sent: calls.filter((c) => c.path === "{path}").length, left: left() }};""")
        assert r == {"sent": 1, "left": {}}

    @pytest.mark.parametrize("path,status,timer", [
        ("/incident-status", 404, "_manualConfirmPollTimer"), ("/incident-status", 401, "_manualConfirmPollTimer"),
        ("/dispatch-status", 401, "_dispatchStatusTimer")])
    def test_a_late_status_does_not_stop_the_next_callouts_timer(self, path, status, timer):
        r = _whole_page(f"""const good = answers["{path}"]; answers["/incident-status"] = {{ body: {{ status: "active" }} }};
          answers["{path}"] = {{ status: {status}, body: {{}} }}; await load(); hold.add("{path}"); await send(); const waited = waiting.length; hold.clear();
          await press("clear-btn"); answers["{path}"] = "{path}" === "/incident-status" ? {{ body: {{ status: "active" }} }} : good;
          await load(); await send(); const before = {timer} !== null; await release(); return {{ waited, before, after: {timer} !== null }};""")
        assert r["waited"] >= 1 and r["before"] is True and r["after"] is True

    def test_a_late_search_does_not_unlock_the_next_forms_search_button(self):
        r = _whole_page("""const find = () => { el("override-address-input").value = "500 Firstchoice St"; return press("override-apply-btn"); };
          await load(); hold.add("/apply-staging-override"); await find(); const first = waiting.splice(0); await press("clear-btn"); await load(); await find();
          first.forEach((f) => f()); await sleep(25); return [first.length, waiting.length, el("override-apply-btn").disabled];""")
        assert r == [1, 1, True]

    def test_the_seconds_counter_of_a_cleared_doc_stops(self):
        r = _whole_page("""await load(); hold.add("/create-doc"); await press("gdoc-btn"); await press("clear-btn"); await sleep(1100); return left();""")
        assert r == {}

    def test_a_doc_made_for_a_cleared_form_still_opens(self):
        r = _whole_page("""await load(); hold.add("/create-doc"); await press("gdoc-btn"); await press("clear-btn"); await release(); return { opened, alerts };""")
        assert r["opened"][-1].endswith("/FIRSTDOC") and r["alerts"] == []

    def test_a_map_made_for_a_cleared_form_still_opens(self):
        """It exists in CalTopo and only a person can delete it."""
        r = _whole_page("""await load(); hold.add("/create-map"); await press("incident-map-btn"); await press("clear-btn"); await release(); return { opened, alerts };""")
        assert r["opened"][-1] == "https://caltopo.com/m/FIRSTMAP" and r["alerts"] == []

    def test_a_half_made_map_for_a_cleared_form_is_still_named(self):
        r = _whole_page("""answers["/create-map"] = { status: 502, body: { detail: "Map half made (orphan map id: ABC12)" } };
          await load(); hold.add("/create-map"); await press("incident-map-btn"); await press("clear-btn"); await release(); return alerts;""")
        assert len(r) == 1 and "orphan map id: ABC12" in r[0]

    def test_the_waiting_messages_stop_when_the_form_is_cleared(self):
        r = _whole_page("""const timed = [], real = globalThis.setTimeout; globalThis.setTimeout = (f, ms, ...a) => ms >= 14000 ? timed.push(f) : real(f, ms, ...a);
          hold.add("/ocr"); await load(); await press("clear-btn"); timed.forEach((f) => f()); return { timed: timed.length, shown: el("status").style.display };""")
        assert r["timed"] >= 5 and r["shown"] == "none"

    def test_a_doc_is_not_made_from_a_cleared_form(self):
        r = _whole_page("""await load(); hold.add("token"); await press("gdoc-btn"); await press("clear-btn"); await release();
          return calls.filter((c) => c.path === "/create-doc").length;""")
        assert r == 0

    @pytest.mark.parametrize("path,button,extra", [
        ("/create-map", "incident-map-btn", "stale_locality_map"), ("/send-notification", "everbridge-slack-btn", "stale_locality")])
    def test_a_late_city_question_is_not_asked(self, path, button, extra):
        """ "Go ahead anyway" would then act on a form that is gone."""
        r = _whole_page(f"""answers["{path}"] = {{ status: 422, body: {{ detail: {{ code: "{extra}", message: "m" }} }} }}; await load(); hold.add("{path}");
          const asked = []; _staleLocalityConfirm = async (m) => {{ asked.push(m); return true; }};
          _ebSelectedGroups.set("g1", "K9"); el("{button}").disabled = false; await press("{button}"); await press("clear-btn"); await release();
          return {{ asked, sent: calls.filter((c) => c.path === "{path}").length, left: left() }};""")
        assert r == {"asked": [], "sent": 1, "left": {}}

    def test_the_first_form_still_works_when_nothing_was_cleared(self):
        """The new checks must not swallow an answer that is wanted."""
        r = _whole_page("""await load(); await choose("rec-2"); await press("gdoc-btn"); await press("incident-map-btn"); await send(); await followup();
          return { doc: _docUrl, map: el("incident-map-btn")._mapUrl, d4h: el("d4h-btn")._d4hUrl, sent: _ebNotificationSent, dots: el("d4h-indicator").textContent,
            text: ta().value, note: el("followup-status").textContent };""")
        assert r["doc"].endswith("FIRSTDOC") and r["map"].endswith("FIRSTMAP") and r["d4h"].endswith("/1") and r["sent"] is True
        assert r["dots"] == "🟢 D4H" and "Follow-up sent to 3" in r["note"]
        for line in ("FIRSTDOC", "FIRSTMAP", "sent for first-event", "D4H incident created for first-event", "Follow-up notification sent"):
            assert line in r["text"]

    @pytest.mark.parametrize("name", IN_FORCE)
    def test_the_second_incident_carries_nothing_of_the_first(self, name):
        r = _whole_page("await load(); " + self.IN_FORCE[name] + """
          await press("clear-btn"); const from = calls.length; answers["/ocr"] = { body: { text: SECOND, map_data: OTHER } };
          const next = (p) => { const a = answers[p]; answers[p] = a[a.length - 1]; }; ["/create-map", "/create-doc", "/send-notification"].forEach(next);
          answers["/dispatch-status"] = { body: { d4h_status: "done", d4h_event_log: [] } };
          await load(); await choose("rec-2"); await press("gdoc-btn"); await press("incident-map-btn"); await send(); await followup();
          return { calls: calls.slice(from), text: ta().value };""")
        by = {c["path"]: c for c in r["calls"]}
        assert by["/send-notification"]["body"]["staging_address"] == "2 Second St, Milpitas"
        assert by["/create-map"]["body"]["map_data"]["staging"][0]["lat"] == 37.402
        assert by["/send-notification"]["body"]["caltopo_url"].endswith("/SECOND")
        assert by["/send-followup-notification"]["url"].endswith("/second-event")
        said = json.dumps(r, ensure_ascii=False)
        for word in ("FIRST", "Firstname", "Firstchoice", "first-event", "Santa Clara", "7th St", "Example"):
            assert word not in said, word


class TestStagingMapPageWiring:
    def test_ocr_success_opens_the_map(self):
        ok = _HTML.index("_rawMapData = data.map_data")
        assert "_smapShow();" in _HTML[ok:_HTML.index('scrollIntoView({ behavior: "smooth" })', ok)]

    def test_text_controls_are_kept_for_the_fallback(self):
        panel = _HTML[_HTML.index('<details id="staging-override-panel">'):]
        panel = panel[:panel.index("</details>")]
        text = panel[panel.index('id="override-text-controls"'):]
        for el in ("override-pick-list", "override-address-input", "override-apply-btn", "override-results"):
            assert f'id="{el}"' in text
        assert "#staging-override-panel.smap-on #override-text-controls { display: none; }" in _HTML
        assert "#staging-override-panel:not(.smap-on) #smap { display: none; }" in _HTML

    def test_streets_credit_names_esri_and_openstreetmap(self):
        """The wording is the service's own copyrightText, plus Esri's "Powered by"."""
        m = _page(TestStagingMapFailsSoft.BOTH + "return streets.options.attribution;")
        assert 'Powered by <a href="https://www.esri.com"' in m
        assert 'href="https://www.openstreetmap.org/copyright"' in m
        assert re.sub(r"<[^>]+>", "", m).endswith(
            "Map data © OpenStreetMap contributors, Microsoft, Esri Community Maps contributors, Map layer by Esri")

    def test_vendored_leaflet_is_the_published_file(self):
        d = _ROOT / "frontend" / "vendor" / "leaflet-1.9.4"
        assert hashlib.sha256((d / "leaflet.js").read_bytes()).hexdigest() == LEAFLET_JS
        assert hashlib.sha256((d / "leaflet.css").read_bytes()).hexdigest() == LEAFLET_CSS
        assert (d / "LICENSE").read_text().startswith("BSD 2-Clause")
        assert 'const _SMAP_LIB = "vendor/leaflet-1.9.4/leaflet";' in _HTML

    def test_site_coordinates_agree_with_the_geocoders(self):
        r = _page("return _smapSites().map((s) => [s.badge, s.lat, s.lng]);")
        assert r == [["R", 37.352505, -121.906443], ["S", 37.355262, -121.905933]]


# --------------------------------------------------------------------------
# The endpoints
# --------------------------------------------------------------------------

class _HTTPException(Exception):
    def __init__(self, status_code, detail=None, headers=None):
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


def _cut(src, *names):
    """The named top-level functions and constants, without their decorators."""
    out = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            node.decorator_list = []
            node.args.defaults = [ast.Constant(None) if isinstance(d, ast.Call) else d for d in node.args.defaults]
            out.append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            t = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(t, ast.Name) and t.id in names:
                out.append(node)
    found = {getattr(n, "name", None) or getattr(n.targets[0] if isinstance(n, ast.Assign) else n.target, "id", None) for n in out}
    assert found == set(names), set(names) - found
    return compile(ast.fix_missing_locations(ast.Module(out, [])), "cut", "exec")


class _Log:
    def __init__(self):
        self.lines = []

    def __getattr__(self, _):
        return lambda msg, *a, **k: self.lines.append(msg % a if a else msg)


def _lookup(body, candidates=(), seen=None, ok=True):
    seen = {} if seen is None else seen
    seen.update(limits=[], poi=[])
    log = _Log()

    async def lookup_limits(email):
        seen["limits"].append(email)

    async def shared_limits(email):
        raise AssertionError("a map lookup must not count against the dispatch limits")

    async def pois(lat, lng, radius_m=0, log_compare=True):
        seen["poi"].append(radius_m)
        return list(candidates), 0, 0, ok

    async def js():
        return body

    async def geocode(q):
        return 37.33, -121.88, q, "San Jose"

    async def reconcile(q, result, label):
        return result, None, None

    ns = {
        "_normalize_staging_geocode_query": lambda a, c: a, "_geocode_lkp_smart": geocode,
        "_reconcile_geocode_city": reconcile,
        "HTTPException": _HTTPException, "JSONResponse": lambda b, **k: b, "Request": object,
        "Depends": None, "require_authorized_dispatcher": None, "time": time, "re": re, "logger": log,
        "check_lookup_limits": lookup_limits, "check_rate_limits": shared_limits, "_query_staging_pois": pois,
        "_haversine_m": lambda *a: 10.0, "_extract_streetname_from_address": lambda a: None,
    }
    exec(_cut(_MAIN, "apply_staging_override", "_format_coordinate_staging_display",
              *[n for n in re.findall(r"^(_OVERRIDE_\w+|_DISPATCHER_OVERRIDE_LABEL)\b[^\n]*=", _MAIN, re.M)]), ns)
    req = SimpleNamespace(json=js)
    out = asyncio.run(ns["apply_staging_override"](req, {"sub": "s", "email": "a@example.com"}))
    return out, seen, log


_AT = {"lat_lng": {"lat": 37.33, "lng": -121.88}}
_CANDS = [{"name": f"Place {i}", "addr": f"{i} Main St, San Jose", "lat": 37.33, "lng": -121.88, "amenity": "school"}
          for i in range(1, 13)]


class TestLookupEndpoint:
    def test_says_when_places_were_left_out_or_not_looked_up(self):
        bare = {"name": "Example Park", "addr": "(address not in OSM)", "lat": 1, "lng": 2}
        out, _, _ = _lookup(_AT, _CANDS[:2] + [bare, bare])
        assert (out["nearby_ok"], out["nearby_without_address"], len(out["nearby"])) == (True, 2, 2)
        out, _, _ = _lookup(_AT, _CANDS, ok=False)
        assert (out["nearby_ok"], out["nearby"]) == (False, [])

    def test_a_place_named_by_its_address_is_not_written_twice(self):
        same = {"name": "523 Example Ave", "addr": "523 Example Ave, San Jose, 95116", "lat": 1, "lng": 2}
        out, _, _ = _lookup(_AT, [same] + _CANDS[:1])
        assert [n["display"] for n in out["nearby"]] == ["523 Example Ave, San Jose", "Place 1, 1 Main St, San Jose"]

    def test_uses_its_own_limit_and_keeps_the_default_radius(self):
        out, seen, _ = _lookup(_AT, _CANDS)
        assert seen["limits"] == ["a@example.com"]
        assert seen["poi"] == [300] and out["search_radius_m"] == 300 and len(out["nearby"]) == 5

    def test_area_search_widens_and_returns_more(self):
        out, seen, _ = _lookup({**_AT, "radius_m": 1200}, _CANDS)
        assert seen["poi"] == [1200] and out["search_radius_m"] == 1200 and len(out["nearby"]) == 8

    @pytest.mark.parametrize("radius", [299, 1201, 0, -1, 10**9, "1200", 800.5, True, [800]])
    def test_a_radius_out_of_bounds_is_refused_before_it_costs_anything(self, radius):
        seen = {}
        with pytest.raises(_HTTPException) as e:
            _lookup({**_AT, "radius_m": radius}, seen=seen)
        assert e.value.status_code == 400
        assert seen == {"limits": [], "poi": []}

    @pytest.mark.parametrize("place", [_AT, {"address": "12 Main St, San Jose"}])
    def test_nothing_about_the_place_is_logged(self, place):
        _, _, log = _lookup({**place, "radius_m": 900}, _CANDS)
        text = " ".join(log.lines)
        assert log.lines and not re.search(r"37\.33|121\.88|Main St|Place 1", text)

    def test_page_and_server_agree_on_the_radius_bounds(self):
        ns = {}
        exec(_cut(_MAIN, "_OVERRIDE_OVERPASS_RADIUS_M", "_OVERRIDE_AREA_RADIUS_MAX_M", "_OVERRIDE_LKP_DIVERGENCE_M"), ns)
        r = _page("return [_SMAP_AREA_MIN_M, _SMAP_AREA_MAX_M, _SMAP_FAR_M];")
        assert r == [ns["_OVERRIDE_OVERPASS_RADIUS_M"], ns["_OVERRIDE_AREA_RADIUS_MAX_M"], ns["_OVERRIDE_LKP_DIVERGENCE_M"]]


class TestMapConfigEndpoint:
    @staticmethod
    def _config(env):
        ns = {"os": SimpleNamespace(environ=env), "_GEOAPIFY_API_KEY": "PLACES-KEY",
              "JSONResponse": lambda b, headers=None: (b, headers)}
        exec(_cut(_MAIN, "map_config", "_MAP_STREET_STYLE"), ns)
        return asyncio.run(ns["map_config"]({}))

    def test_the_places_key_is_never_sent_to_a_browser(self):
        """The staging search runs on Geoapify's daily credits, and every free key
        in the account draws on the same ones."""
        body, _ = self._config({"GEOAPIFY_API_KEY": "PLACES-KEY", "GEOAPIFY_TILES_API_KEY": "TILES-KEY"})
        assert body == {"streets_url": None, "aerial_url": None}

    def test_one_esri_key_serves_streets_and_photo(self):
        body, headers = self._config({"ESRI_TILES_API_KEY": " ESRI-KEY "})
        assert body == {
            "streets_url": (
                "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service"
                "/v1/open/osm-style/static/tile/{z}/{y}/{x}?token=ESRI-KEY"),
            "aerial_url": (
                "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer"
                "/tile/{z}/{y}/{x}?blankTile=false&token=ESRI-KEY")}
        assert headers == {"Cache-Control": "no-store"}

    def test_it_needs_a_signed_in_dispatcher(self):
        for node in ast.parse(_MAIN).body:
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "map_config":
                assert ast.unparse(node.args.defaults[0]) == "Depends(require_authorized_dispatcher)"
                assert ast.unparse(node.decorator_list[0]) == "app.get('/map-config')"
                return
        raise AssertionError("map_config not found")

    def test_vendor_mount_serves_only_the_vendor_folder(self):
        mounts = [ast.unparse(n.value) for n in ast.parse(_MAIN).body
                  if isinstance(n, ast.Expr) and ast.unparse(n.value).startswith("app.mount(")]
        assert len(mounts) == 1
        assert "'/vendor'" in mounts[0] and "os.path.join(_frontend_dir, 'vendor')" in mounts[0]


class TestLookupLimiter:
    @staticmethod
    def _load():
        seen = []
        ns = {"_get_db": lambda: "db", "_int_env": lambda n, d: d}
        exec(_cut(_RATE, "LOOKUP_LIMIT_PER_MINUTE", "LOOKUP_LIMIT_PER_HOUR", "LOOKUP_LIMIT_PER_DAY",
                  "check_lookup_limits"), ns)
        ns["_check_user_limits"] = lambda *a, **k: seen.append((a, k))
        return ns, seen

    def test_counts_in_its_own_document_and_leaves_the_global_cap_alone(self):
        ns, seen = self._load()
        ns["_check_global_cap"] = lambda *a, **k: pytest.fail("global cap touched")
        asyncio.run(ns["check_lookup_limits"]("a@example.com"))
        assert seen == [(("db", "a@example.com"), {"doc_suffix": "-lookup", "limits": (20, 120, 300)})]

    @staticmethod
    def _run_user_limits(counts, **kw):
        """The real _check_user_limits against an in-memory document."""
        import datetime
        store = {}

        class Ref:
            def __init__(self, key):
                self.key = key

            def get(self, transaction=None):
                d = store.get(self.key)
                return SimpleNamespace(exists=d is not None, to_dict=lambda: dict(d or {}))

        class Txn:
            def set(self, ref, data, **k):
                store[ref.key] = dict(data)

            def update(self, ref, data):
                store.setdefault(ref.key, {}).update(data)

        db = SimpleNamespace(collection=lambda c: SimpleNamespace(document=lambda d: Ref((c, d))))
        ns = {"firestore": SimpleNamespace(Client=object, transactional=lambda f: f, Transaction=object,
                                           SERVER_TIMESTAMP=0),
              "HTTPException": _HTTPException, "datetime": datetime.datetime, "timezone": datetime.timezone,
              "timedelta": datetime.timedelta, "_email_hash": lambda e: "H", "logger": _Log(),
              "_run_txn_with_retry": lambda _db, fn, *a, **k: fn(Txn(), *a), "_int_env": lambda n, d: d}
        names = ["LIMIT_PER_MINUTE", "LIMIT_PER_HOUR", "LIMIT_PER_DAY", "_check_user_limits"]
        exec(_cut(_RATE, *names), ns)
        done = 0
        try:
            for _ in range(counts):
                ns["_check_user_limits"](db, "a@example.com", **kw)
                done += 1
        except _HTTPException as e:
            assert e.status_code == 429
        return done, sorted(store)

    def test_limits_are_enforced_separately(self):
        assert self._run_user_limits(30) == (5, [("ocr_rate_limits", "H")])
        assert self._run_user_limits(30, doc_suffix="-lookup", limits=(20, 120, 300)) == (
            20, [("ocr_rate_limits", "H-lookup")])


LEAFLET_JS = "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a"
LEAFLET_CSS = "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6"
