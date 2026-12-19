export type QueuedKind =
  | "confirm"
  | "forward"
  | "return"
  | "request"
  | "flag"
  | "boundary"

export type QueuedAction = {
  client_id: string
  claim_id: string
  kind: QueuedKind
  body: Record<string, unknown>
  created_at: string
}

const KEY = "kv-vaa-queue"
const EVENT = "vaa-offline-change"

export function newClientId() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID()
  }
  return (
    Date.now().toString(36) +
    "-" +
    Math.random().toString(36).slice(2) +
    "-" +
    Math.random().toString(36).slice(2)
  )
}

export function readQueue(): QueuedAction[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "[]")
    return Array.isArray(raw) ? (raw as QueuedAction[]) : []
  } catch {
    return []
  }
}

function writeQueue(items: QueuedAction[]) {
  localStorage.setItem(KEY, JSON.stringify(items))
  window.dispatchEvent(new Event(EVENT))
}

export function enqueue(action: QueuedAction) {
  const items = readQueue()
  if (!items.some((item) => item.client_id === action.client_id)) {
    writeQueue([...items, action])
  }
  return action
}

export function removeQueued(clientId: string) {
  writeQueue(readQueue().filter((item) => item.client_id !== clientId))
}

export function subscribeQueue(listener: () => void) {
  window.addEventListener(EVENT, listener)
  window.addEventListener("storage", listener)
  return () => {
    window.removeEventListener(EVENT, listener)
    window.removeEventListener("storage", listener)
  }
}

/**
 * Replay queued actions in order. Network failures leave the action queued;
 * 4xx responses are dropped because retrying the same request cannot succeed.
 */
export async function flushQueue(
  api: string,
  token: string,
): Promise<{ synced: number; rejected: number; pending: number }> {
  let synced = 0
  let rejected = 0
  const items = readQueue()
  for (const item of items) {
    let response: Response
    try {
      response = await fetch(
        `${api}/vaa/claims/${encodeURIComponent(item.claim_id)}/${item.kind}`,
        {
          method: "POST",
          headers: {
            Authorization: "Bearer " + token,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ ...item.body, client_id: item.client_id }),
        },
      )
    } catch {
      break
    }
    if (response.status === 401) throw new Error("expired")
    if (response.ok) {
      removeQueued(item.client_id)
      synced += 1
    } else if (response.status >= 400 && response.status < 500) {
      removeQueued(item.client_id)
      rejected += 1
    } else {
      break
    }
  }
  return { synced, rejected, pending: readQueue().length }
}
