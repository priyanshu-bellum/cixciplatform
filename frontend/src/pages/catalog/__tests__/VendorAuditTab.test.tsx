import { test, after, afterEach, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import type { AuditProduct } from '../vendorAuditData'

interface TestRequest { endpoint: string; method: string; body: { device_ids?: string[]; product_ids?: string[]; update_type?: string }; params: Record<string, string> }
interface TestHarness {
  state: { rows: AuditProduct[]; requests: TestRequest[]; errors: string[]; failure: { endpoint: string; code: number; data: unknown } | null }
  vendorId: string; productIds: string[]; devices: { id: string }[]; phoneTypeId: string
  reset: (query?: string) => Promise<void>; close: () => Promise<void>
  evaluate: (expression: string) => Promise<unknown>; until: (expression: string) => Promise<void>
  click: (selector: string) => Promise<void>; button: (text: string) => Promise<void>
  select: (label: string, value: string) => Promise<void>; screenshot: (name: string) => Promise<void>
  chooseDevice: (name: string, scope?: string) => Promise<void>; call: (method: string, params: Record<string, unknown>) => Promise<unknown>
}
const h = (globalThis as unknown as { __vendorAuditTest: TestHarness }).__vendorAuditTest
beforeEach(async () => { await h.reset(); await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2') })
after(async () => { await h.close() })
afterEach(() => assert.deepEqual(h.state.errors, []))

test('renders vendor selector and loads products after vendor selection', async () => {
  await h.reset('?empty=1')
  assert.equal(await h.evaluate('!!document.querySelector(\'[data-testid="audit-vendor-selector"]\')'), true)
  assert.equal(await h.evaluate('document.querySelectorAll(\'[data-testid="audit-product"]\').length'), 0)
  await h.select('Vendor', h.vendorId)
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  assert.ok(h.state.requests.some(request => request.endpoint.endsWith('/vendor-audit/') && request.params.vendor === h.vendorId))
})

test('product click shows vendor/system comparison and review errors', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-comparison"]\')')
  const text = String(await h.evaluate('document.querySelector(\'[data-testid="audit-comparison"]\').innerText'))
  assert.match(text, /Provider product 1/)
  assert.match(text, /System product 1/)
  assert.match(text, /Compatibility declaration needs review \(devices\)/)
  await h.screenshot('vendor-audit-comparison.png')
})

test('device add/remove and save send canonical UUIDs', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Auto-suggest')
  await h.button('Model Alpha')
  await h.until('document.querySelector(\'[data-testid="audit-current-devices"]\').innerText.includes("Model Alpha")')
  await h.click('[data-testid="audit-current-devices"] .MuiChip-deleteIcon')
  await h.until('!document.querySelector(\'[data-testid="audit-current-devices"]\').innerText.includes("Model Alpha")')
  await h.chooseDevice('Model Beta')
  await h.button('Save device mapping')
  await h.until('document.body.innerText.includes("Changes saved.")')
  const request = h.state.requests.find(request => request.endpoint.endsWith('/map-devices/'))!
  assert.deepEqual(request.body.device_ids, [h.devices[1].id])
  assert.equal(request.body.update_type, 'replace')
  assert.equal(h.state.rows[0].device_assertions[0].device_id, h.devices[1].id)
})

test('bulk select and map update both selected products', async () => {
  await h.click('input[aria-label="Select SKU-1"]')
  await h.click('input[aria-label="Select SKU-2"]')
  await h.button('Map Devices to Selected')
  await h.until('!!document.querySelector(\'[role="dialog"]\')')
  await h.chooseDevice('Model Alpha', '[role="dialog"]')
  await h.button('Apply device mapping')
  await h.until('!document.querySelector(\'[role="dialog"]\')')
  const request = h.state.requests.find(request => request.endpoint.endsWith('/bulk-map-devices/'))!
  assert.deepEqual(request.body.product_ids, h.productIds)
  assert.deepEqual(request.body.device_ids, [h.devices[0].id])
  assert.ok(h.state.rows.every(row => row.device_assertions.length === 1))
})

test('bulk compatibility values send only the fields the admin filled', async () => {
  await h.click('input[aria-label="Select SKU-1"]')
  await h.click('input[aria-label="Select SKU-2"]')
  await h.button('Set Compatibility Values')
  await h.until('!!document.querySelector(\'[role="dialog"]\')')
  assert.equal(await h.evaluate('[...document.querySelectorAll(\'[role="dialog"] button\')].find(b=>b.textContent.trim()==="Apply to selected").disabled'), true)
  await h.select('Charging Interface', 'USB-C')
  await h.button('Apply to selected')
  await h.until('!document.querySelector(\'[role="dialog"]\')')
  const request = h.state.requests.find(request => request.endpoint.endsWith('/bulk-set-compatibility/'))!
  assert.deepEqual(request.body.product_ids, h.productIds)
  assert.deepEqual((request.body as Record<string, unknown>).values, { compatible_charging_interface: 'USB-C' })
})

test('review resolve clears review and refreshes the product and stats', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Resolve Review')
  await h.until('document.body.innerText.includes("Changes saved.")')
  assert.deepEqual(h.state.rows[0].review_errors, [])
  assert.ok(h.state.requests.filter(request => request.endpoint.endsWith('/vendor-audit-stats/')).length >= 2)
  await h.until('!document.querySelector(\'[data-testid="audit-actions"]\').innerText.includes("Review Required")')
})

