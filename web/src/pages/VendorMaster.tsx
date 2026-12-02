import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { PageHeader } from '../Layout'
import { Card, Label, cx } from '../ui'

export default function VendorMaster() {
  const [rows, setRows] = useState<any[]>([])
  const nav = useNavigate()
  useEffect(() => {
    api.vendors().then(setRows)
  }, [])
  const added = rows.filter((r) => r.source_case).length
  const attention = rows.filter((r) => r.alerts?.length)
  return (
    <div>
      <PageHeader eyebrow="Vendor master" title="Approved vendors">
        <Label>
          {rows.length} vendors · {added} added by Vetted
        </Label>
      </PageHeader>
      <div className="px-10 py-8">
        {attention.length > 0 && (
          <Card className="mb-4 flex items-start gap-3 border-warn/30 bg-warn-soft/60 px-5 py-4">
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-warn font-mono text-[11px] text-white">!</span>
            <div className="text-sm">
              <div className="font-medium">
                {attention.length} approved {attention.length === 1 ? 'vendor needs' : 'vendors need'} attention
              </div>
              <div className="mt-0.5 text-ink-2">
                Every vendor is re-checked against the registries today, not only at onboarding. Registrations lapse after
                approval: {attention.map((r) => `${r.vendor_id} (${r.alerts.join(', ')})`).join('; ')}.
              </div>
            </div>
          </Card>
        )}
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-bone/50 text-left">
                {['Vendor ID', 'Legal name', 'Type', 'PAN', 'Bank account', 'MSME', 'Terms', 'Status', 'Since'].map((h) => (
                  <th key={h} className="mono-label px-4 py-2.5 font-normal">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr
                  key={r.vendor_id}
                  onClick={() => (r.source_case || r.bank_change_case) && nav(`/cases/${r.source_case ?? r.bank_change_case}`)}
                  className={cx(
                    'border-b border-line last:border-0',
                    r.source_case && 'bg-accent-soft/40',
                    (r.source_case || r.bank_change_case) && 'cursor-pointer hover:bg-accent-soft/70',
                  )}
                >
                  <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">
                    {r.vendor_id}
                    {r.source_case && <span className="ml-2 rounded bg-accent px-1 py-px text-[9px] text-white">NEW</span>}
                  </td>
                  <td className="px-4 py-2.5">
                    {r.legal_name}
                    {r.alerts?.map((a: string) => (
                      <span key={a} className="ml-2 rounded bg-warn-soft px-1.5 py-px text-[11px] text-warn">
                        {a}
                      </span>
                    ))}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-ink-3">{r.constitution}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">{r.pan}</td>
                  <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">
                    •••• {String(r.bank_account_number).slice(-4)}
                    {r.bank_changed_on && (
                      <span
                        className="ml-2 rounded bg-accent-soft px-1 py-px font-sans text-[10px] text-accent"
                        title={`Changed on ${r.bank_changed_on} from •••• ${String(r.previous_account).slice(-4)}, after a phone check and two approvals`}
                      >
                        changed
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-xs">{r.msme_type || '–'}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">{r.payment_terms_days ? `${r.payment_terms_days}d` : '–'}</td>
                  <td className="px-4 py-2.5 text-xs">
                    <span className={cx(r.status === 'Blocked' && 'text-bad')}>{r.status}</span>
                  </td>
                  <td className="px-4 py-2.5 text-xs whitespace-nowrap text-ink-3">{r.onboarded_on}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
