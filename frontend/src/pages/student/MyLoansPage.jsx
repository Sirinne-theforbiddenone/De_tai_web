import { useEffect, useState } from 'react'
import endpoints from '../../api/endpoints'
import ConfirmModal from '../../components/ConfirmModal'
import LoanStepper from '../../components/LoanStepper'

const LOAN_STATUS_LABELS = {
  ChoDuyet: 'Chờ duyệt',
  DangChuanBi: 'Đang chuẩn bị',
  SanSangNhan: 'Sẵn sàng nhận',
  DaNhan: 'Đang mượn',
  DaTraHet: 'Đã trả hết',
  DaHuy: 'Đã hủy',
}

const RETURN_LABELS = { ChuaTra: 'Chưa trả', DaTra: 'Đã trả', Mat: 'Mất' }
// A student may withdraw a request until the book is actually handed over.
const CANCELLABLE = ['ChoDuyet', 'DangChuanBi', 'SanSangNhan']
const FINE_LABELS = {
  KhongPhat: 'Không phạt',
  ChuaThanhToan: 'Chưa thanh toán',
  DaThanhToan: 'Đã thanh toán',
}

function formatDate(value) {
  if (!value) return '—'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleDateString('vi-VN')
}

function toneFor(status, goodValues) {
  if (goodValues.includes(status)) return 'bg-emerald-100 text-emerald-800'
  if (status === 'ChuaThanhToan' || status === 'Mat') return 'bg-red-100 text-red-700'
  return 'bg-amber-100 text-amber-800'
}

function LoanCard({ loan, showStepper, showCancel, onRequestCancel }) {
  return (
    <article className="card-pad">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-slate-900">
            {loan.items[0]?.TenSach ?? 'Phiếu mượn'}
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            {loan.MaPhieu} · Yêu cầu ngày {formatDate(loan.NgayYeuCau)}
          </p>
        </div>
        <span className="status-pill bg-primary-light text-primary">
          {LOAN_STATUS_LABELS[loan.TrangThai] ?? loan.TrangThai}
        </span>
      </div>

      {showStepper && (
        <div className="mt-4 border-y border-slate-200 py-4">
          <LoanStepper trangThai={loan.TrangThai} />
        </div>
      )}

      {loan.LyDoTuChoi && (
        <p role="status" className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
          Lý do: {loan.LyDoTuChoi}
        </p>
      )}

      <div className="mt-4 flex flex-wrap gap-x-8 gap-y-2 text-sm">
        <p className="text-slate-600">
          Ngày mượn: <span className="text-slate-800">{formatDate(loan.NgayMuon)}</span>
        </p>
        <p className="text-slate-600">
          Hạn trả: <span className="font-medium text-slate-800">{formatDate(loan.HanTra)}</span>
        </p>
      </div>

      <ul className="mt-4 divide-y divide-slate-200 rounded-lg border border-slate-200">
        {loan.items.length === 0 && (
          <li className="px-4 py-3 text-sm text-slate-500">Không có bản sao nào.</li>
        )}
        {loan.items.map((item) => (
          <li key={item.MaBanSao} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
            <div>
              <p className="text-sm font-medium text-slate-800">
                {item.TenSach ?? item.MaBanSao}
              </p>
              <p className="text-xs text-slate-500">
                Mã bản sao: {item.MaBanSao}
                {item.NgayTra ? ` · Ngày trả: ${formatDate(item.NgayTra)}` : ''}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <span
                className={`status-pill ${toneFor(
                  item.TrangThaiTra,
                  ['DaTra'],
                )}`}
              >
                Trả sách: {RETURN_LABELS[item.TrangThaiTra] ?? item.TrangThaiTra}
              </span>
              <span
                className={`status-pill ${toneFor(
                  item.TrangThaiPhat,
                  ['KhongPhat', 'DaThanhToan'],
                )}`}
              >
                Phạt: {FINE_LABELS[item.TrangThaiPhat] ?? item.TrangThaiPhat}
              </span>
              {item.TienPhat > 0 && (
                <span className="status-pill bg-red-100 text-red-700">
                  {item.TienPhat.toLocaleString('vi-VN')} đ
                </span>
              )}
              {item.LyDoPhat && (
                <span className="w-full text-xs text-slate-500">{item.LyDoPhat}</span>
              )}
            </div>
          </li>
        ))}
      </ul>

      {showCancel && CANCELLABLE.includes(loan.TrangThai) && (
        <div className="mt-4 text-right">
          <button
            type="button"
            onClick={() => onRequestCancel(loan)}
            className="inline-flex items-center rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-100"
          >
            Hủy yêu cầu
          </button>
        </div>
      )}
    </article>
  )
}

