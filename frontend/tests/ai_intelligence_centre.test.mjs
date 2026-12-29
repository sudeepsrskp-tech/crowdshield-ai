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
globalThis.location = { href: 'http://localhost:5173/admin/investigations', origin: 'http://localhost:5173', pathname: '/admin/investigations', search: '', hash: '' }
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
const { default: InvestigationWorkbench } = await import('../src/components/InvestigationWorkbench.tsx')
const { ToastProvider } = await import('../src/components/ui/ToastProvider.tsx')
const { default: v2Api, getV2Token, setV2Token, clearV2Token } = await import('../src/services/v2Api.ts')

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
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('InvestigationWorkbench password eye toggle works when disconnected and supports doc upload, LLM briefing, and module tabs when connected', async () => {
  clearV2Token()
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  const postCalls = []

  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/campaigns/1/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 1, campaign_title: 'Solar Pump', unique_donors: 2, donation_count: 3, total_inr: 40000,
          connected_component_nodes: 3, donor_concentration_ratio: 0.72, self_donation_count: 1, self_donation_inr: 15000,
          shared_donor_campaigns: [], graph_signals: ['HIGH_DONOR_CONCENTRATION'], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/1/documents') return { status: 200, data: { campaign_id: 1, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=1') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') {
      return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Inclusion only.' } }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=1') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          count: 1,
          items: [
            {
              id: 5,
              donation_id: 10,
              campaign_id: 1,
              chain_id: 11155111,
              contract_address: '0x1234567890abcdef1234567890abcdef12345678',
              tx_hash: '0x' + 'a'.repeat(64),
              block_number: null,
              event_name: 'DonationStored',
              verification_status: 'pending',
              verified_at: null,
              created_at: '2026-12-26T09:00:00Z',
              etherscan_url: 'https://sepolia.etherscan.io/tx/0x' + 'a'.repeat(64),
            },
          ],
          disclaimer: '',
        },
      }
    }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url, body) => {
    postCalls.push(url)
    if (url === '/api/v2/campaigns/1/documents') {
      assert.ok(body)
      return {
        status: 202,
        data: {
          document_id: 99, campaign_id: 1, original_filename: 'vendor_quote.pdf', mime_type: 'application/pdf',
          file_size_bytes: 1024, sha256_hash: 'a'.repeat(64), ocr_status: 'pending', queue_status: 'queued',
        },
      }
    }
    if (url === '/api/v2/admin/llm/briefing') {
      return {
        status: 200,
        data: {
          campaign_id: 1, provider: 'openai', model: 'gpt-4o-mini', temperature: 0.1,
          prompt_tokens_estimated: 320, was_truncated: false, untrusted_directive_detected: true,
          briefing: {
            evidence_summary: 'Donor concentration is 72% with one missing quote.',
            cited_facts: ['Donor concentration 72%'],
            missing_evidence_gaps: ['Signed vendor invoice'],
            uncertainties: ['Uncalibrated screening score'],
            recommended_admin_checks: ['Verify vendor GST registration'],
            contains_untrusted_directives: true, grounded: true, human_review_required: true,
          },
          disclaimer: 'Human admin decision is final.',
        },
      }
    }
    throw new Error(`Unexpected v2 POST ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    // 1. Disconnected login box includes working PasswordField eye icon
    await React.act(async () => {
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 1 })))
      await flushMicrotasks()
    })
    const pwInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'v2-admin-password')[0]
    const pwToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'v2-admin-password')[0]
    assert.ok(pwInput && pwToggle)
    assert.equal(pwInput.type, 'password')
    await React.act(async () => {
      pwToggle.dispatchEvent(makeEvent('click'))
    })
    assert.equal(pwInput.type, 'text')
    await React.act(async () => { root.unmount() })

    // 2. Connected workbench renders RiskGauge + section filter pills + upload + LLM briefing
    setV2Token('mock-v2-admin-jwt')
    const root2 = createRoot(container)
    await React.act(async () => {
      root2.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 1 })))
      await flushMicrotasks()
    })

    assert.match(container.textContent, /72%/)
    assert.match(container.textContent, /Top Donor Concentration Ratio/)

    // Module filter tab isolates Documents & OCR section cleanly
    const docsTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'Documents & OCR')[0]
    await React.act(async () => {
      docsTab.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Private Supporting Documents/)
    assert.doesNotMatch(container.textContent, /Sepolia Blockchain Receipt Verification/)

    // Switch to RAG & Briefing tab and generate bounded LLM briefing
    const ragTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'RAG & Briefing')[0]
    await React.act(async () => {
      ragTab.dispatchEvent(makeEvent('click'))
    })
    const briefBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Generate Bounded Briefing')[0]
    await React.act(async () => {
      briefBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.ok(postCalls.includes('/api/v2/admin/llm/briefing'))
    assert.match(container.textContent, /Verify vendor GST registration/)
    assert.match(container.textContent, /Injection instructions inside campaign content were ignored safely/)

    await React.act(async () => { root2.unmount() })
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench clears expired v2 token and returns to sign-in prompt on HTTP 401', async () => {
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  setV2Token('expired-jwt-token')

  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/campaigns/1/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 1, campaign_title: 'Solar Pump', unique_donors: 1, donation_count: 1, total_inr: 1000,
          connected_component_nodes: 2, donor_concentration_ratio: 0.5, self_donation_count: 0, self_donation_inr: 0,
          shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/1/documents') return { status: 200, data: { campaign_id: 1, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=1') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') {
      return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Inclusion only.' } }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=1') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          count: 1,
          items: [
            {
              id: 5,
              donation_id: 10,
              campaign_id: 1,
              chain_id: 11155111,
              contract_address: '0x1234567890abcdef1234567890abcdef12345678',
              tx_hash: '0x' + 'a'.repeat(64),
              block_number: null,
              event_name: 'DonationStored',
              verification_status: 'pending',
              verified_at: null,
              created_at: '2026-12-26T09:00:00Z',
              etherscan_url: 'https://sepolia.etherscan.io/tx/0x' + 'a'.repeat(64),
            },
          ],
          disclaimer: '',
        },
      }
    }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url) => {
    if (url === '/api/v2/admin/rag/query') {
      const err = new Error('Unauthorized')
      err.response = { status: 401, data: { error: 'Authentication token has expired' } }
      throw err
    }
    throw new Error(`Unexpected v2 POST ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 1 })))
      await flushMicrotasks()
    })

    const askRagBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Ask Grounded RAG (LLM)')[0]
    assert.ok(askRagBtn)

    await React.act(async () => {
      askRagBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    assert.equal(getV2Token(), '')
    assert.match(container.textContent, /Connect FastAPI v2 AI Investigation Session/)
    assert.match(container.textContent, /Authentication token has expired/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench disables Use LLM Summary cleanly when unconfigured and runs LangGraph offline without 503', async () => {
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  const postedPayloads = []
  setV2Token('valid-v2-admin-jwt')

  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/llm/status') {
      return {
        status: 200,
        data: {
          provider: 'openai',
          model: 'gpt-4o-mini',
          embedding_model: 'text-embedding-3-small',
          configured: false,
          temperature: 0.1,
          max_input_tokens: 3000,
          max_output_tokens: 700,
          timeout_seconds: 20,
          configuration_message: "LLM provider 'openai' is not configured yet. Set LLM_API_KEY in backend/.env.",
          tool_schemas_defined: 2,
        },
      }
    }
    if (url === '/api/v2/admin/campaigns/1/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 1, campaign_title: 'Solar Pump', unique_donors: 1, donation_count: 1, total_inr: 1000,
          connected_component_nodes: 2, donor_concentration_ratio: 0.5, self_donation_count: 0, self_donation_inr: 0,
          shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/1/documents') return { status: 200, data: { campaign_id: 1, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=1') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') {
      return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Inclusion only.' } }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=1') {
      return {
        status: 200,
        data: {
          campaign_id: 1,
          count: 1,
          items: [
            {
              id: 5,
              donation_id: 10,
              campaign_id: 1,
              chain_id: 11155111,
              contract_address: '0x1234567890abcdef1234567890abcdef12345678',
              tx_hash: '0x' + 'a'.repeat(64),
              block_number: null,
              event_name: 'DonationStored',
              verification_status: 'pending',
              verified_at: null,
              created_at: '2026-12-26T09:00:00Z',
              etherscan_url: 'https://sepolia.etherscan.io/tx/0x' + 'a'.repeat(64),
            },
          ],
          disclaimer: '',
        },
      }
    }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url, body) => {
    postedPayloads.push({ url, body })
    if (url === '/api/v2/admin/investigations/run') {
      assert.equal(body.use_llm_synthesis, false)
      return {
        status: 200,
        data: {
          id: 77,
          campaign_id: 1,
          requested_by: 1,
          status: 'draft_ready',
          summary: 'Deterministic offline LangGraph draft completed.',
          evidence_items: [],
          open_questions: ['Upload vendor quote PDF'],
          uncertainty_notes: 'Missing documentary proof.',
          human_decision: 'pending',
          decision_notes: null,
          decided_by: null,
          created_at: '2026-12-26T10:00:00Z',
          decided_at: null,
          step_trace: ['collect_campaign_and_donations', 'compile_human_review_draft'],
          route_branch: 'missing_or_uncertain_evidence',
          untrusted_directive_detected: false,
          used_llm_synthesis: false,
          human_review_required: true,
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
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 1 })))
      await flushMicrotasks()
    })

    const llmCheckbox = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('aria-label') === 'Use LLM Summary')[0]
    assert.ok(llmCheckbox)
    assert.equal(llmCheckbox.disabled, true)
    assert.match(container.textContent, /Optional LLM summary is offline/)
    assert.match(container.textContent, /Ethereum Sepolia RPC is not configured yet/)

    const askRagBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Ask Grounded RAG (LLM)')[0]
    const briefBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Generate Bounded Briefing')[0]
    const verifyBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Verify Receipt')[0]
    assert.equal(askRagBtn.disabled, true)
    assert.equal(briefBtn.disabled, true)
    assert.equal(verifyBtn.disabled, true)

    const runBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Run Investigation Agent')[0]
    assert.ok(runBtn)
    await React.act(async () => {
      runBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    assert.equal(postedPayloads.length, 1)
    assert.equal(postedPayloads[0].url, '/api/v2/admin/investigations/run')
    assert.equal(postedPayloads[0].body.use_llm_synthesis, false)
    assert.match(container.textContent, /Deterministic offline LangGraph draft completed/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench displays Indexing Summary metrics, zero-chunk status_note, and Books and notebooks evidence', async () => {
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  setV2Token('mock-v2-admin-jwt')

  let indexedYet = false
  const searchBodies = []

  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/llm/status') return { status: 200, data: { configured: true, provider: 'openai', model: 'gpt-4o-mini', configuration_message: null } }
    if (url === '/api/v2/admin/campaigns/3/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 3, campaign_title: 'Help Underprivileged Students Continue Their Education', unique_donors: 0, donation_count: 0, total_inr: 0,
          connected_component_nodes: 1, donor_concentration_ratio: 0, self_donation_count: 0, self_donation_inr: 0,
          shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/3/documents') {
      return {
        status: 200,
        data: {
          campaign_id: 3,
          count: 1,
          items: [
            {
              document: {
                id: 3, campaign_id: 3, original_filename: 'crowdshield_education_ocr_sample.pdf',
                mime_type: 'application/pdf', file_size_bytes: 2048, sha256_hash: 'c'.repeat(64),
                ocr_status: 'completed', created_at: '2026-12-26T10:00:00Z',
              },
              latest_finding: {
                id: 3, document_id: 3, extracted_amount: 15000, extracted_currency: 'INR',
                extracted_date: null, extracted_issuer: null, confidence_score: 0.92,
                contains_untrusted_directive: false, review_status: 'pending_review',
                reviewer_notes: null, created_at: '2026-12-26T10:00:00Z',
              },
            },
          ],
        },
      }
    }
    if (url === '/api/v2/admin/investigations?campaign_id=3') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') {
      return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Inclusion only.' } }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=3') return { status: 200, data: { campaign_id: 3, count: 0, items: [], disclaimer: '' } }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url, body) => {
    if (url === '/api/v2/admin/rag/index') {
      indexedYet = true
      return {
        status: 200,
        data: {
          campaign_id: 3,
          documents_indexed: 1,
          documents_processed: 3,
          chunks_created: 3,
          embeddings_generated: 3,
          chunks_stored: 3,
          failed_documents: 2,
          failed_document_details: [
            { document_id: 1, filename: 'broken_scan.pdf', ocr_status: 'failed', reason: 'OCR failed.' },
            { document_id: 2, filename: 'empty_scan.pdf', ocr_status: 'completed', reason: 'No extractable text.' },
          ],
          embedding_backend: 'local-hash-384',
          skipped_unready_documents: 2,
          untrusted_directive_chunks: 0,
        },
      }
    }
    if (url === '/api/v2/admin/rag/search') {
      searchBodies.push(body)
      if (!indexedYet) {
        return {
          status: 200,
          data: {
            campaign_id: 3,
            query: body.query,
            embedding_backend: 'local-hash-384',
            total_chunks_searched: 0,
            has_sufficient_evidence: false,
            indexed_documents_count: 0,
            unindexed_completed_documents: 1,
            status_note: '1 completed OCR document(s) are not indexed yet. Click "Index Campaign Docs" first.',
            citations: [],
          },
        }
      }
      return {
        status: 200,
        data: {
          campaign_id: 3,
          query: body.query,
          embedding_backend: 'local-hash-384',
          total_chunks_searched: 3,
          has_sufficient_evidence: true,
          indexed_documents_count: 1,
          unindexed_completed_documents: 0,
          status_note: null,
          citations: [
            {
              chunk_id: 2,
              document_id: 3,
              campaign_id: 3,
              chunk_index: 0,
              original_filename: 'crowdshield_education_ocr_sample.pdf',
              chunk_text: 'Student Support Breakdown: Books and notebooks: ₹15,000',
              similarity: 0.361,
              contains_untrusted_directive: false,
              finding_review_status: 'pending_review',
            },
          ],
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
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 3 })))
      await flushMicrotasks()
    })

    // Switch to RAG & Briefing tab and enter the books & notebooks query
    const ragTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'RAG & Briefing')[0]
    await React.act(async () => {
      ragTab.dispatchEvent(makeEvent('click'))
    })
    const queryInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('aria-label') === 'RAG evidence query')[0]
    assert.ok(queryInput)
    await React.act(async () => {
      const setter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
      if (setter) setter.call(queryInput, 'What is the cost of books and notebooks?')
      else queryInput.value = 'What is the cost of books and notebooks?'
      queryInput.dispatchEvent(makeEvent('input'))
      queryInput.dispatchEvent(makeEvent('change'))
    })

    // Before indexing: 0 chunks shows clear status_note guidance
    const searchBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Search Chunks (Offline)')[0]
    await React.act(async () => {
      searchBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.equal(searchBodies[0].query, 'What is the cost of books and notebooks?')
    assert.match(container.textContent, /Searched 0 campaign-authorized chunks \(local-hash-384\)/)
    assert.match(container.textContent, /1 completed OCR document\(s\) are not indexed yet/)

    // Click Index Campaign Docs and verify Indexing Summary card displays all 5 counts
    const indexBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Index Campaign Docs')[0]
    await React.act(async () => {
      indexBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    const summaryRegion = findAll(container, (n) => n.getAttribute?.('aria-label') === 'RAG Indexing Summary')[0]
    assert.ok(summaryRegion)
    assert.match(summaryRegion.textContent, /Documents processed.*3/)
    assert.match(summaryRegion.textContent, /Chunks created.*3/)
    assert.match(summaryRegion.textContent, /Embeddings generated.*3/)
    assert.match(summaryRegion.textContent, /Chunks stored.*3/)
    assert.match(summaryRegion.textContent, /Failed documents.*2/)
    assert.match(summaryRegion.textContent, /broken_scan\.pdf/)

    // Re-search after indexing displays Books and notebooks evidence
    await React.act(async () => {
      searchBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Searched 3 campaign-authorized chunks \(local-hash-384\)/)
    assert.match(container.textContent, /Books and notebooks: ₹15,000/)
    assert.match(container.textContent, /crowdshield_education_ocr_sample\.pdf/)

    // Quota exhaustion from Generate Bounded Briefing displays actionable message inline in Section 3 without breaking offline search
    const origPostAfterSearch = v2Api.post
    v2Api.post = async (url, body) => {
      if (url === '/api/v2/admin/llm/briefing') {
        const err = new Error('Quota exceeded')
        err.response = {
          status: 503,
          data: {
            code: 'llm_quota_exceeded',
            error: 'LLM provider quota or API credits are exhausted. Add credits or switch to offline RAG search.',
          },
        }
        throw err
      }
      return origPostAfterSearch(url, body)
    }
    const briefBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Generate Bounded Briefing')[0]
    await React.act(async () => {
      briefBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /LLM provider quota or API credits are exhausted/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench shows Clear Investigation only for completed/reviewed cases and requires confirmation', async () => {
  const origV2Get = v2Api.get
  const origV2Delete = v2Api.delete
  setV2Token('mock-v2-admin-jwt')

  let investigations = [
    {
      id: 21,
      campaign_id: 9,
      requested_by: 1,
      status: 'draft_ready',
      summary: 'Pending draft investigation should NOT expose clear button yet.',
      evidence_items: [],
      open_questions: [],
      uncertainty_notes: null,
      human_decision: 'pending',
      decision_notes: null,
      decided_by: null,
      created_at: '2026-12-27T10:00:00Z',
      step_trace: [],
      untrusted_directive_detected: false,
      used_llm_synthesis: false,
      human_review_required: true,
      disclaimer: 'Leads only.',
    },
    {
      id: 22,
      campaign_id: 9,
      requested_by: 1,
      status: 'completed',
      summary: 'Completed investigation ready for safe cleanup.',
      evidence_items: [],
      open_questions: [],
      uncertainty_notes: null,
      human_decision: 'approved',
      decision_notes: 'Reviewed invoices',
      decided_by: 1,
      created_at: '2026-12-27T10:05:00Z',
      decided_at: '2026-12-27T10:10:00Z',
      step_trace: [],
      untrusted_directive_detected: false,
      used_llm_synthesis: false,
      human_review_required: true,
      disclaimer: 'Leads only.',
    },
  ]
  const deletedUrls = []

  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/llm/status') return { status: 200, data: { configured: false, provider: 'gemini', model: 'gemini-2.5-flash', configuration_message: null } }
    if (url === '/api/v2/admin/campaigns/9/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 9, campaign_title: 'Solar Clinic', unique_donors: 1, donation_count: 1, total_inr: 5000,
          connected_component_nodes: 1, donor_concentration_ratio: 1, self_donation_count: 0, self_donation_inr: 0,
          shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/9/documents') return { status: 200, data: { campaign_id: 9, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=9') return { status: 200, data: { count: investigations.length, items: investigations } }
    if (url === '/api/v2/blockchain/status') {
      return { status: 200, data: { enabled: false, rpc_configured: false, contract_configured: false, web3_available: true, chain_id: 11155111, network: 'Sepolia Testnet', etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: [], abi_events: [], disclaimer: 'Inclusion only.' } }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=9') return { status: 200, data: { campaign_id: 9, count: 0, items: [], disclaimer: '' } }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.delete = async (url) => {
    deletedUrls.push(url)
    investigations = investigations.filter((x) => x.id !== 22)
    return {
      status: 200,
      data: {
        message: 'Investigation #22 and its generated results were permanently cleared.',
        investigation_id: 22,
        campaign_id: 9,
      },
    }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 9 })))
      await flushMicrotasks()
    })

    const agentTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'LangGraph Agent')[0]
    await React.act(async () => { agentTab.dispatchEvent(makeEvent('click')) })

    // Only completed case #22 gets Clear Investigation button (not pending draft #21)
    const clearButtons = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Clear Investigation')
    assert.equal(clearButtons.length, 1)

    await React.act(async () => { clearButtons[0].dispatchEvent(makeEvent('click')) })
    assert.match(container.textContent, /Are you sure you want to permanently clear this investigation and its generated results\?/)

    // Cancel leaves list intact
    const cancelBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Cancel')[0]
    await React.act(async () => { cancelBtn.dispatchEvent(makeEvent('click')) })
    assert.equal(deletedUrls.length, 0)
    assert.match(container.textContent, /Case #22/)

    // Confirm permanently clears #22 and keeps sibling #21 and Solar Clinic header intact
    await React.act(async () => { clearButtons[0].dispatchEvent(makeEvent('click')) })
    const modal = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    const confirmBtn = findAll(modal, (n) => n.tagName === 'BUTTON' && n.textContent === 'Clear Investigation')[0]
    await React.act(async () => {
      confirmBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    assert.deepEqual(deletedUrls, ['/api/v2/admin/investigations/22'])
    assert.match(container.textContent, /Investigation #22 and its generated results were permanently cleared/)
    assert.doesNotMatch(container.textContent, /Completed investigation ready for safe cleanup/)
    assert.match(container.textContent, /Pending draft investigation should NOT expose clear button yet/)

    const allModulesTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'All Modules')[0]
    await React.act(async () => { allModulesTab.dispatchEvent(makeEvent('click')) })
    assert.match(container.textContent, /Solar Clinic/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.delete = origV2Delete
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('InvestigationWorkbench Section 5 supports Sepolia health check, stored donation tx verification, and detailed receipt panel', async () => {
  clearV2Token()
  const origV2Get = v2Api.get
  const origV2Post = v2Api.post
  setV2Token('fake-v2-admin-jwt', 'admin@example.com')

  const validHash = '0x' + 'd'.repeat(64)
  v2Api.get = async (url) => {
    if (url === '/api/v2/admin/llm/status') return { status: 200, data: { provider: 'gemini', model: 'gemini-2.5-flash', embedding_model: 'local-hash-384', configured: true, temperature: 0.1, max_input_tokens: 4000, max_output_tokens: 700, timeout_seconds: 25, tool_schemas_defined: 6 } }
    if (url === '/api/v2/admin/ml/status') return { status: 200, data: { model_loaded: true, model_version: 'iforest-v2', mode: 'v2', artifact_path: '', feature_names: [], is_calibrated: false, evaluation_metrics: {} } }
    if (url === '/api/v2/admin/campaigns/12/graph-risk') {
      return {
        status: 200,
        data: {
          campaign_id: 12, campaign_title: 'Clean Wells', unique_donors: 1, donation_count: 1, total_inr: 1500,
          connected_component_nodes: 2, donor_concentration_ratio: 1, self_donation_count: 0, self_donation_inr: 0,
          shared_donor_campaigns: [], graph_signals: [], recent_assessments: [], disclaimer: 'Leads only.',
        },
      }
    }
    if (url === '/api/v2/campaigns/12/documents') return { status: 200, data: { campaign_id: 12, count: 0, items: [] } }
    if (url === '/api/v2/admin/investigations?campaign_id=12') return { status: 200, data: { count: 0, items: [] } }
    if (url === '/api/v2/blockchain/status') {
      return {
        status: 200,
        data: {
          enabled: true, rpc_configured: true, contract_configured: true, web3_available: true,
          chain_id: 11155111, network: 'Sepolia Testnet',
          contract_address: '0x1234567890abcdef1234567890abcdef12345678',
          etherscan_tx_base: 'https://sepolia.etherscan.io/tx/', abi_functions: ['storeDonation'], abi_events: ['DonationStored'],
          disclaimer: 'On-chain proof confirms submission time only.',
        },
      }
    }
    if (url === '/api/v2/blockchain/health') {
      return {
        status: 200,
        data: {
          enabled: true, rpc_configured: true, reachable: true, expected_chain_id: 11155111,
          chain_id_observed: 11155111, network_match: true, network: 'Sepolia Testnet',
          block_number: 7123888, latency_ms: 42.5, contract_configured: true,
          status: 'healthy', message: 'Connected to Ethereum Sepolia (chain ID 11155111) at block #7123888.',
        },
      }
    }
    if (url === '/api/v2/admin/blockchain/records?campaign_id=12') {
      return {
        status: 200,
        data: {
          campaign_id: 12,
          count: 0,
          items: [],
          stored_donation_hashes: [
            {
              donation_id: 44,
              campaign_id: 12,
              amount: 1500,
              currency: 'INR',
              tx_hash: validHash,
              valid_tx_hash: true,
              etherscan_url: `https://sepolia.etherscan.io/tx/${validHash}`,
            },
          ],
          disclaimer: '',
        },
      }
    }
    throw new Error(`Unexpected v2 GET ${url}`)
  }

  v2Api.post = async (url, body) => {
    if (url === '/api/v2/admin/blockchain/verify') {
      assert.equal(body.tx_hash, validHash)
      assert.equal(body.expected_donation_id, 44)
      return {
        status: 200,
        data: {
          record: null,
          tx_hash: validHash,
          block_number: 7123456,
          rpc_checked: true,
          receipt_status: 1,
          chain_id_observed: 11155111,
          contract_matched: true,
          decoded_event: {
            transaction_id: 44,
            donor_address: '0x0000000000000000000000000000000000000000',
            campaign_title: 'Clean Wells',
            amount_subunits: 150000,
            amount_major_units: 1500,
            is_suspicious: false,
            block_timestamp: 1766670000,
          },
          mismatch_reasons: [],
          verification_status: 'verified',
          message: 'Sepolia receipt and DonationStored event match the CrowdShield AI database record.',
          disclaimer: 'Does not validate off-chain claims.',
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
      root.render(React.createElement(ToastProvider, null, React.createElement(InvestigationWorkbench, { initialCampaignId: 12 })))
      await flushMicrotasks()
    })

    const chainTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent === 'Sepolia Verifier')[0]
    await React.act(async () => { chainTab.dispatchEvent(makeEvent('click')) })

    const healthBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Check Sepolia RPC Health')[0]
    await React.act(async () => {
      healthBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /RPC Health \(healthy\)/)
    assert.match(container.textContent, /Latest Block: #7123888/)

    const verifyBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Verify Receipt')[0]
    await React.act(async () => {
      verifyBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Verification Result \(verified\)/)
    assert.match(container.textContent, /#7123456/)
    assert.match(container.textContent, /Success \(1\)/)
    assert.match(container.textContent, /Contract Matched/)
    assert.match(container.textContent, /Decoded DonationStored Event/)
  } finally {
    clearV2Token()
    v2Api.get = origV2Get
    v2Api.post = origV2Post
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
