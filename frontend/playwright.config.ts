import {defineConfig} from '@playwright/test'
export default defineConfig({testDir:'./e2e',workers:1, use:{baseURL:process.env.BASE_URL||'http://127.0.0.1:8089',channel:process.env.CI?undefined:'chrome',locale:'zh-CN',screenshot:'only-on-failure'}})
