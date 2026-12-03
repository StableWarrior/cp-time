import type { components } from '@cp-time/api-client';
export type MonthlyReport = components['schemas']['MonthlyReport'];
export type ReportGroup = MonthlyReport['groups'][number];
export type ReportRow = ReportGroup['rows'][number];
export type ReportCell = NonNullable<ReportGroup['cells'][number]>;
export type CellSelection = {
  triggerId: string;
  group: ReportGroup;
  row: ReportRow | null;
  day: MonthlyReport['days'][number];
  cell: ReportCell;
  entries: MonthlyReport['entries'];
  generatedAt: string;
  source: MonthlyReport['source'];
};
