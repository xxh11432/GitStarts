const path = require('node:path');
const ts = require('typescript');
const fs = require('node:fs');

// Compile TS/TSX in-memory and resolve local imports through the application's aliases.
const { paths } = require('../tsconfig.json').compilerOptions;
function load(name) {
  const absolute = path.resolve(__dirname, '..', name);
  const filename = fs.existsSync(absolute + '.tsx') ? absolute + '.tsx' : absolute + '.ts';
  const code = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    fileName: filename,
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS,
      esModuleInterop: true, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  Function('require', 'exports', code)(key => {
    if (key.startsWith('./')) return load(path.join(path.dirname(name), key));
    for (const [alias, [target]] of Object.entries(paths)) {
      if (key === alias) return load(target);
      if (alias.endsWith('*') && key.startsWith(alias.slice(0, -1))) {
        return load(target.replace('*', key.slice(alias.length - 1)));
      }
    }
    return require(key);
  }, exports);
  return exports;
}

module.exports = load;
