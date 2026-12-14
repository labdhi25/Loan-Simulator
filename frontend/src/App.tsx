import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Charts from './components/Charts';
import Dashboard from './components/Dashboard';
import Ledger from './components/Ledger';
import { ApiError, exportScenario, simulate, validate } from './api';
import { money } from './format';
import type {
  CapitalizationScope, CompoundingFrequency, DayCount, InterestType, LoanConfig,
  PaymentFrequency, SimulationResult, UnpaidInterestTreatment, ValidateResult, Waterfall,
} from './types';

type Mode = 'payment_from_term' | 'term_from_payment';

interface MissedForm { month: string; year: string }
interface OneTimeForm { date: string; amount: string }
interface ForbearanceForm {
  start_date: string; end_date: string;
  capitalize_at_end: boolean; capitalization_scope: CapitalizationScope;
}
interface FormState {
  interest_type: InterestType;
  compounding_frequency: CompoundingFrequency;
  day_count: DayCount;
  unpaid_interest_treatment: UnpaidInterestTreatment;
  waterfall: Waterfall;
  event_order: number;
  missed_payment_fee: string;
  funded_amount: string;
  billing_day: string;
  funded_date: string;
  apr: string;
  mode: Mode;
  projected_term_months: string;
  payment_frequency: PaymentFrequency;
  payment_amount: string;
  semi_first_day: string;
  semi_second_day: string;
  semi_first_amount: string;
  semi_second_amount: string;
  first_payment_date: string;
  missed_months: MissedForm[];
  one_time_payments: OneTimeForm[];
  forbearance_periods: ForbearanceForm[];
}

const DEFAULTS: FormState = {
  interest_type: 'simple',
  compounding_frequency: 'monthly',
  day_count: 'actual/365.25',
  unpaid_interest_treatment: 'keep_outstanding',
  waterfall: 'I-P-F',
  event_order: 1,
  missed_payment_fee: '25',
  funded_amount: '25000',
  billing_day: '1',
  funded_date: '2026-01-01',
  apr: '8.99',
  mode: 'payment_from_term',
  projected_term_months: '60',
  payment_frequency: 'monthly',
  payment_amount: '520',
  semi_first_day: '1',
  semi_second_day: '15',
  semi_first_amount: '260',
  semi_second_amount: '260',
  first_payment_date: '2026-02-01',
  missed_months: [],
  one_time_payments: [],
  forbearance_periods: [],
};

const EVENT_ORDERS: Array<[number, string]> = [
  [1, '1. Interest accrual/capitalization → Fees → Payment'],
  [2, '2. Interest accrual/capitalization → Payment → Fees'],
  [3, '3. Fees → Interest accrual/capitalization → Payment'],
  [4, '4. Fees → Payment → Interest accrual/capitalization'],
  [5, '5. Payment → Interest accrual/capitalization → Fees'],
  [6, '6. Payment → Fees → Interest accrual/capitalization'],
];
const WATERFALLS: Array<[Waterfall, string]> = [
  ['I-P-F', 'I → P → F (Interest → Principal → Fees)'],
  ['I-F-P', 'I → F → P (Interest → Fees → Principal)'],
  ['F-I-P', 'F → I → P (Fees → Interest → Principal)'],
  ['F-P-I', 'F → P → I (Fees → Principal → Interest)'],
  ['P-I-F', 'P → I → F (Principal → Interest → Fees)'],
  ['P-F-I', 'P → F → I (Principal → Fees → Interest)'],
];
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
  'August', 'September', 'October', 'November', 'December'];

const num = (v: string) => (v.trim() === '' ? NaN : Number(v));
const isIntIn = (v: string, lo: number, hi: number) => {
  const n = num(v);
  return Number.isInteger(n) && n >= lo && n <= hi;
};

