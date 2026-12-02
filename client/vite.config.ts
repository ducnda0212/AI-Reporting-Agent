import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { fileURLToPath, URL } from 'node:url';

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  // Máy yếu / đường dẫn có dấu cách: ít tiến trình song song và heap lớn hơn để worker không bị tắt giữa chừng ("Worker exited unexpectedly").
  test: { environment: 'node', pool: 'forks', poolOptions: { forks: { maxForks: 2, minForks: 1, execArgv: ['--max-old-space-size=4096'] } } },
});
