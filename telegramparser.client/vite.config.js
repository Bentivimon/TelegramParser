import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import plugin from '@vitejs/plugin-react';

export default defineConfig({
    plugins: [plugin()],
    resolve: {
        alias: {
            '@': fileURLToPath(new URL('./src', import.meta.url))
        }
    },
    server: {
        proxy: {
            '/api': {
                //target: 'http://localhost:8030', // бекенд management-app
                target: 'http://management-app:8000',
                changeOrigin: true,
                secure: false,
            },
            '/analytics1': {
                //target: 'http://localhost:8010',
                target: 'http://detection-app:8000',
                changeOrigin: true,
                secure: false,
                rewrite: path => path.replace(/^\/analytics1/, '')
            },
            '/analytics2': {
                //target: 'http://localhost:8020',
                target: 'http://channel-audience-app:8000',
                changeOrigin: true,
                secure: false,
                rewrite: path => path.replace(/^\/analytics2/, '')
            }
        },
        port: parseInt(process.env.VITE_DEV_SERVER_PORT || '5002'),
        https: false
    }
});