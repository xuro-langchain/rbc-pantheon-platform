import { Badge } from '@langchain/macaw-components/Badge';

// The credit memo, laid out the way credit committee reads it. The agent returns
// it as `structured_response` on the run's outputs.

interface PolicyException {
  rule: string;
  actual: number;
  limit: number;
  mitigant: string;
}

export interface Memo {
  borrower_id: string;
  sector: string;
  fiscal_year: number;
  dscr: number;
  leverage: number;
  current_ratio: number;
  policy_exceptions: PolicyException[];
  risk_rating: number;
  recommendation: 'approve' | 'approve_with_exceptions' | 'decline';
  rationale: string;
}

const RECOMMENDATION = {
  approve: { label: 'Approve', color: 'success' },
  approve_with_exceptions: { label: 'Approve with exceptions', color: 'warning' },
  decline: { label: 'Decline', color: 'error' },
} as const;

const RATIOS = [
  ['dscr', 'Coverage (DSCR)'],
  ['leverage', 'Leverage'],
  ['current_ratio', 'Current ratio'],
] as const;

const isNumber = (value: unknown) => typeof value === 'number';
const isString = (value: unknown) => typeof value === 'string';

const isException = (value: unknown) => {
  const exception = (value ?? {}) as Record<string, unknown>;
  return isString(exception.rule) && isNumber(exception.actual) && isNumber(exception.limit) && isString(exception.mitigant);
};

// Returns the memo only if it has each field that the view reads, with the right type.
// For any other output, the caller shows the raw output.
export function memoFrom(outputs: Record<string, unknown> | null): Memo | null {
  const memo = outputs?.structured_response;
  if (typeof memo !== 'object' || memo === null) return null;
  const field = memo as Record<string, unknown>;
  const complete =
    isString(field.borrower_id) &&
    isString(field.sector) &&
    isString(field.rationale) &&
    isNumber(field.fiscal_year) &&
    isNumber(field.risk_rating) &&
    RATIOS.every(([ratio]) => isNumber(field[ratio])) &&
    Object.keys(RECOMMENDATION).includes(String(field.recommendation)) &&
    Array.isArray(field.policy_exceptions) &&
    field.policy_exceptions.every(isException);
  return complete ? (memo as Memo) : null;
}

export function MemoView({ memo }: { memo: Memo }) {
  const recommendation = RECOMMENDATION[memo.recommendation];
  const exceptions = new Map(memo.policy_exceptions.map((exception) => [exception.rule, exception]));
  const label = Object.fromEntries(RATIOS) as Record<string, string>;

  return (
    <div className="flex flex-col gap-4 border-b border-secondary p-6">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-lg font-semibold text-primary">{memo.borrower_id}</span>
        <span className="text-sm text-tertiary">
          {memo.sector.replace(/_/g, ' ')} · fiscal year {memo.fiscal_year} · risk rating {memo.risk_rating}
        </span>
        <Badge color={recommendation.color}>{recommendation.label}</Badge>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {RATIOS.map(([rule, label]) => (
          <div key={rule} className="rounded-lg border border-secondary p-3">
            <div className="text-xs uppercase tracking-wide text-tertiary">{label}</div>
            <div className="flex items-baseline gap-2">
              <span className="text-xl font-semibold text-primary">{memo[rule].toFixed(2)}x</span>
              {exceptions.has(rule) && (
                <Badge color="error">{`exception · limit ${exceptions.get(rule)!.limit.toFixed(2)}x`}</Badge>
              )}
            </div>
          </div>
        ))}
      </div>

      {memo.policy_exceptions.length > 0 && (
        <div className="flex flex-col gap-1">
          <div className="text-xs font-medium uppercase tracking-wide text-tertiary">Policy exceptions</div>
          <ul className="flex flex-col gap-1 text-sm text-secondary">
            {memo.policy_exceptions.map((exception) => (
              <li key={exception.rule}>
                <span className="font-medium text-primary">{label[exception.rule] ?? exception.rule}</span>:{' '}
                {exception.actual.toFixed(2)}x against a limit of {exception.limit.toFixed(2)}x. {exception.mitigant}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex flex-col gap-1">
        <div className="text-xs font-medium uppercase tracking-wide text-tertiary">Rationale</div>
        <p className="whitespace-pre-wrap text-sm leading-6 text-primary">{memo.rationale}</p>
      </div>
    </div>
  );
}
