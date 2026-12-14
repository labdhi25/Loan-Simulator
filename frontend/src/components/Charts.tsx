import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart,
  Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { SimulationCharts } from '../types';
import { downsample, fmtDate, fmtDateShort, money, moneyShort } from '../format';

const COLORS = {
  total: '#0f3b5c', principal: '#0e7c86', interest: '#e8a33d',
  fees: '#c0504d', oneTime: '#7a5ea8', scheduled: '#0e7c86',
};

function ChartBox({ title, children, caption }: {
  title: string; children: React.ReactNode; caption?: string;
}) {
  return (
    <figure className="chart-box">
      <figcaption>{title}</figcaption>
      <div className="chart-body">{children}</div>
      {caption && <p className="muted chart-caption">{caption}</p>}
    </figure>
  );
}

const moneyTip = (value: unknown) => money(typeof value === 'number' ? value : Number(value));
const dateTip = (label: unknown) => fmtDate(String(label));

export default function Charts({ charts }: { charts: SimulationCharts }) {
  const balance = downsample(charts.balance_over_time);
  const payments = downsample(charts.payment_history, 400);
  const accrued = downsample(charts.interest_accrued_vs_paid);
  const split = [
    { name: 'Principal', value: charts.split.principal, color: COLORS.principal },
    { name: 'Interest', value: charts.split.interest, color: COLORS.interest },
    { name: 'Fees', value: charts.split.fees, color: COLORS.fees },
  ].filter((d) => d.value > 0);
  const pva = charts.projected_vs_actual;
  const termData = [
    { name: 'Projected', months: pva.projected_term_months },
    ...(pva.actual_term_months !== null
      ? [{ name: 'Actual', months: pva.actual_term_months }] : []),
  ];

  const axis = {
    tick: { fontSize: 11 },
    tickFormatter: (v: string) => fmtDateShort(v),
    minTickGap: 40,
  } as const;

  return (
    <div className="charts-grid">
      <ChartBox title="Outstanding balance over time">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={balance}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" {...axis} />
            <YAxis tickFormatter={moneyShort} tick={{ fontSize: 11 }} width={72} />
            <Tooltip formatter={moneyTip} labelFormatter={dateTip} />
            <Legend />
            <Line type="monotone" dataKey="total" name="Total balance"
              stroke={COLORS.total} strokeWidth={2} dot={false} />
            <Line type="monotone" dataKey="principal" name="Principal"
              stroke={COLORS.principal} strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </ChartBox>

      <ChartBox title="Principal vs interest vs fees paid">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={split} dataKey="value" nameKey="name" outerRadius="75%"
              label={(p: { name?: string }) => p.name ?? ''}>
              {split.map((d) => <Cell key={d.name} fill={d.color} />)}
            </Pie>
            <Tooltip formatter={moneyTip} />
            <Legend />
          </PieChart>
        </ResponsiveContainer>
      </ChartBox>

      <ChartBox title="Payment history">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={payments}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" {...axis} />
            <YAxis tickFormatter={moneyShort} tick={{ fontSize: 11 }} width={72} />
            <Tooltip formatter={moneyTip} labelFormatter={dateTip} />
            <Bar dataKey="amount" name="Payment">
              {payments.map((p, i) => (
                <Cell key={i}
                  fill={p.type === 'one_time' ? COLORS.oneTime : COLORS.scheduled} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <p className="muted chart-caption">
          <span className="swatch" style={{ background: COLORS.scheduled }} /> Scheduled
          {'  '}
          <span className="swatch" style={{ background: COLORS.oneTime }} /> One-time
        </p>
      </ChartBox>

      <ChartBox title="Balance composition">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={balance}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" {...axis} />
            <YAxis tickFormatter={moneyShort} tick={{ fontSize: 11 }} width={72} />
            <Tooltip formatter={moneyTip} labelFormatter={dateTip} />
            <Legend />
            <Area type="monotone" dataKey="principal" name="Principal" stackId="1"
              stroke={COLORS.principal} fill={COLORS.principal} fillOpacity={0.75} />
            <Area type="monotone" dataKey="unpaid_interest" name="Unpaid interest" stackId="1"
              stroke={COLORS.interest} fill={COLORS.interest} fillOpacity={0.75} />
            <Area type="monotone" dataKey="unpaid_fees" name="Unpaid fees" stackId="1"
              stroke={COLORS.fees} fill={COLORS.fees} fillOpacity={0.75} />
          </AreaChart>
        </ResponsiveContainer>
      </ChartBox>

      <ChartBox title="Interest accrued vs paid (cumulative)">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={accrued}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" {...axis} />
            <YAxis tickFormatter={moneyShort} tick={{ fontSize: 11 }} width={72} />
            <Tooltip formatter={moneyTip} labelFormatter={dateTip} />
            <Legend />
            <Line type="monotone" dataKey="accrued_cumulative" name="Accrued (cumulative)"
              stroke={COLORS.interest} strokeWidth={2} dot={false} />
            <Line type="monotone" dataKey="paid_cumulative" name="Paid (cumulative)"
              stroke={COLORS.principal} strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </ChartBox>

      <ChartBox
        title="Projected vs actual term"
        caption={`Projected payoff: ${fmtDate(pva.projected_payoff_date)}` +
          (pva.actual_payoff_date ? ` · Actual payoff: ${fmtDate(pva.actual_payoff_date)}` : ' · Not paid off yet')}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={termData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="name" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} width={48}
              label={{ value: 'months', angle: -90, position: 'insideLeft', fontSize: 11 }} />
            <Tooltip formatter={(v: unknown) => [`${v} months`, 'Term']} />
            <Bar dataKey="months" name="Term (months)">
              {termData.map((d) => (
                <Cell key={d.name}
                  fill={d.name === 'Actual' ? COLORS.principal : COLORS.total} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartBox>
    </div>
  );
}
