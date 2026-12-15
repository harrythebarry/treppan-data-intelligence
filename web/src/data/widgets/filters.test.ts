import { describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from '../../features/data/http';

describe('a widget’s filters on the data engine', () => {
  it('sends every slicer, the comparison included, on the read and on the export', async () => {
    const calls: { path: string; body?: BodyInit | null }[] = [];
    const { figures } = createHttpDataRepositories({
      fetcher: async (path, init) => {
        calls.push({ path, body: init?.body });
        return new Response('{}', { status: 200 });
      },
    });
    const filters = { period: 'last_quarter', project: 'Treppan Tower', compare: 'last_year' as const };
    await figures.widgetData('w-a', filters);
    await figures.exportWidget('w-a', filters);
    expect(Object.fromEntries(new URL(calls[0].path, 'http://x').searchParams)).toEqual(filters);
    expect(JSON.parse(String(calls[1].body))).toEqual(filters);
  });
});
