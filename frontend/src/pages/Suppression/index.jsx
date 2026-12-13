import { Modal } from '../../components/ui/Modal'
import { useEffect, useMemo, useState } from 'react'
import { apiClient } from '../../api/client'
import { FALLBACK_SUPPRESSION_LIST } from '../../api/approvals'
import { can } from '../../utils/roles'
// API helpers (contract: GET/POST /suppression in contracts/openapi.yaml).
// DELETE /suppression/{id} is not in the contract yet; errors are shown to the user.
async function listSuppression() {
  const list = await apiClient('/suppression', { method: 'GET' })
  return Array.isArray(list) ? list : []
}

async function addSuppression({ value, kind, reason }) {
  return apiClient('/suppression', {
    method: 'POST',
    body: JSON.stringify({ value, kind, reason })
  })
}

const USE_MOCKS = import.meta.env.VITE_USE_MOCKS === 'true'


const KINDS = ['email', 'domain']
const REASONS = ['unsubscribe', 'bounce', 'manual']
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const DOMAIN_RE = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/

const card = {
  backgroundColor: 'var(--color-bg-surface)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  padding: '24px'
}
const input = {
  padding: '8px 12px',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  fontSize: '14px',
  width: '100%',
  boxSizing: 'border-box'
}
const primaryBtn = {
  padding: '8px 16px',
  backgroundColor: 'var(--color-primary)',
  color: '#ffffff',
  border: 'none',
  borderRadius: 'var(--radius-md)',
  fontWeight: 600,
  fontSize: '13px',
  cursor: 'pointer'
}
const plainBtn = {
  padding: '8px 16px',
  backgroundColor: 'transparent',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  fontSize: '13px',
  cursor: 'pointer'
}
const formStyle = { display: 'flex', flexDirection: 'column', gap: '12px' }
const errorText = { color: '#dc2626', fontSize: '13px', margin: 0 }

