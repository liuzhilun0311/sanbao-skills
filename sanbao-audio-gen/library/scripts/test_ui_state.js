const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../assets/app.js"), "utf8");
function functions(names) {
  return names.map((name) => source.match(new RegExp(`(?:async )?function ${name}\\([^]*?\\n\\}`))[0]).join("\n");
}

test("exit snapshot remains newer than all queued snapshots", async () => {
  let speed = 1;
  let stored;
  const pending = [];
  const context = {
    current:"doubao", drafts:{}, filters:{}, ready:true, preferenceTimer:null,
    preferenceRevision:0, savingPreferences:Promise.resolve(), clearTimeout() {},
    $(id) {return {value:""};},
    payload() {return {provider:"doubao", speed};},
    api(url, state) {
      return new Promise((resolve) => pending.push(() => {
        if (!stored || state.revision >= stored.revision) stored = state;
        resolve({saved:true});
      }));
    },
  };
  vm.createContext(context);
  vm.runInContext(functions(["preferenceState", "savePreferences"]), context);
  context.savePreferences();
  await Promise.resolve();
  speed = 1.2;
  context.savePreferences();
  speed = 1.3;
  const exitState = context.preferenceState();
  stored = exitState;
  while (pending.length) {
    pending.shift()();
    await new Promise((resolve) => setImmediate(resolve));
  }
  await context.savingPreferences;
  assert.equal(stored.drafts.doubao.form.speed, 1.3);
  assert.equal(stored.revision, exitState.revision);
});

test("catalogue opens when preference loading fails", async () => {
  const status = {textContent:""};
  const context = {
    providers:[], drafts:{}, filters:{}, window:{}, preferenceRevision:0,
    textPresets:[{id:"default"}], ready:false, current:"",
    api:async (url) => {
      if (url === "/api/preferences") throw new Error("Unavailable");
      return {providers:[{id:"doubao", name:"Doubao"}], sampleText:"Hello"};
    },
    $(id) {return id === "status" ? status : {append() {}};},
    node() {return {dataset:{}, addEventListener() {}};},
    switchPlatform(id) {context.current = id;},
    refreshSamples:async () => {},
  };
  vm.createContext(context);
  vm.runInContext(functions(["init"]), context);
  await context.init();
  assert.equal(context.current, "doubao");
  assert.equal(context.ready, true);
  assert.ok(status.textContent);
});
