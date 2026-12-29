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
    this.type = this.tagName === 'INPUT' ? 'text' : ''
    this.disabled = false
    this.files = []
  }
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

const sessionStore = new Map()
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
globalThis.location = { href: 'http://localhost:5173/create-campaign', origin: 'http://localhost:5173', pathname: '/create-campaign', search: '', hash: '' }
globalThis.addEventListener = (type, fn) => DOC.addEventListener(type, fn)
globalThis.removeEventListener = (type, fn) => DOC.removeEventListener(type, fn)
globalThis.sessionStorage = {
  getItem: (k) => sessionStore.get(k) ?? null,
  setItem: (k, v) => sessionStore.set(k, String(v)),
  removeItem: (k) => sessionStore.delete(k),
}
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
const { default: v2Api, setV2Token, clearV2Token } = await import('../src/services/v2Api.ts')
const { AuthProvider } = await import('../src/context/AuthContext.jsx')
const { ToastProvider } = await import('../src/components/ui/ToastProvider.tsx')
const { default: CreateCampaign } = await import('../src/pages/CreateCampaign.jsx')
const { default: CampaignDocumentUploader } = await import('../src/components/wizard/CampaignDocumentUploader.tsx')
const tp = await import('../src/utils/transparencyPlan.ts')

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

function setInputValue(input, value) {
  const valueSetter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
  if (valueSetter) valueSetter.call(input, value)
  else input.value = value
  input.dispatchEvent(makeEvent('input'))
  input.dispatchEvent(makeEvent('change'))
}

