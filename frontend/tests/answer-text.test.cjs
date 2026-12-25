const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const Module = require("node:module");
const path = require("node:path");
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");

const filename = path.resolve(__dirname, "../src/components/AnswerText.tsx");
const compiled = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
  compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
}).outputText;
const component = new Module(filename, module);
component.filename = filename;
component.paths = Module._nodeModulePaths(path.dirname(filename));
component._compile(compiled, filename);
const { AnswerText } = component.exports;

test("renders headings, lists and emphasis without literal Markdown markers", () => {
  const html = renderToStaticMarkup(React.createElement(AnswerText, {
    text: "## Decision\n\n1. **Refund** ordered.\n2. Costs awarded.\n\n- See *source*.",
  }));
  assert.match(html, /<h3/);
  assert.match(html, /<ol/);
  assert.match(html, /<ul/);
  assert.match(html, /<strong>Refund<\/strong>/);
  assert.match(html, /<em>source<\/em>/);
  assert.doesNotMatch(html, /\*\*|##/);
});

test("renders escaped formatting and source text as text", () => {
  const html = renderToStaticMarkup(React.createElement(AnswerText, {
    text: "A \\*literal\\* marker and <example>.",
  }));
  assert.match(html, /\*literal\*/);
  assert.match(html, /&lt;example&gt;/);
});
