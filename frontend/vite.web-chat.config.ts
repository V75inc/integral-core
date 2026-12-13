import { publicImages } from './plugins/publicChatImages';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Opt-in deployable asset only. The standard build does not include the
// visitor page, and this configuration does not register any app route.
export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src/vendor/jvmessenger', import.meta.url)) } },
  base: '/web-chat-assets/',
  plugins: [react()],
  define: { __PUBLIC_CHAT_IMAGES__: JSON.stringify(publicImages(process.env.WEB_CHAT_PUBLIC_IMAGES_DIR)) },
  publicDir: false,
  build: {
    outDir: 'dist-web-chat',
    rolldownOptions: { input: 'public-web-chat.html' },
  },
});
