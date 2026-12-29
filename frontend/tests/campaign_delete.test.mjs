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
  set textContent(v) { this.childNodes = []; if (v) this.appendChild(new DomText(String(v))) }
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
  oninput: null,
  onchange: null,
  onsubmit: null,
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
globalThis.location = { href: 'http://localhost:5173/dashboard', origin: 'http://localhost:5173', pathname: '/dashboard', search: '', hash: '' }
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
const { ToastProvider } = await import('../src/components/ui/index.ts')
const { default: Dashboard } = await import('../src/pages/Dashboard.jsx')
const { default: AdminPanel } = await import('../src/pages/AdminPanel.jsx')
const { default: Campaigns } = await import('../src/pages/Campaigns.jsx')
const { default: CampaignDetail } = await import('../src/pages/CampaignDetail.jsx')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function clickEl(el) {
  el.dispatchEvent({
    type: 'click',
    bubbles: true,
    cancelable: true,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true },
    stopPropagation() { this.cancelBubble = true },
  })
}

async function flushMicrotasks() {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('Dashboard modal Cancel skips DELETE, duplicate clicks are blocked, and UI updates only after backend confirms', async () => {
  const origGet = api.get
  const origDelete = api.delete
  const deleteCalls = []
  let resolveDelete

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 3, username: 'sudeep', email: 's@example.com', is_admin: false, profile_complete: true } } }
    if (url === '/api/campaigns/mine') {
      return {
        data: [
          { id: 101, title: 'Removable Well', description: 'Clean water', goal_amount: 10000, current_amount: 0, currency: 'INR', progress: 0, donation_count: 0, payment_count: 0, blockchain_count: 0, status: 'pending', is_active: 1 },
          { id: 102, title: 'Funded Microgrid', description: 'Solar panels', goal_amount: 50000, current_amount: 5000, currency: 'INR', progress: 10, donation_count: 1, payment_count: 1, blockchain_count: 1, has_financial_history: true, status: 'approved', is_active: 1 },
        ],
      }
    }
    if (url === '/api/donations/mine' || url === '/api/payments/mine' || url === '/api/notifications' || url === '/api/stats') return { data: [] }
    if (url === '/api/payments/config') return { data: { sandbox: true } }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.delete = (url) => {
    deleteCalls.push(url)
    return new Promise((res) => { resolveDelete = res })
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/dashboard?tab=My+Campaigns'] },
          React.createElement(ToastProvider, null, React.createElement(AuthProvider, null, React.createElement(Dashboard)))
        )
      )
      await flushMicrotasks()
    })

    // 1. Both Delete (for empty) and Archive (for funded/blockchain) buttons include accessible trash SVG icons
    const delBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete campaign Removable Well')[0]
    const archBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Archive campaign Funded Microgrid')[0]
    assert.ok(delBtn && archBtn)
    assert.ok(findAll(delBtn, (n) => n.tagName === 'SVG').length >= 1)

    // 2. Opening modal and clicking Cancel closes modal without calling DELETE
    await React.act(async () => { clickEl(delBtn) })
    assert.match(container.textContent, /Delete Campaign\?/)
    assert.match(container.textContent, /This action may be irreversible/)
    const cancelBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Cancel')[0]
    await React.act(async () => { clickEl(cancelBtn) })
    assert.equal(deleteCalls.length, 0)
    assert.doesNotMatch(container.textContent, /Delete Campaign\?/)

    // 3. Re-open and confirm -> while promise pending, campaign stays in UI and duplicate clicks are blocked!
    await React.act(async () => { clickEl(delBtn) })
    const confirmBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Delete Campaign'))[0]
    await React.act(async () => {
      clickEl(confirmBtn)
      clickEl(confirmBtn) // Duplicate click while in flight!
    })
    assert.equal(deleteCalls.length, 1)
    assert.match(container.textContent, /Processing…/)
    assert.match(container.textContent, /Removable Well/, 'Must NOT remove from UI before backend confirms')

    // 4. Resolve backend confirmation -> item removed cleanly!
    await React.act(async () => {
      resolveDelete({ data: { message: 'Campaign permanently deleted.', action: 'deleted', campaign_id: 101 } })
      await flushMicrotasks()
    })
    assert.doesNotMatch(container.textContent, /Removable Well/)
    assert.match(container.textContent, /Campaign permanently deleted/)

    // 5. Archive funded campaign -> calls ?mode=archive and updates status badge to Archived
    api.delete = async (url) => {
      deleteCalls.push(url)
      return { data: { message: 'Campaign archived.', action: 'archived', campaign_id: 102, is_active: false } }
    }
    const archBtnNow = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Archive campaign Funded Microgrid')[0]
    await React.act(async () => { clickEl(archBtnNow) })
    assert.match(container.textContent, /Archive Campaign\?/)
    const confirmArch = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Archive Campaign'))[0]
    await React.act(async () => {
      clickEl(confirmArch)
      await flushMicrotasks()
    })
    assert.ok(deleteCalls.includes('/api/campaigns/102?mode=archive'))
    assert.match(container.textContent, /Archived/)
  } finally {
    api.get = origGet
    api.delete = origDelete
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('CampaignCard & CampaignDetail only display delete controls to owner/admin and remove on confirmed delete', async () => {
  const origGet = api.get
  const origDelete = api.delete
  let currentUser = { id: 99, username: 'other_donor', is_admin: false, profile_complete: true }
  const deletedUrls = []

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: currentUser } }
    if (url.startsWith('/api/campaigns/10')) {
      return {
        data: {
          campaign: {
            id: 10, title: 'Owner Pending Aid', description: 'Books for school', goal_amount: 5000, current_amount: 0,
            currency: 'INR', progress: 0, creator_id: 5, creator_name: 'creator5', status: 'pending', is_active: 1,
            donation_count: 0, payment_count: 0, blockchain_count: 0, created_at: '2026-12-20T00:00:00Z',
          },
          donations: [],
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    if (url === '/api/campaigns') {
      return {
        data: [
          { id: 10, title: 'Owner Pending Aid', description: 'Books for school', goal_amount: 5000, current_amount: 0, currency: 'INR', progress: 0, creator_id: 5, creator_name: 'creator5', status: 'approved', is_active: 1, donation_count: 0 },
        ],
      }
    }
    if (url === '/api/payments/config') return { data: { sandbox: true, configured: true, supported_methods: [] } }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.delete = async (url) => {
    deletedUrls.push(url)
    return { data: { message: 'Campaign permanently deleted.', action: 'deleted', campaign_id: 10 } }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)

  // 1. Non-owner / non-admin sees NO delete button on CampaignCard or CampaignDetail
  const root1 = createRoot(container)
  try {
    await React.act(async () => {
      root1.render(React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AuthProvider, null, React.createElement(Campaigns)))))
      await flushMicrotasks()
    })
    assert.equal(findAll(container, (n) => n.tagName === 'BUTTON' && (n.getAttribute('aria-label') || '').includes('Delete campaign')).length, 0)
    await React.act(async () => { root1.unmount() })

    // 2. Logged-in owner sees Delete button on CampaignDetail & confirms deletion
    currentUser = { id: 5, username: 'creator5', is_admin: false, profile_complete: true }
    const root2 = createRoot(container)
    await React.act(async () => {
      root2.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/campaigns/10'] },
          React.createElement(
            ToastProvider,
            null,
            React.createElement(
              AuthProvider,
              null,
              React.createElement(Routes, null, React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) }))
            )
          )
        )
      )
      await flushMicrotasks()
    })

    const detailDelBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete campaign Owner Pending Aid')[0]
    assert.ok(detailDelBtn)
    await React.act(async () => { clickEl(detailDelBtn) })
    const confirmBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Delete Campaign'))[0]
    await React.act(async () => {
      clickEl(confirmBtn)
      await flushMicrotasks()
    })
    assert.deepEqual(deletedUrls, ['/api/campaigns/10'])
    assert.match(container.textContent, /Campaign permanently deleted/)
    await React.act(async () => { root2.unmount() })
  } finally {
    api.get = origGet
    api.delete = origDelete
    DOC.body.removeChild(container)
  }
})

