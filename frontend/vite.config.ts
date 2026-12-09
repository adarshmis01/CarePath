import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  return {
    server: {
      proxy: {
        '/api': {
          target: env.CAREPATH_API_TARGET || 'http://127.0.0.1:8003',
          changeOrigin: true,
        },
      },
    },
  };
});
