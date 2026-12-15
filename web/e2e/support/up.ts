import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, openSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { forgetLoads, lane, output, port, python, root, script, web } from './lane';

const waits = async (url: string, name: string, ok: (status: number) => boolean = (s) => s < 500) => {
  for (let i = 0; i < 120; i += 1) {
    const status = await fetch(url).then((r) => r.status, () => 0);
    if (status && ok(status)) return;
    await new Promise((done) => setTimeout(done, 500));
  }
  throw new Error(`${name} did not answer at ${url}. Its log is in ${output}.`);
};

/** The stack from nothing: a new copy of the sample database, then the engine, its worker, devbrain and the app. */
export default async function up(): Promise<void> {
  mkdirSync(output, { recursive: true });
  if (process.env.E2E_BASE_URL) return waits(`${process.env.E2E_BASE_URL}/data/`, 'The running stack');
  if (await fetch(web).then(() => true, () => false)) throw new Error(`Something already answers at ${web}. Stop it, or set E2E_BASE_URL=${web} to use it.`);
  const env = { ...process.env, PATH: `/opt/homebrew/bin:${process.env.PATH}` };
  execFileSync(python, [script, 'create', lane], { cwd: root, env, stdio: ['ignore', openSync(path.join(output, 'create.log'), 'w'), openSync(path.join(output, 'create-errors.log'), 'w')] });
  forgetLoads();
  /* devbrain keeps its tasks and notifications beside its keys, for the lane's last database. */
  rmSync(path.join(root, 'brain-side/devbrain/.local', lane, 'devbrain.sqlite'), { force: true });
  const started: number[] = [];
  const run = (name: string, command: string, args: string[], cwd: string, more: Record<string, string> = {}) => {
    const log = openSync(path.join(output, `${name}.log`), 'w');
    const child = spawn(command, args, { cwd, env: { ...env, ...more }, detached: true, stdio: ['ignore', log, log] });
    child.unref();
    started.push(child.pid as number);
    writeFileSync(path.join(output, 'pids.json'), JSON.stringify(started));
  };
  for (const part of ['devbrain', 'engine', 'worker']) run(part, python, [script, part, lane], root);
  run('web', 'npx', ['vite', '--config', 'e2e/vite.config.ts', '--port', String(port('web')), '--strictPort'], path.join(root, 'web'), {
    VITE_PROXY_TARGET: `http://127.0.0.1:${port('devbrain')}`,
  });
  await waits(`http://127.0.0.1:${port('engine')}/api/v1/health/live`, 'The engine');
  await waits(`http://127.0.0.1:${port('devbrain')}/health`, 'devbrain');
  await waits(`${web}/data/`, 'The app', (s) => s === 200);
}