test('AdminPanel enforces Archive before Archived Campaigns UI, exact-title permanent delete, safe anonymization, and refresh persistence', async () => {
  const origGet = api.get
  const origPost = api.post
  const origDelete = api.delete

  let campaignsDb = [
    {
      id: 88, title: 'Admin Target Campaign', creator_name: 'alice', goal_amount: 10000, current_amount: 0,
      currency: 'INR', status: 'pending', is_active: 1, donation_count: 0, total_donation_count: 0,
      payment_count: 0, refund_count: 0, dispute_count: 0, blockchain_count: 0, has_financial_history: false,
      archived_at: null, anonymized_at: null,
    },
    {
      id: 89, title: 'Protected Archived Donor Campaign', creator_name: 'bob', goal_amount: 50000, current_amount: 5000,
      currency: 'INR', status: 'approved', is_active: 0, donation_count: 2, total_donation_count: 2,
      payment_count: 2, refund_count: 1, dispute_count: 1, blockchain_count: 1, has_financial_history: true,
      archived_at: '2026-12-26T09:30:00Z', anonymized_at: null,
    },
  ]
  const postCalls = []
  const deletePayloads = []

  api.get = async (url) => {
    if (url === '/api/admin/stats') {
      return {
        data: {
          total_donations: 2, suspicious_count: 0, total_amount: 5000, avg_amount: 2500, blockchain_count: 1,
          pending_campaigns: campaignsDb.filter((c) => c.status === 'pending' && c.is_active).length,
          archived_campaigns: campaignsDb.filter((c) => !c.is_active).length,
          currently_blocked_users: 0, unread_alerts: 0, pending_risk_events: 0, pending_payments: 0,
          ml: { model_loaded: true, mode: 'IsolationForest' },
        },
      }
    }
    if (url === '/api/admin/campaigns') {
      return { data: campaignsDb.map((c) => ({ ...c })) }
    }
    if (url === '/api/admin/campaigns/archived') {
      return {
        data: campaignsDb
          .filter((c) => !c.is_active)
          .map((c) => ({
            ...c,
            creator_name: c.anonymized_at ? 'Creator anonymized' : c.creator_name,
            can_permanent_delete: !c.is_active && !c.has_financial_history,
          })),
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.post = async (url, body) => {
    postCalls.push({ url, body })
    if (url === '/api/admin/campaigns/88/archive') {
      campaignsDb = campaignsDb.map((c) => (
        c.id === 88 ? { ...c, is_active: 0, archived_at: '2026-12-27T11:00:00Z' } : c
      ))
      return { data: { message: 'Campaign archived.', action: 'archived', campaign_id: 88, is_active: false } }
    }
    if (url === '/api/admin/campaigns/89/anonymize') {
      campaignsDb = campaignsDb.map((c) => (
        c.id === 89
          ? {
              ...c,
              title: 'Archived Campaign #89 (Anonymized)',
              creator_name: 'Creator anonymized',
              anonymized_at: '2026-12-27T11:05:00Z',
              is_anonymized: true,
            }
          : c
      ))
      return { data: { message: 'Personal details anonymized.', action: 'anonymized', campaign_id: 89 } }
    }
    throw new Error(`Unexpected POST ${url}`)
  }

  api.delete = async (url, config) => {
    deletePayloads.push({ url, data: config?.data })
    if (url === '/api/admin/campaigns/88/permanent-delete') {
      campaignsDb = campaignsDb.filter((c) => c.id !== 88)
      return { data: { message: 'Archived campaign #88 and eligible associated records were permanently deleted.', action: 'deleted' } }
    }
    throw new Error(`Unexpected DELETE ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  let root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AdminPanel))))
      await flushMicrotasks()
    })

    // 1. Active campaign in All Campaigns exposes Archive Campaign, NEVER Delete Permanently
    const allCampTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('All Campaigns'))[0]
    await React.act(async () => {
      clickEl(allCampTab)
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Admin Target Campaign/)
    assert.equal(findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Delete Permanently').length, 0)

    // 2. Archiving active campaign requires confirmation and removes it from active list
    const archiveBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Archive campaign Admin Target Campaign')[0]
    assert.ok(archiveBtn)
    await React.act(async () => { clickEl(archiveBtn) })
    assert.match(container.textContent, /Archive Campaign\?/)
    const archiveDialog = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const confirmArchBtn = findAll(archiveDialog, (n) => n.tagName === 'BUTTON' && n.textContent === 'Archive Campaign')[0]
    await React.act(async () => {
      clickEl(confirmArchBtn)
      await flushMicrotasks()
    })
    assert.equal(postCalls[0].url, '/api/admin/campaigns/88/archive')
    assert.doesNotMatch(container.textContent, /Admin Target Campaign/)

    // 3. Switch to Archived Campaigns section -> EVERY archived campaign displays View, Docs & Delete Permanently
    const archivedTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('Archived Campaigns'))[0]
    assert.ok(archivedTab)
    await React.act(async () => {
      clickEl(archivedTab)
      await flushMicrotasks()
    })
    assert.match(container.textContent, /#88/)
    assert.match(container.textContent, /Admin Target Campaign/)
    assert.match(container.textContent, /#89/)
    assert.match(container.textContent, /Protected Archived Donor Campaign/)
    assert.ok(findAll(container, (n) => n.textContent === 'View').length >= 2)
    assert.ok(findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Docs').length >= 2)

    // Mock 409 backend block for protected #89, then allow Anonymize fallback
    const origDeleteMock = api.delete
    api.delete = async (url, config) => {
      deletePayloads.push({ url, data: config?.data })
      if (url === '/api/admin/campaigns/89/permanent-delete') {
        const err = new Error('Protected')
        err.response = {
          status: 409,
          data: {
            error: 'Permanent deletion is blocked because required financial or legal records exist (2 donation(s), 2 payment transaction(s)).',
            code: 'protected_records_exist',
            can_anonymize: true,
          },
        }
        throw err
      }
      return origDeleteMock(url, config)
    }

    const setInputVal = (inputEl, nextVal) => {
      const setter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
      if (setter) setter.call(inputEl, nextVal)
      else inputEl.value = nextVal
      inputEl.dispatchEvent({ type: 'input', bubbles: true, cancelable: true })
      inputEl.dispatchEvent({ type: 'change', bubbles: true, cancelable: true })
    }

    // Protected #89 exposes Delete Permanently -> opens modal -> requires exact title -> backend blocks with explanation & offers Anonymize
    const protPermDelBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete permanently Protected Archived Donor Campaign')[0]
    assert.ok(protPermDelBtn)
    await React.act(async () => { clickEl(protPermDelBtn) })
    assert.match(container.textContent, /Permanently Delete Archived Campaign\?/)
    assert.match(container.textContent, /Retention Check/)

    const protTitleInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'confirm-exact-campaign-title')[0]
    await React.act(async () => {
      setInputVal(protTitleInput, 'Protected Archived Donor Campaign')
    })
    const permDialog0 = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const permSubmit0 = findAll(permDialog0, (n) => n.tagName === 'BUTTON' && n.textContent === 'Delete Permanently')[0]
    await React.act(async () => {
      clickEl(permSubmit0)
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Permanent deletion is blocked because required financial or legal records exist/)
    assert.match(container.textContent, /Safe alternative \(Anonymize Personal Data\)/)

    // Complete safe Anonymize Personal Data on #89
    const anonDialog = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const anonInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'confirm-exact-campaign-title')[0]
    await React.act(async () => {
      setInputVal(anonInput, 'Protected Archived Donor Campaign')
    })
    const anonSubmit = findAll(anonDialog, (n) => n.tagName === 'BUTTON' && n.textContent === 'Anonymize Personal Data')[0]
    await React.act(async () => {
      clickEl(anonSubmit)
      await flushMicrotasks()
    })
    assert.ok(postCalls.some((c) => c.url === '/api/admin/campaigns/89/anonymize' && c.body?.confirm_title === 'Protected Archived Donor Campaign'))
    assert.match(container.textContent, /Creator anonymized/)

    // 4. Eligible #88 Delete Permanently requires exact-title input before button enables
    const permDelBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete permanently Admin Target Campaign')[0]
    assert.ok(permDelBtn)
    await React.act(async () => { clickEl(permDelBtn) })
    const titleInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'confirm-exact-campaign-title')[0]
    const permDialog = () => findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const submitPermDel = () => findAll(permDialog(), (n) => n.tagName === 'BUTTON' && n.textContent === 'Delete Permanently')[0]

    // Wrong partial text keeps button disabled and shows character-for-character mismatch message
    await React.act(async () => {
      setInputVal(titleInput, 'Admin Target')
    })
    assert.equal(submitPermDel().disabled, true)
    assert.match(container.textContent, /Title must match/)

    // Exact title enables and executes permanent delete
    await React.act(async () => {
      setInputVal(titleInput, 'Admin Target Campaign')
    })
    assert.equal(submitPermDel().disabled, false)
    await React.act(async () => {
      clickEl(submitPermDel())
      await flushMicrotasks()
    })
    assert.ok(deletePayloads.some((p) => p.url === '/api/admin/campaigns/88/permanent-delete' && p.data?.confirm_title === 'Admin Target Campaign'))
    assert.doesNotMatch(container.textContent, /Admin Target Campaign/)

    // 5. Simulate page refresh (unmount & remount AdminPanel) -> #88 remains gone, #89 remains archived cleanly!
    await React.act(async () => { root.unmount() })
    root = createRoot(container)
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AdminPanel))))
      await flushMicrotasks()
    })
    const archivedTabAfter = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent.startsWith('Archived Campaigns'))[0]
    await React.act(async () => {
      clickEl(archivedTabAfter)
      await flushMicrotasks()
    })
    assert.doesNotMatch(container.textContent, /Admin Target Campaign/)
    assert.match(container.textContent, /Archived Campaign #89 \(Anonymized\)/)
  } finally {
    api.get = origGet
    api.post = origPost
    api.delete = origDelete
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('Dashboard My Campaigns shows View, Docs, and Delete Permanently for admin on already-archived Campaign ID 2 (AI plantetion) and never for active campaigns', async () => {
  const origGet = api.get
  const origDelete = api.delete
  let permRequests = []

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 1, username: 'admin_sudeep', email: 'admin@example.com', is_admin: true, profile_complete: true } } }
    if (url === '/api/campaigns/mine') {
      return {
        data: [
          {
            id: 2, title: 'AI plantetion', description: 'Already archived before feature.', goal_amount: 1000000, current_amount: 500,
            currency: 'INR', progress: 0.1, donation_count: 1, total_donation_count: 1, payment_count: 1, refund_count: 0, dispute_count: 0,
            document_count: 0, blockchain_count: 0, has_financial_history: true, status: 'approved', is_active: 0, archived_at: null,
          },
          {
            id: 3, title: 'Education Fund Active', description: 'Live campaign.', goal_amount: 50000, current_amount: 0,
            currency: 'INR', progress: 0, donation_count: 0, total_donation_count: 0, payment_count: 0, status: 'approved', is_active: 1, archived_at: null,
          },
        ],
      }
    }
    if (url === '/api/donations/mine' || url === '/api/payments/mine' || url === '/api/notifications' || url === '/api/stats') return { data: [] }
    if (url === '/api/payments/config') return { data: { sandbox: true } }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.delete = async (url, config) => {
    permRequests.push({ url, data: config?.data })
    const err = new Error('Protected')
    err.response = {
      status: 409,
      data: {
        error: 'Permanent deletion is blocked because required financial or legal records exist (1 donation(s), 1 payment transaction(s)).',
        code: 'protected_records_exist',
        can_anonymize: true,
      },
    }
    throw err
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/dashboard?tab=My+Campaigns'] },
          React.createElement(ToastProvider, null, React.createElement(AuthProvider, null, React.createElement(Dashboard)))
        )
      )
      await flushMicrotasks()
    })

    // AI plantetion (#2) shows Archived badge, View, Docs, and Delete Permanently; active #3 does NOT show Delete Permanently
    assert.match(container.textContent, /AI plantetion/)
    assert.match(container.textContent, /Archived/)
    assert.ok(findAll(container, (n) => n.textContent === 'View').length >= 2)
    assert.ok(findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Supporting documents for AI plantetion').length === 1)
    assert.equal(findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete permanently Education Fund Active').length, 0)

    const permBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Delete permanently AI plantetion')[0]
    assert.ok(permBtn)
    await React.act(async () => { clickEl(permBtn) })
    assert.match(container.textContent, /Permanently Delete Archived Campaign\?/)

    const titleInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'confirm-exact-campaign-title')[0]
    const setter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
    await React.act(async () => {
      if (setter) setter.call(titleInput, 'AI plantetion')
      else titleInput.value = 'AI plantetion'
      titleInput.dispatchEvent({ type: 'input', bubbles: true, cancelable: true })
      titleInput.dispatchEvent({ type: 'change', bubbles: true, cancelable: true })
    })
    const dialog = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const submitBtn = findAll(dialog, (n) => n.tagName === 'BUTTON' && n.textContent === 'Delete Permanently')[0]
    await React.act(async () => {
      clickEl(submitBtn)
      await flushMicrotasks()
    })

    assert.equal(permRequests[0].url, '/api/admin/campaigns/2/permanent-delete')
    assert.equal(permRequests[0].data.confirm_title, 'AI plantetion')
    assert.match(container.textContent, /1 donation\(s\), 1 payment transaction\(s\)/)
    assert.match(container.textContent, /AI plantetion/)
  } finally {
    api.get = origGet
    api.delete = origDelete
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
