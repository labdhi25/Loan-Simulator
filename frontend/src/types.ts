export type InterestType = 'simple' | 'compound';
export type CompoundingFrequency =
  | 'daily' | 'weekly' | 'biweekly' | 'monthly' | 'quarterly' | 'annually';
export type DayCount =
  | '30/360' | 'actual/365' | 'actual/360' | 'actual/actual' | 'actual/365.25';
export type UnpaidInterestTreatment = 'keep_outstanding' | 'capitalize';
export type Waterfall = 'I-P-F' | 'I-F-P' | 'F-I-P' | 'F-P-I' | 'P-I-F' | 'P-F-I';
export type PaymentFrequency = 'weekly' | 'biweekly' | 'monthly' | 'semi_monthly';
export type CapitalizationScope = 'all' | 'during';

export interface MissedMonth { month: number; year: number }
export interface OneTimePayment { date: string; amount: number }
export interface ForbearancePeriod {
  start_date: string;
  end_date: string;
  capitalize_at_end: boolean;
  capitalization_scope: CapitalizationScope;
}

export interface LoanConfig {
  interest_type: InterestType;
  compounding_frequency: CompoundingFrequency | null;
  day_count: DayCount;
  unpaid_interest_treatment: UnpaidInterestTreatment;
  waterfall: Waterfall;
  event_order: number;
  missed_payment_fee: number;
  funded_amount: number;
  billing_day: number;
  funded_date: string;
  apr: number;
  projected_term_months: number | null;
  payment_frequency: PaymentFrequency;
  payment_amount: number | null;
  semi_first_day: number | null;
  semi_second_day: number | null;
  semi_first_amount: number | null;
  semi_second_amount: number | null;
  first_payment_date: string;
  missed_months: MissedMonth[];
  one_time_payments: OneTimePayment[];
  forbearance_periods: ForbearancePeriod[];
}

export interface SimulationSummary {
  funded_amount: number;
  apr: number;
  interest_type: string;
  compounding_frequency: string | null;
  day_count: string;
  waterfall: string;
  event_order: number;
  payment_frequency: string;
  projected_term_months: number;
  actual_term_months: number | null;
  funded_date: string;
  first_payment_date: string;
  projected_payoff_date: string;
  actual_payoff_date: string | null;
  paid_off: boolean;
  payment_amount: number | null;
  semi_first_amount: number | null;
  semi_second_amount: number | null;
  payment_amount_source: 'user' | 'calculated';
  term_source: 'user' | 'calculated';
  final_payment_amount: number | null;
  total_principal_paid: number;
  total_interest_paid: number;
  total_fees_paid: number;
  total_amount_paid: number;
  total_interest_accrued: number;
  total_interest_capitalized: number;
  total_fees_accrued: number;
  total_overpayment: number;
  remaining_principal: number;
  remaining_unpaid_interest: number;
  remaining_unpaid_fees: number;
  total_outstanding: number;
}

export interface LedgerEvent {
  event_id: number | string;
  date: string;
  sequence: number;
  event_name: string;
  payment_amount: number;
  principal_applied: number;
  interest_applied: number;
  fees_applied: number;
  interest_accrued: number;
  fee_accrued: number;
  interest_capitalized: number;
  principal_balance: number;
  unpaid_interest: number;
  unpaid_fees: number;
  total_balance: number;
  note: string | null;
}

export interface SimulationCharts {
  balance_over_time: Array<{
    date: string; principal: number; unpaid_interest: number;
    unpaid_fees: number; total: number;
  }>;
  payment_history: Array<{ date: string; amount: number; type: 'scheduled' | 'one_time' }>;
  interest_accrued_vs_paid: Array<{
    date: string; accrued_cumulative: number; paid_cumulative: number;
  }>;
  split: { principal: number; interest: number; fees: number };
  projected_vs_actual: {
    projected_term_months: number;
    actual_term_months: number | null;
    projected_payoff_date: string;
    actual_payoff_date: string | null;
  };
}

export interface SimulationResult {
  summary: SimulationSummary;
  ledger: LedgerEvent[];
  charts: SimulationCharts;
  warnings: string[];
  assumptions: string[];
}

export interface ValidateResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
}
