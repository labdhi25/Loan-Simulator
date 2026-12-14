import { useEffect, useMemo, useState } from 'react';
import type { LedgerEvent } from '../types';
import { fmtDate, money } from '../format';

const PAGE_SIZE = 25;

function rowClass(name: string): string {
  const n = name.toLowerCase();
  if (n.includes('missed')) return 'row-missed';
  if (n.includes('capital')) return 'row-capitalization';
  if (n.includes('fee')) return 'row-fee';
  if (n.includes('payment')) return 'row-payment';
  return '';
}

export default function Ledger({ ledger }: { ledger: LedgerEvent[] }) {
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [page, setPage] = useState(1);
  // Daily interest accrual rows are hidden by default; this is a display
  // filter only -- the backend always accrues daily and exports always
  // contain the complete ledger.
  const [showDailyAccrual, setShowDailyAccrual] = useState(false);

  const dailyAccrualCount = useMemo(
    () => ledger.filter((e) => e.event_name === 'Interest Accrual').length,
    [ledger],
  );

  const eventTypes = useMemo(
    () => Array.from(new Set(ledger.map((e) => e.event_name))).sort(),
    [ledger],
  );
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return ledger.filter((e) => {
      if (!showDailyAccrual && e.event_name === 'Interest Accrual') return false;
      if (filter !== 'all' && e.event_name !== filter) return false;
      if (!q) return true;
      return e.event_name.toLowerCase().includes(q)
        || e.date.includes(q)
        || fmtDate(e.date).toLowerCase().includes(q)
        || (e.note ?? '').toLowerCase().includes(q);
    });
  }, [ledger, search, filter, showDailyAccrual]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  useEffect(() => { setPage(1); }, [search, filter, ledger, showDailyAccrual]);
  const safePage = Math.min(page, pageCount);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const cols = [
    'Event ID', 'Date', 'Seq', 'Event', 'Payment', 'Principal Applied',
    'Interest Applied', 'Fees Applied', 'Interest Accrued', 'Fee Accrued',
    'Interest Capitalized', 'Principal Balance', 'Unpaid Interest',
    'Unpaid Fees', 'Total Balance', 'Note',
  ];

  return (
    <div>
      <div className="ledger-controls">
        <label>
          Search ledger
          <input
            type="search" value={search} placeholder="Event name or date…"
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <label>
          Event type
          <select value={filter} onChange={(e) => {
            setFilter(e.target.value);
            // Filtering to daily accrual rows implies showing them.
            if (e.target.value === 'Interest Accrual') setShowDailyAccrual(true);
          }}>
            <option value="all">All events</option>
            {eventTypes.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>
        <label className="radio-label ledger-toggle">
          <input
            type="checkbox"
            checked={showDailyAccrual}
            onChange={(e) => {
              setShowDailyAccrual(e.target.checked);
              if (!e.target.checked && filter === 'Interest Accrual') {
                setFilter('all');
              }
            }}
          />
          Show daily interest accrual entries
        </label>
        <span className="muted">
          {filtered.length} of {ledger.length} events
          {!showDailyAccrual && dailyAccrualCount > 0
            ? ` (${dailyAccrualCount} daily interest accrual entries hidden)`
            : ''}
        </span>
      </div>
      <div className="table-wrap ledger-wrap">
        <table className="ledger-table">
          <thead>
            <tr>{cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr>
          </thead>
          <tbody>
            {pageRows.map((e) => (
              <tr key={`${e.event_id}-${e.sequence}`} className={rowClass(e.event_name)}>
                <td>{e.event_id}</td>
                <td className="nowrap">{fmtDate(e.date)}</td>
                <td>{e.sequence}</td>
                <td className="nowrap">{e.event_name}</td>
                <td className="num">{money(e.payment_amount)}</td>
                <td className="num">{money(e.principal_applied)}</td>
                <td className="num">{money(e.interest_applied)}</td>
                <td className="num">{money(e.fees_applied)}</td>
                <td className="num">{money(e.interest_accrued)}</td>
                <td className="num">{money(e.fee_accrued)}</td>
                <td className="num">{money(e.interest_capitalized)}</td>
                <td className="num">{money(e.principal_balance)}</td>
                <td className="num">{money(e.unpaid_interest)}</td>
                <td className="num">{money(e.unpaid_fees)}</td>
                <td className="num strong">{money(e.total_balance)}</td>
                <td className="note" title={e.note ?? undefined}>{e.note ?? '—'}</td>
              </tr>
            ))}
            {pageRows.length === 0 && (
              <tr><td colSpan={cols.length} className="muted">No events match.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="pagination">
        <button type="button" disabled={safePage <= 1} onClick={() => setPage(safePage - 1)}>
          ← Previous
        </button>
        <span>Page {safePage} of {pageCount}</span>
        <button type="button" disabled={safePage >= pageCount} onClick={() => setPage(safePage + 1)}>
          Next →
        </button>
      </div>
    </div>
  );
}
