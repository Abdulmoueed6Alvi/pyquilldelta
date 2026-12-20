// Runs quill-delta 5.1.0 (and fast-diff 1.3.0) on the calls the Python tests
// send, one JSON call per line on stdin, and prints one JSON result per line.
//
//   node compat.mjs < calls.jsonl > results.jsonl
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const Delta = require("quill-delta");
const fastDiff = require("fast-diff");
const { AttributeMap } = Delta;

// The same embed handler as the Python tests: an embed whose data is itself a
// list of ops, as Quill's table embed is.
Delta.registerEmbed("delta", {
  compose: (a, b, keepNull) => new Delta(a).compose(new Delta(b)).ops,
  invert: (a, b) => new Delta(a).invert(new Delta(b)).ops,
  transform: (a, b, priority) => new Delta(a).transform(new Delta(b), priority).ops,
});

function build(calls) {
  const delta = new Delta();
  for (const [method, ...args] of calls) delta[method](...args);
  return delta;
}

function run(call) {
  const d = (x) => new Delta(x);
  switch (call.op) {
    case "build":
      return build(call.calls);
    case "compose":
      return d(call.a).compose(d(call.b));
    case "transform":
      return d(call.a).transform(d(call.b), call.priority);
    case "transformPosition":
      return d(call.a).transformPosition(call.index, call.priority);
    case "diff":
      return d(call.a).diff(d(call.b), call.cursor);
    case "invert":
      return d(call.a).invert(d(call.b));
    case "slice":
      return d(call.a).slice(call.start, call.end);
    case "concat":
      return d(call.a).concat(d(call.b));
    case "length":
      return { length: d(call.a).length(), changeLength: d(call.a).changeLength() };
    case "chop":
      return d(call.a).chop();
    case "eachLine": {
      const lines = [];
      d(call.a).eachLine((line, attributes, i) => {
        lines.push([line, attributes, i]);
        if (call.stop != null && i >= call.stop) return false;
      }, call.newline);
      return lines;
    }
    case "attr":
      return { r: AttributeMap[call.fn](...call.args.map((x) => (x === "__undefined__" ? undefined : x))) ?? "undefined" };
    case "fastDiff":
      return fastDiff(call.a, call.b, call.cursor, call.cleanup);
    case "roundtrip": {
      // compose(a, b) then invert, compose back, and diff back
      const a = d(call.a);
      const change = d(call.b);
      const after = a.compose(change);
      const inverted = change.invert(a);
      return { after, inverted, back: after.compose(inverted), diff: a.diff(after) };
    }
    default:
      throw new Error("unknown op " + call.op);
  }
}

const chunks = [];
process.stdin.setEncoding("utf8");
process.stdin.on("data", (c) => chunks.push(c));
process.stdin.on("end", () => {
  const out = [];
  for (const line of chunks.join("").split("\n")) {
    if (!line) continue;
    const call = JSON.parse(line);
    try {
      out.push(JSON.stringify({ ok: run(call) }));
    } catch (e) {
      out.push(JSON.stringify({ error: e.constructor.name, message: String(e.message) }));
    }
  }
  process.stdout.write(out.join("\n") + "\n");
});
