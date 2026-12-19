import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import ts from "typescript"

const source = readFileSync(new URL("./src/vaaOffline.ts", import.meta.url), "utf8")
const js = ts.transpile(source, { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext })
const { enqueue, readQueue, flushQueue } = await import("data:text/javascript," + encodeURIComponent(js))

test("offline replay isolates accounts, retains transient failures and preserves order", async () => {
  const storage = new Map([["kv-vaa-queue", '[{"client_id":"unknown"}]']])
  globalThis.localStorage = { getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v) }
  globalThis.window = new EventTarget()
  const calls = []
  let status = 429
  globalThis.fetch = async (_, options) => {
    calls.push([options.headers.Authorization, JSON.parse(options.body).client_id])
    return new Response(null, { status })
  }
  const action = { claim_id:"sample", kind:"confirm", client_id:"first", body:{} }
  enqueue("A", action)
  enqueue("A", action)
  enqueue("A", {...action, kind:"forward", client_id:"second"})
  await flushQueue("/mock", "other", "B")
  assert.deepEqual(calls, [])
  for (status of [429, 408, 503]) {
    assert.deepEqual(await flushQueue("/mock","original","A"), { synced:0, rejected:0, pending:2 })
  }
  status = 401
  await assert.rejects(flushQueue("/mock","original","A"), /expired/)
  assert.equal(readQueue("A").length, 2)
  status = 200
  assert.deepEqual(await flushQueue("/mock","renewed","A"), { synced:2, rejected:0, pending:0 })
  assert.deepEqual(calls.slice(-2), [["Bearer renewed","first"],["Bearer renewed","second"]])
  assert.equal(storage.get("kv-vaa-queue"), '[{"client_id":"unknown"}]')
})
