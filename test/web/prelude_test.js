// The prelude's logic, tested with node and small stand-ins for the host
// functions -- node is on this computer, for tests only, as TASK11 allows. The
// engine is not here yet, so the host side (`__dom`, `__listen`, `__timer`,
// `__event`, ...) stands in for itself: it records what the prelude asks and
// answers with what a page would give. Run with `node test/web/prelude_test.js`.
"use strict";
const vm = require("vm");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "kernel", "web", "prelude.js"), "utf8");

let failures = 0;
function check(cond, msg) {
  if (!cond) { failures += 1; console.log("FAIL: " + msg); }
}

// The stand-in host: it records each call and answers as a page would.
const log = [];
function record(name, ...args) { log.push([name, ...args]); }

const ctx = {
  console: { error: () => {}, log: () => {}, warn: () => {} },
  Promise, Date, JSON, Math, Object, Array, String, Number, Boolean, Error,
  __dom: (op, a, b, c) => {
    record("__dom", op, a, b, c);
    if (op === "kind") { return 0; }
    if (op === "create") { return "9:0"; }
    if (op === "hold") { return true; }
    if (op === "byid") { return "5:0"; }
    if (op === "children") { return ""; }
    return "";
  },
  __listen: (num, ref, type, cap, once, passive) => { record("__listen", num, ref, type, cap, once, passive); return true; },
  __unlisten: (num) => { record("__unlisten", num); return true; },
  __timer: (op, num, delay, period) => { record("__timer", op, num, delay, period); return 0; },
  __event: (op, num) => {
    record("__event", op, num);
    if (op === "type") { return "click"; }
    if (op === "target") { return "5:0"; }
    if (op === "x") { return 7; }
    if (op === "y") { return 9; }
    return true;
  },
  __win: (op, a, b, c) => { record("__win", op, a, b, c); return ""; },
  __store: (kind, op, k, v) => { record("__store", kind, op, k, v); return ""; },
  __net: (op, a, b, c) => { record("__net", op, a, b, c); return ""; },
  __doc: (op, a, b) => { record("__doc", op, a, b); return ""; },
  __time: () => 1234,
};
ctx.window = ctx;
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx, { filename: "prelude.js" });

// A node of the page, stood up by hand over the prelude's Node.
function node(ref) {
  const el = Object.create(ctx.Node.prototype);
  el.__ref = ref;
  return el;
}

// An element of the page, stood up by hand over the prelude's Element.
function elem(ref) {
  const el = Object.create(ctx.Element.prototype);
  el.__ref = ref;
  return el;
}

// 1. addEventListener tells the host the number, the node, the type and flags.
log.length = 0;
const el = node("5:0");
let clicked = 0;
const fn = function (ev) { clicked += 1; el.__lastEv = ev; };
el.addEventListener("click", fn, false, false, false);
check(log.some((c) => c[0] === "__listen" && c[2] === "5:0" && c[3] === "click" && c[4] === false),
  "addEventListener told the host to listen on the node for the type");
const lnum = log.find((c) => c[0] === "__listen")[1];

// 2. __dispatch calls the listener with an event read from the host.
log.length = 0;
ctx.__dispatch(lnum, 100);
check(clicked === 1, "the dispatcher called the listener once");
check(el.__lastEv && el.__lastEv.type === "click", "the event the listener saw is the host's event");
check(el.__lastEv && el.__lastEv.__num === 100, "the event carries its number");
check(log.some((c) => c[0] === "__event" && c[1] === "type" && c[2] === 100), "the dispatcher read the event's type from the host");

// 3. The event's preventDefault and stopPropagation tell the host, by number.
log.length = 0;
el.__lastEv.preventDefault();
el.__lastEv.stopPropagation();
check(log.some((c) => c[0] === "__event" && c[1] === "prevent" && c[2] === 100), "preventDefault told the host");
check(log.some((c) => c[0] === "__event" && c[1] === "stop" && c[2] === 100), "stopPropagation told the host");

// 4. The same event number stands one event object, shared by its listeners.
const ev1 = ctx.__events[100];
ctx.__dispatch(lnum, 100);
check(ctx.__events[100] === ev1, "one event object per event number");

// 5. removeEventListener tells the host and forgets the listener.
log.length = 0;
el.removeEventListener("click", fn);
check(log.some((c) => c[0] === "__unlisten" && c[1] === lnum), "removeEventListener told the host");
clicked = 0;
ctx.__dispatch(lnum, 101);
check(clicked === 0, "the taken-away listener is not called");

// 6. setTimeout and setInterval stand their due times with the host and keep
//    the function; __fire_timer calls it, a one-shot once and an interval each time.
log.length = 0;
let ticks = 0;
const tnum = ctx.setTimeout(function () { ticks += 1; }, 250);
check(log.some((c) => c[0] === "__timer" && c[1] === "timeout" && c[2] === tnum && c[3] === 250),
  "setTimeout told the host when it is due");
