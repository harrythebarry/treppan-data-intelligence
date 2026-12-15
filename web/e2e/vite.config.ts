import { defineConfig, mergeConfig, type UserConfigFnObject } from 'vite';
import app from '../vite.config';

/* The app's own configuration with a dependency cache of its own, so that a test run never disturbs another dev server
   on the same working tree. */
export default defineConfig((env) => mergeConfig((app as UserConfigFnObject)(env), { cacheDir: 'node_modules/.vite-e2e' }));
