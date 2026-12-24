// The BloodOS browser's objects, as a small layer of JavaScript on top of a
// few host functions. The engine loads this before the page's own scripts, so
// `document`, `window`, `Element`, `Event`, `fetch` and the rest stand ready
// for them. Every getter, setter and method here reaches the page through a
// host function -- `__dom`, `__doc`, `__win`, `__net`, `__store`, `__time`,
// `__event`, `__listen`, `__unlisten` and `__timer` -- answered by
// kernel/web.blood.
//
// A node reaches this layer as the string "number:generation" its host gives;
// one object stands for each such reference, kept in `__nodes`, so the same
// element is always the same object, and it is held so the page does not reuse
// its number underneath. Functions and objects never cross to the host: a
// listener, a timer and an event each stand a number here, and the host is
// told the number. The machine drives the page: it calls `__dispatch` with a
// listener's number and an event's number for each listener of an event, and
// `__fire_timer` with a timer's number when it comes due.

// ---------------------------------------------------------------- node objects

var __nodes = {};

function __wrap(ref) {
  if (ref === "" || ref === null || ref === undefined) { return null; }
  var held = __nodes[ref];
  if (held) { return held; }
  var kind = __dom("kind", ref, "", "");
  var obj;
  if (kind === 1) { obj = Object.create(Node.prototype); }
  else { obj = Object.create(Element.prototype); }
  obj.__ref = ref;
  __nodes[ref] = obj;
  if (kind >= 0) { __dom("hold", ref, "", ""); }
  // The on* attributes of the element stand up as listeners of their own, as
  // the standard says: name and source apart by a zero byte.
  var onsrc = __dom("onattrs", ref, "", "");
  if (onsrc !== "") {
    var parts = onsrc.split("\u0000");
    for (var pi = 0; pi + 1 < parts.length; pi += 2) {
      var nm = parts[pi];
      try { __on_set(obj, nm, nm.slice(2), new Function("event", parts[pi + 1])); } catch (e) {}
    }
  }
  return obj;
}

function __refOf(node) {
  if (node === null || node === undefined) { return ""; }
  return node.__ref || "";
}

// ---------------------------------------------------------------- Event types

function Event(type, opts) {
  this.type = type || "";
  this.bubbles = !!(opts && opts.bubbles);
  this.cancelable = !!(opts && opts.cancelable);
  this.target = null;
  this.currentTarget = null;
  this.eventPhase = 0;
  this.defaultPrevented = false;
  this.__num = -1;
}
Event.prototype.stopPropagation = function () { this.__stopped = true; if (this.__num >= 0) { __event("stop", this.__num); } };
Event.prototype.stopImmediatePropagation = function () { this.__stopped = true; this.__immediate = true; if (this.__num >= 0) { __event("stopimm", this.__num); } };
Event.prototype.preventDefault = function () { this.defaultPrevented = true; if (this.__num >= 0) { __event("prevent", this.__num); } };

function CustomEvent(type, opts) { Event.call(this, type, opts); this.detail = opts && opts.detail; }
CustomEvent.prototype = Object.create(Event.prototype);
CustomEvent.prototype.constructor = CustomEvent;

function MouseEvent(type, opts) {
  Event.call(this, type, opts);
  this.clientX = opts && opts.clientX || 0;
  this.clientY = opts && opts.clientY || 0;
  this.button = opts && opts.button || 0;
}
MouseEvent.prototype = Object.create(Event.prototype);
MouseEvent.prototype.constructor = MouseEvent;

function KeyboardEvent(type, opts) {
  Event.call(this, type, opts);
  this.key = opts && opts.key || "";
  this.code = opts && opts.code || "";
}
KeyboardEvent.prototype = Object.create(Event.prototype);
KeyboardEvent.prototype.constructor = KeyboardEvent;

// ---------------------------------------------------------------- listeners

// The listeners the page stands, by the number this layer gave each: its
// function, the node reference it stands on, and its type. The host keeps the
// same numbers in its own registry, and stands each listener up with a call of
// `__dispatch` carrying the number.
var __lnum = 1;
var __listeners = {};