export default function MyLoansPage() {
  const [data, setData] = useState({ active: [], history: [] })
  const [tab, setTab] = useState('active')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [cancelTarget, setCancelTarget] = useState(null)
  const [cancelling, setCancelling] = useState(false)
  const [cancelError, setCancelError] = useState('')

  useEffect(() => {
    let active = true
    endpoints
      .myLoans()
      .then((response) => {
        if (active) setData(response.data)
      })
      .catch(() => {
        if (active) setError('Không tải được danh sách sách đã mượn.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function handleCancelConfirm() {
    setCancelling(true)
    setCancelError('')
    try {
      await endpoints.cancelLoan(cancelTarget.MaPhieu)
      setData((current) => ({
        ...current,
        active: current.active.filter((loan) => loan.MaPhieu !== cancelTarget.MaPhieu),
      }))
      setCancelTarget(null)
    } catch (err) {
      setCancelError(
        err.response?.data?.detail?.message || 'Không hủy được yêu cầu. Vui lòng thử lại.'
      )
    } finally {
      setCancelling(false)
    }
  }

  if (loading) return <p className="p-8 text-center text-slate-500">Đang tải...</p>

  const loans = tab === 'active' ? data.active : data.history

  return (
    <section className="space-y-6">
      <div>
        <h1 className="page-title">Phiếu mượn của tôi</h1>
        <p className="page-subtitle">
          Theo dõi tiến trình yêu cầu mượn và lịch sử giao dịch của bạn.
        </p>
      </div>

      {error && (
        <p role="alert" className="alert-error">
          {error}
        </p>
      )}

      <div className="flex gap-2 border-b enter-top">
        <button
          type="button"
          onClick={() => setTab('active')}
          className={`px-4 py-2 text-sm font-medium ${
            tab === 'active'
              ? 'border-b-2 border-primary text-primary'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          Đang xử lý / Đang mượn
        </button>
        <button
          type="button"
          onClick={() => setTab('history')}
          className={`px-4 py-2 text-sm font-medium ${
            tab === 'history'
              ? 'border-b-2 border-primary text-primary'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          Lịch sử (3 tháng gần nhất)
        </button>
      </div>

      {loans.length === 0 ? (
        <p className="card enter-bottom p-8 text-center text-slate-500">
          {tab === 'active' ? 'Bạn chưa có yêu cầu mượn nào.' : 'Không có lịch sử trong 3 tháng gần nhất.'}
        </p>
      ) : (
        <div className="space-y-4 enter-bottom">
          {loans.map((loan) => (
            <LoanCard
              key={loan.MaPhieu}
              loan={loan}
              showStepper={tab === 'active'}
              showCancel={tab === 'active'}
              onRequestCancel={(target) => {
                setCancelError('')
                setCancelTarget(target)
              }}
            />
          ))}
        </div>
      )}

      <ConfirmModal
        open={Boolean(cancelTarget)}
        title="Hủy yêu cầu mượn sách"
        message={`Bạn có chắc muốn hủy phiếu ${cancelTarget?.MaPhieu ?? ''}?`}
        confirmLabel="Hủy yêu cầu"
        cancelLabel="Giữ lại"
        busy={cancelling}
        error={cancelError}
        onConfirm={handleCancelConfirm}
        onCancel={() => setCancelTarget(null)}
      />
    </section>
  )
}
