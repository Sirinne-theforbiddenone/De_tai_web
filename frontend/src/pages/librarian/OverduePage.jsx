import { useCallback, useEffect, useState } from 'react'
import endpoints from '../../api/endpoints'

const INPUT_CLASS = 'input-field'
const BUTTON_CLASS = 'btn-primary'

export default function OverduePage() {
  const [minDays, setMinDays] = useState('0')
  const [escalatedOnly, setEscalatedOnly] = useState(false)
  const [applied, setApplied] = useState({ minDays: '0', escalatedOnly: false })
  const [items, setItems] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const loadOverdue = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const response = await endpoints.overdueLoans({
        min_days: Math.max(0, Number(applied.minDays) || 0),
        escalated_only: applied.escalatedOnly,
      })
      setItems(response.data)
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail?.message ||
          'Không tải được danh sách sách quá hạn.',
      )
    } finally {
      setLoading(false)
    }
  }, [applied])

  useEffect(() => {
    loadOverdue()
  }, [loadOverdue])

  function applyFilters(next) {
    setApplied(next)
  }

  function handleSubmit(event) {
    event.preventDefault()
    applyFilters({ minDays, escalatedOnly })
  }

  function handleToggle(event) {
    const checked = event.target.checked
    setEscalatedOnly(checked)
    applyFilters({ minDays, escalatedOnly: checked })
  }

  return (
    <section className="space-y-5">
      <div>
        <h1 className="page-title">Sách quá hạn</h1>
        <p className="page-subtitle">
          Theo dõi các phiếu mượn quá hạn và thông tin liên hệ sinh viên.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="card-pad enter-top flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          Số ngày quá hạn tối thiểu
          <input
            type="number"
            min="0"
            value={minDays}
            onChange={(event) => setMinDays(event.target.value)}
            className={`${INPUT_CLASS} max-w-[6rem]`}
          />
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={escalatedOnly}
            onChange={handleToggle}
            className="h-4 w-4"
          />
          Quá hạn &gt; 30 ngày
        </label>
        <button type="submit" className={BUTTON_CLASS} disabled={loading}>
          <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2a2 2 0 01-.293 1.293L13 14.828V20l-2 1v-6.172L4.293 7.293A2 2 0 014 6V4z" />
          </svg>
          {loading ? 'Đang tải...' : 'Lọc'}
        </button>
      </form>

      {error && <p className="alert-error">{error}</p>}

      <div className="card enter-bottom overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="table-head">
            <tr>
              <th className="table-cell">Mã phiếu</th>
              <th className="table-cell">Sinh viên</th>
              <th className="table-cell">Liên hệ</th>
              <th className="table-cell">Sách</th>
              <th className="table-cell">Hạn trả</th>
              <th className="table-cell">Quá hạn</th>
              <th className="table-cell">Thẻ thư viện</th>
              <th className="table-cell">Cảnh báo</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {items.length === 0 ? (
              <tr>
                <td colSpan={8} className="table-cell text-center text-slate-500">
                  Không có phiếu mượn quá hạn phù hợp.
                </td>
              </tr>
            ) : (
              items.map((loan) => (
                <tr key={loan.MaPhieu} className="hover:bg-slate-50">
                  <td className="table-cell font-medium text-slate-800">{loan.MaPhieu}</td>
                  <td className="table-cell">
                    {loan.TenSV} ({loan.MaSV})
                  </td>
                  <td className="table-cell">
                    {loan.SDT || '—'}
                    <br />
                    <span className="text-xs text-slate-500">{loan.Email}</span>
                  </td>
                  <td className="table-cell">{loan.TenSach ?? loan.MaBanSao}</td>
                  <td className="table-cell">{loan.HanTra}</td>
                  <td className="table-cell font-semibold text-red-600">
                    {loan.OverdueDays} ngày
                  </td>
                  <td className="table-cell">
                    <span
                      className={`status-pill ${
                        loan.IsCardExpired
                          ? 'bg-red-100 text-red-700'
                          : 'bg-emerald-100 text-emerald-800'
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          loan.IsCardExpired ? 'bg-red-500' : 'bg-emerald-500'
                        }`}
                        aria-hidden="true"
                      />
                      {loan.IsCardExpired ? 'Thẻ hết hạn' : 'Thẻ còn hạn'}
                    </span>
                  </td>
                  <td className="table-cell">
                    {loan.IsEscalated ? (
                      <span className="status-pill bg-red-600 text-white">
                        <span className="h-1.5 w-1.5 rounded-full bg-white" aria-hidden="true" />
                        Quá hạn &gt; 30 ngày
                      </span>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}