function __addListener(node, type, fn, capture, once, passive) {
  if (typeof fn !== "function") { return; }
  var num = __lnum++;
  __listeners[num] = { fn: fn, ref: __refOf(node), type: type, capture: !!capture };
  __listen(num, __refOf(node), type, !!capture, !!once, !!passive);
}

Node.prototype.addEventListener = function (type, fn, capture, once, passive) {
  __addListener(this, type, fn, capture, once, passive);
};
Node.prototype.removeEventListener = function (type, fn) {
  var ref = __refOf(this);
  for (var k in __listeners) {
    var l = __listeners[k];
    if (l.ref === ref && l.type === type && l.fn === fn) { __unlisten(Number(k)); delete __listeners[k]; }
  }
};

// The on* properties and attributes: one table per node stands its handlers,
// and each stands registered with the host as a listener of its type, so the
// machine's walk reaches them beside the addEventListener ones.
function __on_set(node, name, type, fn) {
  var tbl = node.__ont;
  if (!tbl) { tbl = node.__ont = {}; }
  var old = tbl[name];
  if (old) { __unlisten(old.num); delete tbl[name]; }
  if (fn === null || fn === undefined || typeof fn !== "function") { return; }
  var num = __lnum++;
  tbl[name] = { num: num, fn: fn };
  __listeners[num] = { fn: fn, ref: __refOf(node), type: type, capture: false };
  __listen(num, __refOf(node), type, false, false, false);
}

var __ON = [
  ["onclick", "click"], ["ondblclick", "dblclick"], ["onmousedown", "mousedown"],
  ["onmouseup", "mouseup"], ["onmouseover", "mouseover"], ["onmouseout", "mouseout"],
  ["onmousemove", "mousemove"], ["onkeydown", "keydown"], ["onkeyup", "keyup"],
  ["oninput", "input"], ["onchange", "change"], ["onsubmit", "submit"],
  ["onfocus", "focus"], ["onblur", "blur"], ["onscroll", "scroll"],
];
for (var __oni = 0; __oni < __ON.length; __oni++) {
  (function (name, type) {
    Object.defineProperty(Node.prototype, name, {
      configurable: true,
      get: function () { var t = this.__ont; var h = t && t[name]; return h ? h.fn : null; },
      set: function (fn) { __on_set(this, name, type, fn); },
    });
  })(__ON[__oni][0], __ON[__oni][1]);
}

// The event objects by their number, so the listeners of one event share one.
var __events = {};

// The machine stands one listener of one event up with this: the listener's
// number and the event's number. The event is read from the host, the listener
// is called with it, and a preventDefault or a stop in the listener stands told
// to the host through the event's number.
function __dispatch(listener_num, event_num) {
  var l = __listeners[listener_num];
  if (!l) { return; }
  var ev = __events[event_num];
  if (!ev) {
    var typ = String(__event("type", event_num));
    ev = new Event(typ);
    ev.__num = event_num;
    ev.clientX = Number(__event("x", event_num));
    ev.clientY = Number(__event("y", event_num));
    ev.key = String(__event("key", event_num));
    ev.code = String(__event("code", event_num));
    ev.target = __wrap(String(__event("target", event_num)));
    __events[event_num] = ev;
  }
  ev.currentTarget = __wrap(l.ref);
  l.fn.call(ev.currentTarget, ev);
}

// The console: every line stands to the serial port through the host, with
// "[js] " before it there, and to the window's ring of the newest 200 lines,
// which about:console reads. An uncaught error reaches the machine whole, with
// its name, its message and its line, because the machine answers the script
// that ended; these five stand for what a page prints of its own.
function __argstr(a) {
  var s = "";
  for (var i = 0; i < a.length; i++) { s = i ? s + " " + String(a[i]) : String(a[i]); }
  return s;
}
console = {
  log: function () { __con(__argstr(arguments)); },
  info: function () { __con(__argstr(arguments)); },
  warn: function () { __con(__argstr(arguments)); },
  debug: function () { __con(__argstr(arguments)); },
  error: function () { __con(__argstr(arguments)); },
};

// Once the machine has walked an event's listeners, the event stands done here
// and its object is taken away: the numbers never come back, so nothing else
// can stand on it.
function __event_done(event_num) { delete __events[event_num]; }

