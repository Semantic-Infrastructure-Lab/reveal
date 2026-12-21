// Independent source import oracle: TypeScript's parser and resolveModuleName.
// Reads the explicit tracked population from stdin; does not execute corpus code.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const ts = require(process.env.REVEAL_TS_ORACLE_MODULE || './oracles/node_modules/typescript');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const config = input.config;
if (ts.version !== config.typescript_version || process.versions.node !== config.node_version) {
  throw new Error(`Oracle toolchain mismatch: TypeScript ${ts.version}, Node ${process.versions.node}`);
}
if (input.mode === 'jsx' || input.mode === 'interfaces') {
  const references = [], protocols = [];
  const bindingName = declaration => declaration && ts.isIdentifier(declaration.name) ? declaration.name.text : null;
  // Component wrappers the owner rule looks through: memo(fn), React.memo(fn, areEqual), forwardRef(fn).
  const isWrapperCall = (call, fn) => ts.isCallExpression(call) && call.arguments[0] === fn &&
      /^(React\.)?(memo|forwardRef)$/.test(call.expression.getText());
  // Owner = nearest enclosing function-like or class with a name of its own (BACK-1832). A function
  // value is named by its variable, through any wrapper chain and Object.assign(...) around it. An
  // unnamed callback (test blocks, hooks, array callbacks) belongs to the nearest named scope above
  // it; with none it is '<anonymous>', and a use outside every function is '<module>'.
  const scopeOwner = node => {
    let anonymous = false;
    for (let current = node.parent; current; current = current.parent) {
      if (ts.isFunctionDeclaration(current) || ts.isMethodDeclaration(current) ||
          ts.isGetAccessorDeclaration(current) || ts.isSetAccessorDeclaration(current)) {
        if (current.name) return current.name.getText();
        anonymous = true;
      } else if (ts.isArrowFunction(current) || ts.isFunctionExpression(current)) {
        let value = current, holder = current.parent;
        while (holder && (isWrapperCall(holder, value) ||
               (ts.isCallExpression(holder) && holder.arguments[0] === value && /^Object\.assign$/.test(holder.expression.getText())))) {
          value = holder; holder = holder.parent;
        }
        const name = holder && ts.isVariableDeclaration(holder) && holder.initializer === value ? bindingName(holder) : null;
        if (name) return name;
        // Test-framework blocks are named elements in Reveal (`it(renders)`, `beforeEach`): the
        // callback is picked here from the syntax tree, only the label follows Reveal's convention.
        const call = current.parent;
        if (call && ts.isCallExpression(call) && call.arguments.includes(current) &&
            /^(describe|it|test|beforeEach|afterEach|beforeAll|afterAll)$/.test(call.expression.getText())) {
          const title = call.arguments[0];
          return title && title !== current && ts.isStringLiteralLike(title)
            ? `${call.expression.getText()}(${title.text})` : call.expression.getText();
        }
        anonymous = true;
      } else if (ts.isClassDeclaration(current)) {
        return current.name ? current.name.text : '<class>';
      }
    }
    return anonymous ? '<anonymous>' : '<module>';
  };
  for (const file of input.importers) {
    const source = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
    if (source.parseDiagnostics.length) throw new Error(`TypeScript cannot parse ${file}`);
    ts.forEachChild(source, function visit(node) {
      const line = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const callee = node.tagName.getText(source).replace(/\s+/g, '');
        if (!callee.includes(':') && !(ts.isIdentifier(node.tagName) && ts.isIntrinsicJsxName(callee))) {
          references.push({ line, callee, owner: scopeOwner(node) });
        }
      }
      if (ts.isInterfaceDeclaration(node)) protocols.push({ name: node.name.text, line });
      ts.forEachChild(node, visit);
    });
  }
  process.stdout.write(JSON.stringify({ references, protocols }));
  process.exit(0);
}
const root = path.resolve(input.root);
const scan = path.resolve(input.scan);
const relative = file => path.relative(root, file).split(path.sep).join('/');
const inside = file => { const rel = path.relative(scan, file); return rel !== '..' && !rel.startsWith('..' + path.sep) && !path.isAbsolute(rel); };
const configReads = new Map();
const host = { ...ts.sys, readFile(file) {
  const text = ts.sys.readFile(file);
  if (text !== undefined) configReads.set(relative(path.resolve(file)), text);
  return text;
}};
let options;
if (config.tsconfig) {
  const filename = path.join(root, config.tsconfig);
  const loaded = ts.readConfigFile(filename, host.readFile);
  if (loaded.error) throw new Error(ts.flattenDiagnosticMessageText(loaded.error.messageText, '\n'));
  const parsed = ts.parseJsonConfigFileContent(loaded.config, host, path.dirname(filename));
  if (parsed.errors.length) {
    throw new Error(parsed.errors.map(e => ts.flattenDiagnosticMessageText(e.messageText, '\n')).join('\n'));
  }
  options = parsed.options;
} else {
  // JS source-only projects may have no compiler configuration; this explicit
  // resolution population is committed in the manifest, not inferred by Reveal.
  const parsed = ts.convertCompilerOptionsFromJson(config.compiler_options, root);
  if (parsed.errors.length) throw new Error('Invalid compiler_options for oracle');
  options = parsed.options;
}
// A workspace with nothing installed has no node_modules, so the compiler resolves none of its packages by name.
// `workspace_links` (manifest: the workspace's own member globs, `packages/*`) presents the links `npm install`
// makes, <root>/node_modules/<package.json name> -> the member's directory, and nothing else of an install.
const links = new Map();
for (const glob of config.workspace_links || []) {
  if (!/^[\w./-]+\/\*$/.test(glob)) throw new Error(`workspace_links takes DIR/*, not ${glob}`);
  const parent = path.join(root, glob.slice(0, -2));
  for (const name of fs.readdirSync(parent).sort()) {
    const manifest = path.join(parent, name, 'package.json');
    if (fs.existsSync(manifest)) links.set(JSON.parse(fs.readFileSync(manifest, 'utf8')).name, path.join(parent, name));
  }
}
if (config.workspace_links && !links.size) throw new Error('workspace_links names no package');
const modules = path.join(root, 'node_modules') + path.sep;
const linked = file => {
  if (!file.startsWith(modules)) return file;
  const parts = file.slice(modules.length).split(path.sep);
  const taken = parts[0].startsWith('@') ? 2 : 1;
  const target = links.get(parts.slice(0, taken).join('/'));
  return target ? path.join(target, ...parts.slice(taken)) : file;
};
const scopes = new Set([...links.keys()].filter(name => name.startsWith('@')).map(name => modules + name.split('/')[0]));
const resolutionHost = !links.size ? ts.sys : { ...ts.sys,
  fileExists: file => ts.sys.fileExists(linked(file)),
  readFile: file => ts.sys.readFile(linked(file)),
  directoryExists: dir => dir + path.sep === modules || scopes.has(dir) || ts.sys.directoryExists(linked(dir)),
  realpath: file => ts.sys.realpath(linked(file)),
};
const cache = ts.createModuleResolutionCache(scan, f => f, options);
const edges = new Map();
const moduleEdges = new Map();
// A function value called where it is written (`(function () {})()`, `(() => {})()`, `f.call(this)` on a literal)
// runs with the code around it. A generator does not run when called.
const immediatelyInvoked = fn => {
  if (!(ts.isFunctionExpression(fn) || ts.isArrowFunction(fn)) || fn.asteriskToken) return false;
  let callee = fn;
  while (ts.isParenthesizedExpression(callee.parent)) callee = callee.parent;
  if (ts.isPropertyAccessExpression(callee.parent) && callee.parent.expression === callee &&
      ['call', 'apply'].includes(callee.parent.name.text)) callee = callee.parent;
  return ts.isCallExpression(callee.parent) && callee.parent.expression === callee;
};
// Lexical function scope, independent of whether an import executes dynamically.
const functionLocal = node => {
  for (let current = node.parent; current; current = current.parent) {
    if (immediatelyInvoked(current)) continue;
    if (ts.isFunctionDeclaration(current) || ts.isFunctionExpression(current) ||
        ts.isArrowFunction(current) || ts.isMethodDeclaration(current) ||
        ts.isConstructorDeclaration(current) || ts.isGetAccessorDeclaration(current) ||
        ts.isSetAccessorDeclaration(current)) return true;
  }
  return false;
};
let files = 0, directives = 0, unresolved = 0, excluded = 0, declarations = 0;
const population = [];
for (const raw of input.importers) {
  const file = path.resolve(raw);
  if (/\.d\.[cm]?ts$/.test(file)) { declarations++; continue; }
  population.push(relative(file));
  const source = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
  if (source.parseDiagnostics.length) throw new Error(`TypeScript cannot parse ${relative(file)}`);
  files++;
  const specifiers = [];
  ts.forEachChild(source, function visit(node) {
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier && ts.isStringLiteralLike(node.moduleSpecifier)) {
      specifiers.push({specifier: node.moduleSpecifier.text, local: functionLocal(node)});
    } else if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument) && ts.isStringLiteralLike(node.argument.literal)) {
      specifiers.push({specifier: node.argument.literal.text, local: functionLocal(node)});
    } else if (ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference) && node.moduleReference.expression && ts.isStringLiteralLike(node.moduleReference.expression)) {
      specifiers.push({specifier: node.moduleReference.expression.text, local: functionLocal(node)});
    } else if (ts.isCallExpression(node) && node.arguments.length && ts.isStringLiteralLike(node.arguments[0]) &&
               (node.expression.kind === ts.SyntaxKind.ImportKeyword || (ts.isIdentifier(node.expression) && node.expression.text === 'require'))) {
      specifiers.push({specifier: node.arguments[0].text, local: functionLocal(node)});
    }
    ts.forEachChild(node, visit);
  });
  for (const {specifier, local} of specifiers) {
    directives++;
    const resolved = ts.resolveModuleName(specifier, file, options, resolutionHost, cache).resolvedModule;
    if (!resolved) { unresolved++; continue; }
    const target = path.resolve(resolved.resolvedFileName);
    if (!inside(target) || target.split(path.sep).includes('node_modules') || /\.d\.[cm]?ts$/.test(target) ||
        !/\.[cm]?[jt]sx?$/.test(target) || target === file) { excluded++; continue; }
    const key = relative(target);
    if (!edges.has(key)) edges.set(key, new Set());
    edges.get(key).add(relative(file));
    if (!local) {
      if (!moduleEdges.has(key)) moduleEdges.set(key, new Set());
      moduleEdges.get(key).add(relative(file));
    }
  }
}
const digest = value => crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');
const output = Object.fromEntries([...edges].sort(([a], [b]) => a.localeCompare(b)).map(([target, importers]) => [target, [...importers].sort()]));
const lazyOnly = Object.fromEntries(Object.entries(output)
  .map(([target, importers]) => [target, importers.filter(file => !moduleEdges.get(target)?.has(file))])
  .filter(([, importers]) => importers.length));
process.stdout.write(JSON.stringify({ edges: output, lazy_only: lazyOnly, coverage: {
  files, directives, unresolved_directives: unresolved, excluded_targets: excluded,
  declaration_files_skipped: declarations, population_digest: digest(population.sort()),
  config_digest: digest([...configReads].sort(([a], [b]) => a.localeCompare(b))),
  compiler_options_digest: digest(config.compiler_options || {}),
  typescript_version: ts.version, node_version: process.versions.node,
  scan_file_cap: config.scan_file_cap || 5000,
}}));
