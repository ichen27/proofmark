import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {runInNewContext} from "node:vm";

const page = readFileSync(new URL("../src/detecteval/static/index.html", import.meta.url), "utf8");
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];

class Element {
  events = {};
  children = [];
  style = {};
  value = "";
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute() {}
  addEventListener(type, listener) { this.events[type] = listener; }
}

function openPage() {
  const nodes = new Map(), calls = [];
  function get(id) {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  }
  const fetch = async path => {
    if (path === "api/info") return {json:async () => ({limits:[]})};
    assert.equal(path, "api/detect");
    return new Promise((resolve, reject) => calls.push({resolve, reject}));
  };
  runInNewContext(script, {fetch, document:{getElementById:get, createElement:() => new Element()}});
  const submit = () => get("form").events.submit({preventDefault() {}});
  return {get, calls, submit};
}

function score(percent) {
  const reading = {ai_likelihood_percent:percent, human_texts_scoring_at_least_this:{public:0.1},
    human_reference_sizes:{public:100}, ai_texts_scoring_at_most_this:0.2, ai_reference_size:100};
  return {ok:true, json:async () => ({
    ok:true, summary:reading, limits:[], notes:[],
    passages:[{words:254, scored_words:130, scored_at_words:150, detectors:{"classifier-mirrors":reading}}],
  })};
}

test("an old response cannot replace a newer draft or re-enable its busy submit button", async () => {
  const {get, calls, submit} = openPage();
  get("text").value = "First";
  const first = submit();
  get("text").value = "Second";
  get("text").events.input();
  const second = submit();
  calls[0].resolve(score(88));
  await first;
  assert.equal(get("result").hidden, true);
  assert.equal(get("submit").disabled, true);
  calls[1].resolve(score(42));
  await second;
  assert.equal(get("number").textContent, "42%");
  assert.equal(get("result").hidden, false);
  const heading = get("passages").children[0].children[0];
  assert.deepEqual(heading.children, ["254 words, scored on the first 130"]);
  get("binoculars").events.change();
  assert.equal(get("result").hidden, true);
});

test("edits and failed retries remove prior scores, including delayed errors", async () => {
  const {get, calls, submit} = openPage();
  const stale = submit();
  get("text").events.input();
  const current = submit();
  calls[1].resolve(score(23));
  await current;
  calls[0].reject(new Error("stale"));
  await stale;
  assert.equal(get("result").hidden, false);
  assert.equal(get("status").children.length, 0);
  const retry = submit();
  assert.equal(get("result").hidden, true);
  calls[2].reject(new Error("offline"));
  await retry;
  assert.equal(get("result").hidden, true);
  assert.equal(get("submit").disabled, false);
  assert.equal(get("status").children.length, 1);
});