// A synthetic event, stood up by a script's own dispatchEvent: this layer
// walks the path and calls the listeners itself, since the machine only drives
// the events of the page it stands.
function __synthetic(target, ev) {
  var path = [];
  var cur = target;
  while (cur !== null && cur !== undefined) { path.push(cur); cur = cur.parentNode; }
  ev.target = target;
  function phase(node, ph) {
    if (ev.__stopped) { return; }
    ev.currentTarget = node;
    ev.eventPhase = ph;
    if (ph === 2) {
      var on = node["on" + ev.type];
      if (typeof on === "function") { try { on.call(node, ev); } catch (e) { console.error("Uncaught " + String(e)); } }
    }
    for (var k in __listeners) {
      if (ev.__stopped) { return; }
      var l = __listeners[k];
      if (l.ref !== __refOf(node) || l.type !== ev.type) { continue; }
      if (ph === 1 && !l.capture) { continue; }
      if (ph === 3 && l.capture) { continue; }
      try { l.fn.call(node, ev); } catch (e) { console.error("Uncaught " + String(e)); }
    }
  }
  // the capture comes down from the root to the target, the target stands, and
  // the bubble comes up; a stop ends it where the script says.
  for (var c = path.length - 1; c >= 1; c--) { phase(path[c], 1); }
  phase(target, 2);
  for (var b = 1; b < path.length; b++) { phase(path[b], 3); }
  return !ev.defaultPrevented;
}

Node.prototype.dispatchEvent = function (ev) { return __synthetic(this, ev); };
Node.prototype.click = function () { this.dispatchEvent(new Event("click", { bubbles: true })); };
Node.prototype.focus = function () { __win("focus", __refOf(this), "", ""); };
Node.prototype.blur = function () { __win("blur", __refOf(this), "", ""); };
Node.prototype.scrollIntoView = function () {};

// ---------------------------------------------------------------- Node / Element

function Node() {}
Node.prototype.appendChild = function (child) { __dom("append", __refOf(this), __refOf(child), ""); return child; };
// append takes nodes and text alike: a string or a number stands a text node
// up, as the standard says.
Node.prototype.append = function () {
  for (var i = 0; i < arguments.length; i++) {
    var a = arguments[i];
    if (a === null || a === undefined) { continue; }
    var ref = (typeof a === "object" && a.__ref !== undefined) ? a.__ref : __dom("createtext", String(a), "", "");
    if (ref !== "") { __dom("append", __refOf(this), ref, ""); }
  }
};
Node.prototype.insertBefore = function (child, before) { __dom("insertbefore", __refOf(this), __refOf(child), __refOf(before)); return child; };
Node.prototype.removeChild = function (child) { __dom("remove", __refOf(child), "", ""); return child; };
Node.prototype.replaceChild = function (nu, old) { this.insertBefore(nu, old); this.removeChild(old); return old; };
Node.prototype.hasChildNodes = function () { return __dom("childcount", __refOf(this), "", "") > 0; };
Node.prototype.contains = function (other) { return __dom("contains", __refOf(this), __refOf(other), "") === true; };
Object.defineProperty(Node.prototype, "parentNode", { get: function () { return __wrap(__dom("parent", __refOf(this), "", "")); } });
Object.defineProperty(Node.prototype, "childNodes", { get: function () { return __list(__dom("children", __refOf(this), "", "")); } });
Object.defineProperty(Node.prototype, "firstChild", { get: function () { return __wrap(__dom("child", __refOf(this), "0", "")); } });
Object.defineProperty(Node.prototype, "lastChild", { get: function () { var n = __dom("childcount", __refOf(this), "", ""); return __wrap(__dom("child", __refOf(this), String(n - 1), "")); } });
Object.defineProperty(Node.prototype, "nextSibling", { get: function () { return __wrap(__dom("nextsib", __refOf(this), "", "")); } });
Object.defineProperty(Node.prototype, "previousSibling", { get: function () { return __wrap(__dom("prevsib", __refOf(this), "", "")); } });
Object.defineProperty(Node.prototype, "textContent", {
  get: function () { return __dom("text", __refOf(this), "", ""); },
  set: function (v) { __dom("settext", __refOf(this), String(v), ""); },
});
Object.defineProperty(Node.prototype, "nodeType", { get: function () { return __dom("kind", __refOf(this), "", ""); } });

