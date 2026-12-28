import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';

// One .env for the whole project lives in the repository root (resolved from frontend/).
const envDir = '..';

function requireEnv(env: Record<string, string>, key: string): string {
  const value = env[key];
  if (value === undefined || value === '') {
    throw new Error(`${key} is not set. Copy .env.example to .env in the project root.`);
  }
  return value;
}

export default defineConfig(({ mode }) => {
  const isTest = mode === 'test';
  const env = loadEnv(mode, envDir, '');
  const port = isTest ? undefined : Number(requireEnv(env, 'FRONTEND_PORT'));
  if (!isTest) {
    requireEnv(env, 'VITE_API_BASE_URL');
  }

  return {
    envDir,
    plugins: [react()],
    server: port === undefined ? {} : { port, strictPort: true },
    preview: port === undefined ? {} : { port, strictPort: true },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/tests/setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      restoreMocks: true,
      env: { VITE_API_BASE_URL: 'http://api.test.invalid/api' },
    },
  };
});
