/**
 * 阶段十材质链路 E2E：登录 seed 用户 → 识别历史详情断言材质徽标(DOM) + API 读回断言
 *
 * 前置：uvicorn(8000) + vite dev(5173) 已启动，seed_material_record.py 已注入记录
 * 用法：node e2e/material-detail.mjs <record_id>
 */
import { chromium } from 'playwright-core'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = 'http://localhost:5173'
const recordId = process.argv[2]
if (!recordId) {
  console.error('缺少 record_id：node e2e/material-detail.mjs <record_id>')
  process.exit(1)
}

const USER = 'mat_e2e_user'
const PASSWORD = 'mat_e2e_pass'
const EXPECT_MATERIAL = 'plastic'

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

// ===== 1. 登录 seed 用户 =====
const page = await browser.newPage()
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
await page.fill('#f-login-account input', USER)
await page.fill('#f-login-pwd input', PASSWORD)
await page.click('#loginBtn')
await page.waitForURL(`${BASE}/`, { timeout: 10000 })
console.log('1. 登录成功')

// ===== 2. 打开识别历史 → 点击首行 → 详情抽屉 =====
await page.goto(`${BASE}/records`, { waitUntil: 'networkidle' })
await page.waitForSelector('.ant-table-tbody tr', { timeout: 15000 })
await page.click('.ant-table-tbody tr:first-child')
await page.waitForSelector('.det-item', { timeout: 10000 })
console.log('2. 识别历史详情抽屉打开')

// ===== 3. DOM 断言：材质徽标 .det-mat（i18n zh → 塑料） =====
const matText = (await page.locator('.det-item .det-mat').first().textContent())?.trim()
console.log(`3. 材质徽标 DOM 文本: "${matText}"`)
if (!matText || matText !== '塑料') {
  throw new Error(`材质徽标断言失败：期望"塑料"，实际"${matText}"`)
}

// ===== 4. API 读回断言：/records/{id} 返回 material + material_confidence =====
const res = await page.request.get(`${BASE}/api/v1/records/${recordId}`)
if (!res.ok()) {
  throw new Error(`API /records/${recordId} 返回 ${res.status()}`)
}
const body = await res.json()
const det = body?.data?.detections?.[0]
console.log(
  `4. API 读回: material=${det?.material} material_confidence=${det?.material_confidence}`,
)
if (det?.material !== EXPECT_MATERIAL) {
  throw new Error(`API material 断言失败：期望 ${EXPECT_MATERIAL}，实际 ${det?.material}`)
}
if (det?.material_confidence !== 0.92) {
  throw new Error(`API material_confidence 断言失败：期望 0.92，实际 ${det?.material_confidence}`)
}

await browser.close()
console.log('MATERIAL E2E PASS')
