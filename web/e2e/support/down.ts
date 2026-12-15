import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, rmSync } from 'node:fs';
import path from 'node:path';
import { lane, output, python, root, script } from './lane';

/** Stops what `up` started, and nothing else, then drops its copy of the database. */
export default async function down(): Promise<void> {
  const pids = path.join(output, 'pids.json');
  if (process.env.E2E_BASE_URL || process.env.E2E_KEEP || !existsSync(pids)) return;
  for (const pid of JSON.parse(readFileSync(pids, 'utf8')) as number[]) {
    try {
      process.kill(-pid, 'SIGTERM');
    } catch {
      /* it had already ended */
    }
  }
  rmSync(pids);
  await new Promise((done) => setTimeout(done, 3_000));
  execFileSync(python, [script, 'drop', lane], { cwd: root, stdio: 'ignore' });
}
