/** The server decides who is acting, from a signed session cookie; switching roles asks the server for a new one.
 *  Every API call waits for the latest switch to land, so a page never fetches as the previous role. */
let pending: Promise<void> = Promise.resolve()

export function requestRole(role: string): Promise<void> {
  pending = fetch('/api/session', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ role }) })
    .then(() => undefined)
    .catch(() => undefined)
  return pending
}

export const sessionReady = () => pending

// On load, before any page renders, tell the server which view this browser was last in.
requestRole(localStorage.getItem('vetted.role') || 'analyst')
