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

// Legacy unowned entries must never be replayed under an arbitrary account.
const key = (owner: string) => "kv-vaa-queue:" + owner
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

export function readQueue(owner: string): QueuedAction[] {
  try {
    const raw = JSON.parse(localStorage.getItem(key(owner)) || "[]")
    return Array.isArray(raw) ? (raw as QueuedAction[]) : []
  } catch {
    return []
  }
}

function writeQueue(owner: string, items: QueuedAction[]) {
  localStorage.setItem(key(owner), JSON.stringify(items))
  window.dispatchEvent(new Event(EVENT))
}

export function enqueue(owner: string, action: QueuedAction) {
  const items = readQueue(owner)
  if (!items.some((item) => item.client_id === action.client_id)) {
    writeQueue(owner, [...items, action])
  }
  return action
}

export function removeQueued(owner: string, clientId: string) {
  writeQueue(owner, readQueue(owner).filter((item) => item.client_id !== clientId))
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
 * Transient errors preserve replay order and the original idempotency key.
 */
export async function flushQueue(
  api: string,
  token: string,
  owner: string,
): Promise<{ synced: number; rejected: number; pending: number }> {
  let synced = 0
  let rejected = 0
  const items = readQueue(owner)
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
      removeQueued(owner, item.client_id)
      synced += 1
    } else if ([408, 425, 429].includes(response.status)) {
      break
    } else if (response.status >= 400 && response.status < 500) {
      removeQueued(owner, item.client_id)
      rejected += 1
    } else {
      break
    }
  }
  return { synced, rejected, pending: readQueue(owner).length }
}
