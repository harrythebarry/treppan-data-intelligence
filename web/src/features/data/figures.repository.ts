import type { Dimensions, ExportFile, Figure, FigureEvidence, Filters, Id, Kpi, Widget, WidgetData } from './types';

/**
 * Figures: the KPI catalogue, the widget library, what a widget draws, and the evidence behind a figure.
 * Routes: `GET /kpis`, `GET /widgets`, `GET /widgets/{id}/data`, `GET /evidence/figure?kpi=&slice=&load=`.
 *
 * A figure outside the caller's access throws `out_of_scope`; when the data engine is down, `data_unavailable`
 * (a widget shows it on itself only).
 */
export interface FiguresRepository {
  kpis(): Promise<Kpi[]>;
  kpi(id: Id): Promise<Kpi>;
  figure(kpi: Id, slice?: string): Promise<Figure>;
  widgets(): Promise<Widget[]>;
  widget(id: Id): Promise<Widget>;
  widgetData(id: Id, filters?: Filters): Promise<WidgetData>;
  dimensions(): Promise<Dimensions>;
  figureEvidence(kpi: Id, slice?: string): Promise<FigureEvidence>;
  /** Needs View and export on the domain (`out_of_scope` otherwise). */
  exportWidget(id: Id, filters?: Filters): Promise<ExportFile>;
}
