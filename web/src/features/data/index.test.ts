import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { createDataRepositories } from './index';
import { DATA_BASE, ENGINE_BASE } from './http';

describe('choosing the repositories', () => {
  it('uses the HTTP repositories unless the mocks were switched on', () => {
    expect(createDataRepositories({ mocks: false }).kind).toBe('http');
    expect(createDataRepositories({ mocks: true }).kind).toBe('mock');
  });
});

describe('the API bases', () => {
  it('serves the product API under /brain/data/v1 and the engine API under /brain/data/engine/v1', () => {
    expect(DATA_BASE).toBe('/brain/data/v1');
    expect(ENGINE_BASE).toBe('/brain/data/engine/v1');
  });

  it('has no route left on the old Brain base: every literal path in the HTTP repositories is under /brain/data', () => {
    const dir = new URL('./http/', import.meta.url);
    for (const file of readdirSync(dir).filter((f) => f.endsWith('.ts') && !f.endsWith('.test.ts'))) {
      const text = readFileSync(new URL(file, dir), 'utf8')
        .split('\n')
        .filter((l) => !/^\s*(\*|\/\/|\/\*)/.test(l))
        .join('\n');
      expect(text, file).not.toMatch(/BRAIN_BASE|\/brain\/v1/);
      for (const m of text.matchAll(/`(\/[^`$]*)/g)) expect(m[1].startsWith('/brain/data/'), `${file}: ${m[1]}`).toBe(true);
    }
  });
});