function Element() {}
Element.prototype = Object.create(Node.prototype);
Element.prototype.constructor = Element;
Element.prototype.getAttribute = function (n) { var v = __dom("getattr", __refOf(this), n, ""); return v === "" && !__dom("hasattr", __refOf(this), n, "") ? null : v; };
Element.prototype.setAttribute = function (n, v) { __dom("setattr", __refOf(this), n, String(v)); };
Element.prototype.removeAttribute = function (n) { __dom("rmattr", __refOf(this), n, ""); };
Element.prototype.hasAttribute = function (n) { return __dom("hasattr", __refOf(this), n, "") === true; };
Element.prototype.querySelector = function (sel) {
  var all = __dom("query", sel, "", "");
  return all === "" ? null : __wrap(all.split("\n")[0]);
};
Element.prototype.querySelectorAll = function (sel) { return __list(__dom("query", sel, "", "")); };
Element.prototype.closest = function (sel) { return __wrap(__dom("closest", __refOf(this), sel, "")); };
Element.prototype.matches = function (sel) { return __dom("matches", __refOf(this), sel, "") === true; };
Element.prototype.cloneNode = function (deep) { return __wrap(__dom("clone", __refOf(this), deep ? "true" : "false", "")); };
Element.prototype.insertAdjacentHTML = function (where, html) {
  if (where === "beforeend" || where === "afterbegin") {
    var tmp = __dom("create", "div", "", "");
    __dom("setinnerhtml", tmp, html, "");
    var kids = __list(__dom("children", tmp, "", ""));
    for (var i = 0; i < kids.length; i++) {
      if (where === "afterbegin") { this.insertBefore(kids[i], this.firstChild); }
      else { this.appendChild(kids[i]); }
    }
  }
};
Object.defineProperty(Element.prototype, "innerHTML", {
  get: function () { return __dom("innerhtml", __refOf(this), "", ""); },
  set: function (v) { __dom("setinnerhtml", __refOf(this), String(v), ""); },
});
Object.defineProperty(Element.prototype, "outerHTML", { get: function () { return "<" + this.tagName.toLowerCase() + ">" + this.innerHTML + "</" + this.tagName.toLowerCase() + ">"; } });
Object.defineProperty(Element.prototype, "children", { get: function () { return __list(__dom("children", __refOf(this), "", "")); } });
// The class list of the element, read from the host each time it stands asked:
// a library adding and removing classes finds them on the node it touched.
// Where the host already stands one, that one is kept.
Object.defineProperty(Element.prototype, "tagName", { get: function () { return __dom("tag", __refOf(this), "", "").toUpperCase(); } });

