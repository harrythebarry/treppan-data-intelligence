import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import type { FullResult, Reporter, TestCase, TestResult } from '@playwright/test/reporter';
import { output } from './lane';

type Row = { id: string; point: string; result: 'pass' | 'fail' | 'needs real data' | 'not run'; seen: string };

/** Writes the acceptance table: each point of the execution plan, its result, and what was seen. */
export default class AcceptanceReport implements Reporter {
  private rows: Row[] = [];

  onTestEnd(test: TestCase, result: TestResult): void {
    const note = (type: string) => result.annotations.filter((a) => a.type === type).map((a) => a.description ?? '');
    const id = note('point')[0];
    if (!id) return;
    const outcome = result.status === 'passed' ? (note('needs')[0] ? 'needs real data' : 'pass') : result.status === 'skipped' ? 'not run' : 'fail';
    const failed = result.error?.message?.replace(/\u001b\[[0-9;]*m/g, '').split('\n').slice(0, 3).join(' ') ?? '';
    this.rows.push({ id, point: test.title, result: outcome, seen: [...note('needs'), ...note('saw'), ...(outcome === 'fail' ? [failed] : []), ...(outcome === 'not run' ? note('skip') : [])].join('. ').replace(/:\. /g, ': ') });
  }

  onEnd(result: FullResult): void {
    if (!this.rows.length) return;
    mkdirSync(output, { recursive: true });
    const cell = (s: string) => s.replace(/\|/g, '/').replace(/\s+/g, ' ');
    const table = this.rows.map((r) => `| ${r.id} | ${cell(r.point)} | ${r.result} | ${cell(r.seen)} |`);
    writeFileSync(path.join(output, 'acceptance.md'), ['| Point | What was checked | Result | What was seen |', '|---|---|---|---|', ...table, ''].join('\n'));
    writeFileSync(path.join(output, 'acceptance.json'), JSON.stringify({ finished: new Date().toISOString(), status: result.status, rows: this.rows }, null, 2));
    console.log(`\nAcceptance: ${this.rows.filter((r) => r.result === 'pass').length} pass, ${this.rows.filter((r) => r.result === 'needs real data').length} need real data, ${this.rows.filter((r) => r.result === 'fail').length} fail, ${this.rows.filter((r) => r.result === 'not run').length} not run. ${path.join(output, 'acceptance.md')}`);
  }
}
