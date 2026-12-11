import path from 'node:path';
import { fileURLToPath } from 'node:url';
import HtmlWebpackPlugin from 'html-webpack-plugin';
import { tanstackRouter } from '@tanstack/router-plugin/webpack';
import type { Configuration } from 'webpack';
// Pull in webpack-dev-server's `declare module "webpack"` augmentation
// (adds `devServer` to `Configuration`). Type-only import — no runtime cost.
import 'webpack-dev-server';

const __dirname = fileURLToPath(new URL('.', import.meta.url));

export default (
    env: Record<string, string | boolean | undefined>,
    argv?: { env?: Record<string, string | boolean | undefined> },
): Configuration => {
    const serveEnv = argv?.env ?? env ?? {};
    const isDev = serveEnv.WEBPACK_SERVE === true;

    return {
        target: 'web',
        mode: isDev ? 'development' : 'production',
        entry: path.resolve(__dirname, './src/index.tsx'),
        output: {
            path: path.resolve(__dirname, './dist'),
            filename: '[name].bundle.js',
            clean: true,
            publicPath: '',
        },
        resolve: {
            extensions: ['.ts', '.tsx', '.js', '.jsx'],
            alias: {
                '@': path.resolve(__dirname, 'src'),
            },
        },
        module: {
            rules: [
                {
                    test: /\.tsx?$/,
                    exclude: /(node_modules)/,
                    use: { loader: 'swc-loader' },
                },
                {
                    test: /\.css$/,
                    use: ['style-loader', 'css-loader', '@tailwindcss/webpack'],
                },
            ],
        },
        plugins: [
            new HtmlWebpackPlugin({
                template: path.resolve(__dirname, './public/index.html'),
                filename: 'index.html',
            }),
            tanstackRouter({
                target: 'react',
                autoCodeSplitting: true,
                codeSplittingOptions: { addHmr: isDev },
            }),
        ],
        devServer: {
            host: '127.0.0.1',
            open: false,
            hot: true,
            historyApiFallback: {
                rewrites: [{ from: /./, to: '/index.html' }],
            },
            static: ['public'],
        },
    };
};