// The geometry the layout stood: the rectangle against the viewport, the
// offset in the page, the client box and the scroll size. The machine reads
// them from the table the layout copied into the page.
function __geo4(op, ref) { var g = __geo(op, ref, "", "").split(","); return [Number(g[0] || 0), Number(g[1] || 0), Number(g[2] || 0), Number(g[3] || 0)]; }
Element.prototype.getBoundingClientRect = function () {
  var r = __geo4("rect", __refOf(this));
  return { x: r[0], y: r[1], left: r[0], top: r[1], width: r[2], height: r[3], right: r[0] + r[2], bottom: r[1] + r[3] };
};
Object.defineProperty(Element.prototype, "offsetLeft", { get: function () { return __geo4("offset", __refOf(this))[0]; } });
Object.defineProperty(Element.prototype, "offsetTop", { get: function () { return __geo4("offset", __refOf(this))[1]; } });
Object.defineProperty(Element.prototype, "offsetWidth", { get: function () { return __geo4("offset", __refOf(this))[2]; } });
Object.defineProperty(Element.prototype, "offsetHeight", { get: function () { return __geo4("offset", __refOf(this))[3]; } });
Object.defineProperty(Element.prototype, "clientWidth", { get: function () { return __geo4("client", __refOf(this))[0]; } });
Object.defineProperty(Element.prototype, "clientHeight", { get: function () { return __geo4("client", __refOf(this))[1]; } });
Object.defineProperty(Element.prototype, "scrollWidth", { get: function () { return __geo4("scroll", __refOf(this))[0]; } });
Object.defineProperty(Element.prototype, "scrollHeight", { get: function () { return __geo4("scroll", __refOf(this))[1]; } });
Object.defineProperty(Element.prototype, "id", {
  get: function () { return __dom("getattr", __refOf(this), "id", ""); },
  set: function (v) { __dom("setattr", __refOf(this), "id", String(v)); },
});
Object.defineProperty(Element.prototype, "className", {
  get: function () { return __dom("getattr", __refOf(this), "class", ""); },
  set: function (v) { __dom("setattr", __refOf(this), "class", String(v)); },
});
Object.defineProperty(Element.prototype, "classList", {
  get: function () {
    var self = this;
    var arr = function () { return self.className.split(" ").filter(function (x) { return x !== ""; }); };
    return {
      contains: function (c) { return arr().indexOf(c) >= 0; },
      add: function (c) { var a = arr(); if (a.indexOf(c) < 0) { a.push(c); self.className = a.join(" "); } },
      remove: function (c) { self.className = arr().filter(function (x) { return x !== c; }).join(" "); },
      toggle: function (c) { if (this.contains(c)) { this.remove(c); } else { this.add(c); } },
    };
  },
});
Object.defineProperty(Element.prototype, "value", {
  get: function () { return __dom("getattr", __refOf(this), "value", ""); },
  set: function (v) { __dom("setattr", __refOf(this), "value", String(v)); },
});
Object.defineProperty(Element.prototype, "checked", {
  get: function () { return __dom("hasattr", __refOf(this), "checked", "") === true; },
  set: function (v) { if (v) { __dom("setattr", __refOf(this), "checked", ""); } else { __dom("rmattr", __refOf(this), "checked", ""); } },
});
Object.defineProperty(Element.prototype, "disabled", {
  get: function () { return __dom("hasattr", __refOf(this), "disabled", "") === true; },
  set: function (v) { if (v) { __dom("setattr", __refOf(this), "disabled", ""); } else { __dom("rmattr", __refOf(this), "disabled", ""); } },
});
Object.defineProperty(Element.prototype, "href", { get: function () { return __dom("getattr", __refOf(this), "href", ""); } });
Object.defineProperty(Element.prototype, "src", { get: function () { return __dom("getattr", __refOf(this), "src", ""); } });

// A list of node references as an array of objects.
function __list(refs) {
  var out = [];
  if (refs === "" || refs === null || refs === undefined) { return out; }
  var parts = refs.split("\n");
  for (var i = 0; i < parts.length; i++) { out.push(__wrap(parts[i])); }
  return out;
}

// ---------------------------------------------------------------- document

var document = {
  getElementById: function (id) { return __wrap(__dom("byid", id, "", "")); },
  querySelector: function (sel) { var all = __dom("query", sel, "", ""); return all === "" ? null : __wrap(all.split("\n")[0]); },
  querySelectorAll: function (sel) { return __list(__dom("query", sel, "", "")); },
  getElementsByClassName: function (c) { return __list(__dom("byclass", c, "", "")); },
  getElementsByTagName: function (t) { return __list(__dom("bytag", t, "", "")); },
  createElement: function (tag) { return __wrap(__dom("create", tag, "", "")); },
  createTextNode: function (t) { return __wrap(__dom("createtext", String(t), "", "")); },
  createDocumentFragment: function () { return __wrap(__dom("create", "div", "", "")); },
  readyState: "complete",
};
document.addEventListener = function (t, fn, cap) { __addListener(document.body || document, t, fn, cap); };
document.removeEventListener = function (t, fn) { Node.prototype.removeEventListener.call(document.body || document, t, fn); };
Object.defineProperty(document, "body", { get: function () { return __wrap(__doc("body", "", "")); } });
Object.defineProperty(document, "head", { get: function () { return __wrap(__doc("head", "", "")); } });
Object.defineProperty(document, "documentElement", { get: function () { return __wrap(__doc("documentElement", "", "")); } });
Object.defineProperty(document, "title", {
  get: function () { return __doc("title", "", ""); },
  set: function (v) { __doc("settitle", String(v), ""); },
});
Object.defineProperty(document, "cookie", {
  get: function () { return __doc("cookie", "", ""); },
  set: function (v) { __doc("setcookie", String(v), ""); },
});
Object.defineProperty(document, "activeElement", { get: function () { return __wrap(__doc("activeElement", "", "")); } });

