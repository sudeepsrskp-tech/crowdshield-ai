import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { registerHooks } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import esbuild from 'esbuild'

let DOC
class DomNode {
  constructor(nodeType) {
    this.nodeType = nodeType
    this.childNodes = []
    this.parentNode = null
    this.ownerDocument = DOC
    this._listeners = {}
  }
  get firstChild() { return this.childNodes[0] || null }
  get nextSibling() {
    if (!this.parentNode) return null
    const siblings = this.parentNode.childNodes
    return siblings[siblings.indexOf(this) + 1] || null
  }
  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child)
    child.parentNode = this
    this.childNodes.push(child)
    return child
  }
  insertBefore(child, ref) {
    if (!ref) return this.appendChild(child)
    if (child.parentNode) child.parentNode.removeChild(child)
    child.parentNode = this
    const idx = this.childNodes.indexOf(ref)
    this.childNodes.splice(idx >= 0 ? idx : this.childNodes.length, 0, child)
    return child
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child)
    if (idx >= 0) this.childNodes.splice(idx, 1)
    child.parentNode = null
    return child
  }
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn) }
  removeEventListener(type, fn) { this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn) }
  dispatchEvent(ev) {
    ev.target ??= this
    ev.currentTarget = this
    for (const fn of [...(this._listeners[ev.type] || [])]) fn(ev)
    if (this.parentNode && !ev.cancelBubble && ev.bubbles !== false) this.parentNode.dispatchEvent(ev)
    return !ev.defaultPrevented
  }
}

class DomElement extends DomNode {
  constructor(tagName) {
    super(1)
    this.tagName = tagName.toUpperCase()
    this.nodeName = this.tagName
    this.attributes = {}
    this.style = {}
    this._value = ''
    this.type = ''
    this.disabled = false
    this.multiple = false
    this.selected = false
  }
  get options() { return findAll(this, (n) => n !== this && n.tagName === 'OPTION') }
  get value() { return this._value }
  set value(v) { this._value = v == null ? '' : String(v) }
  setAttribute(k, v) {
    this.attributes[k] = String(v)
    if (k === 'type') this.type = String(v)
    if (k === 'value') this.value = String(v)
    if (k === 'disabled') this.disabled = true
  }
  getAttribute(k) {
    if (k === 'type' && this.type) return this.type
    return this.attributes[k] ?? null
  }
  removeAttribute(k) {
    delete this.attributes[k]
    if (k === 'disabled') this.disabled = false
  }
  hasAttribute(k) { return k in this.attributes }
  set textContent(v) {
    this.childNodes = []
    if (v) this.appendChild(new DomText(String(v)))
  }
  get textContent() {
    return this.childNodes.map((c) => c.textContent || c.data || '').join('')
  }
  focus() { DOC.activeElement = this }
}

class DomText extends DomNode {
  constructor(data) { super(3); this.data = data }
  set nodeValue(v) { this.data = v }
  get nodeValue() { return this.data }
}

const WIN_LOCATION = { href: 'http://localhost:5173/', origin: 'http://localhost:5173', pathname: '/', search: '', hash: '' }
DOC = {
  nodeType: 9,
  ownerDocument: null,
  oninput: null,
  onchange: null,
  onsubmit: null,
  location: WIN_LOCATION,
  _listeners: {},
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn) },
  removeEventListener(type, fn) { this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn) },
  dispatchEvent(ev) {
    ev.currentTarget = this
    for (const fn of [...(this._listeners[ev.type] || [])]) fn(ev)
  },
  createElement: (tag) => new DomElement(tag),
  createElementNS: (_ns, tag) => new DomElement(tag),
  createTextNode: (text) => new DomText(text),
  createComment: () => new DomNode(8),
  activeElement: null,
  defaultView: null,
}
DOC.documentElement = new DomElement('html')
DOC.body = new DomElement('body')
DOC.documentElement.appendChild(DOC.body)
DOC.defaultView = globalThis

globalThis.window = globalThis
globalThis.location = WIN_LOCATION
globalThis.addEventListener = (type, fn) => DOC.addEventListener(type, fn)
globalThis.removeEventListener = (type, fn) => DOC.removeEventListener(type, fn)
globalThis.document = DOC
globalThis.Node = { ELEMENT_NODE: 1, TEXT_NODE: 3, COMMENT_NODE: 8, DOCUMENT_NODE: 9 }
globalThis.Element = DomElement
globalThis.HTMLIFrameElement = class {}
globalThis.HTMLElement = DomElement
globalThis.HTMLInputElement = DomElement
globalThis.navigator ??= { userAgent: 'node' }
globalThis.IS_REACT_ACT_ENVIRONMENT = true

registerHooks({
  resolve(specifier, context, nextResolve) {
    if ((specifier.startsWith('./') || specifier.startsWith('../')) && !path.extname(specifier) && context.parentURL) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL))
      for (const ext of ['.tsx', '.ts', '.jsx', '.js']) {
        const candidate = path.resolve(parentDir, specifier + ext)
        if (fs.existsSync(candidate)) {
          return { url: pathToFileURL(candidate).href, shortCircuit: true }
        }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.tsx') || url.endsWith('.ts') || url.endsWith('.jsx') || url.endsWith('/api.js')) {
      const source = fs.readFileSync(fileURLToPath(url), 'utf8')
      const loader = url.endsWith('.tsx') ? 'tsx' : url.endsWith('.ts') ? 'ts' : url.endsWith('.jsx') ? 'jsx' : 'js'
      const transformed = esbuild.transformSync(source, {
        loader,
        jsx: 'automatic',
        format: 'esm',
        define: { 'import.meta.env': '{}' },
      })
      return { format: 'module', source: transformed.code, shortCircuit: true }
    }
    return nextLoad(url, context)
  },
})

