const path = require('node:path');
const ts = require('typescript');
const fs = require('node:fs');

// Compile the existing TS/TSX entries in-memory with the same @/ alias as tsconfig.
function load(name) {
  const absolute = path.resolve(__dirname, '..', name);
  const filename = fs.existsSync(absolute + '.tsx') ? absolute + '.tsx' : absolute + '.ts';
  const code = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    fileName: filename,
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS,
      esModuleInterop: true, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  Function('require', 'exports', code)(key =>
    key.startsWith('@/') ? load(key.slice(2)) : key.startsWith('./')
      ? load(path.join(path.dirname(name), key)) : require(key), exports);
  return exports;
}

module.exports = load;