// ---------------------------------------------------------------- timers

// The timers the page stands, by the number this layer gave each. The host
// keeps the same numbers and their due times; when one comes due the machine
// stands it up with `__fire_timer`.
var __tnum = 1;
var __timers = {};

function __toFn(fn) { return typeof fn === "function" ? fn : function () {}; }

setTimeout = function (fn, ms) {
  var f = __toFn(fn);
  // The extra arguments after the timeout: slice.call stands on the built-ins.
  var args = Array.prototype.slice.call(arguments, 2);
  var num = __tnum++;
  __timers[num] = { fn: f, args: args, every: 0 };
  __timer("timeout", num, ms || 0, 0);
  return num;
};
setInterval = function (fn, ms) {
  var f = __toFn(fn);
  var args = Array.prototype.slice.call(arguments, 2);
  var num = __tnum++;
  var d = ms || 0;
  __timers[num] = { fn: f, args: args, every: d > 0 ? d : 1 };
  __timer("interval", num, d, d);
  return num;
};
clearTimeout = function (num) { __timer("clear", num, 0, 0); delete __timers[num]; };
clearInterval = clearTimeout;

function __fire_timer(num) {
  var t = __timers[num];
  if (!t) { return; }
  if (t.every === 0) { delete __timers[num]; }
  t.fn.apply(null, t.args);
}

// A frame stands as a timer about 16 ms out: the machine drives the page's
// timers between turns, so the page's own frames come with them, and a
// cancelled frame is a cancelled timer.
requestAnimationFrame = function (fn) { return setTimeout(fn, 16); };
cancelAnimationFrame = function (num) { clearTimeout(num); };

// ---------------------------------------------------------------- window and friends

var location = {
  href: __win("href", "", ""),
  pathname: __win("pathname", "", ""),
  host: __win("host", "", ""),
  hostname: __win("hostname", "", ""),
  protocol: __win("protocol", "", ""),
  search: __win("search", "", ""),
  hash: __win("hash", "", ""),
  assign: function (u) { __win("navigate", String(u), ""); },
  reload: function () { __win("reload", "", ""); },
};
// location.href stands read and stood set as the standard wants: setting it
// navigates, reading it stands the page's address.
Object.defineProperty(location, "href", {
  get: function () { return __win("href", "", ""); },
  set: function (u) { __win("navigate", String(u), ""); },
});
var history = {
  length: __win("historyLength", "", ""),
  back: function () { __win("back", "", ""); },
  forward: function () { __win("forward", "", ""); },
  pushState: function (st, title, url) { __win("pushState", url ? String(url) : "", ""); },
  replaceState: function (st, title, url) { __win("replaceState", url ? String(url) : "", ""); },
};
var navigator = { userAgent: "BloodOS", appName: "Netscape", language: "en" };
// The window stands the page's own corners as a browser's does: a library
// reaching for window.document finds the page's document, not undefined.
window.document = document;
window.location = location;
window.navigator = navigator;
window.history = history;
window.self = window;
window.top = window;
window.screen = { width: 1024, height: 768, availWidth: 1024, availHeight: 768, colorDepth: 24 };
// The corners a library reaches for on the window and the document: the
// frames and the dispatched event stand the prelude's own, and a media
// query stands a list that matches nothing, as the machine's width stands.
window.requestAnimationFrame = function (fn) { return requestAnimationFrame(fn); };
window.cancelAnimationFrame = function (num) { return cancelAnimationFrame(num); };
window.dispatchEvent = function (ev) { return dispatchEvent(ev); };
window.matchMedia = function (q) {
  return { matches: false, media: String(q), addListener: function () {}, removeListener: function () {}, addEventListener: function () {}, removeEventListener: function () {} };
};
document.createAttribute = function (name) { return { name: String(name), value: "" }; };

