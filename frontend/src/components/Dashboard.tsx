import type { SimulationResult } from '../types';
import { fmtDate, money, prettyLabel } from '../format';

function Badge({ source }: { source: 'user' | 'calculated' }) {
  return (
    <span className={`badge ${source === 'calculated' ? 'badge-calc' : 'badge-user'}`}>
      {source === 'calculated' ? 'Calculated' : 'User-entered'}
    </span>
  );
}

export default function Dashboard({ result }: { result: SimulationResult }) {
  const s = result.summary;
  const isSemi = s.payment_frequency === 'semi_monthly';
  const payoff = s.actual_payoff_date ?? s.projected_payoff_date;
  const rows: Array<[string, React.ReactNode]> = [
    ['Funded amount', money(s.funded_amount)],
    ['APR', `${s.apr}%`],
    ['Interest type', prettyLabel(s.interest_type)],
    ...(s.compounding_frequency
      ? [['Compounding frequency', prettyLabel(s.compounding_frequency)] as [string, React.ReactNode]]
      : []),
    ['Day-count convention', s.day_count],
    ['Payment waterfall', s.waterfall.replace(/-/g, ' → ')],
    ['Event order', String(s.event_order)],
    ['Payment frequency', prettyLabel(s.payment_frequency)],
    ['Funded date', fmtDate(s.funded_date)],
    ['First payment date', fmtDate(s.first_payment_date)],
    ['Projected term', <>{s.projected_term_months} months <Badge source={s.term_source} /></>],
    ['Actual term', s.actual_term_months !== null ? `${s.actual_term_months} months` : '— (not paid off)'],
    ['Projected payoff date', fmtDate(s.projected_payoff_date)],
    ['Actual payoff date', fmtDate(s.actual_payoff_date)],
    ['Paid off', s.paid_off ? 'Yes' : 'No'],
    ...(isSemi
      ? [
          ['Semi-monthly payment 1', <>{money(s.semi_first_amount)} <Badge source={s.payment_amount_source} /></>] as [string, React.ReactNode],
          ['Semi-monthly payment 2', <>{money(s.semi_second_amount)} <Badge source={s.payment_amount_source} /></>] as [string, React.ReactNode],
        ]
      : [['Payment amount', <>{money(s.payment_amount)} <Badge source={s.payment_amount_source} /></>] as [string, React.ReactNode]]),
    ['Final payment amount', money(s.final_payment_amount)],
    ['Total principal paid', money(s.total_principal_paid)],
    ['Total interest paid', money(s.total_interest_paid)],
    ['Total fees paid', money(s.total_fees_paid)],
    ['Total amount paid', money(s.total_amount_paid)],
    ['Total interest accrued', money(s.total_interest_accrued)],
    ['Total interest capitalized', money(s.total_interest_capitalized)],
    ['Total fees accrued', money(s.total_fees_accrued)],
    ...(s.total_overpayment > 0
      ? [['Total overpayment', money(s.total_overpayment)] as [string, React.ReactNode]]
      : []),
    ['Remaining principal', money(s.remaining_principal)],
    ['Remaining unpaid interest', money(s.remaining_unpaid_interest)],
    ['Remaining unpaid fees', money(s.remaining_unpaid_fees)],
    ['Total outstanding', money(s.total_outstanding)],
  ];

  return (
    <div>
      {result.warnings.length > 0 && (
        <div className="banner banner-warning" role="alert">
          <strong>Warnings</strong>
          <ul>{result.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}
      {!s.paid_off && (
        <div className="banner banner-warning" role="alert">
          This loan is <strong>not paid off</strong> within the simulated period —
          {' '}{money(s.total_outstanding)} remains outstanding.
        </div>
      )}
      <div className="cards">
        <div className="card">
          <div className="card-label">{isSemi ? 'Semi-monthly payments' : 'Payment amount'}</div>
          <div className="card-value">
            {isSemi
              ? `${money(s.semi_first_amount)} / ${money(s.semi_second_amount)}`
              : money(s.payment_amount)}
          </div>
          <Badge source={s.payment_amount_source} />
        </div>
        <div className="card">
          <div className="card-label">Total interest paid</div>
          <div className="card-value">{money(s.total_interest_paid)}</div>
        </div>
        <div className="card">
          <div className="card-label">Total amount paid</div>
          <div className="card-value">{money(s.total_amount_paid)}</div>
        </div>
        <div className="card">
          <div className="card-label">{s.actual_payoff_date ? 'Actual payoff date' : 'Projected payoff date'}</div>
          <div className="card-value">{fmtDate(payoff)}</div>
        </div>
        <div className="card">
          <div className="card-label">Term (actual vs projected)</div>
          <div className="card-value">
            {s.actual_term_months !== null ? `${s.actual_term_months}` : '—'}
            {' / '}{s.projected_term_months} mo
          </div>
          <Badge source={s.term_source} />
        </div>
      </div>
      <div className="table-wrap">
        <table className="detail-table">
          <tbody>
            {rows.map(([label, value], i) => (
              <tr key={i}><th scope="row">{label}</th><td>{value}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.assumptions.length > 0 && (
        <details className="assumptions">
          <summary>Assumptions ({result.assumptions.length})</summary>
          <ul>{result.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
        </details>
      )}
    </div>
  );
}