const React = await import('react')
const { createRoot } = await import('react-dom/client')
const { MemoryRouter, Routes, Route } = await import('react-router-dom')
const { default: api } = await import('../src/api.js')
const { AuthProvider } = await import('../src/context/AuthContext.jsx')
const { default: CampaignCard } = await import('../src/components/CampaignCard.jsx')
const { default: Campaigns } = await import('../src/pages/Campaigns.jsx')
const { default: CampaignDetail } = await import('../src/pages/CampaignDetail.jsx')
const { default: CreateCampaign } = await import('../src/pages/CreateCampaign.jsx')
const { AdminRoute } = await import('../src/components/RouteGuards.jsx')
const { default: AdminPanel } = await import('../src/pages/AdminPanel.jsx')
const { default: AdminInvestigations } = await import('../src/pages/AdminInvestigations.tsx')
const { default: InvestigationWorkbench } = await import('../src/components/InvestigationWorkbench.tsx')
const { default: v2Api, setV2Token, clearV2Token } = await import('../src/services/v2Api.ts')
const { hasV2Session } = await import('../src/services/v2AdminService.ts')
const { formatInr, formatCampaignAmount } = await import('../src/utils/currency.js')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function makeEvent(type) {
  return {
    type,
    bubbles: true,
    cancelable: true,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true },
    stopPropagation() { this.cancelBubble = true },
  }
}

async function flushMicrotasks() {
  for (let i = 0; i < 10; i++) await Promise.resolve()
}