Object.defineProperty(window, "innerWidth", { get: function () { return __win("innerWidth", "", ""); } });
Object.defineProperty(window, "innerHeight", { get: function () { return __win("innerHeight", "", ""); } });
Object.defineProperty(window, "scrollY", { get: function () { return __win("scrollY", "", ""); } });
Object.defineProperty(window, "pageYOffset", { get: function () { return __win("scrollY", "", ""); } });
window.scrollTo = function (x, y) { __win("scrollTo", String(y), ""); };
window.scrollBy = function (x, y) { __win("scrollBy", String(y), ""); };
window.alert = function (m) { __win("alert", String(m), ""); };
window.getComputedStyle = function (el) { return __style(el); };
window.matchMedia = function (q) { return { matches: false, media: q, addListener: function () {}, removeListener: function () {} }; };
window.addEventListener = function (t, fn, cap) { __addListener(window, t, fn, cap); };
window.removeEventListener = function (t, fn) { Node.prototype.removeEventListener.call(window, t, fn); };

function __style(el) {
  var ref = __refOf(el);
  return {
    getPropertyValue: function (p) { return __win("styleGet", ref, p, ""); },
    setProperty: function (p, v) { __win("styleSet", ref, p, String(v), ""); },
  };
}

var performance = { now: function () { return __time(); } };

function URL(url) { this.href = url; }
URL.prototype.toString = function () { return this.href; };
function URLSearchParams(q) { this.q = q || ""; }
URLSearchParams.prototype.get = function (k) { return __win("uspGet", this.q + ":" + k, "", ""); };
URLSearchParams.prototype.toString = function () { return this.q; };

function atob(s) { return __win("atob", String(s), ""); }
function btoa(s) { return __win("btoa", String(s), ""); }

// ---------------------------------------------------------------- storage

function __storage(kind) {
  return {
    getItem: function (k) { var v = __store(kind, "get", k, ""); return v === "" ? null : v; },
    setItem: function (k, v) { __store(kind, "set", k, String(v)); },
    removeItem: function (k) { __store(kind, "remove", k, ""); },
    clear: function () { __store(kind, "clear", "", ""); },
    key: function (i) { return __store(kind, "key", String(i), ""); },
    get length() { return __store(kind, "count", "", ""); },
  };
}
var localStorage = __storage("local");
var sessionStorage = __storage("session");

// ---------------------------------------------------------------- fetch / XHR

var __pendingNet = {};

// A relative address stands resolved against the page's own, as the standard
// wants, before the host's rules see it.
function __resolve(u) {
  var s = String(u);
  if (s.indexOf("://") >= 0) { return s; }
  var base = String(__win("href"));
  if (s.slice(0, 1) === "/") {
    var k = base.indexOf("://");
    var e = base.indexOf("/", k + 3);
    return e < 0 ? base + s : base.slice(0, e) + s;
  }
  var cut = base.lastIndexOf("/");
  return (cut < 0 ? base : base.slice(0, cut + 1)) + s;
}

function fetch(url, opts) {
  var method = opts && opts.method ? opts.method : "GET";
  var body = opts && opts.body ? opts.body : "";
  // The request's number stands the host's own, given back by open.
  var id = __net("open", method, __resolve(url));
  if (body !== "") { __net("body", id, body, ""); }
  var resolve, reject;
  var p = new Promise(function (res, rej) { resolve = res; reject = rej; });
  __pendingNet[id] = { resolve: resolve, reject: reject };
  return p;
}

// The machine stands a fetched answer up with this, once it has arrived.
function __net_answer(id, status, text, headers) {
  var pend = __pendingNet[id];
  if (!pend) { return; }
  delete __pendingNet[id];
  pend.resolve({ ok: status >= 200 && status < 300, status: status, text: function () { return Promise.resolve(text); }, json: function () { return Promise.resolve(JSON.parse(text)); } });
}

