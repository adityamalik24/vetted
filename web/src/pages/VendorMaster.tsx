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
  return (
    <div>
      <PageHeader eyebrow="Vendor master" title="Approved vendors">
        <Label>
          {rows.length} vendors · {added} added by Vetted
        </Label>
      </PageHeader>
      <div className="px-10 py-8">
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
                  onClick={() => r.source_case && nav(`/cases/${r.source_case}`)}
                  className={cx('border-b border-line last:border-0', r.source_case && 'cursor-pointer bg-accent-soft/40 hover:bg-accent-soft/70')}
                >
                  <td className="px-4 py-2.5 font-mono text-xs">
                    {r.vendor_id}
                    {r.source_case && <span className="ml-2 rounded bg-accent px-1 py-px text-[9px] text-white">NEW</span>}
                  </td>
                  <td className="px-4 py-2.5">{r.legal_name}</td>
                  <td className="px-4 py-2.5 text-xs text-ink-3">{r.constitution}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">{r.pan}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">•••• {String(r.bank_account_number).slice(-4)}</td>
                  <td className="px-4 py-2.5 text-xs">{r.msme_type || '–'}</td>
                  <td className="px-4 py-2.5 font-mono text-xs">{r.payment_terms_days ? `${r.payment_terms_days}d` : '–'}</td>
                  <td className="px-4 py-2.5 text-xs">
                    <span className={cx(r.status === 'Blocked' && 'text-bad')}>{r.status}</span>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-ink-3">{r.onboarded_on}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