function validateForm(f: FormState): string[] {
  const e: string[] = [];
  if (!(num(f.funded_amount) > 0)) e.push('Funded amount must be greater than 0.');
  if (!(num(f.apr) > 0 && num(f.apr) < 100)) e.push('APR must be greater than 0 and less than 100.');
  if (!isIntIn(f.billing_day, 1, 31)) e.push('Billing day must be a whole number between 1 and 31.');
  if (!(num(f.missed_payment_fee) >= 0)) e.push('Missed-payment fee must be 0 or more.');
  if (!f.funded_date) e.push('Funded date is required.');
  if (!f.first_payment_date) e.push('First payment date is required.');
  if (f.funded_date && f.first_payment_date && f.first_payment_date < f.funded_date) {
    e.push('First payment date must be on or after the funded date.');
  }
  if (f.mode !== 'term_from_payment' && !isIntIn(f.projected_term_months, 1, 1200)) {
    e.push('Projected term must be a whole number of months (1–1200).');
  }
  const semi = f.payment_frequency === 'semi_monthly';
  if (semi) {
    if (!isIntIn(f.semi_first_day, 1, 31) || !isIntIn(f.semi_second_day, 1, 31)) {
      e.push('Semi-monthly payment days must be whole numbers between 1 and 31.');
    } else if (num(f.semi_first_day) === num(f.semi_second_day)) {
      e.push('Semi-monthly payment days must be different.');
    }
  }
  if (f.mode !== 'payment_from_term') {
    if (semi) {
      if (!(num(f.semi_first_amount) > 0) || !(num(f.semi_second_amount) > 0)) {
        e.push('Both semi-monthly payment amounts must be greater than 0.');
      }
    } else if (!(num(f.payment_amount) > 0)) {
      e.push('Payment amount must be greater than 0.');
    }
  }
  const seenMissed = new Set<string>();
  f.missed_months.forEach((m, i) => {
    if (!isIntIn(m.month, 1, 12) || !isIntIn(m.year, 1900, 2200)) {
      e.push(`Missed payment #${i + 1}: choose a month and a valid year.`);
    }
    const key = `${m.year}-${m.month}`;
    if (seenMissed.has(key)) e.push(`Missed payment #${i + 1} duplicates an earlier month.`);
    seenMissed.add(key);
  });
  f.one_time_payments.forEach((p, i) => {
    if (!p.date) e.push(`One-time payment #${i + 1}: date is required.`);
    if (!(num(p.amount) > 0)) e.push(`One-time payment #${i + 1}: amount must be greater than 0.`);
  });
  const periods = [...f.forbearance_periods].sort((a, b) => a.start_date.localeCompare(b.start_date));
  f.forbearance_periods.forEach((p, i) => {
    if (!p.start_date || !p.end_date) e.push(`Forbearance #${i + 1}: start and end dates are required.`);
    else if (p.end_date < p.start_date) e.push(`Forbearance #${i + 1}: end date must be on or after the start date.`);
  });
  for (let i = 1; i < periods.length; i++) {
    if (periods[i].start_date && periods[i - 1].end_date
      && periods[i].start_date <= periods[i - 1].end_date) {
      e.push('Forbearance periods must not overlap.');
      break;
    }
  }
  return e;
}

function buildConfig(f: FormState): LoanConfig {
  const semi = f.payment_frequency === 'semi_monthly';
  const sendTerm = f.mode !== 'term_from_payment';
  const sendPayment = f.mode !== 'payment_from_term';
  return {
    interest_type: f.interest_type,
    compounding_frequency: f.interest_type === 'compound' ? f.compounding_frequency : null,
    day_count: f.day_count,
    unpaid_interest_treatment: f.unpaid_interest_treatment,
    waterfall: f.waterfall,
    event_order: f.event_order,
    missed_payment_fee: num(f.missed_payment_fee),
    funded_amount: num(f.funded_amount),
    billing_day: num(f.billing_day),
    funded_date: f.funded_date,
    apr: num(f.apr),
    projected_term_months: sendTerm ? num(f.projected_term_months) : null,
    payment_frequency: f.payment_frequency,
    payment_amount: !semi && sendPayment ? num(f.payment_amount) : null,
    semi_first_day: semi ? num(f.semi_first_day) : null,
    semi_second_day: semi ? num(f.semi_second_day) : null,
    semi_first_amount: semi && sendPayment ? num(f.semi_first_amount) : null,
    semi_second_amount: semi && sendPayment ? num(f.semi_second_amount) : null,
    first_payment_date: f.first_payment_date,
    missed_months: f.missed_months.map((m) => ({ month: num(m.month), year: num(m.year) })),
    one_time_payments: f.one_time_payments.map((p) => ({ date: p.date, amount: num(p.amount) })),
    forbearance_periods: f.forbearance_periods.map((p) => ({ ...p })),
  };
}

