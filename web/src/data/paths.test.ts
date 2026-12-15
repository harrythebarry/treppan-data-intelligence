import { describe, expect, it } from 'vitest';
import { DATA_TAB, dataPaths, isDataPath, moduleOfPath, openDataApp } from './paths';

describe('Data addresses', () => {
  it('knows its own addresses and no others', () => {
    expect(isDataPath('/data')).toBe(true);
    expect(isDataPath('/data/rooms/tt')).toBe(true);
    expect(isDataPath('/database')).toBe(false);
    expect(isDataPath('/pulse')).toBe(false);
  });

  it('names the module of an address, Home for anything else', () => {
    expect(moduleOfPath('/data/boards/recv')).toBe('boards');
    expect(moduleOfPath('/data/lens/alerts')).toBe('lens');
    expect(moduleOfPath('/data/admin/roles')).toBe('admin');
    expect(moduleOfPath('/data/nowhere')).toBe('home');
  });

  it('encodes ids, never anything else', () => {
    expect(dataPaths.room('a/b')).toBe('/data/rooms/a%2Fb');
    expect(dataPaths.board('recv')).toBe('/data/boards/recv');
  });

  it('opens Data in the one named tab, and only Data addresses', () => {
    const opened: [string, string][] = [];
    const win = { open: (url: string, name: string) => (opened.push([url, name]), null) } as unknown as Window;
    openDataApp(undefined, win);
    openDataApp('/data/rooms/tt', win);
    openDataApp('https://elsewhere.example', win);
    expect(opened).toEqual([
      ['/data', DATA_TAB],
      ['/data/rooms/tt', DATA_TAB],
      ['/data', DATA_TAB],
    ]);
  });
});
