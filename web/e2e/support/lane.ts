import { execFileSync } from 'node:child_process';
import path from 'node:path';

/* Where a lane's parts listen comes from harness/scripts/lane.py, so the ports are written in one place. */
export const root = path.resolve(import.meta.dirname, '../../..');
export const python = path.join(root, 'engine/.venv/bin/python');
export const script = path.join(root, 'harness/scripts/lane.py');
export const lane = process.env.E2E_LANE ?? 'acceptance';
export const output = path.join(root, 'web/e2e/.output');

/* "e2e" is the copy people look at. Creating a lane drops the one before it, so it is never ours to make. */
if (lane === 'e2e') throw new Error('The lane "e2e" is the one people look at. Choose another with E2E_LANE.');

const said = execFileSync(python, [script, 'ports', lane], { encoding: 'utf8' });
export const port = (part: 'engine' | 'devbrain' | 'web') => Number(new RegExp(`${part}=(\\d+)`).exec(said)?.[1]);
export const web = `http://localhost:${port('web')}`;

/** Whether the stack under test is this lane, so that its database is ours to prepare. */
export const ours = !process.env.E2E_BASE_URL || process.env.E2E_BASE_URL === web;

const database = /database=(\w+)/.exec(said)?.[1] ?? '';
const sql = (...statements: string[]) => {
  if (!ours || !/^tdi_dev_\w+$/.test(database)) throw new Error('Only the database of this run\u2019s own lane may be prepared.');
  execFileSync(python, ['-c', 'import sys, psycopg\nwith psycopg.connect(host="localhost", dbname=sys.argv[1]) as db:\n    for s in sys.argv[2:]: db.execute(s)', database, ...statements]);
};

/** A copy brings along the ended lens jobs of the database it was made from, and the worker takes those as "this load
    has been looked at": it would follow the newest load at once. Without them nobody has activated a load yet. */
export const forgetLoads = () =>
  sql("DELETE FROM ops.job_events WHERE job_id IN (SELECT id FROM ops.jobs WHERE kind='lens_run')", "DELETE FROM ops.jobs WHERE kind='lens_run'");

/** Loads come one a night and people are told with the day's first. A walk over three loads in ten minutes moves what
    has happened so far back by a day before each next one; nothing else is touched. */
export const aNightPasses = () => sql('UPDATE di.lens_loads SET day = day - 1', 'UPDATE di.lens_told SET day = day - 1');