test('CampaignCard displays Indian Rupee formatting and preserves legacy USD conversions', async () => {
  assert.equal(formatInr(150000, 0), '₹1,50,000')
  assert.equal(formatCampaignAmount({ currency: 'USD', current_amount: 100, current_amount_inr: 8500 }, 'current', 0), '₹8,500 ($100 USD)')

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          null,
          React.createElement('div', null,
            React.createElement(CampaignCard, {
              campaign: { id: 1, title: 'Clean Water', description: 'Water filters', current_amount: 150000, goal_amount: 500000, currency: 'INR', progress: 30, donation_count: 5, creator_name: 'alice', is_funded: false },
            }),
            React.createElement(CampaignCard, {
              campaign: { id: 2, title: 'Legacy Solar Kit', description: 'School solar', current_amount: 1000, goal_amount: 1000, currency: 'USD', current_amount_inr: 85000, goal_amount_inr: 85000, progress: 100, donation_count: 1, creator_name: 'bob', is_funded: true },
            })
          )
        )
      )
      await flushMicrotasks()
    })
    const text = container.textContent
    assert.match(text, /₹1,50,000 raised/)
    assert.match(text, /of ₹5,00,000/)
    assert.match(text, /₹85,000 \(\$1,000 USD\) raised/)
    assert.match(text, /Active/)
    assert.match(text, /5 donations/)
    assert.match(text, /Funded/)
    assert.match(text, /1 donation(?!s)/)
  } finally {
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('CreateCampaign warns and disables submit when profile is incomplete', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 9, username: 'newuser', email: 'new@example.com', is_admin: false, profile_complete: false } } }
    throw new Error(`Unexpected GET ${url}`)
  }
  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          null,
          React.createElement(AuthProvider, null, React.createElement(CreateCampaign))
        )
      )
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Complete your profile first\./)
    assert.match(container.textContent, /Fundraising Goal \(₹\)/)
    assert.match(container.textContent, /Goal between ₹100 and ₹1,00,00,000\./)
    const links = findAll(container, (n) => n.tagName === 'A')
    assert.ok(links.some((a) => a.getAttribute('href') === '/dashboard?tab=Profile'))
    const submitBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('type') === 'submit')[0]
    assert.equal(submitBtn.disabled, true)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('AdminPanel displays Reason Codes, Risk Level badges, Risk Queue, and unread Alerts tab', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/admin/stats') {
      return {
        data: {
          total_donations: 2, suspicious_count: 1, total_amount: 15100, avg_amount: 7550,
          blockchain_count: 0, pending_campaigns: 0, currently_blocked_users: 1, unread_alerts: 2, pending_risk_events: 1,
          ml: { model_loaded: true, mode: 'IsolationForest', n_estimators: 100, contamination: 0.1 },
        },
      }
    }
    if (url === '/api/admin/donations') {
      return {
        data: [
          { id: 10, donor_name: 'donor1', campaign_title: 'Medical Aid', amount: 15000, anomaly_score: -0.68, risk_level: 'High', reason_codes: ['UNUSUAL_DONATION_AMOUNT', 'REPEATED_PAYMENT_FAILURES'], review_status: 'pending_review', is_suspicious: 1, donated_at: '2026-12-21T10:00:00Z', tx_hash: '' },
          { id: 11, donor_name: 'donor2', campaign_title: 'Books', amount: 100, anomaly_score: -0.44, risk_level: 'Low', reason_codes: [], review_status: 'none', is_suspicious: 0, donated_at: '2026-12-21T11:00:00Z', tx_hash: '' },
        ],
      }
    }
    if (url === '/api/admin/risk-events') {
      return {
        data: [
          { id: 50, entity_type: 'donation', entity_id: 10, username: 'donor1', risk_level: 'High', reason_codes: ['UNUSUAL_DONATION_AMOUNT', 'VERIFIED_PAYMENT_DISPUTE'], review_status: 'pending_review', created_at: '2026-12-21T10:00:00Z' },
        ],
      }
    }
    if (url === '/api/notifications') {
      return {
        data: [
          { id: 5, title: 'Fraud Alert (High Risk): Donation review needed', message: 'Donation #10 flagged.', type: 'warning', is_read: 0, created_at: '2026-12-21T10:00:00Z' },
        ],
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(AdminPanel)))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Alerts \(2\)/)
    assert.match(container.textContent, /Risk Queue \(1\)/)
    assert.match(container.textContent, /₹15,100/)
    assert.match(container.textContent, /₹7,550\.00/)

    const donationsTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent === 'Donations')[0]
    await React.act(async () => {
      donationsTab.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /₹15,000/)
    assert.match(container.textContent, /₹100/)
    assert.match(container.textContent, /Risk Level/)
    assert.match(container.textContent, /Reason Codes/)
    assert.match(container.textContent, /Unusual Amount/)
    assert.match(container.textContent, /Payment Failures/)
    assert.match(container.textContent, /High/)
    assert.match(container.textContent, /Low/)

    const riskTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('Risk Queue'))[0]
    await React.act(async () => {
      riskTab.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Verified Dispute/)
    assert.match(container.textContent, /Pending Review/)

    const alertsTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('Alerts'))[0]
    await React.act(async () => {
      alertsTab.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Fraud Alert \(High Risk\): Donation review needed/)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('CampaignDetail renders INR preset buttons, ₹ label, and legacy USD donation preservation', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/auth/me') {
      return { data: { user: { id: 5, username: 'donor1', is_admin: false, profile_complete: true } } }
    }
    if (url === '/api/campaigns/1') {
      return {
        data: {
          campaign: {
            id: 1, title: 'Village Solar Grid', description: 'Solar power for village school.',
            creator_name: 'alice', created_at: '2026-12-20T10:00:00Z',
            status: 'approved', is_active: 1, is_funded: false, progress: 50,
            currency: 'INR', current_amount: 150000, goal_amount: 300000,
            current_amount_inr: 150000, goal_amount_inr: 300000, donation_count: 1,
          },
          donations: [
            { id: 10, donor_name: 'bob', amount: 100, currency: 'USD', amount_inr: 8500, payment_method: 'legacy', donated_at: '2026-12-20T12:00:00Z', tx_hash: '', is_suspicious: 0 },
          ],
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    if (url === '/api/payments/config') {
      return {
        data: {
          provider: 'razorpay',
          configured: true,
          key_id: 'rzp_test_demo',
          currency: 'INR',
          supported_methods: [
            { id: 'upi', label: 'UPI', description: 'UPI checkout', supports_inr: true },
            { id: 'card', label: 'Card', description: 'Razorpay hosted card form', supports_inr: true },
            { id: 'netbanking', label: 'Netbanking', description: 'Indian bank netbanking', supports_inr: true },
            { id: 'wallet', label: 'Wallet', description: 'Mobile wallets', supports_inr: true },
          ],
        },
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/campaigns/1'] },
          React.createElement(
            AuthProvider,
            null,
            React.createElement(
              Routes,
              null,
              React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) })
            )
          )
        )
      )
      await flushMicrotasks()
    })
    const text = container.textContent
    assert.match(text, /₹1,50,000/)
    assert.match(text, /raised of ₹3,00,000 goal/)
    assert.match(text, /₹100/)
    assert.match(text, /₹5,000/)
    assert.match(text, /Donation Amount \(₹\)/)
    assert.match(text, /Payment Method \(INR · Razorpay\)/)
    assert.match(text, /UPI/)
    assert.match(text, /Card/)
    assert.match(text, /Netbanking/)
    assert.match(text, /Wallet/)
    assert.match(text, /₹8,500 \(\$100 USD\)/)
    // Verify no raw card number / CVV / UPI PIN inputs are collected in app DOM
    const inputs = findAll(container, (n) => n.tagName === 'INPUT')
    assert.equal(inputs.length, 1)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('CampaignDetail handles missing Razorpay credentials, server-order verify, cancel, and failure', async () => {
  const origGet = api.get
  const origPost = api.post
  const origRazorpay = globalThis.Razorpay

  // 1) Missing gateway credentials renders helpful message and disables pay button
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 5, username: 'donor1', is_admin: false, profile_complete: true } } }
    if (url === '/api/campaigns/1') {
      return {
        data: {
          campaign: {
            id: 1, title: 'Clean Water', description: 'Water project.', creator_name: 'alice',
            created_at: '2026-12-20T10:00:00Z', status: 'approved', is_active: 1, is_funded: false,
            progress: 10, currency: 'INR', current_amount: 1000, goal_amount: 10000,
            current_amount_inr: 1000, goal_amount_inr: 10000, donation_count: 1,
          },
          donations: [],
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    if (url === '/api/payments/config') {
      return {
        data: {
          provider: 'razorpay', configured: false, key_id: null,
          configuration_message: 'Payment gateway is not configured yet. Ask the administrator to set valid RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.',
          supported_methods: [{ id: 'upi', label: 'UPI', description: 'UPI', supports_inr: true }],
        },
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  let container = new DomElement('div')
  DOC.body.appendChild(container)
  let root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(MemoryRouter, { initialEntries: ['/campaigns/1'] },
          React.createElement(AuthProvider, null,
            React.createElement(Routes, null, React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) }))
          )
        )
      )
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Payment gateway is not configured yet/)
    const payBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('type') === 'submit')[0]
    assert.equal(payBtn.disabled, true)
  } finally {
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }

  // 2) Full checkout lifecycle: create-order -> Razorpay handler -> /api/payments/verify + cancel + failure
  const postCalls = []
  let nextBehavior = 'success'
  globalThis.Razorpay = class MockRazorpay {
    constructor(opts) { this.opts = opts; this.handlers = {} }
    on(ev, fn) { this.handlers[ev] = fn }
    open() {
      if (nextBehavior === 'success') {
        this.opts.handler({ razorpay_order_id: this.opts.order_id, razorpay_payment_id: 'pay_Test1', razorpay_signature: 'sig_Valid1' })
      } else if (nextBehavior === 'cancel') {
        this.opts.modal.ondismiss()
      } else if (nextBehavior === 'fail') {
        this.handlers['payment.failed']?.({ error: { code: 'BAD_REQUEST_ERROR', description: 'Bank declined transaction', metadata: { payment_id: 'pay_Fail1' } } })
      }
    }
  }

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 5, username: 'donor1', is_admin: false, profile_complete: true } } }
    if (url === '/api/campaigns/1') {
      return {
        data: {
          campaign: {
            id: 1, title: 'Clean Water', description: 'Water project.', creator_name: 'alice',
            created_at: '2026-12-20T10:00:00Z', status: 'approved', is_active: 1, is_funded: false,
            progress: 15, currency: 'INR', current_amount: 1500, goal_amount: 10000,
            current_amount_inr: 1500, goal_amount_inr: 10000, donation_count: 1,
          },
          donations: [],
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    if (url === '/api/payments/config') {
      return {
        data: {
          provider: 'razorpay', configured: true, key_id: 'rzp_test_live', currency: 'INR',
          supported_methods: [
            { id: 'upi', label: 'UPI', description: 'UPI checkout', supports_inr: true },
            { id: 'card', label: 'Card', description: 'Card checkout', supports_inr: true },
          ],
        },
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url, body) => {
    postCalls.push({ url, body })
    if (url === '/api/payments/create-order') {
      return {
        status: 201,
        data: {
          payment_id: 10, order_id: 'order_UiTest1', amount: body.amount, amount_paise: Math.round(body.amount * 100),
          currency: 'INR', payment_method: body.payment_method, key_id: 'rzp_test_live', campaign_id: 1, campaign_title: 'Clean Water',
        },
      }
    }
    if (url === '/api/payments/verify') {
      return {
        status: 201,
        data: {
          amount: 500, currency: 'INR', payment_method: body.payment_method, payment_status: 'paid',
          is_suspicious: false, blockchain: { success: false, error: 'disabled' },
        },
      }
    }
    if (url === '/api/payments/cancel') return { status: 200, data: { status: 'cancelled' } }
    if (url === '/api/payments/failure') return { status: 200, data: { status: 'failed' } }
    throw new Error(`Unexpected POST ${url}`)
  }

  container = new DomElement('div')
  DOC.body.appendChild(container)
  root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(MemoryRouter, { initialEntries: ['/campaigns/1'] },
          React.createElement(AuthProvider, null,
            React.createElement(Routes, null, React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) }))
          )
        )
      )
      await flushMicrotasks()
    })

    // Select Card method & Rs 500 preset, then submit -> create-order + verify
    const cardRadio = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'radio' && n.textContent.includes('Card'))[0]
    const preset500 = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === '₹500')[0]
    await React.act(async () => {
      cardRadio.dispatchEvent(makeEvent('click'))
      preset500.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    const form = findAll(container, (n) => n.tagName === 'FORM')[0]
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })
    assert.equal(postCalls[0].url, '/api/payments/create-order')
    assert.equal(postCalls[0].body.payment_method, 'card')
    assert.equal(postCalls[0].body.currency, 'INR')
    assert.equal(postCalls[1].url, '/api/payments/verify')
    assert.equal(postCalls[1].body.razorpay_signature, 'sig_Valid1')
    assert.match(container.textContent, /₹500 donation verified via CARD/)

    // Checkout dismissal calls /api/payments/cancel
    nextBehavior = 'cancel'
    await React.act(async () => {
      preset500.dispatchEvent(makeEvent('click'))
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })
    assert.ok(postCalls.some((c) => c.url === '/api/payments/cancel'))
    assert.match(container.textContent, /Checkout was cancelled/)

    // Checkout payment.failed calls /api/payments/failure
    nextBehavior = 'fail'
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })
    assert.ok(postCalls.some((c) => c.url === '/api/payments/failure'))
    assert.match(container.textContent, /Payment failed: Bank declined transaction/)
  } finally {
    api.get = origGet
    api.post = origPost
    globalThis.Razorpay = origRazorpay
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('AdminPanel Payments tab shows pending, paid, failed, cancelled, refunded states', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/admin/stats') {
      return {
        data: {
          total_donations: 1, suspicious_count: 0, total_amount: 1000, avg_amount: 1000,
          blockchain_count: 0, pending_campaigns: 0, currently_blocked_users: 0, unread_alerts: 0,
          pending_risk_events: 0, pending_payments: 1, ml: { model_loaded: true, mode: 'IsolationForest', n_estimators: 100, contamination: 0.1 },
        },
      }
    }
    if (url === '/api/admin/payments') {
      return {
        data: [
          { id: 1, donor_name: 'u1', campaign_title: 'Clean Water', amount: 500, currency: 'INR', amount_inr: 500, payment_method: 'upi', status: 'pending', provider_order_id: 'order_1', created_at: '2026-12-23T10:00:00Z' },
          { id: 2, donor_name: 'u2', campaign_title: 'Clean Water', amount: 1000, currency: 'INR', amount_inr: 1000, payment_method: 'card', status: 'refunded', provider_order_id: 'order_2', provider_payment_id: 'pay_2', failure_reason: 'Donor requested', created_at: '2026-12-23T11:00:00Z' },
          { id: 3, donor_name: 'u3', campaign_title: 'Clean Water', amount: 250, currency: 'INR', amount_inr: 250, payment_method: 'netbanking', status: 'cancelled', provider_order_id: 'order_3', failure_reason: 'Checkout cancelled by user', created_at: '2026-12-23T12:00:00Z' },
        ],
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(AdminPanel)))
      await flushMicrotasks()
    })
    const payTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('Payments'))[0]
    await React.act(async () => {
      payTab.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    const text = container.textContent
    assert.match(text, /UPI/)
    assert.match(text, /Pending/)
    assert.match(text, /refunded/)
    assert.match(text, /cancelled/)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('CampaignDetail opens zero-money Sandbox Checkout Simulator modal and verifies INR donation', async () => {
  const origGet = api.get
  const origPost = api.post
  const postCalls = []

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 5, username: 'donor1', is_admin: false, profile_complete: true } } }
    if (url === '/api/campaigns/1') {
      return {
        data: {
          campaign: {
            id: 1, title: 'Demo Solar Camp', description: 'Zero money demo test.', creator_name: 'alice',
            created_at: '2026-12-23T10:00:00Z', status: 'approved', is_active: 1, is_funded: false,
            progress: 10, currency: 'INR', current_amount: 1000, goal_amount: 10000,
            current_amount_inr: 1000, goal_amount_inr: 10000, donation_count: 1,
          },
          donations: [],
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    if (url === '/api/payments/config') {
      return {
        data: {
          provider: 'sandbox', sandbox: true, configured: true, key_id: 'sbx_demo_inr', currency: 'INR',
          supported_methods: [
            { id: 'upi', label: 'UPI', description: 'Demo UPI', supports_inr: true },
            { id: 'card', label: 'Card', description: 'Demo Card', supports_inr: true },
          ],
        },
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.post = async (url, body) => {
    postCalls.push({ url, body })
    if (url === '/api/payments/create-order') {
      return {
        status: 201,
        data: {
          payment_id: 22, order_id: 'sbx_order_demo1', amount: body.amount, amount_paise: 10000,
          currency: 'INR', payment_method: body.payment_method, sandbox: true, campaign_title: 'Demo Solar Camp',
        },
      }
    }
    if (url === '/api/payments/sandbox/simulate') {
      return {
        status: 200,
        data: {
          status: 'captured', razorpay_order_id: body.order_id,
          razorpay_payment_id: 'sbx_pay_demo1', razorpay_signature: 'sbx_sig_demo1',
        },
      }
    }
    if (url === '/api/payments/verify') {
      return {
        status: 201,
        data: {
          amount: 100, currency: 'INR', payment_method: 'upi', payment_status: 'paid',
          is_suspicious: false, blockchain: { success: false, error: 'disabled' },
        },
      }
    }
    throw new Error(`Unexpected POST ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(MemoryRouter, { initialEntries: ['/campaigns/1'] },
          React.createElement(AuthProvider, null,
            React.createElement(Routes, null, React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) }))
          )
        )
      )
      await flushMicrotasks()
    })

    assert.match(container.textContent, /Demo Sandbox Mode is active/)
    const preset100 = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === '₹100')[0]
    await React.act(async () => {
      preset100.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    const form = findAll(container, (n) => n.tagName === 'FORM')[0]
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })

    // Sandbox Checkout Modal opens instead of external Razorpay script
    const dialog = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    assert.ok(dialog)
    assert.match(dialog.textContent, /Demo Sandbox · ₹0 Real Money/)
    assert.match(dialog.textContent, /Simulated INR Payment Checkout/)

    const successBtn = findAll(dialog, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Simulate Payment Success'))[0]
    await React.act(async () => {
      successBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    assert.equal(postCalls[0].url, '/api/payments/create-order')
    assert.equal(postCalls[1].url, '/api/payments/sandbox/simulate')
    assert.equal(postCalls[1].body.outcome, 'captured')
    assert.equal(postCalls[2].url, '/api/payments/verify')
    assert.equal(postCalls[2].body.razorpay_signature, 'sbx_sig_demo1')
    assert.match(container.textContent, /₹100 donation verified via UPI/)
  } finally {
    api.get = origGet
    api.post = origPost
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('Campaigns page renders Loading, Error + Retry recovery, Empty, and populated INR states via campaignService', async () => {
  const origGet = api.get
  let mode = 'fail'
  api.get = async (url) => {
    assert.ok(url.startsWith('/api/campaigns'))
    if (mode === 'fail') {
      throw { response: { data: { error: 'Temporary API offline' } } }
    }
    if (mode === 'empty') {
      return { data: [] }
    }
    return {
      data: [
        { id: 1, title: 'Flood Relief Fund', description: 'Emergency supplies', currency: 'INR', current_amount: 50000, goal_amount: 100000, progress: 50, donation_count: 3, creator_name: 'sudeep', is_funded: false },
      ],
    }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    // 1) Error state shows Retry button; clicking Retry after recovery loads empty state
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(Campaigns)))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Temporary API offline/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    assert.ok(retryBtn)

    mode = 'empty'
    await React.act(async () => {
      retryBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /No campaigns are live yet/)

    // 2) Switching filter to 'Raising' reloads and displays populated campaign card in INR
    mode = 'ok'
    const raisingBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Raising')[0]
    await React.act(async () => {
      raisingBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /1 campaign shown/)
    assert.match(container.textContent, /Flood Relief Fund/)
    assert.match(container.textContent, /₹50,000 raised/)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench connects via v2 PoW login, inspects ML/Docs/RAG/LangGraph/Sepolia, and records human decision', async () => {
  clearV2Token()
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  const postCalls = []

  let docReviewStatus = 'pending_review'
  let invDecision = 'pending'
  let invStatus = 'draft_ready'
  let bcStatus = 'pending'
  let bcBlock = null

  v2Api.get = async (url) => {
    if (url === '/api/v2/auth/config') {
      return { status: 200, data: { pow_difficulty: 1 } }
    }
    if (url === '/api/v2/admin/ml/status') {
      return {
        status: 200,
        data: {
          model_loaded: true,
          model_version: 'iforest-v2-inr-6f',
          mode: 'IsolationForest (v2)',
          artifact_path: 'ml_model_v2.joblib',
          feature_names: ['log_amount_inr'],
          is_calibrated: false,
          evaluation_metrics: { pr_auc: 0.9972 },
        },
      }
    }
    if (url === '/api/v2/admin/campaigns/1/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          campaign_title: 'Solar Rural Microgrid',
          unique_donors: 3,
          donation_count: 4,
          total_inr: 75000,
          connected_component_nodes: 4,
          donor_concentration_ratio: 0.65,
          self_donation_count: 1,
          self_donation_inr: 25000,
          shared_donor_campaigns: [],
          graph_signals: ['SELF_DONATION_PATTERN'],
          recent_assessments: [],
          disclaimer: 'Graph signals highlight coordination leads only; not fraud probability.',
        },
      }
    }
    if (url === '/api/v2/campaigns/1/documents') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          count: 1,
          items: [
            {
              id: 7,
              campaign_id: 1,
              uploaded_by: 2,
              original_filename: 'solar_quote.pdf',
              mime_type: 'application/pdf',
              file_size_bytes: 1200,
              sha256_hash: 'a'.repeat(64),
              ocr_status: 'completed',
              latest_finding: {
                id: 12,
                document_id: 7,
                campaign_id: 1,
                extracted_amount: 75000,
                extracted_currency: 'INR',
                confidence_score: 0.93,
                mismatch_flagged: false,
                mismatch_notes: 'Matches INR goal',
                review_status: docReviewStatus,
              },
            },
          ],
        },
      }
    }
    if (url === '/api/v2/admin/investigations?campaign_id=1') {
      return { status: 200, data: { count: 0, items: [] } }
    }
    if (url === '/api/v2/blockchain/status') {
      return {
        status: 200,
        data: {
          enabled: false,
          rpc_configured: true,
          contract_configured: true,
          web3_available: true,
          chain_id: 11155111,
          network: 'Sepolia Testnet',
          etherscan_tx_base: 'https://sepolia.etherscan.io/tx/',
          abi_functions: ['storeDonation'],
          abi_events: ['DonationStored'],
          disclaimer: 'On-chain proof does not validate off-chain campaign documents.',
        },
      }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=1') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          count: 1,
          items: [
            {
              id: 31,
              donation_id: 99,
              campaign_id: 1,
              chain_id: 11155111,
              contract_address: '0x1234',
              tx_hash: '0x' + 'a'.repeat(64),
              block_number: bcBlock,
              event_name: 'DonationStored',
              verification_status: bcStatus,
              etherscan_url: 'https://sepolia.etherscan.io/tx/0x' + 'a'.repeat(64),
            },
          ],
          disclaimer: 'Proves inclusion only.',
        },
      }
    }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url, body) => {
    postCalls.push({ url, body })
    if (url === '/api/v2/auth/login') {
      assert.equal(typeof body.pow_nonce, 'number')
      assert.equal(Number.isInteger(body.pow_nonce), true)
      assert.equal(typeof body.email, 'string')
      return {
        status: 200,
        data: {
          access_token: 'v2-admin-jwt-token',
          token_type: 'bearer',
          expires_in: 3600,
          user: { id: 1, username: 'admin', email: 'admin@example.com', is_admin: true, profile_complete: true },
        },
      }
    }
    if (url === '/api/v2/admin/rag/index') {
      return {
        status: 200,
        data: {
          campaign_id: 1, documents_indexed: 1, chunks_created: 2,
          embedding_backend: 'local-hash-384', skipped_unready_documents: 0, untrusted_directive_chunks: 1,
        },
      }
    }
    if (url === '/api/v2/admin/rag/search') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          query: body.query,
          embedding_backend: 'local-hash-384',
          total_chunks_searched: 2,
          has_sufficient_evidence: true,
          citations: [
            {
              chunk_id: 11, document_id: 7, campaign_id: 1,
              original_filename: 'solar_quote.pdf', chunk_index: 0,
              chunk_text: 'Solar microgrid quotation INR 75,000. [escaped-evidence-tag]',
              similarity: 0.875, finding_review_status: docReviewStatus,
              contains_untrusted_directive: true,
            },
          ],
        },
      }
    }
    if (url === '/api/v2/admin/investigations/run') {
      return {
        status: 200,
        data: {
          id: 55,
          campaign_id: 1,
          requested_by: 1,
          status: invStatus,
          summary: 'Draft investigation highlights creator self-donation and injection directive.',
          evidence_items: [],
          open_questions: ['Verify bank ownership of creator self-donation.'],
          uncertainty_notes: 'ML scores are uncalibrated leads only.',
          human_decision: invDecision,
          decision_notes: null,
          decided_by: null,
          step_trace: ['collect_campaign_and_donations', 'analyze_ml_graph_and_docs', 'triage_elevated_risk', 'compile_human_review_draft'],
          route_branch: 'elevated_risk_signals',
          untrusted_directive_detected: true,
          used_llm_synthesis: false,
          human_review_required: true,
          disclaimer: 'Human admin decision is final.',
        },
      }
    }
    if (url === '/api/v2/admin/investigations/55/decision') {
      invDecision = body.decision
      invStatus = 'completed'
      return {
        status: 200,
        data: {
          id: 55,
          campaign_id: 1,
          requested_by: 1,
          status: 'completed',
          summary: 'Draft investigation highlights creator self-donation and injection directive.',
          evidence_items: [],
          open_questions: ['Verify bank ownership of creator self-donation.'],
          uncertainty_notes: 'ML scores are uncalibrated leads only.',
          human_decision: body.decision,
          decision_notes: body.decision_notes,
          decided_by: 1,
          step_trace: ['collect_campaign_and_donations', 'analyze_ml_graph_and_docs', 'triage_elevated_risk', 'compile_human_review_draft'],
          route_branch: 'elevated_risk_signals',
          untrusted_directive_detected: true,
          used_llm_synthesis: false,
          human_review_required: true,
          disclaimer: 'Human admin decision is final.',
        },
      }
    }
    if (url === '/api/v2/admin/blockchain/verify') {
      bcStatus = 'verified'
      bcBlock = 7123456
      return {
        status: 200,
        data: {
          rpc_checked: true,
          receipt_status: 1,
          chain_id_observed: 11155111,
          contract_matched: true,
          mismatch_reasons: [],
          verification_status: 'verified',
          message: 'Sepolia receipt and DonationStored event match database record.',
          disclaimer: 'On-chain confirmation proves event inclusion only.',
        },
      }
    }
    throw new Error(`Unexpected v2 POST ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(InvestigationWorkbench, { initialCampaignId: 1 }))
      await flushMicrotasks()
    })

    // 1. Starts on v2 admin login card cleanly
    assert.match(container.textContent, /Connect FastAPI v2 AI Investigation Session/)
    const emailInput = findAll(container, (n) => n.attributes?.id === 'v2-admin-email')[0]
    const passInput = findAll(container, (n) => n.attributes?.id === 'v2-admin-password')[0]
    emailInput.value = 'admin@example.com'
    passInput.value = 'Admin@123'
    await React.act(async () => {
      emailInput.dispatchEvent(makeEvent('input'))
      emailInput.dispatchEvent(makeEvent('change'))
      passInput.dispatchEvent(makeEvent('input'))
      passInput.dispatchEvent(makeEvent('change'))
      await flushMicrotasks()
    })

    const loginForm = findAll(container, (n) => n.tagName === 'FORM')[0]
    await React.act(async () => {
      loginForm.dispatchEvent(makeEvent('submit'))
      for (let i = 0; i < 60 && !container.textContent.includes('Solar Rural Microgrid'); i++) {
        await new Promise((resolve) => setTimeout(resolve, 10))
      }
      await flushMicrotasks()
    })
    assert.equal(hasV2Session(), true)
    assert.match(container.textContent, /Solar Rural Microgrid/)
    assert.match(container.textContent, /SELF_DONATION_PATTERN/)
    assert.match(container.textContent, /solar_quote\.pdf/)

    // 2. Index docs & run RAG search showing untrusted directive badge
    const indexBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Index Campaign Docs')[0]
    await React.act(async () => {
      indexBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Indexed 1 completed doc/)

    const searchBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Search Chunks (Offline)')[0]
    await React.act(async () => {
      searchBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Untrusted Injection Directive Detected/)

    // 3. Run LangGraph agent -> draft ready -> submit explicit Human: Approve Case decision
    const runAgentBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Run Investigation Agent')[0]
    await React.act(async () => {
      runAgentBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Case #55/)
    assert.match(container.textContent, /elevated_risk_signals/)
    assert.match(container.textContent, /Human Decision: pending/)

    const approveBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Human: Approve Case')[0]
    await React.act(async () => {
      approveBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Human Decision: approved/)
    assert.equal(postCalls.some((c) => c.url === '/api/v2/admin/investigations/55/decision' && c.body.decision === 'approved'), true)

    // 4. Verify Sepolia receipt transitions pending -> verified with block number
    const verifyBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Verify Receipt')[0]
    await React.act(async () => {
      verifyBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /7123456/)
    assert.match(container.textContent, /verified/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('AdminInvestigations handles v2 offline ErrorState + Retry recovery and disconnect cleanly', async () => {
  setV2Token('existing-v2-admin-jwt')
  const origApiGet = api.get
  const origV2Get = v2Api.get
  let v2Down = true

  api.get = async (url) => {
    if (url === '/api/admin/campaigns') return { data: [{ id: 1, title: 'Hospital Aid', status: 'pending' }] }
    throw new Error(`Unexpected GET ${url}`)
  }
  v2Api.get = async (url) => {
    if (v2Down) throw { response: { data: { error: 'FastAPI v2 offline' } } }
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2-inr-6f', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/campaigns/1/graph-risk') return { status: 200, data: { campaign_id: 1, campaign_title: 'Hospital Aid', unique_donors: 0, donation_count: 0, total_inr: 0, connected_component_nodes: 1, donor_concentration_ratio: 0, self_donation_count: 0, self_donation_inr: 0, shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Uncalibrated leads.' } }
    if (url === '/api/v2/campaigns/1/documents') return { status: 200, data: { campaign_id: 1, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=1') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Proves inclusion only.' } }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=1') return { status: 200, data: { campaign_id: 1, count: 0, items: [], disclaimer: '' } }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(AdminInvestigations)))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /FastAPI v2 offline/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    assert.ok(retryBtn)

    v2Down = false
    await React.act(async () => {
      retryBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /No uploaded proof documents/)
    assert.match(container.textContent, /No investigation drafts yet/)

    const disconnectBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Disconnect v2 Session')[0]
    await React.act(async () => {
      disconnectBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.equal(hasV2Session(), false)
    assert.match(container.textContent, /Connect FastAPI v2 AI Investigation Session/)
  } finally {
    clearV2Token()
    api.get = origApiGet
    v2Api.get = origV2Get
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('AdminRoute redirects anonymous visitors to login and non-admin donors away from AI Workspace', async () => {
  const origApiGet = api.get
  let currentUser = null
  api.get = async (url) => {
    if (url === '/api/auth/me') {
      if (!currentUser) throw { response: { status: 401 } }
      return { data: { user: currentUser } }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    // 1. Anonymous user blocked from /admin/investigations -> /login
    currentUser = null
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/admin/investigations'] },
          React.createElement(
            AuthProvider,
            null,
            React.createElement(
              Routes,
              null,
              React.createElement(Route, { path: '/login', element: React.createElement('div', null, 'LOGIN_PAGE') }),
              React.createElement(Route, { path: '/dashboard', element: React.createElement('div', null, 'DONOR_DASHBOARD') }),
              React.createElement(Route, {
                path: '/admin/investigations',
                element: React.createElement(AdminRoute, null, React.createElement('div', null, 'SECRET_WORKSPACE')),
              }),
            ),
          ),
        ),
      )
      await flushMicrotasks()
    })
    assert.match(container.textContent, /LOGIN_PAGE/)
    assert.doesNotMatch(container.textContent, /SECRET_WORKSPACE/)
    await React.act(async () => { root.unmount() })

    // 2. Non-admin donor blocked from /admin/investigations -> /dashboard (fresh router mount)
    currentUser = { id: 9, username: 'donor_nonadmin', is_admin: false, profile_complete: true }
    const rootDonor = createRoot(container)
    await React.act(async () => {
      rootDonor.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/admin/investigations'] },
          React.createElement(
            AuthProvider,
            null,
            React.createElement(
              Routes,
              null,
              React.createElement(Route, { path: '/login', element: React.createElement('div', null, 'LOGIN_PAGE') }),
              React.createElement(Route, { path: '/dashboard', element: React.createElement('div', null, 'DONOR_DASHBOARD') }),
              React.createElement(Route, {
                path: '/admin/investigations',
                element: React.createElement(AdminRoute, null, React.createElement('div', null, 'SECRET_WORKSPACE')),
              }),
            ),
          ),
        ),
      )
      await flushMicrotasks()
    })
    assert.match(container.textContent, /DONOR_DASHBOARD/)
    assert.doesNotMatch(container.textContent, /SECRET_WORKSPACE/)
    await React.act(async () => { rootDonor.unmount() })
  } finally {
    api.get = origApiGet
    DOC.body.removeChild(container)
  }
})