test('category override uses the product PATCH contract and colors accept several values', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.select('Approved category', 'Screen Protection')
  await h.until('!!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  await h.chooseDevice('Model Alpha', '[aria-label="Category compatibility setup"]')
  await h.button('Save category')
  await h.until('document.querySelector(\'[data-testid="audit-comparison"]\').innerText.includes("Screen Protection")')
  assert.equal(h.state.rows[0].product_category_override, 'Screen Protection')
  // Black is preselected: deselect it, choose Blue, then add Black back so Blue is primary.
  await h.select('System colors', 'Blue')
  await h.click('[role="option"][data-value="Black"]')
  await h.click('[role="option"][data-value="Black"]')
  await h.evaluate('document.activeElement?.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}))')
  await h.button('Save colors')
  await h.until('[...document.querySelectorAll(\'[data-testid="audit-comparison"] tr\')].some(row=>row.cells[0]?.textContent === "Color" && row.cells[2]?.textContent === "Blue, Black")')
  const request = h.state.requests.find(request => request.endpoint.endsWith('/audit-set-colors/'))!
  assert.deepEqual(request.body as Record<string, unknown>, { system_colors: ['Blue', 'Black'], apply_to_vendor_color: true })
  assert.equal(h.state.rows[0].system_color, 'Blue')
})

test('draft product collects the required answer before it can be activated', async () => {
  await h.reset('?draft=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-draft"]\')')
  assert.equal(await h.evaluate('[...document.querySelectorAll(\'[data-testid="audit-draft"] button\')].find(b=>b.textContent.trim()==="Activate product").disabled'), true)
  await h.select('Charging Interface', 'USB-C')
  await h.button('Save answers')
  await h.until('!document.querySelector(\'[data-testid="audit-draft"] [role="combobox"]\')')
  const answers = h.state.requests.find(request => request.endpoint.endsWith('/bulk-set-compatibility/'))!
  assert.deepEqual(answers.body as Record<string, unknown>, { product_ids: [h.productIds[0]], values: { compatible_charging_interface: 'USB-C' } })
  await h.button('Activate product')
  await h.until('!document.querySelector(\'[data-testid="audit-draft"]\')')
  assert.equal(h.state.rows[0].status, 'active')
})

test('not imported row shows the import rules step by step and imports with an admin correction', async () => {
  await h.until('document.body.innerText.includes("did not become a CIXCI product")')
  await h.button('Show them')
  await h.until('!!document.querySelector(\'[data-testid="audit-unimported"] [data-source-id]\')')
  assert.match(String(await h.evaluate('document.querySelector(\'[data-testid="audit-unimported"]\').innerText')), /Heat Press Machine/)
  await h.click('[data-source-id="source-unimported"]')
  await h.until('!!document.querySelector(\'[data-step="prices"][data-status="blocked"]\')')
  const steps = String(await h.evaluate('document.querySelector(\'[data-testid="import-steps"]\').innerText'))
  assert.match(steps, /lower than MSRP/)
  assert.match(String(await h.evaluate('document.querySelector(\'[data-testid="import-verdict"]\').innerText')), /cannot be imported yet/)
  assert.equal(await h.evaluate('[...document.querySelectorAll(\'[data-testid="import-detail"] button\')].find(b=>b.textContent.trim()==="Import").disabled'), true)
  await h.evaluate(`(()=>{const node=[...document.querySelectorAll('[data-step="prices"] input')][1];node.focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(node,'90');node.dispatchEvent(new Event('input',{bubbles:true}));return true})()`)
  await h.button('Check with my changes')
  await h.until('!!document.querySelector(\'[data-step="prices"][data-status="ok"]\')')
  await h.button('Import')
  await h.until('document.body.innerText.includes("Imported.")')
  const imported = h.state.requests.find(request => request.endpoint.endsWith('/vendor-audit-retry-import/'))!
  assert.deepEqual(imported.body as Record<string, unknown>, { source_id: 'source-unimported', corrections: { vendor_wholesale_price_amount: '90' } })
  await h.until('!document.querySelector(\'[data-source-id="source-unimported"]\')')
})

