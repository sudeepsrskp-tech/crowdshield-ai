import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createRequire } from 'node:module'
import esbuild from 'esbuild'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { safeHttpUrl } from '../src/utils/safeUrl.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(import.meta.url)

function loadTsxComponent(relPath) {
  const absPath = path.resolve(__dirname, relPath)
  const out = esbuild.buildSync({
    entryPoints: [absPath],
    bundle: true,
    write: false,
    platform: 'node',
    format: 'cjs',
    external: ['react', 'react-dom'],
    loader: { '.tsx': 'tsx', '.ts': 'ts', '.js': 'js' },
  })
  const mod = { exports: {} }
  const fn = new Function('require', 'module', 'exports', out.outputFiles[0].text)
  fn(require, mod, mod.exports)
  return mod.exports
}

test('safeHttpUrl permits http/https and rejects javascript/data/vbscript URLs', () => {
  assert.equal(
    safeHttpUrl('https://sepolia.etherscan.io/tx/0xabc'),
    'https://sepolia.etherscan.io/tx/0xabc',
  )
  assert.equal(safeHttpUrl('http://localhost:8000/tx/1'), 'http://localhost:8000/tx/1')
  assert.equal(safeHttpUrl('javascript:alert(document.domain)'), undefined)
  assert.equal(safeHttpUrl('  JaVaScRiPt:alert(1) '), undefined)
  assert.equal(safeHttpUrl('data:text/html,<script>alert(1)</script>'), undefined)
  assert.equal(safeHttpUrl('vbscript:msgbox(1)'), undefined)
  assert.equal(safeHttpUrl(''), undefined)
  assert.equal(safeHttpUrl(null), undefined)
})

test('HashChip blocks unsafe javascript: href while preserving safe Etherscan links', () => {
  const { HashChip } = loadTsxComponent('../src/components/ui/HashChip.tsx')

  const unsafeHtml = renderToStaticMarkup(
    React.createElement(HashChip, {
      hash: '0x1234567890abcdef',
      href: 'javascript:alert(1)',
    }),
  )
  assert.ok(!unsafeHtml.includes('javascript:'), 'Unsafe URI leaked into HashChip HTML')
  assert.ok(!unsafeHtml.includes('<a '), 'Unsafe href should not render an anchor tag')

  const safeHtml = renderToStaticMarkup(
    React.createElement(HashChip, {
      hash: '0x1234567890abcdef1234567890abcdef',
      href: 'https://sepolia.etherscan.io/tx/0x1234',
    }),
  )
  assert.ok(safeHtml.includes('href="https://sepolia.etherscan.io/tx/0x1234"'))
  assert.ok(safeHtml.includes('rel="noopener noreferrer"'))
})

test('Frontend source tree has no dangerous HTML sinks or committed live secrets', () => {
  const srcRoot = path.resolve(__dirname, '../src')
  const walk = (dir) =>
    fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const full = path.join(dir, entry.name)
      return entry.isDirectory() ? walk(full) : [full]
    })

  for (const file of walk(srcRoot)) {
    const content = fs.readFileSync(file, 'utf8')
    assert.ok(!content.includes('dangerouslySetInnerHTML'), `Found dangerouslySetInnerHTML in ${file}`)
    assert.ok(!content.includes('innerHTML'), `Found innerHTML in ${file}`)
    assert.ok(!/AIza[A-Za-z0-9_-]{10,}/.test(content), `Found Google key pattern in ${file}`)
    assert.ok(!/rzp_live_[A-Za-z0-9]+/.test(content), `Found Razorpay live key in ${file}`)
  }
})