export default function App() {
  const [form, setForm] = useState<FormState>(DEFAULTS);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [showClientErrors, setShowClientErrors] = useState(false);
  const [validation, setValidation] = useState<ValidateResult | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);
  const requestId = useRef(0);
  const hasResult = useRef(false);

  const clientErrors = useMemo(() => validateForm(form), [form]);
  const semi = form.payment_frequency === 'semi_monthly';

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const run = useCallback(async (f: FormState) => {
    const id = ++requestId.current;
    setLoading(true);
    try {
      const r = await simulate(buildConfig(f));
      if (id !== requestId.current) return;
      setResult(r);
      hasResult.current = true;
      setError(null);
      setStale(false);
    } catch (err) {
      if (id !== requestId.current) return;
      setError(err instanceof ApiError ? err.message : 'Simulation failed unexpectedly.');
      if (hasResult.current) setStale(true);
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, []);

  // Debounced auto-recalculate; keep the last good result visible while typing.
  useEffect(() => {
    if (hasResult.current) setStale(true);
    const t = setTimeout(() => {
      if (validateForm(form).length === 0) {
        setShowClientErrors(false);
        void run(form);
      } else {
        setShowClientErrors(true);
      }
    }, 700);
    return () => clearTimeout(t);
  }, [form, run]);

  const onRun = () => {
    if (clientErrors.length) { setShowClientErrors(true); return; }
    setShowClientErrors(false);
    void run(form);
  };

  const onValidate = async () => {
    if (clientErrors.length) { setShowClientErrors(true); setValidation(null); return; }
    setValidation(null);
    try {
      setValidation(await validate(buildConfig(form)));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Validation failed unexpectedly.');
    }
  };

  const onReset = () => {
    setForm(DEFAULTS);
    setValidation(null);
    setError(null);
    setShowClientErrors(false);
  };

  const onExport = async (format: 'csv' | 'xlsx' | 'pdf') => {
    if (clientErrors.length) { setShowClientErrors(true); return; }
    setExporting(format);
    try {
      await exportScenario(buildConfig(form), format);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Export (${format}) failed unexpectedly.`);
    } finally {
      setExporting(null);
    }
  };

  const s = result?.summary;
  const calcPayment = semi
    ? (s ? `${money(s.semi_first_amount)} / ${money(s.semi_second_amount)}` : '—')
    : money(s?.payment_amount);

  return (
    <div className="page">
      <header className="hero">
        <h1>Loan Simulator</h1>
        <p>
          Model interest, payment schedules, missed payments, one-time payments and
          forbearance — every calculation is performed by the backend engine.
        </p>
      </header>

      <section className="panel" aria-labelledby="general-heading">
        <h2 id="general-heading">General Interest Settings</h2>
        <div className="grid">
          <label htmlFor="interest_type">Interest type
            <select id="interest_type" value={form.interest_type}
              onChange={(e) => set('interest_type', e.target.value as InterestType)}>
              <option value="simple">Simple</option>
              <option value="compound">Compound</option>
            </select>
          </label>
          {form.interest_type === 'compound' && (
            <label htmlFor="compounding_frequency">Compounding frequency
              <select id="compounding_frequency" value={form.compounding_frequency}
                onChange={(e) => set('compounding_frequency', e.target.value as CompoundingFrequency)}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="biweekly">Bi-weekly</option>
                <option value="monthly">Monthly</option>
                <option value="quarterly">Quarterly</option>
                <option value="annually">Annually</option>
              </select>
            </label>
          )}
          {form.interest_type === 'simple' && (
            <label htmlFor="unpaid_interest_treatment">Unpaid interest treatment
              <select id="unpaid_interest_treatment" value={form.unpaid_interest_treatment}
                onChange={(e) => set('unpaid_interest_treatment', e.target.value as UnpaidInterestTreatment)}>
                <option value="keep_outstanding">Keep outstanding</option>
                <option value="capitalize">Capitalize</option>
              </select>
            </label>
          )}
          <label htmlFor="day_count">Day-count convention
            <select id="day_count" value={form.day_count}
              onChange={(e) => set('day_count', e.target.value as DayCount)}>
              <option value="30/360">30/360</option>
              <option value="actual/365">Actual/365</option>
              <option value="actual/360">Actual/360</option>
              <option value="actual/actual">Actual/Actual</option>
              <option value="actual/365.25">Actual/365.25</option>
            </select>
          </label>
          <label htmlFor="waterfall">Payment waterfall
            <select id="waterfall" value={form.waterfall}
              onChange={(e) => set('waterfall', e.target.value as Waterfall)}>
              {WATERFALLS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
            </select>
          </label>
          <label htmlFor="event_order">Event order
            <select id="event_order" value={form.event_order}
              onChange={(e) => set('event_order', Number(e.target.value))}>
              {EVENT_ORDERS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
            </select>
          </label>
          <label htmlFor="missed_payment_fee">Missed-payment fee ($)
            <input id="missed_payment_fee" type="number" min="0" step="any"
              value={form.missed_payment_fee}
              onChange={(e) => set('missed_payment_fee', e.target.value)} />
          </label>
        </div>
      </section>

      <section className="panel" aria-labelledby="loan-heading">
        <h2 id="loan-heading">Loan Details</h2>
        <div className="grid">
          <label htmlFor="funded_amount">Funded amount ($)
            <input id="funded_amount" type="number" min="0" step="any" value={form.funded_amount}
              onChange={(e) => set('funded_amount', e.target.value)} />
          </label>
          <label htmlFor="apr">APR (%)
            <input id="apr" type="number" min="0" max="100" step="any" value={form.apr}
              onChange={(e) => set('apr', e.target.value)} />
          </label>
          <label htmlFor="funded_date">Funded date
            <input id="funded_date" type="date" value={form.funded_date}
              onChange={(e) => set('funded_date', e.target.value)} />
          </label>
          <label htmlFor="billing_day">Billing / statement day (1–31)
            <input id="billing_day" type="number" min="1" max="31" step="1" value={form.billing_day}
              onChange={(e) => set('billing_day', e.target.value)} />
            <span className="field-help">
              Billing day does not set payment dates — scheduled payments
              start on the first payment date and follow the payment
              frequency. For compound interest, the first capitalization
              falls on the first billing date after funding.
            </span>
          </label>
          <label htmlFor="first_payment_date">First payment date
            <input id="first_payment_date" type="date" value={form.first_payment_date}
              onChange={(e) => set('first_payment_date', e.target.value)} />
          </label>
          <label htmlFor="payment_frequency">Payment frequency
            <select id="payment_frequency" value={form.payment_frequency}
              onChange={(e) => set('payment_frequency', e.target.value as PaymentFrequency)}>
              <option value="weekly">Weekly</option>
              <option value="biweekly">Bi-weekly</option>
              <option value="monthly">Monthly</option>
              <option value="semi_monthly">Semi-monthly</option>
            </select>
          </label>
        </div>

        <fieldset className="mode-box">
          <legend>Payment / term</legend>
          <div className="mode-options" role="radiogroup" aria-label="Payment and term mode">
            {([
              ['payment_from_term', 'Calculate payment from term'],
              ['term_from_payment', 'Calculate term from payment'],
            ] as Array<[Mode, string]>).map(([v, label]) => (
              <label key={v} className="radio-label">
                <input type="radio" name="mode" value={v} checked={form.mode === v}
                  onChange={() => set('mode', v)} />
                {label}
              </label>
            ))}
          </div>
          <div className="grid">
            {form.mode === 'term_from_payment' ? (
              <label htmlFor="calc_term">Projected term (months)
                <span className="readonly-field">
                  <input id="calc_term" type="text" readOnly
                    value={s ? String(s.projected_term_months) : '—'} />
                  <span className="badge badge-calc">Calculated</span>
                </span>
              </label>
            ) : (
              <label htmlFor="projected_term_months">Projected term (months)
                <span className="readonly-field">
                  <input id="projected_term_months" type="number" min="1" step="1"
                    value={form.projected_term_months}
                    onChange={(e) => set('projected_term_months', e.target.value)} />
                  <span className="badge badge-user">User-entered</span>
                </span>
              </label>
            )}

            {semi ? (
              <>
                <label htmlFor="semi_first_day">First payment day (1–31)
                  <input id="semi_first_day" type="number" min="1" max="31" step="1"
                    value={form.semi_first_day}
                    onChange={(e) => set('semi_first_day', e.target.value)} />
                </label>
                <label htmlFor="semi_second_day">Second payment day (1–31)
                  <input id="semi_second_day" type="number" min="1" max="31" step="1"
                    value={form.semi_second_day}
                    onChange={(e) => set('semi_second_day', e.target.value)} />
                </label>
                {form.mode === 'payment_from_term' ? (
                  <label htmlFor="calc_semi">Semi-monthly payments ($)
                    <span className="readonly-field">
                      <input id="calc_semi" type="text" readOnly value={calcPayment} />
                      <span className="badge badge-calc">Calculated</span>
                    </span>
                  </label>
                ) : (
                  <>
                    <label htmlFor="semi_first_amount">First payment amount ($)
                      <span className="readonly-field">
                        <input id="semi_first_amount" type="number" min="0" step="any"
                          value={form.semi_first_amount}
                          onChange={(e) => set('semi_first_amount', e.target.value)} />
                        <span className="badge badge-user">User-entered</span>
                      </span>
                    </label>
                    <label htmlFor="semi_second_amount">Second payment amount ($)
                      <span className="readonly-field">
                        <input id="semi_second_amount" type="number" min="0" step="any"
                          value={form.semi_second_amount}
                          onChange={(e) => set('semi_second_amount', e.target.value)} />
                        <span className="badge badge-user">User-entered</span>
                      </span>
                    </label>
                  </>
                )}
              </>
            ) : form.mode === 'payment_from_term' ? (
              <label htmlFor="calc_payment">Payment amount ($)
                <span className="readonly-field">
                  <input id="calc_payment" type="text" readOnly value={calcPayment} />
                  <span className="badge badge-calc">Calculated</span>
                </span>
              </label>
            ) : (
              <label htmlFor="payment_amount">Payment amount ($)
                <span className="readonly-field">
                  <input id="payment_amount" type="number" min="0" step="any"
                    value={form.payment_amount}
                    onChange={(e) => set('payment_amount', e.target.value)} />
                  <span className="badge badge-user">User-entered</span>
                </span>
              </label>
            )}
          </div>
        </fieldset>
      </section>

      <section className="panel" aria-labelledby="events-heading">
        <h2 id="events-heading">Optional Loan Events</h2>

        <h3>Missed-payment months</h3>
        {form.missed_months.map((m, i) => (
          <div className="list-row" key={i}>
            <label>Month
              <select aria-label={`Missed month ${i + 1}`} value={m.month}
                onChange={(e) => set('missed_months', form.missed_months.map(
                  (x, j) => (j === i ? { ...x, month: e.target.value } : x)))}>
                {MONTHS.map((name, mi) => (
                  <option key={name} value={mi + 1}>{name}</option>
                ))}
              </select>
            </label>
            <label>Year
              <input aria-label={`Missed year ${i + 1}`} type="number" step="1" value={m.year}
                onChange={(e) => set('missed_months', form.missed_months.map(
                  (x, j) => (j === i ? { ...x, year: e.target.value } : x)))} />
            </label>
            <button type="button" className="btn btn-ghost"
              onClick={() => set('missed_months', form.missed_months.filter((_, j) => j !== i))}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" className="btn btn-secondary"
          onClick={() => set('missed_months', [...form.missed_months, { month: '1', year: '2026' }])}>
          + Add missed month
        </button>

        <h3>One-time payments</h3>
        {form.one_time_payments.map((p, i) => (
          <div className="list-row" key={i}>
            <label>Date
              <input aria-label={`One-time payment date ${i + 1}`} type="date" value={p.date}
                onChange={(e) => set('one_time_payments', form.one_time_payments.map(
                  (x, j) => (j === i ? { ...x, date: e.target.value } : x)))} />
            </label>
            <label>Amount ($)
              <input aria-label={`One-time payment amount ${i + 1}`} type="number" min="0"
                step="any" value={p.amount}
                onChange={(e) => set('one_time_payments', form.one_time_payments.map(
                  (x, j) => (j === i ? { ...x, amount: e.target.value } : x)))} />
            </label>
            <button type="button" className="btn btn-ghost"
              onClick={() => set('one_time_payments', form.one_time_payments.filter((_, j) => j !== i))}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" className="btn btn-secondary"
          onClick={() => set('one_time_payments',
            [...form.one_time_payments, { date: '2026-06-01', amount: '1000' }])}>
          + Add one-time payment
        </button>

        <h3>Forbearance periods</h3>
        {form.forbearance_periods.map((p, i) => {
          const update = (patch: Partial<ForbearanceForm>) =>
            set('forbearance_periods', form.forbearance_periods.map(
              (x, j) => (j === i ? { ...x, ...patch } : x)));
          return (
            <div className="list-row" key={i}>
              <label>Start date
                <input aria-label={`Forbearance start ${i + 1}`} type="date" value={p.start_date}
                  onChange={(e) => update({ start_date: e.target.value })} />
              </label>
              <label>End date
                <input aria-label={`Forbearance end ${i + 1}`} type="date" value={p.end_date}
                  onChange={(e) => update({ end_date: e.target.value })} />
              </label>
              <label>Capitalize at end?
                <select aria-label={`Capitalize at end ${i + 1}`}
                  value={p.capitalize_at_end ? 'yes' : 'no'}
                  onChange={(e) => update({ capitalize_at_end: e.target.value === 'yes' })}>
                  <option value="no">No</option>
                  <option value="yes">Yes</option>
                </select>
              </label>
              {p.capitalize_at_end && (
                <label>Capitalization scope
                  <select aria-label={`Capitalization scope ${i + 1}`}
                    value={p.capitalization_scope}
                    onChange={(e) => update({
                      capitalization_scope: e.target.value as CapitalizationScope,
                    })}>
                    <option value="all">All unpaid interest</option>
                    <option value="during">Only interest accrued during forbearance</option>
                  </select>
                </label>
              )}
              <button type="button" className="btn btn-ghost"
                onClick={() => set('forbearance_periods',
                  form.forbearance_periods.filter((_, j) => j !== i))}>
                Remove
              </button>
            </div>
          );
        })}
        <button type="button" className="btn btn-secondary"
          onClick={() => set('forbearance_periods', [...form.forbearance_periods, {
            start_date: '2026-03-01', end_date: '2026-05-31',
            capitalize_at_end: false, capitalization_scope: 'all',
          }])}>
          + Add forbearance period
        </button>
      </section>

      <div className="actions">
        <button type="button" className="btn btn-primary" onClick={onRun} disabled={loading}>
          {loading ? 'Running…' : 'Run Simulation'}
        </button>
        <button type="button" className="btn btn-secondary" onClick={onValidate}>
          Validate
        </button>
        <button type="button" className="btn btn-ghost" onClick={onReset}>Reset</button>
        <span className="actions-spacer" />
        <span className="muted">Export:</span>
        {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
          <button key={fmt} type="button" className="btn btn-secondary"
            disabled={exporting !== null} onClick={() => void onExport(fmt)}>
            {exporting === fmt ? 'Exporting…' : fmt === 'xlsx' ? 'Excel' : fmt.toUpperCase()}
          </button>
        ))}
      </div>

      {showClientErrors && clientErrors.length > 0 && (
        <div className="banner banner-error" role="alert">
          <strong>Please fix:</strong>
          <ul>{clientErrors.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </div>
      )}
      {error && (
        <div className="banner banner-error" role="alert">{error}</div>
      )}
      {validation && (
        <div className={`banner ${validation.valid ? 'banner-ok' : 'banner-error'}`} role="status">
          {validation.valid ? 'Configuration is valid.' : 'Configuration is not valid.'}
          {validation.errors.length > 0 && (
            <ul>{validation.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
          )}
          {validation.warnings.length > 0 && (
            <ul>{validation.warnings.map((w, i) => <li key={i}>Warning: {w}</li>)}</ul>
          )}
        </div>
      )}
      {loading && <p className="muted" role="status">Running simulation…</p>}
      {stale && result && !loading && (
        <div className="banner banner-warning" role="status">
          Inputs have changed — the results below may be stale
          {clientErrors.length > 0 ? ' (fix the errors above to recalculate)' : ''}.
        </div>
      )}

      <section className="panel" aria-labelledby="results-heading">
        <h2 id="results-heading">Simulation Results</h2>
        {result ? <Dashboard result={result} />
          : <p className="muted">{loading ? 'Loading…' : 'No results yet — run a simulation.'}</p>}
      </section>

      {result && (
        <>
          <section className="panel" aria-labelledby="charts-heading">
            <h2 id="charts-heading">Charts</h2>
            <Charts charts={result.charts} />
          </section>
          <section className="panel" aria-labelledby="ledger-heading">
            <h2 id="ledger-heading">Transaction Ledger</h2>
            <Ledger ledger={result.ledger} />
          </section>
        </>
      )}
    </div>
  );
}