ctx.__fire_timer(tnum);
check(ticks === 1, "firing the timer called it");
ctx.__fire_timer(tnum);
check(ticks === 1, "a one-shot timer fires once");

const inum = ctx.setInterval(function () { ticks += 1; }, 100);
check(log.some((c) => c[0] === "__timer" && c[1] === "interval" && c[2] === inum && c[3] === 100 && c[4] === 100),
  "setInterval told the host its delay and period");
ctx.__fire_timer(inum);
ctx.__fire_timer(inum);
check(ticks === 3, "an interval fires each time it is stood up");
log.length = 0;
ctx.clearTimeout(inum);
check(log.some((c) => c[0] === "__timer" && c[1] === "clear" && c[2] === inum), "clearTimeout told the host");

// 7. A synthetic event bubbles up the path and a stop ends it where the script says.
const parentOf = { "2:0": "1:0", "12:0": "11:0" };
ctx.__dom = (op, a, b, c) => {
  record("__dom", op, a, b, c);
  if (op === "kind") { return 0; }
  if (op === "parent") { return parentOf[a] || ""; }
  if (op === "hold") { return true; }
  return "";
};
let order = "";
const outer = node("1:0");
const inner = node("2:0");
outer.addEventListener("click", function () { order += "outer "; });
inner.addEventListener("click", function () { order += "inner "; });
inner.dispatchEvent(new ctx.Event("click", { bubbles: true }));
check(order === "inner outer ", "a synthetic event bubbles from the target up: " + JSON.stringify(order));

// a stop on a fresh pair ends the event before the ancestor hears it.
let order2 = "";
const outer2 = node("11:0");
const inner2 = node("12:0");
outer2.addEventListener("click", function () { order2 += "outer2 "; });
inner2.addEventListener("click", function stopper(ev) { order2 += "stop "; ev.stopPropagation(); });
inner2.dispatchEvent(new ctx.Event("click", { bubbles: true }));
check(order2 === "stop ", "stopPropagation ends the synthetic event: " + JSON.stringify(order2));

// 8. One object stands for one node reference, so === holds.
check(ctx.__wrap("7:0") === ctx.__wrap("7:0"), "the same reference wraps to the same object");
check(ctx.__wrap("7:0") !== ctx.__wrap("8:0"), "different references wrap to different objects");

// 9. The jQuery subset: $(selector) queries the document, $(fn) stands ready,
//    the named methods stand and what is missing stands missing loudly.
const oldDom = ctx.__dom;
ctx.__dom = (op, a, b, c) => {
  if (op === "query") { record("__dom", op, a, b, c); return "5:0\n6:0"; }
  return oldDom(op, a, b, c);
};
const $$ = ctx.window.$;
check($$ === ctx.window.jQuery, "$ and jQuery stand as the same function");
let readyRan = 0;
$$(function () { readyRan += 1; });
check(readyRan === 1, "$(fn) stands run on ready");
log.length = 0;
const xs = $$(".x");
check(xs.length === 2, "$(selector) stands the matched set: " + xs.length);
check(log.some((c) => c[0] === "__dom" && c[1] === "query" && c[2] === ".x"), "$(selector) queried the host");
let seen = "";
xs.each(function (i, el) { seen += i + ":" + el.__ref + " "; });
check(seen === "0:5:0 1:6:0 ", ".each walked the set in order: " + JSON.stringify(seen));
log.length = 0;
xs.on("click", function () {});
check(log.filter((c) => c[0] === "__listen" && c[3] === "click").length === 2, ".on(click) listened on every match");
let onMsg = "";
try { xs.on("mouseover", function () {}); } catch (e) { onMsg = e.message; }
check(onMsg.indexOf("on(mouseover)") >= 0, ".on stands named when out of the subset: " + onMsg);
log.length = 0;
const inp = elem("5:0");
$$(inp).val("v1");
check(log.some((c) => c[0] === "__dom" && c[1] === "setattr" && c[3] === "value" && c[4] === "v1"),
  ".val stands set on an input");
log.length = 0;
$$(elem("6:0")).css("color", "red");
check(log.some((c) => c[0] === "__win" && c[1] === "styleSet" && c[3] === "color" && c[4] === "red"),
  ".css stands set on an element");
let ajaxMsg = "";
try { $$.ajax({}); } catch (e) { ajaxMsg = e.message; }
check(ajaxMsg.indexOf("ajax") >= 0, "a method out of the subset stands missing by name: " + ajaxMsg);

if (failures === 0) { console.log("prelude test passed"); process.exit(0); }
else { console.log(failures + " check(s) failed"); process.exit(1); }