async function flushMicrotasks() {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('Transparency utilities test exact goal, < goal, > goal, invalid/empty/duplicate allocations, invalid dates & merge', () => {
  const goal = 50000
  const less = tp.calculateAllocationStats([{ id: '1', expense_name: 'Panels', amount: 30000 }], goal)
  assert.equal(less.totalAllocated, 30000)
  assert.equal(less.remainingAmount, 20000)
  assert.equal(less.exceedsGoal, false)
  assert.equal(less.exactMatch, false)

  const exact = tp.calculateAllocationStats(
    [{ id: '1', expense_name: 'Panels', amount: 30000 }, { id: '2', expense_name: 'Labor', amount: 20000 }],
    goal,
  )
  assert.equal(exact.totalAllocated, 50000)
  assert.equal(exact.remainingAmount, 0)
  assert.equal(exact.exactMatch, true)
  assert.equal(exact.exceedsGoal, false)

  const over = tp.calculateAllocationStats([{ id: '1', expense_name: 'All', amount: 65000 }], goal)
  assert.equal(over.exceedsGoal, true)
  assert.equal(over.overAmount, 15000)

  // Validation: empty expense name, invalid amount (<=0 / NaN), duplicate name
  assert.equal(tp.validateAllocationInput('', 1000, []).valid, false)
  assert.equal(tp.validateAllocationInput('Panels', 0, []).valid, false)
  assert.equal(tp.validateAllocationInput('Panels', -500, []).valid, false)
  assert.equal(tp.validateAllocationInput('Panels', 'abc', []).valid, false)
  assert.equal(
    tp.validateAllocationInput('panels', 500, [{ id: 'a1', expense_name: 'Panels', amount: 1000 }]).valid,
    false,
  )
  assert.equal(
    tp.validateAllocationInput('Panels', 1500, [{ id: 'a1', expense_name: 'Panels', amount: 1000 }], 'a1').valid,
    true,
  )

  // Milestones: invalid date checks & chronological ordering
  assert.equal(tp.validateMilestoneInput('Phase 1', '2026-02-30').valid, false)
  assert.equal(tp.validateMilestoneInput('Phase 1', 'not-a-date').valid, false)
  assert.equal(tp.validateMilestoneInput('Phase 1', '2027-03-15', 'Install').valid, true)
  const sorted = tp.sortMilestonesChronologically([
    { id: '2', title: 'Later', target_date: '2027-05-01', description: '' },
    { id: '1', title: 'First', target_date: '2027-01-15', description: '' },
  ])
  assert.deepEqual(sorted.map((m) => m.title), ['First', 'Later'])

  // Non-duplicating merge preserves original story and distinguishes editable summary
  const merged1 = tp.mergeDescriptionWithBreakdown('Original story here.', '• Panels: ₹30,000')
  const merged2 = tp.mergeDescriptionWithBreakdown(merged1, '• Panels: ₹50,000')
  assert.equal(merged2.split(tp.BREAKDOWN_START).length - 1, 1)
  assert.match(merged2, /^Original story here\./)
  assert.match(merged2, /₹50,000/)
  assert.doesNotMatch(merged2, /₹30,000/)
})

test('Interactive CreateCampaign Step 2 handles allocations/milestones, warning > goal, step nav & draft restore', async () => {
  sessionStore.clear()
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 1, username: 'creator1', is_admin: false, profile_complete: true } } }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root1 = createRoot(container)
  try {
    await React.act(async () => {
      root1.render(React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AuthProvider, null, React.createElement(CreateCampaign)))))
      await flushMicrotasks()
    })

    setInputValue(findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'campaign-title')[0], 'Clean Borewell')
    setInputValue(findAll(container, (n) => n.tagName === 'TEXTAREA' && n.getAttribute('id') === 'campaign-description')[0], 'Clean water access project story.')
    setInputValue(findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'campaign-goal')[0], '10000')

    await React.act(async () => {
      findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Next: Transparency Plan'))[0].dispatchEvent(makeEvent('click'))
    })

    // Invalid empty/negative allocation error message
    const expName = () => findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'alloc-expense-name')[0]
    const expAmt = () => findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'alloc-amount')[0]
    const addAlloc = () => findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Allocation'))[0]

    await React.act(async () => {
      setInputValue(expName(), '')
      setInputValue(expAmt(), '-50')
      addAlloc().dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Expense name must be between 2 and 120 characters/)

    // Add allocation exceeding ₹10,000 goal -> shows over-budget warning!
    await React.act(async () => {
      setInputValue(expName(), 'Submersible Pump')
      setInputValue(expAmt(), '12000')
      addAlloc().dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /exceed your Step 1 goal \(₹10,000\) by ₹2,000/)

    // Remove and re-add exact allocation ₹10,000 -> shows 100% Allocated
    await React.act(async () => {
      findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Remove allocation Submersible Pump')[0].dispatchEvent(makeEvent('click'))
    })
    await React.act(async () => {
      setInputValue(expName(), 'Submersible Pump')
      setInputValue(expAmt(), '10000')
      addAlloc().dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /100% Allocated/)

    // Invalid milestone date error -> then valid milestone
    const msTitle = () => findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'milestone-title')[0]
    const msDate = () => findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'milestone-date')[0]
    const addMs = () => findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Milestone'))[0]

    await React.act(async () => {
      setInputValue(msTitle(), 'Drill Well')
      setInputValue(msDate(), '2026-02-31')
      addMs().dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /valid milestone completion date/)

    await React.act(async () => {
      setInputValue(msTitle(), 'Drill Well')
      setInputValue(msDate(), '2027-04-01')
      addMs().dispatchEvent(makeEvent('click'))
    })

    // Add Breakdown without overwriting original story, then navigate Step 2 -> Step 1 -> Step 2 (state preserved!)
    await React.act(async () => {
      findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Breakdown to Description'))[0].dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Clean water access project story\./)
    assert.match(container.textContent, /Generated Transparency Summary/)

    await React.act(async () => {
      findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === '← Back')[0].dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Step 1 of 3/)

    await React.act(async () => {
      findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Next: Transparency Plan'))[0].dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Submersible Pump/)
    assert.match(container.textContent, /Drill Well/)

    await React.act(async () => { root1.unmount() })

    // Remount fresh component -> draft is restored automatically from sessionStorage!
    const root2 = createRoot(container)
    await React.act(async () => {
      root2.render(React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AuthProvider, null, React.createElement(CreateCampaign)))))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Restored your saved campaign draft cleanly/)
    assert.match(container.textContent, /Submersible Pump/)
    assert.match(container.textContent, /Drill Well/)
    await React.act(async () => { root2.unmount() })
  } finally {
    sessionStore.clear()
    api.get = origGet
    DOC.body.removeChild(container)
  }
})

test('CampaignDocumentUploader handles FastAPI offline state, upload validation, real upload & OCR failure status', async () => {
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  clearV2Token()

  // 1. When FastAPI v2 is offline -> shows honest offline message (zero fake uploads)
  v2Api.get = async (url) => {
    if (url === '/api/v2/health') throw new Error('Connection refused')
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root1 = createRoot(container)
  try {
    await React.act(async () => {
      root1.render(React.createElement(CampaignDocumentUploader, { campaignId: 42, campaignTitle: 'Solar Grid' }))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /FastAPI v2 document service is not connected right now/)
    assert.equal(findAll(container, (n) => n.tagName === 'INPUT' && n.type === 'file').length, 0)
    await React.act(async () => { root1.unmount() })

    // 2. When online + authenticated -> validates file type, uploads cleanly, and surfaces OCR Failed status honestly
    setV2Token('valid-creator-v2-jwt')
    v2Api.get = async (url) => {
      if (url === '/api/v2/health') return { status: 200, data: { status: 'ok' } }
      if (url === '/api/v2/campaigns/42/documents') {
        return {
          status: 200,
          data: {
            campaign_id: 42,
            count: 1,
            items: [
              {
                id: 9,
                campaign_id: 42,
                uploaded_by: 1,
                original_filename: 'blurry_invoice.pdf',
                mime_type: 'application/pdf',
                file_size_bytes: 2048,
                sha256_hash: 'a'.repeat(64),
                ocr_status: 'failed',
                latest_finding: { id: 3, document_id: 9, campaign_id: 42, review_status: 'uncertain', mismatch_flagged: false },
              },
            ],
          },
        }
      }
      throw new Error(`Unexpected GET ${url}`)
    }
    v2Api.post = async (url) => {
      if (url === '/api/v2/campaigns/42/documents') {
        return {
          status: 202,
          data: {
            document_id: 9,
            campaign_id: 42,
            original_filename: 'vendor_quote.pdf',
            mime_type: 'application/pdf',
            file_size_bytes: 2048,
            sha256_hash: 'a'.repeat(64),
            ocr_status: 'pending',
            queue_status: 'queued',
          },
        }
      }
      throw new Error(`Unexpected POST ${url}`)
    }

    const root2 = createRoot(container)
    await React.act(async () => {
      root2.render(React.createElement(CampaignDocumentUploader, { campaignId: 42, campaignTitle: 'Solar Grid' }))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /OCR: failed/)
    assert.match(container.textContent, /OCR extraction failed\. Manual administrator review is required\./)
    assert.match(container.textContent, /never automatically verifying or approving a campaign/)

    const fileInput = findAll(container, (n) => n.tagName === 'INPUT' && n.type === 'file')[0]
    fileInput.files = [{ name: 'malware.exe', size: 512, type: 'application/x-msdownload' }]
    await React.act(async () => {
      fileInput.dispatchEvent(makeEvent('change'))
    })
    assert.match(container.textContent, /Unsupported file type/)

    fileInput.files = [{ name: 'vendor_quote.pdf', size: 2048, type: 'application/pdf' }]
    await React.act(async () => {
      fileInput.dispatchEvent(makeEvent('change'))
    })
    const uploadForm = findAll(container, (n) => n.tagName === 'FORM')[0]
    await React.act(async () => {
      uploadForm.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /vendor_quote\.pdf uploaded securely/)
    await React.act(async () => { root2.unmount() })
  } finally {
    clearV2Token()
    sessionStore.clear()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    DOC.body.removeChild(container)
  }
})
