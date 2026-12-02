// node --test scripts/api-errors.test.mjs — readable API error text (frontend/src/lib/apiErrors.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const source = await fs.readFile(path.join(root, 'frontend/src/lib/apiErrors.ts'), 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText
const out = path.join(root, '.local-copy/api-errors.generated.mjs')
await fs.mkdir(path.dirname(out), { recursive: true })
await fs.writeFile(out, compiled)
const { errorText, syncErrorText, humanize } = await import(pathToFileURL(out).href)
const wrapped = (detail, status = 400) => ({ response: { status, data: { error: true, status_code: status, detail } } })

test('non_field_errors become their message, never an object', () => {
  assert.equal(errorText(wrapped({ non_field_errors: ['The fields field_name, value must make a unique set.'] })), 'This value already exists.')
})

test('field errors name the field in screen words', () => {
  assert.equal(errorText(wrapped({ compatibility_rules: ['Choose the matching operation or Informational for compatible_watch_case_size.'] })),
    'Compatibility rules: Choose the matching operation or Informational for Watch Case Size.')
  assert.equal(errorText(wrapped({ vendor_wholesale_price_amount: ['Vendor Wholesale Price must be lower than MSRP.'] })),
    'Vendor wholesale price: Vendor Wholesale Price must be lower than MSRP.')
})

test('string details, legacy { error } bodies and the boolean flag', () => {
  assert.equal(errorText(wrapped('Admin only.', 403)), 'Admin only.')
  assert.equal(errorText({ response: { status: 400, data: { error: 'Source row not found.' } } }), 'Source row not found.')
  assert.equal(errorText(wrapped({}, 500), 'fallback'), 'The server had a problem. Try again in a moment.')
})

test('machine details are dropped and network errors are explained', () => {
  assert.equal(errorText(wrapped({ status: ['A product cannot be Active without an image.'], media_readiness: { is_ready: false, issues: ['x'], reason: 'No images.' } })),
    'Status: A product cannot be Active without an image. Images: Reason: No images.')
  assert.equal(errorText({ message: 'Network Error' }), 'The server could not be reached. Check the connection and try again.')
  assert.equal(errorText({ response: { status: 502, data: '<html>bad gateway</html>' } }), 'The server had a problem. Try again in a moment.')
})

test('sync codes read as sentences', () => {
  assert.match(syncErrorText('PAGE_IMPORT_FAILED'), /could not be imported/)
  assert.equal(syncErrorText('SOMETHING_NEW'), 'Something new.')
  assert.equal(humanize('Category requires compatible_charging_interface'), 'Category requires Charging Interface')
})
