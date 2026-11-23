// What a reviewer sees for one item of the credit memo review queue: the request, then the memo.
// LangSmith shows this in place of the list of the model's steps. register.py uploads the file.
// It is plain JavaScript with no JSX, so the file needs no build step. It cannot call any API.
var React = require('react');
var h = React.createElement;

var RATIOS = [['dscr', 'Debt service coverage'], ['leverage', 'Leverage'], ['current_ratio', 'Current ratio']];
var RECOMMENDATION = {
  approve: ['Approve', '#1a7f4b'],
  approve_with_exceptions: ['Approve with exceptions', '#b26a00'],
  decline: ['Decline', '#c0362c'],
};
var LINE = '1px solid rgba(128,128,128,0.35)';
var LABEL = { fontSize: 11, letterSpacing: '0.06em', textTransform: 'uppercase', opacity: 0.65, marginBottom: 6 };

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

function Section(props) {
  return h('div', { style: { marginTop: 20 } }, h('div', { style: LABEL }, props.label), props.children);
}

function Memo(props) {
  var memo = props.memo;
  var exceptions = memo.policy_exceptions || [];
  var recommendation = RECOMMENDATION[memo.recommendation] || [String(memo.recommendation), '#666666'];
  return h('div', null,
    h('div', { style: { display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 12 } },
      h('span', { style: { fontSize: 20, fontWeight: 600 } }, memo.borrower_id),
      h('span', { style: { background: recommendation[1], color: '#ffffff', borderRadius: 999, padding: '3px 12px', fontSize: 13, fontWeight: 600 } }, recommendation[0]),
      h('span', { style: { opacity: 0.7, fontSize: 13 } },
        String(memo.sector).replace(/_/g, ' ') + ' · fiscal year ' + memo.fiscal_year + ' · risk rating ' + memo.risk_rating + ' of 10')),
    h('div', { style: { display: 'flex', gap: 12, marginTop: 16 } }, RATIOS.map(function (ratio) {
      var exception = exceptions.filter(function (e) { return e.rule === ratio[0]; })[0];
      return h('div', { key: ratio[0], style: { flex: 1, border: exception ? '1px solid #c0362c' : LINE, borderRadius: 8, padding: 12 } },
        h('div', { style: LABEL }, ratio[1]),
        h('div', { style: { fontSize: 22, fontWeight: 600 } }, Number(memo[ratio[0]]).toFixed(2) + 'x'),
        exception && h('div', { style: { color: '#c0362c', fontSize: 12, marginTop: 4 } }, 'Exception. The limit is ' + Number(exception.limit).toFixed(2) + 'x.'));
    })),
    h(Section, { label: 'Policy exceptions' }, exceptions.length === 0 ? h('div', null, 'None.') : exceptions.map(function (e) {
      var name = RATIOS.filter(function (ratio) { return ratio[0] === e.rule; })[0];
      return h('div', { key: e.rule, style: { marginBottom: 6, lineHeight: 1.5 } }, h('strong', null, (name ? name[1] : e.rule) + ': '), e.mitigant);
    })),
    h(Section, { label: 'Rationale' }, h('div', { style: { lineHeight: 1.6, whiteSpace: 'pre-wrap' } }, memo.rationale)),
    memo.policy_sections && h('div', { style: { marginTop: 16, opacity: 0.65, fontSize: 12 } }, 'Policy sections: ' + memo.policy_sections.join(', ')));
}

function View(props) {
  var run = props.data.run || {};
  var asked = ((run.inputs || {}).messages || []).filter(function (m) { return isFrom(m, ['human', 'user']); });
  var outputs = run.outputs || {};
  var replies = (outputs.messages || []).filter(function (m) { return isFrom(m, ['ai', 'assistant']) && text(m); });
  var memo = outputs.structured_response;
  return h('div', { style: { fontFamily: 'system-ui, sans-serif', fontSize: 14, padding: 24, maxWidth: 860 } },
    h('div', { style: LABEL }, 'Request'),
    h('div', { style: { borderLeft: '3px solid rgba(128,128,128,0.5)', paddingLeft: 12, lineHeight: 1.6, whiteSpace: 'pre-wrap' } },
      asked.length ? text(asked[asked.length - 1]) : 'No request in this run.'),
    h('div', { style: { borderTop: LINE, marginTop: 20, paddingTop: 20 } },
      memo && memo.recommendation ? h(Memo, { memo: memo })
        // A run with no memo: show the last thing that the agent said.
        : h('div', { style: { whiteSpace: 'pre-wrap', lineHeight: 1.6 } }, replies.length ? text(replies[replies.length - 1]) : 'This run has no memo.')));
}

module.exports.default = View;
