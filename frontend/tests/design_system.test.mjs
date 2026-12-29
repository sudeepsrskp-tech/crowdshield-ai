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
    this.disabled = false
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v)
    if (k === 'disabled') this.disabled = true
  }
  getAttribute(k) { return this.attributes[k] ?? null }
  removeAttribute(k) {
    delete this.attributes[k]
    if (k === 'disabled') this.disabled = false
  }
  hasAttribute(k) { return k in this.attributes }
  set textContent(v) {
    this.childNodes = []
    if (v) this.appendChild(new DomText(String(v)))
  }
  get textContent() { return this.childNodes.map((c) => c.textContent || c.data || '').join('') }
  focus() { DOC.activeElement = this }
}

class DomText extends DomNode {
  constructor(data) { super(3); this.data = data }
  set nodeValue(v) { this.data = v }
  get nodeValue() { return this.data }
}

DOC = {
  nodeType: 9,
  ownerDocument: null,
  _listeners: {},
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn) },
  removeEventListener(type, fn) { this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn) },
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
globalThis.location = { href: 'http://localhost:5173/', origin: 'http://localhost:5173', pathname: '/', search: '', hash: '' }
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
      const indexCandidate = path.resolve(parentDir, specifier, 'index.ts')
      if (fs.existsSync(indexCandidate)) {
        return { url: pathToFileURL(indexCandidate).href, shortCircuit: true }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.tsx') || url.endsWith('.ts') || url.endsWith('.jsx')) {
      const source = fs.readFileSync(fileURLToPath(url), 'utf8')
      const loader = url.endsWith('.tsx') ? 'tsx' : url.endsWith('.ts') ? 'ts' : 'jsx'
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
const ui = await import('../src/components/ui/index.ts')
const { LoadingState } = await import('../src/components/StateView.tsx')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function makeClickEvent() {
  return { type: 'click', bubbles: true, cancelable: true, defaultPrevented: false, preventDefault() { this.defaultPrevented = true }, stopPropagation() { this.cancelBubble = true } }
}

test('GlassCard, StatMetricCard, RiskGauge, and TrendChart render fintech states cleanly', async () => {
  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement('div', null,
          React.createElement(ui.GlassCard, {
            title: 'AI Screening Overview',
            subtitle: 'Human oversight active',
            interactive: true,
          },
          React.createElement(ui.StatMetricCard, {
            label: 'Total Escrowed',
            value: '₹1,25,000',
            numericTarget: 125000,
            formatValue: (n) => `₹${Math.round(n).toLocaleString('en-IN')}`,
            delta: 'Verified',
            tone: 'verified',
          }),
          React.createElement(ui.RiskGauge, { score: 0.78, riskLevel: 'High' }),
          React.createElement(ui.TrendChart, {
            title: 'Weekly Donations',
            points: [
              { label: 'Mon', value: 1200 },
              { label: 'Tue', value: 5400, flagged: true },
            ],
            formatValue: (v) => `₹${v}`,
          })
          )
        )
      )
    })

    const text = container.textContent
    assert.match(text, /AI Screening Overview/)
    assert.match(text, /₹1,25,000/)
    assert.match(text, /78%/)
    assert.match(text, /High Signal/)
    assert.match(text, /not proof of fraud/i)
    assert.match(text, /Weekly Donations/)
    assert.match(text, /2 periods/)
  } finally {
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('HashChip copies full hash cleanly via clipboard API', async () => {
  let copiedText = ''
  const prevClipboard = globalThis.navigator?.clipboard
  if (!globalThis.navigator) globalThis.navigator = {}
  Object.defineProperty(globalThis.navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: async (txt) => { copiedText = txt },
    },
  })

  const fullHash = '0x1234567890abcdef1234567890abcdef9999'
  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(ui.HashChip, { hash: fullHash }))
    })
    assert.match(container.textContent, /0x12345678…9999/)
    const copyBtn = findAll(container, (n) => n.tagName === 'BUTTON')[0]
    await React.act(async () => {
      copyBtn.dispatchEvent(makeClickEvent())
      await Promise.resolve()
    })
    assert.equal(copiedText, fullHash)
    assert.match(container.textContent, /Copied/)
  } finally {
    if (prevClipboard) {
      Object.defineProperty(globalThis.navigator, 'clipboard', { configurable: true, value: prevClipboard })
    }
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('ConfirmModal, ToastProvider, PaginationBar, DashboardSidebar, and Skeleton work interactively', async () => {
  let confirmed = 0
  let cancelled = 0
  let activeTab = 'overview'
  let page = 2

  function DemoHarness() {
    const { showToast } = ui.useToast()
    const [open, setOpen] = React.useState(true)
    const [tab, setTab] = React.useState('overview')
    const [currPage, setCurrPage] = React.useState(2)
    return React.createElement('div', null,
      React.createElement(ui.DashboardSidebar, {
        title: 'CrowdShield Nav',
        items: [
          { id: 'overview', label: 'Overview', icon: '◈' },
          { id: 'alerts', label: 'Alerts', icon: '⚠', badge: 3 },
        ],
        activeId: tab,
        onSelect: (id) => { activeTab = id; setTab(id) },
      },
      React.createElement('button', {
        type: 'button',
        onClick: () => showToast({ type: 'success', title: 'Action verified', message: 'Ledger updated', durationMs: 0 }),
      }, 'Trigger Toast'),
      React.createElement(LoadingState, { variant: 'skeleton', message: 'Loading telemetry' }),
      React.createElement(ui.PaginationBar, {
        page: currPage,
        pageSize: 5,
        totalItems: 14,
        onPageChange: (next) => { page = next; setCurrPage(next) },
      })
      ),
      React.createElement(ui.ConfirmModal, {
        open,
        title: 'Confirm Refund',
        message: 'Issue INR refund for this donation?',
        confirmLabel: 'Refund INR',
        tone: 'danger',
        onConfirm: () => { confirmed += 1; setOpen(false) },
        onCancel: () => { cancelled += 1; setOpen(false) },
      })
    )
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(ui.ToastProvider, null, React.createElement(DemoHarness)))
    })
    assert.match(container.textContent, /Confirm Refund/)
    assert.match(container.textContent, /Showing 6–10 of 14/)

    const buttons = findAll(container, (n) => n.tagName === 'BUTTON')
    const refundBtn = buttons.find((b) => b.textContent.includes('Refund INR'))
    const toastBtn = buttons.find((b) => b.textContent.includes('Trigger Toast'))
    const alertsBtn = buttons.find((b) => b.textContent.includes('Alerts'))
    const prevBtn = buttons.find((b) => b.textContent === 'Previous')
    const collapseBtn = buttons.find((b) => b.getAttribute('aria-label') === 'Collapse sidebar')

    await React.act(async () => {
      refundBtn.dispatchEvent(makeClickEvent())
      toastBtn.dispatchEvent(makeClickEvent())
      alertsBtn.dispatchEvent(makeClickEvent())
      prevBtn.dispatchEvent(makeClickEvent())
      collapseBtn.dispatchEvent(makeClickEvent())
    })

    assert.equal(confirmed, 1)
    assert.equal(cancelled, 0)
    assert.equal(activeTab, 'alerts')
    assert.equal(page, 1)
    assert.match(container.textContent, /Action verified/)
    assert.match(container.textContent, /Showing 1–5 of 14/)
  } finally {
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('getCampaignMedia maps campaign domains to authentic impact photography with alt text', async () => {
  const { getCampaignMedia } = await import('../src/utils/campaignMedia.ts')
  const edu = getCampaignMedia({ id: 3, title: 'Help Underprivileged Students Continue Their Education' })
  assert.equal(edu.src, '/images/campaigns/education.jpg')
  assert.equal(edu.category, 'Education')
  assert.match(edu.alt, /Help Underprivileged Students/)

  const plant = getCampaignMedia({ id: 2, title: 'Community Tree Plantation Drive' })
  assert.equal(plant.src, '/images/campaigns/environment-planting.jpg')
  assert.equal(plant.category, 'Sustainability')

  const solar = getCampaignMedia({ id: 5, title: 'Solar Microgrid Rural Clinic' })
  assert.equal(solar.src, '/images/campaigns/solar-clinic.jpg')

  const water = getCampaignMedia({ id: 6, title: 'Clean Drinking Water Well' })
  assert.equal(water.src, '/images/campaigns/clean-water.jpg')
})
