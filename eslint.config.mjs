import { defineConfig, globalIgnores } from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypescript from 'eslint-config-next/typescript';
export default defineConfig([
  ...nextVitals, ...nextTypescript,
  { settings: { next: { rootDir: 'apps/admin/' } } },
  { rules: {
    // Hydrate browser preferences and debounce values after mounting; no render loops.
    'react-hooks/set-state-in-effect': 'off',
    // TanStack Table exposes a mutable adapter by design; React compiler is not enabled.
    'react-hooks/incompatible-library': 'off',
    '@typescript-eslint/no-empty-object-type': 'error',
    // Allow _ prefix for intentionally unused parameters.
    '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
  } },
  globalIgnores(['**/.next/**','**/node_modules/**','packages/api-client/src/schema.d.ts','**/next-env.d.ts','.tools/**','test-results/**','playwright-report/**','apps/backend/**']),
]);