function XMLHttpRequest() {
  this.readyState = 0;
  this.status = 0;
  this.responseText = "";
  this.onreadystatechange = null;
  this._id = 0;
}
XMLHttpRequest.prototype.open = function (method, url) { this._method = method; this._url = __resolve(url); this.readyState = 1; };
XMLHttpRequest.prototype.send = function (body) {
  var self = this;
  var id = __net("open", self._method, self._url);
  self._id = id;
  if (body) { __net("body", id, String(body), ""); }
  // the answer stands read when it arrives, by __net_answer_sync.
  self.readyState = 4;
  self.status = Number(__net("wait", id, "", ""));
  self.responseText = String(__net("response", id, "", ""));
  if (self.onreadystatechange) { self.onreadystatechange(); }
};
XMLHttpRequest.prototype.getAllResponseHeaders = function () { return String(__net("headers", this._id, "", "")); };
// ---- jQuery, the named working subset --------------------------------------
// $(selector) over the document and $(fn) on ready; on a matched set: .each,
// .on with click and input, .html, .text, .css, .append, .remove and .val on
// inputs and selects. The real library stands swapped out at the load: a page
// whose script asks for jQuery stands answered by this subset, so its init
// never ends and a page walking the subset stands loaded, interactive and
// quiet. A method or an argument the subset does not stand is missing on
// purpose: calling it ends with one clear line naming it, never a silent end.
(function () {
  var SUBSET_ON = { click: true, input: true };

  function missing(what) {
    throw new Error("jQuery: " + what + " is not in the working subset");
  }

  function JQ(refs) {
    var self = this;
    for (var i = 0; i < refs.length; i++) { self[i] = refs[i]; }
    self.length = refs.length;
  }

  JQ.prototype.each = function (fn) {
    for (var i = 0; i < this.length; i++) { fn.call(this[i], i, this[i]); }
    return this;
  };
  JQ.prototype.on = function (type, fn) {
    if (!SUBSET_ON[type]) { missing("on(" + type + ")"); }
    this.each(function (i, el) { el.addEventListener(type, fn, false); });
    return this;
  };
  JQ.prototype.html = function (v) {
    if (v === undefined) { return this.length ? this[0].innerHTML : ""; }
    this.each(function (i, el) { el.innerHTML = String(v); });
    return this;
  };
  JQ.prototype.text = function (v) {
    if (v === undefined) { return this.length ? this[0].textContent : ""; }
    this.each(function (i, el) { el.textContent = String(v); });
    return this;
  };
  JQ.prototype.css = function (name, value) {
    if (typeof name === "object" && name !== null) {
      this.each(function (i, el) {
        for (var k in name) { __style(el).setProperty(k, String(name[k])); }
      });
      return this;
    }
    if (value === undefined) { return this.length ? __style(this[0]).getPropertyValue(String(name)) : ""; }
    this.each(function (i, el) { __style(el).setProperty(String(name), String(value)); });
    return this;
  };
  JQ.prototype.append = function (what) {
    this.each(function (i, el) {
      if (what instanceof JQ) { what.each(function (j, node) { el.appendChild(node); }); }
      else if (what && what.__ref !== undefined) { el.appendChild(what); }
      else { missing("append of html text"); }
    });
    return this;
  };
  JQ.prototype.remove = function () {
    this.each(function (i, el) { el.parentNode.removeChild(el); });
    return this;
  };
  JQ.prototype.val = function (v) {
    if (v === undefined) { return this.length ? this[0].value : ""; }
    this.each(function (i, el) { el.value = String(v); });
    return this;
  };

  function $$(what) {
    if (typeof what === "function") {
      // Ready: the document stands parsed before the page's scripts run.
      what(document, $$);
      return $$;
    }
    if (typeof what === "string") { return new JQ(__list(__dom("query", what, "", ""))); }
    if (what === undefined || what === null) { return new JQ([]); }
    if (what && what.__ref !== undefined) { return new JQ([what]); }
    missing("$(" + typeof what + ")");
  }
  // The methods a page reaches for and the subset does not stand: each one
  // stands a thrower of its own name, so a page using anything else fails
  // with one clear line naming the method, never a silent end.
  var OUT = ["ajax", "getJSON", "getScript", "post", "get", "load", "find",
    "closest", "parent", "parents", "children", "siblings", "addClass",
    "removeClass", "toggleClass", "hasClass", "attr", "removeAttr", "prop",
    "show", "hide", "fadeIn", "fadeOut", "slideUp", "slideDown", "after",
    "before", "prepend", "detach", "clone", "empty", "filter", "not", "has",
    "is", "map", "slice", "first", "last", "eq", "end", "off", "one",
    "trigger", "hover", "serialize", "extend"];
  for (var oi = 0; oi < OUT.length; oi++) {
    (function (nm) {
      JQ.prototype[nm] = function () { missing(nm); };
      $$[nm] = function () { missing(nm); };
    })(OUT[oi]);
  }

  $$.fn = JQ.prototype;
  window.jQuery = $$;
  window.$ = $$;
})();
