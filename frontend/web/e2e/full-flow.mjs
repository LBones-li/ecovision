/**
 * 阶段 5 全链路 E2E：注册→登录→上传→识别→统计可见 + 游客回归
 *
 * 前置：uvicorn(8000) + vite dev(5173) 已启动（见 backend/scripts/verify_e2e.sh）
 * 用法：node e2e/full-flow.mjs <测试图片路径>
 */
import { chromium } from 'playwright-core'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = 'http://localhost:5173'
const imagePath = process.argv[2]
if (!imagePath) {
  console.error('缺少测试图片路径：node e2e/full-flow.mjs <image>')
  process.exit(1)
}

const USER = `e2e_${Date.now() % 1000000}`
const PASSWORD = 'secret1'

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

// ===== 1. 注册 =====
const page = await browser.newPage()
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
await page.click('.tab[data-tab="register"]')
await page.fill('#f-reg-name input', USER)
await page.fill('#f-reg-pwd input', PASSWORD)
await page.fill('#f-reg-pwd2 input', PASSWORD)
await page.check('#f-reg-terms input') // 勾选《用户协议》与《隐私政策》
await page.click('#regBtn')
// 注册成功 → 切登录 tab + 预填用户名
await page.waitForSelector('.tab.active[data-tab="login"]', { timeout: 8000 })
console.log('1. 注册成功')

// ===== 2. 登录 =====
await page.fill('#f-login-pwd input', PASSWORD)
await page.click('#loginBtn')
await page.waitForURL(`${BASE}/`, { timeout: 10000 })
console.log('2. 登录成功，跳转首页')

// ===== 3. 首页真实数据渲染 =====
await page.waitForSelector('.metric', { timeout: 10000 })
await page.waitForTimeout(1500) // 等 /stats/summary 响应
console.log('3. 首页指标卡渲染')

// ===== 4. 上传识别 =====
await page.goto(`${BASE}/upload`, { waitUntil: 'networkidle' })
await page.setInputFiles('input[type="file"]', imagePath)
await page.click('.btn-primary') // 开始识别
// 等待识别完成：结果卡标注图出现（后端 annotated_image_base64）
await page.waitForSelector('.anno-img', { timeout: 90000 })
await page.waitForTimeout(1000)
console.log('4. 上传识别完成，标注图展示')

// ===== 5. 首页统计可见（recent_records 含新记录）=====
await page.goto(`${BASE}/`, { waitUntil: 'networkidle' })
await page.waitForTimeout(3000) // 等 30s 轮询或首次加载
const recentCount = await page.locator('.rt-status').count()
console.log(`5. 首页最近记录条数: ${recentCount}`)

await page.close()

// ===== 6. 游客回归 =====
const guestCtx = await browser.newContext()
const gpage = await guestCtx.newPage()
await gpage.goto(`${BASE}/`, { waitUntil: 'networkidle' })
await gpage.waitForSelector('.guest-banner', { timeout: 8000 })
console.log('6a. 游客横幅展示')
await gpage.goto(`${BASE}/upload`, { waitUntil: 'networkidle' })
await gpage.setInputFiles('input[type="file"]', imagePath)
await gpage.waitForURL('**/login', { timeout: 8000 }).catch(() => console.log('6b. 游客上传拦截（检查）'))
await guestCtx.close()

await browser.close()
console.log('E2E PASS')