test('required compatibility answers are asked in a side panel and the product imports as Active', async () => {
  await h.button('Show them')
  await h.click('[data-source-id="source-speaker"]')
  await h.until('!!document.querySelector(\'[data-step="compatibility"][data-status="draft"]\')')
  await h.button('Answer and import as Active')
  await h.until('!!document.querySelector(\'[data-testid="answers-drawer"]\')')
  assert.equal(await h.evaluate('[...document.querySelectorAll(\'.MuiDrawer-paper button\')].find(b=>b.textContent.trim()==="Import as Active").disabled'), true)
  await h.select('Charging Interface', 'USB-C')
  await h.button('Import as Active')
  await h.until('document.body.innerText.includes("Imported as Active with your answers.")')
  const imported = h.state.requests.find(request => request.endpoint.endsWith('/vendor-audit-retry-import/'))!
  assert.deepEqual(imported.body as Record<string, unknown>, { source_id: 'source-speaker', corrections: { compatible_charging_interface: 'USB-C' } })
  await h.until('!document.querySelector(\'[data-source-id="source-speaker"]\')')
})

test('name correction is saved as an override and can go back to the vendor name', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-actions"] textarea\')')
  await h.evaluate(`(()=>{const node=document.querySelector('[data-testid="audit-actions"] textarea');node.focus();
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(node,'Fixed Galaxy S25+ Case');node.dispatchEvent(new Event('input',{bubbles:true}));return true})()`)
  await h.button('Save name')
  await h.until('document.querySelector(\'[data-testid="audit-comparison"]\').innerText.includes("Fixed Galaxy S25+ Case")')
  assert.equal(h.state.rows[0].name_override, 'Fixed Galaxy S25+ Case')
  await h.button('Use vendor name')
  await h.until('document.querySelector(\'[data-testid="audit-comparison"] h6\').innerText.includes("Provider product 1")')
  assert.equal(h.state.rows[0].name_override, null)
})

test('watch band sizes are chosen per product and offered for every product with the same size text', async () => {
  await h.reset('?watch=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-watch-sizes"]\')')
  assert.match(String(await h.evaluate('document.querySelector(\'[data-testid="audit-watch-sizes"]\').innerText')), /38\/40\/41\/42mm/)
  await h.select('Fits case sizes', '41mm')
  await h.click('[role="option"][data-value="42mm"]')
  await h.evaluate('document.activeElement?.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}))')
  await h.button('Save sizes')
  await h.until('document.body.innerText.includes("Changes saved.")')
  const request = h.state.requests.find(request => request.endpoint.endsWith('/audit-set-watch-sizes/'))!
  assert.deepEqual(request.body as Record<string, unknown>, { sizes: ['41mm', '42mm'], apply_to_size_text: true })
  assert.equal((h.state.rows[0] as AuditProduct).compatible_watch_case_size, '41mm+42mm')
})

test('images match when every vendor image has a stored copy, and all stored images are shown', async () => {
  await h.reset('?images=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-comparison"]\')')
  const row = await h.evaluate(`(()=>{const row=[...document.querySelectorAll('[data-testid="audit-comparison"] tr')].find(row=>row.cells[0]?.textContent==="Images");
    return {stored: row.cells[2].querySelectorAll('img').length, text: row.cells[2].innerText, match: !!row.cells[3].querySelector('[data-testid="CheckCircleIcon"]')}})()`) as { stored: number; text: string; match: boolean }
  assert.equal(row.stored, 2)
  assert.match(row.text, /2 stored/)
  assert.equal(row.match, true)
})

test('Speakers category opens required fields and saves declared answers and Universal scope together', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.select('Approved category','Speakers')
  await h.until('document.body.innerText.includes("Speakers fields")')
  await h.button('Save category')
  await h.until('document.body.innerText.includes("Charging Interface requires a declared answer")')
  assert.equal(h.state.requests.filter(request=>request.method==='PATCH').length,0)
  await h.select('Charging Interface','USB-C')
  await h.select('Bluetooth','No')
  await h.click('input[aria-label="Universal Phone"]')
  await h.button('Save category')
  await h.until('!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  const request=h.state.requests.find(request=>request.method==='PATCH')!
  assert.equal((request.body as Record<string,unknown>).compatible_charging_interface,'USB-C')
  assert.equal((request.body as Record<string,unknown>).bluetooth_compatibility,'No')
  assert.deepEqual((request.body as Record<string,unknown>).compatible_device_types,[h.phoneTypeId])
})

