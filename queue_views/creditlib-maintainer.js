// What a reviewer sees for one item of the coding agent's review queue: the issue, the agent's summary,
// each change to a file, and each command with its result. register.py uploads the file.
// It is plain JavaScript with no JSX, so the file needs no build step. It cannot call any API.
var React = require('react');
var h = React.createElement;

var LINE = '1px solid rgba(128,128,128,0.35)';
var LABEL = { fontSize: 11, letterSpacing: '0.06em', textTransform: 'uppercase', opacity: 0.65, marginBottom: 6 };
var CODE = { fontFamily: 'ui-monospace, Menlo, monospace', fontSize: 12, lineHeight: 1.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word' };
var REMOVED = { background: 'rgba(192,54,44,0.18)' };
var ADDED = { background: 'rgba(26,127,75,0.18)' };

// A message is a plain object, or a serialized LangChain message with its fields under kwargs.
function fields(message) {
  return (message && message.kwargs) || message || {};
}

function text(message) {
  var content = fields(message).content;
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.map(function (part) { return typeof part === 'string' ? part : part.text || ''; }).join('');
}

function isFrom(message, kinds) {
  var kind = fields(message).type || fields(message).role || '';
  return kinds.indexOf(kind) !== -1;
}

// The agent works on a copy of the library in a sandbox, under /work. Show the path from there.
// A run from before the sandbox worked in a temporary checkout, under .../repo.
function inWorkFolder(path) {
  return String(path).replace(/^\/work\/|^.*\/repo\//, '');
}

// The lines that an edit removed and the lines that it added, without the lines that are the same at each end.
function changedLines(before, after) {
  var removed = before ? before.split('\n') : [];
  var added = after ? after.split('\n') : [];
  while (removed.length && added.length && removed[0] === added[0]) { removed.shift(); added.shift(); }
  while (removed.length && added.length && removed[removed.length - 1] === added[added.length - 1]) { removed.pop(); added.pop(); }
  return { removed: removed, added: added };
}

// Issues and summaries are Markdown. Show **bold** and `code`, and leave the rest as written.
function marked(markdown) {
  return markdown.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map(function (part, i) {
    if (/^\*\*.+\*\*$/.test(part)) return h('strong', { key: i }, part.slice(2, -2));
    if (/^`.+`$/.test(part)) return h('code', { key: i, style: { fontFamily: CODE.fontFamily, fontSize: 13, background: 'rgba(128,128,128,0.18)', borderRadius: 4, padding: '1px 4px' } }, part.slice(1, -1));
    return part;
  });
}

function Section(props) {
  return h('div', { style: { marginTop: 24 } }, h('div', { style: LABEL }, props.label), props.children);
}

function Change(props) {
  var args = props.call.args;
  var lines = changedLines(args.old_string, args.new_string !== undefined ? args.new_string : args.content);
  return h('div', { style: { border: LINE, borderRadius: 8, marginBottom: 10, overflow: 'hidden' } },
    h('div', { style: Object.assign({}, CODE, { padding: '6px 12px', borderBottom: LINE, fontWeight: 600 }) }, inWorkFolder(args.file_path)),
    h('div', { style: CODE },
      lines.removed.map(function (line, i) { return h('div', { key: 'r' + i, style: Object.assign({ padding: '0 12px' }, REMOVED) }, '- ' + line); }),
      lines.added.map(function (line, i) { return h('div', { key: 'a' + i, style: Object.assign({ padding: '0 12px' }, ADDED) }, '+ ' + line); })));
}

function Command(props) {
  var result = props.result.trim();
  var failed = /exit code [1-9]|Traceback|\bfailed\b/.test(result);
  return h('div', { style: { border: LINE, borderRadius: 8, marginBottom: 10, overflow: 'hidden' } },
    h('div', { style: Object.assign({}, CODE, { padding: '6px 12px', borderBottom: LINE, fontWeight: 600 }) },
      h('span', { style: { color: failed ? '#c0362c' : '#1a7f4b', marginRight: 8 } }, failed ? '✗' : '✓'), '$ ' + props.call.args.command),
    h('div', { style: Object.assign({}, CODE, { padding: '6px 12px', maxHeight: 180, overflow: 'auto', opacity: 0.85 }) }, result || 'No output.'));
}

function View(props) {
  var run = props.data.run || {};
  var asked = ((run.inputs || {}).messages || []).filter(function (m) { return isFrom(m, ['human', 'user']); });
  var messages = ((run.outputs || {}).messages || []).map(fields);
  var replies = messages.filter(function (m) { return isFrom(m, ['ai', 'assistant']) && text(m); });
  var results = {};
  messages.forEach(function (m) { if (m.tool_call_id) results[m.tool_call_id] = text(m); });
  var calls = [].concat.apply([], messages.map(function (m) { return m.tool_calls || []; }));
  // A file that the agent deletes before it stops is a scratch file, not part of the patch.
  var deleted = calls.filter(function (c) { return c.name === 'delete'; }).map(function (c) { return c.args.file_path; });
  var changes = calls.filter(function (c) {
    return (c.name === 'edit_file' || c.name === 'write_file') && deleted.indexOf(c.args.file_path) === -1;
  });
  var commands = calls.filter(function (c) { return c.name === 'execute'; });
  return h('div', { style: { fontFamily: 'system-ui, sans-serif', fontSize: 14, padding: 24, maxWidth: 860 } },
    h('div', { style: LABEL }, 'Issue'),
    h('div', { style: { borderLeft: '3px solid rgba(128,128,128,0.5)', paddingLeft: 12, lineHeight: 1.6, whiteSpace: 'pre-wrap' } },
      asked.length ? marked(text(asked[asked.length - 1])) : 'No issue in this run.'),
    h(Section, { label: "The agent's summary" },
      h('div', { style: { lineHeight: 1.6, whiteSpace: 'pre-wrap' } }, replies.length ? marked(text(replies[replies.length - 1])) : 'The agent gave no summary.')),
    h(Section, { label: 'Changes to files (' + changes.length + ')' },
      changes.length === 0 ? h('div', null, 'None.') : changes.map(function (c) { return h(Change, { key: c.id, call: c }); })),
    h(Section, { label: 'Commands (' + commands.length + ')' },
      commands.length === 0 ? h('div', null, 'None.') : commands.map(function (c) { return h(Command, { key: c.id, call: c, result: results[c.id] || '' }); })));
}

module.exports.default = View;
