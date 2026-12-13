import { publicImages } from './plugins/publicChatImages';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Separate opt-in artifact only. This does not add a route to Integral.
export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src/vendor/jvmessenger', import.meta.url)) } },
  base: '/web-chat-embed-assets/',
  plugins: [react()],
  define: { __PUBLIC_CHAT_IMAGES__: JSON.stringify(publicImages(process.env.WEB_CHAT_PUBLIC_IMAGES_DIR)) },
  publicDir: false,
  build: {
    outDir: 'dist-web-chat-embed',
    rolldownOptions: { input: 'public-web-chat-embed.html' },
  },
});
