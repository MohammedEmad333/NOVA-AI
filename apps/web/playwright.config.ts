import {defineConfig} from '@playwright/test';
export default defineConfig({
 testDir:'tests',workers:1,use:{viewport:{width:390,height:844},launchOptions:{executablePath:process.env.CHROMIUM_PATH,args:process.env.CHROMIUM_PATH?['--no-zygote','--single-process','--disable-gpu']:[]}},
 webServer:{command:'mkdir -p .next/standalone/apps/web/.next/static && cp -R .next/static/. .next/standalone/apps/web/.next/static/ && PORT=3100 HOSTNAME=127.0.0.1 node .next/standalone/apps/web/server.js',url:'http://127.0.0.1:3100'}
});