export default function SuppressionPage({ currentUser }) {
  const role = currentUser?.role
  const isAdmin = can(role, 'manage_users') // admin-only permission in utils/roles.js

  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [offline, setOffline] = useState(false)
  const [search, setSearch] = useState('')
  const [saving, setSaving] = useState(false)

  const [showAdd, setShowAdd] = useState(false)
  const [form, setForm] = useState({ value: '', kind: 'email', reason: 'manual' })
  const [formError, setFormError] = useState('')

  const [target, setTarget] = useState(null)
  const [explanation, setExplanation] = useState('')
  const [removeError, setRemoveError] = useState('')

  useEffect(() => {
    let active = true
    listSuppression()
      .then((list) => {
        if (active) setItems(list)
      })
      .catch((err) => {
        if (!active) return
        if (err.status === 0) {
          // Backend unreachable: show demo data so the page can still be tested
          setItems(FALLBACK_SUPPRESSION_LIST)
          setOffline(true)
        } else {
          setLoadError(err.message || 'Could not load the suppression list.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (i) =>
        i.value.toLowerCase().includes(q) ||
        (i.reason || '').toLowerCase().includes(q) ||
        i.kind.toLowerCase().includes(q)
    )
  }, [items, search])

  function closeAdd() {
    setShowAdd(false)
    setForm({ value: '', kind: 'email', reason: 'manual' })
    setFormError('')
  }

  function closeRemove() {
    setTarget(null)
    setExplanation('')
    setRemoveError('')
  }

  async function handleAdd(e) {
    e.preventDefault()
    const value = form.value.trim().toLowerCase()
    if (!value) return setFormError('Please enter a value.')
    if (form.kind === 'email' && !EMAIL_RE.test(value)) {
      return setFormError('Enter a valid email address.')
    }
    if (form.kind === 'domain' && !DOMAIN_RE.test(value)) {
      return setFormError('Enter a valid domain, for example example.com.')
    }
    if (items.some((i) => i.value.toLowerCase() === value && i.kind === form.kind)) {
      return setFormError(`'${value}' is already suppressed.`)
    }

    setSaving(true)
    try {
      const entry = offline
        ? {
            id: `demo_${Date.now()}`,
            value,
            kind: form.kind,
            reason: form.reason,
            created_at: new Date().toISOString()
          }
        : await addSuppression({ value, kind: form.kind, reason: form.reason })
      setItems((prev) => [entry, ...prev])
      closeAdd()
    } catch (err) {
      // A 409 from the backend (duplicate) arrives here with a readable message
      setFormError(err.message || 'Could not add the entry. Please try again.')
    } finally {
      setSaving(false)
    }
  }

    async function handleRemove(e) {
    e.preventDefault()
    if (!isAdmin) return
    if (!explanation.trim()) {
      return setRemoveError('A written explanation is required.')
    }
    setSaving(true)
    try {
      if (!offline && !USE_MOCKS) {
        setRemoveError('Removing entries is not supported yet: the backend has no delete endpoint.')
        return
      }
      setItems((prev) => prev.filter((i) => i.id !== target.id))
      closeRemove()
    } catch (err) {
      setRemoveError(err.message || 'Could not remove the entry. Please try again.')
    } finally {
      setSaving(false)
    }
  }
  if (!can(role, 'manage_suppression')) {
    return (
      <div style={{ padding: '32px' }}>
        <div style={card}>You do not have permission to view the suppression list.</div>
      </div>
    )
  }

  return (
    <div style={{ padding: '32px' }}>
      <div style={card}>
        <h2 style={{ fontSize: '20px', fontWeight: 600, marginBottom: '4px' }}>
          Suppression &amp; Do-Not-Contact List
        </h2>
        <p style={{ color: 'var(--color-text-muted)', marginBottom: '16px' }}>
          Emails and domains that must never be contacted.
        </p>

        {offline && (
          <p style={{ ...errorText, color: '#b45309', marginBottom: '12px' }}>
            Backend not reachable. Showing demo data; changes are not saved.
          </p>
        )}
        {loadError && <p style={{ ...errorText, marginBottom: '12px' }}>{loadError}</p>}

        <div style={{ display: 'flex', gap: '12px', marginBottom: '16px' }}>
          <input
            style={input}
            placeholder="Search by email, domain or reason..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <button style={{ ...primaryBtn, whiteSpace: 'nowrap' }} onClick={() => setShowAdd(true)}>
            Add Suppression Entry
          </button>
        </div>

        {loading ? (
          <p>Loading...</p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '14px' }}>
            <thead>
              <tr style={{ textAlign: 'left', borderBottom: '1px solid var(--color-border)' }}>
                <th style={{ padding: '8px' }}>Value</th>
                <th style={{ padding: '8px' }}>Type</th>
                <th style={{ padding: '8px' }}>Reason</th>
                <th style={{ padding: '8px' }}>Added</th>
                <th style={{ padding: '8px' }} />
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ padding: '16px', color: 'var(--color-text-muted)' }}>
                    No suppressed entries found.
                  </td>
                </tr>
              )}
              {filtered.map((i) => (
                <tr key={i.id} style={{ borderBottom: '1px solid var(--color-border)' }}>
                  <td style={{ padding: '8px' }}>{i.value}</td>
                  <td style={{ padding: '8px' }}>{i.kind}</td>
                  <td style={{ padding: '8px' }}>{i.reason}</td>
                  <td style={{ padding: '8px' }}>
                    {i.created_at ? new Date(i.created_at).toLocaleDateString() : '-'}
                  </td>
                  <td style={{ padding: '8px', textAlign: 'right' }}>
                    {isAdmin && (
                      <button style={plainBtn} onClick={() => setTarget(i)}>
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <Modal isOpen={showAdd} onClose={closeAdd} title="Add Suppression Entry">
  <form style={formStyle} onSubmit={handleAdd}>
            <label>
              Value
              <input
                style={input}
                value={form.value}
                placeholder={form.kind === 'email' ? 'name@example.com' : 'example.com'}
                onChange={(e) => setForm({ ...form, value: e.target.value })}
              />
            </label>
            <label>
              Type
              <select
                style={input}
                value={form.kind}
                onChange={(e) => setForm({ ...form, kind: e.target.value })}
              >
                {KINDS.map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reason
              <select
                style={input}
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
              >
                {REASONS.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </label>
            {formError && <p style={errorText}>{formError}</p>}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
              <button type="button" style={plainBtn} onClick={closeAdd}>
                Cancel
              </button>
              <button type="submit" style={primaryBtn} disabled={saving}>
                {saving ? 'Saving...' : 'Add'}
              </button>
            </div>
            </form>
</Modal>

      <Modal
  isOpen={Boolean(target) && isAdmin}
  onClose={closeRemove}
  title={target ? `Remove ${target.value}?` : 'Remove entry'}
>
  <form style={formStyle} onSubmit={handleRemove}>
            <label>
              Explanation (required)
              <textarea
                style={{ ...input, minHeight: '90px' }}
                value={explanation}
                placeholder="Why is this entry being unblocked?"
                onChange={(e) => setExplanation(e.target.value)}
              />
            </label>
            {removeError && <p style={errorText}>{removeError}</p>}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
              <button type="button" style={plainBtn} onClick={closeRemove}>
                Cancel
              </button>
              <button type="submit" style={primaryBtn} disabled={saving}>
                {saving ? 'Removing...' : 'Confirm removal'}
              </button>
            </div>
              </form>
</Modal>
</div>
  )
}