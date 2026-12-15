import type { FiguresRepository } from '../figures.repository';
import type { Dimensions, ExportFile, Figure, FigureEvidence, Filters, Kpi, Widget, WidgetData } from '../types';
import { DATA_BASE, seg, type DataHttp } from './request';

const filterQuery = (f: Filters = {}) => ({ period: f.period, company: f.company, project: f.project, cross: f.cross, compare: f.compare });

/** Figures, widgets and figure evidence on the data engine (architecture 5.2, "Shared"). */
export function createHttpFiguresRepository(http: DataHttp): FiguresRepository {
  return {
    kpis: () => http.all<Kpi>(`${DATA_BASE}/kpis`),
    kpi: (id) => http.call<Kpi>('GET', `${DATA_BASE}/kpis/${seg(id)}`),
    figure: (kpi, slice) => http.call<Figure>('GET', `${DATA_BASE}/figures`, { query: { kpi, slice } }),
    widgets: () => http.all<Widget>(`${DATA_BASE}/widgets`),
    widget: (id) => http.call<Widget>('GET', `${DATA_BASE}/widgets/${seg(id)}`),
    widgetData: (id, filters) => http.call<WidgetData>('GET', `${DATA_BASE}/widgets/${seg(id)}/data`, { query: filterQuery(filters) }),
    dimensions: () => http.call<Dimensions>('GET', `${DATA_BASE}/dimensions`),
    figureEvidence: (kpi, slice) => http.call<FigureEvidence>('GET', `${DATA_BASE}/evidence/figure`, { query: { kpi, slice } }),
    exportWidget: (id, filters) => http.call<ExportFile>('POST', `${DATA_BASE}/widgets/${seg(id)}:export`, { body: filterQuery(filters) }),
  };
}
