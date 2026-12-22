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
import re
import shutil
import subprocess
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
  append(...k) { this.children.push(...k); }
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
const window = { matchMedia: () => ({ matches: false }) };
const BACKEND_URL = "";
let idToken = "t"; const _oidcNonce = "n";
let _rawOcrText = "", _rawMapData = null, _dispatcherStagingOverride = null, _stagingOverrideBackup = null;
const alerts = []; const alert = (m) => alerts.push(m);
const _clearStaleLocalityBanner = () => {};
const calls = []; let reply = () => ({ ok: true, status: 200, body: {} });
const fetch = async (url, opt) => {
  const c = { url, body: opt && opt.body ? JSON.parse(opt.body) : null }; calls.push(c);
  const r = await reply(c);
  return { ok: r.ok !== false && (r.status || 200) < 400, status: r.status || 200,
           headers: { get: (h) => (r.headers || {})[h] || null }, json: async () => r.body };
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Leaflet stand-in: records pins, layers and handlers; the view is a fixed box.
const mapLog = { layers: [], frames: 0 };
let view = { s: 37.30, n: 37.40, w: -121.95, e: -121.85 };
function fakeLeaflet() {
  const bounds = { contains: ([a, b]) => a > view.s && a < view.n && b > view.w && b < view.e,
    pad: () => bounds, getNorth: () => view.n, getSouth: () => view.s, getEast: () => view.e, getWest: () => view.w };
  const m = { handlers: {}, attributionControl: { setPrefix() {} }, dragging: { enable() {}, disable() {}, enabled: () => true },
    scrollWheelZoom: { enable() {}, disable() {} }, setView() { return m; }, invalidateSize() {},
    fitBounds() { mapLog.frames += 1; }, getBounds: () => bounds, getZoom: () => 15,
    getCenter: () => ({ lat: (view.n + view.s) / 2, lng: (view.e + view.w) / 2 }),
    latLngToLayerPoint: ([a, b]) => ({ x: b * 1e5, y: -a * 1e5 }),
    on(t, f) { m.handlers[t] = f; } };
  mapLog.map = m;
  return { map: () => m, Browser: { retina: false }, divIcon: (o) => o,
    layerGroup: () => { const g = { pins: [], addTo: () => g, clearLayers() { g.pins = []; } }; mapLog.group = g; return g; },
    marker: (at, o) => ({ at, o, on() {}, getElement: () => null, addTo(g) { g.pins.push(this); return this; } }),
    tileLayer: (url) => { const l = { url, h: {}, on(t, f) { l.h[t] = f; }, shown: false,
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
        ("10s 598000 4132500", {"utm": "10s 598000 4132500"}),
        ("12 N 4th St, San Jose", {"address": "12 N 4th St, San Jose"}),
        ("10.30 11.45", {"address": "10.30 11.45"}),
        ("1000 S 7th St", {"address": "1000 S 7th St"}),
    ])
    def test_one_box_reads_all_three_forms(self, typed, payload):
        assert _page(f"return _smapParseQuery({json.dumps(typed)}).payload;") == payload

    @pytest.mark.parametrize("typed", ["", "   ", "95.2, -121.9", "-121.88110, 37.33520"])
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

    def test_dead_street_tiles_swap_to_the_keyless_map(self):
        r = _page("""console.warn = () => {}; reply = (c) => c.url.endsWith("/map-config")
            ? { body: { streets_url: "https://maps.geoapify.com/x/{z}/{x}/{y}{r}.png?apiKey=k" } } : { body: {} };
          await open(); const g = mapLog.layers.find((l) => l.url.includes("geoapify"));
          const first = g.shown; for (let i = 0; i < 4; i += 1) g.h.tileerror();
          return [first, g.shown, mapLog.layers.filter((l) => l.shown).map((l) => l.url)];""")
        assert r[0] is True and r[1] is False
        assert len(r[2]) == 1 and "USGSTopo" in r[2][0]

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

    def test_required_credits(self):
        m = re.search(r"const _SMAP_STREETS_CREDIT =(.*?);\n", _HTML, re.S).group(1)
        for part in ("https://www.geoapify.com/", "https://www.openstreetmap.org/copyright",
                     "© OpenStreetMap contributors", "https://openmaptiles.org/"):
            assert part in m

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


def _lookup(body, candidates=()):
    seen = {"limits": [], "poi": []}
    log = _Log()

    async def lookup_limits(email):
        seen["limits"].append(email)

    async def shared_limits(email):
        raise AssertionError("a map lookup must not count against the dispatch limits")

    async def pois(lat, lng, radius_m=0, log_compare=True):
        seen["poi"].append(radius_m)
        return list(candidates), 0, 0, True

    async def js():
        return body

    ns = {
        "HTTPException": _HTTPException, "JSONResponse": lambda b, **k: b, "Request": object,
        "Depends": None, "require_authorized_dispatcher": None, "time": time, "re": re, "logger": log,
        "check_lookup_limits": lookup_limits, "check_rate_limits": shared_limits, "_query_staging_pois": pois,
        "_haversine_m": lambda *a: 10.0,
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
    def test_uses_its_own_limit_and_keeps_the_default_radius(self):
        out, seen, _ = _lookup(_AT, _CANDS)
        assert seen["limits"] == ["a@example.com"]
        assert seen["poi"] == [300] and out["search_radius_m"] == 300 and len(out["nearby"]) == 5

    def test_area_search_widens_and_returns_more(self):
        out, seen, _ = _lookup({**_AT, "radius_m": 1200}, _CANDS)
        assert seen["poi"] == [1200] and out["search_radius_m"] == 1200 and len(out["nearby"]) == 8

    @pytest.mark.parametrize("radius", [299, 1201, 0, -1, 10**9, "1200", 800.5, True, [800]])
    def test_a_radius_out_of_bounds_is_refused_before_it_costs_anything(self, radius):
        with pytest.raises(_HTTPException) as e:
            _lookup({**_AT, "radius_m": radius})
        assert e.value.status_code == 400

    def test_nothing_about_the_place_is_logged(self):
        _, _, log = _lookup({**_AT, "radius_m": 900}, _CANDS)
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
        body, _ = self._config({"GEOAPIFY_API_KEY": "PLACES-KEY"})
        assert body == {"streets_url": None}

    def test_the_tiles_key_is_sent_and_not_cached(self):
        body, headers = self._config({"GEOAPIFY_TILES_API_KEY": " TILES-KEY "})
        assert body["streets_url"] == (
            "https://maps.geoapify.com/v1/tile/osm-bright/{z}/{x}/{y}{r}.png?apiKey=TILES-KEY")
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