test('per-product Universal option preserves category and requires explicit type selection', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Edit compatibility / Universal')
  await h.until('!!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  await h.select('Product compatibility','universal')
  await h.click('input[aria-label="Universal Phone"]')
  await h.button('Save category')
  await h.until('!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  assert.equal(h.state.rows[0].product_category,'Cases')
  assert.equal(h.state.rows[0].product_category_override,undefined)
  assert.equal(h.state.rows[0].compatibility_mode,'universal_device_type')
})

test('No Devices feature-based product requires an explicit Hybrid rule change before model mapping', async () => {
  await h.reset('?feature=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.button('No Devices')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('document.querySelector(\'[data-testid="audit-actions"]\').innerText.includes("Hybrid category rules")')
  assert.equal(await h.evaluate('[...document.querySelectorAll("button")].some(button=>button.textContent === "Save device mapping")'),false)
  await h.button('Edit compatibility / Universal')
  await h.button('Edit Category Rules')
  await h.select('Compatibility Mode','hybrid')
  await h.button('Save Configuration')
  await h.until('!!document.querySelector(\'[aria-label="Category compatibility setup"] input[role="combobox"]\')')
  await h.chooseDevice('Model Beta','[aria-label="Category compatibility setup"]')
  await h.button('Save category')
  await h.until('!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  const mapping=h.state.requests.find(request=>request.method==='PATCH'&&request.endpoint.includes('/products/'))!
  assert.deepEqual(mapping.body.device_ids,[h.devices[1].id])
  assert.equal(await h.evaluate('document.body.innerText.includes("Some mappings were unavailable or protected")'),false)
})

test('failed mutation shows error and keeps review unchanged', async () => {
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  h.state.failure = { endpoint: `/api/v1/catalog/products/${h.productIds[0]}/resolve-review/`, code: 400, data: { detail: 'Review could not be saved' } }
  await h.button('Resolve Review')
  await h.until('document.body.innerText.includes("Review could not be saved")')
  assert.equal(h.state.rows[0].review_errors.length, 1)
})

test('bundle mapping has a direct Hybrid setup action and saves a different canonical model', async () => {
  await h.reset('?bundle=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Configure manual mapping')
  await h.until('document.body.innerText.includes("Configuring Category:")')
  assert.equal(h.state.requests.filter(request=>request.method==='PATCH').length,0)
  assert.equal(await h.evaluate('document.querySelector(\'[role="dialog"]\').innerText.includes("Feature Based")'),true)
  assert.equal(await h.evaluate('document.querySelector(\'[role="dialog"]\').innerText.includes("every product in Phone Attachments")'),true)
  await h.select('Compatibility Mode','hybrid')
  await h.button('Save Configuration')
  await h.until('!!document.querySelector(\'[data-testid="audit-actions"] input[role="combobox"]\')')
  await h.chooseDevice('Galaxy Z Fold8','[data-testid="audit-actions"]')
  await h.button('Save device mapping')
  await h.until('document.body.innerText.includes("Changes saved.")')
  const mapping=h.state.requests.find(request=>request.endpoint.endsWith('/map-devices/'))!
  assert.deepEqual(mapping.body.device_ids,[h.devices[2].id])
  assert.equal(h.state.rows[0].product_category,'Phone Attachments')
  assert.deepEqual(h.state.rows[0].payload_devices,[{name:'Galaxy Z Flip8'}])
  assert.deepEqual(h.state.rows[0].vendor_payload.compatible_devices,[{name:'Galaxy Z Flip8'}])
  assert.equal(h.state.rows[0].device_assertions[0].device_id,h.devices[2].id)
  await h.screenshot('vendor-audit-bundle-manual-mapping.png')
})

test('cancelled or rejected category configuration does not enable manual mapping', async () => {
  await h.reset('?bundle=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Configure manual mapping')
  await h.until('document.body.innerText.includes("Configuring Category:")')
  await h.click('[aria-label="Close category configuration"]')
  await h.until('!document.querySelector(\'[role="dialog"]\')')
  assert.equal(h.state.requests.filter(request=>request.method==='PATCH').length,0)
  await h.button('Configure manual mapping')
  await h.select('Compatibility Mode','hybrid')
  h.state.failure={endpoint:'/api/v1/catalog/dropdown-configs/config-2/',code:400,data:{detail:'Category rule change rejected'}}
  await h.button('Save Configuration')
  await h.until('document.body.innerText.includes("Category rule change rejected")')
  assert.equal(await h.evaluate('!!document.querySelector(\'[data-testid="audit-actions"] input[role="combobox"]\')'),false)
  assert.equal(h.state.requests.filter(request=>request.endpoint.endsWith('/map-devices/')).length,0)
})

test('switching a Universal product to category rules does not turn rule-derived devices into selections', async () => {
  await h.reset('?derived=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('document.querySelector(\'[data-testid="audit-comparison"]\').innerText.includes("Model Alpha")')
  await h.button('Edit compatibility / Universal')
  await h.until('!!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  await h.select('Product compatibility','category')
  const drawerDevices = '[aria-label="Category compatibility setup"] [data-testid="audit-current-devices"]'
  await h.until(`!!document.querySelector('${drawerDevices}')`)
  assert.equal(await h.evaluate(`document.querySelector('${drawerDevices}').innerText.includes("No models selected")`),true)
  assert.equal(await h.evaluate(`document.querySelector('${drawerDevices}').innerText.includes("Model Alpha")`),false)
  await h.button('Save category')
  await h.until('!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  const request=h.state.requests.find(request=>request.method==='PATCH')!
  assert.equal((request.body as Record<string,unknown>).compatibility_mode,'direct_device')
  assert.deepEqual(request.body.device_ids,[])
})

test('saved Universal types outside the category are named and resolved in place', async () => {
  await h.reset('?scope=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.button('Edit compatibility / Universal')
  const rows = '[data-testid="out-of-scope-type"]'
  const rowsText = `[...document.querySelectorAll('${rows}')].map(node=>node.innerText).join('|')`
  await h.until(`${rowsText}.includes("Tablet (inactive)")`)
  assert.equal(await h.evaluate(`${rowsText}.includes("Smartwatch")`), true)
  assert.equal(await h.evaluate(`/[0-9a-f]{8}-[0-9a-f]{4}-/.test(document.querySelector('[aria-label="Category compatibility setup"]').innerText)`), false)
  assert.equal(await h.evaluate('document.querySelector(\'[data-testid="category-allows"]\').innerText'), 'Cases allows: Phone')
  // Save stays disabled and says what is left to do.
  await h.until('[...document.querySelectorAll("button")].some(node=>node.textContent.trim()==="Untick 2 types to save" && node.disabled)')
  await h.button('Allow for Cases')
  await h.button('Yes, allow Smartwatch')
  await h.until(`!${rowsText}.includes("Smartwatch")`)
  const rule = h.state.requests.find(request => request.method === 'PATCH' && request.endpoint.includes('/dropdown-configs/'))!
  assert.ok((rule.body as { eligible_device_types: string[] }).eligible_device_types.includes('00000000-0000-4000-8000-000000000008'))
  await h.click('[aria-label="Universal Tablet (inactive) (not allowed here)"]')
  await h.until(`!document.querySelector('${rows}')`)
  await h.button('Save category')
  await h.until('!document.querySelector(\'[aria-label="Category compatibility setup"]\')')
  const saved = h.state.requests.find(request => request.method === 'PATCH' && request.endpoint.includes('/products/'))!
  assert.deepEqual((saved.body as { compatible_device_types: string[] }).compatible_device_types, [h.phoneTypeId, '00000000-0000-4000-8000-000000000008'])
})

test('dark mode narrow layout and buyer guard', async () => {
  await h.reset('?dark=1')
  await h.until('document.querySelectorAll(\'[data-testid="audit-product"]\').length===2')
  await h.call('Emulation.setDeviceMetricsOverride', { width: 480, height: 900, deviceScaleFactor: 1, mobile: false })
  await h.click(`[data-product-id="${h.productIds[0]}"]`)
  await h.until('!!document.querySelector(\'[data-testid="audit-actions"]\')')
  assert.equal(await h.evaluate('document.documentElement.scrollWidth <= innerWidth'), true)
  await h.screenshot('vendor-audit-mobile-dark.png')
  await h.reset('?buyer=1')
  assert.equal(await h.evaluate('!!document.querySelector(\'[data-testid="vendor-audit"]\')'), false)
  assert.equal(h.state.requests.length, 0)
})
