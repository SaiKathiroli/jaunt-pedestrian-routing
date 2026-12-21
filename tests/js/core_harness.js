// Runs JauntCore functions for the Python tests: reads {"tasks": [{"id", "fn", "args"}]} from a JSON file
// and prints {"<id>": result} as JSON.
"use strict";
const fs = require("fs");
const path = require("path");
const core = require(path.resolve(__dirname, "..", "..", "app", "static", "jaunt-core.js"));

const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const output = {};
for (const task of input.tasks) {
  if (typeof core[task.fn] !== "function") { throw new Error("unknown function " + task.fn); }
  output[task.id] = core[task.fn].apply(null, task.args);
}
process.stdout.write(JSON.stringify(output));
