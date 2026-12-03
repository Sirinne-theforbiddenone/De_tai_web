import { useCallback, useEffect, useState } from 'react'
import endpoints from '../../api/endpoints'

const LOAN_STATUS_LABELS = {
  ChoDuyet: 'Chờ duyệt',
  DangChuanBi: 'Đang chuẩn bị',
  SanSangNhan: 'Sẵn sàng nhận',
  DaNhan: 'Đã nhận',
  DaTraHet: 'Đã trả hết',
  DaHuy: 'Đã hủy',
}

const INPUT_CLASS = 'input-field'
const BUTTON_CLASS = 'btn-primary'
const LIGHT_BUTTON_CLASS = 'btn-secondary'
const DANGER_BUTTON_CLASS =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-red-300 bg-white px-4 py-2.5 text-sm font-medium text-red-600 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60'

const EMPTY_FILTERS = {
  status: '',
  date_from: '',
  date_to: '',
  shelf: '',
  ma_sv: '',
}

function messageOf(error, fallback) {
  return error.response?.data?.detail?.message || fallback
}

// Default due date offered in the approve dialog: today + 14 days, matching the
// loan period the backend used before the due date became explicit.
function defaultDueDate() {
  const due = new Date()
  due.setDate(due.getDate() + 14)
  return due.toISOString().slice(0, 10)
}

function LoanStatusBadge({ status }) {
  const done = status === 'SanSangNhan' || status === 'DaNhan'
  const tone =
    status === 'ChoDuyet'
      ? 'bg-amber-100 text-amber-800'
      : status === 'DaHuy'
        ? 'bg-red-100 text-red-700'
        : done
          ? 'bg-emerald-100 text-emerald-800'
          : 'bg-primary-light text-primary'
  const dot =
    status === 'ChoDuyet'
      ? 'bg-amber-500'
      : status === 'DaHuy'
        ? 'bg-red-500'
        : done
          ? 'bg-emerald-500'
          : 'bg-primary'
  return (
    <span className={`status-pill ${tone}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden="true" />
      {LOAN_STATUS_LABELS[status] ?? status}
    </span>
  )
}

export default function ApprovalsPage() {
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [applied, setApplied] = useState(EMPTY_FILTERS)
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [selected, setSelected] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [rejectTarget, setRejectTarget] = useState(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectError, setRejectError] = useState('')
  const [approveTarget, setApproveTarget] = useState(null)
  const [dueDate, setDueDate] = useState('')
  const [approveError, setApproveError] = useState('')
  const [busy, setBusy] = useState(false)

  const loadLoans = useCallback(async () => {
    try {
      // Empty filter strings must be omitted: the API parses date_from/date_to as
      // dates and rejects "" with 422, which would blank the whole list.
      const params = Object.fromEntries(
        Object.entries({ ...applied, page, page_size: pageSize }).filter(
          ([, value]) => value !== '',
        ),
      )
      const response = await endpoints.listLoans(params)
      setItems(response.data.items)
      setTotal(response.data.total)
      setTotalPages(response.data.total_pages)
    } catch (requestError) {
      setError(messageOf(requestError, 'Không tải được danh sách phiếu mượn.'))
    }
  }, [applied, page, pageSize])

  useEffect(() => {
    loadLoans()
  }, [loadLoans])

  const setFilter = (key, value) => setFilters((current) => ({ ...current, [key]: value }))

  function applyFilters(event) {
    event.preventDefault()
    setPage(1)
    setApplied(filters)
  }

  function clearFilters() {
    setFilters(EMPTY_FILTERS)
    setApplied(EMPTY_FILTERS)
    setPage(1)
  }

  function toggleSelected(maPhieu) {
    setSelected((current) =>
      current.includes(maPhieu)
        ? current.filter((id) => id !== maPhieu)
        : [...current, maPhieu],
    )
  }

  async function runBulk(action) {
    if (selected.length === 0) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const response = await endpoints.bulkLoanAction(selected, action)
      const { succeeded, failed } = response.data
      const label =
        action === 'approve'
          ? `duyệt (hạn trả mặc định 14 ngày)`
          : 'đánh dấu sẵn sàng'
      let summary = `Đã ${label} ${succeeded.length} phiếu.`
      if (failed.length) {
        summary += ` ${failed.length} phiếu không hợp lệ: ${failed
          .map((entry) => `${entry.ma_phieu} (${entry.message})`)
          .join(', ')}`
      }
      setNotice(summary)
      setSelected([])
      await loadLoans()
    } catch (requestError) {
      setError(messageOf(requestError, 'Thao tác hàng loạt không thành công.'))
    } finally {
      setBusy(false)
    }
  }

  // Approving needs a due date, so it opens a small dialog instead of firing
  // straight away. Ready stays a one-click action.
  function openApprove(loan) {
    setApproveError('')
    setDueDate(defaultDueDate())
    setApproveTarget(loan)
  }

  async function confirmApprove() {
    if (!dueDate) {
      setApproveError('Vui lòng chọn hạn trả sách.')
      return
    }
    setApproveError('')
    setBusy(true)
    try {
      await endpoints.approveLoan(approveTarget.MaPhieu, dueDate)
      setNotice(`Đã duyệt phiếu ${approveTarget.MaPhieu} với hạn trả ${dueDate}.`)
      setSelected((current) => current.filter((id) => id !== approveTarget.MaPhieu))
      setApproveTarget(null)
      await loadLoans()
    } catch (requestError) {
      setApproveError(messageOf(requestError, 'Không thể duyệt phiếu mượn.'))
    } finally {
      setBusy(false)
    }
  }

  async function runSingle(loan, action) {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await endpoints.readyLoan(loan.MaPhieu)
      setNotice(`Đã đánh dấu phiếu ${loan.MaPhieu} sẵn sàng nhận.`)
      setSelected((current) => current.filter((id) => id !== loan.MaPhieu))
      await loadLoans()
    } catch (requestError) {
      setError(messageOf(requestError, 'Thao tác không thành công.'))
    } finally {
      setBusy(false)
    }
  }

  function openReject(loan) {
    setRejectTarget(loan)
    setRejectReason('')
    setRejectError('')
  }

  async function confirmReject() {
    const reason = rejectReason.trim()
    if (!reason) {
      setRejectError('Vui lòng nhập lý do từ chối.')
      return
    }
    setRejectError('')
    setBusy(true)
    try {
      await endpoints.rejectLoan(rejectTarget.MaPhieu, reason)
      setNotice(`Đã từ chối phiếu ${rejectTarget.MaPhieu} và thông báo cho sinh viên.`)
      setRejectTarget(null)
      setSelected((current) => current.filter((id) => id !== rejectTarget.MaPhieu))
      await loadLoans()
    } catch (requestError) {
      setRejectError(messageOf(requestError, 'Không thể từ chối phiếu mượn.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-5">
      <div>
        <h1 className="page-title">Duyệt yêu cầu mượn sách</h1>
        <p className="page-subtitle">
          Lọc, phê duyệt, từ chối hoặc đánh dấu sẵn sàng các phiếu mượn của sinh viên.
        </p>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {notice && (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
          {notice}
        </p>
      )}

      <form
        className="card-pad enter-top flex flex-wrap items-end gap-3 text-sm"
        onSubmit={applyFilters}
      >
        <label className="w-40">
          <span className="field-label">Trạng thái</span>
          <select
            className={INPUT_CLASS}
            value={filters.status}
            onChange={(event) => setFilter('status', event.target.value)}
          >
            <option value="">Tất cả</option>
            {Object.entries(LOAN_STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="w-40">
          <span className="field-label">Từ ngày</span>
          <input
            type="date"
            className={INPUT_CLASS}
            value={filters.date_from}
            onChange={(event) => setFilter('date_from', event.target.value)}
          />
        </label>
        <label className="w-40">
          <span className="field-label">Đến ngày</span>
          <input
            type="date"
            className={INPUT_CLASS}
            value={filters.date_to}
            onChange={(event) => setFilter('date_to', event.target.value)}
          />
        </label>
        <label className="w-40">
          <span className="field-label">Vị trí kệ</span>
          <input
            className={INPUT_CLASS}
            placeholder="VD: A1"
            value={filters.shelf}
            onChange={(event) => setFilter('shelf', event.target.value)}
          />
        </label>
        <label className="w-40">
          <span className="field-label">Mã sinh viên</span>
          <input
            className={INPUT_CLASS}
            placeholder="VD: SV001"
            value={filters.ma_sv}
            onChange={(event) => setFilter('ma_sv', event.target.value)}
          />
        </label>
        <button type="submit" className={BUTTON_CLASS}>
          <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
          Tìm kiếm
        </button>
        <button type="button" className={LIGHT_BUTTON_CLASS} onClick={clearFilters}>
          Xóa lọc
        </button>
        <span className="ml-auto text-slate-500">Tổng: {total} phiếu</span>
      </form>

      <div className="card-pad flex flex-wrap items-center gap-2">
        <span className="text-sm text-slate-600">
          Đã chọn {selected.length} phiếu
        </span>
        <button
          type="button"
          className={BUTTON_CLASS}
          disabled={selected.length === 0 || busy}
          onClick={() => runBulk('approve')}
        >
          Duyệt hàng loạt
        </button>
        <button
          type="button"
          className={LIGHT_BUTTON_CLASS}
          disabled={selected.length === 0 || busy}
          onClick={() => runBulk('ready')}
        >
          Đánh dấu sẵn sàng
        </button>
      </div>

      <div className="card enter-bottom overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead className="table-head">
            <tr>
              <th className="table-cell">
                <input
                  type="checkbox"
                  aria-label="Chọn tất cả phiếu trên trang này"
                  checked={
                    items.length > 0 &&
                    items.every((item) => selected.includes(item.MaPhieu))
                  }
                  onChange={(event) => {
                    const pageIds = items.map((item) => item.MaPhieu)
                    setSelected((current) =>
                      event.target.checked
                        ? [...new Set([...current, ...pageIds])]
                        : current.filter((id) => !pageIds.includes(id)),
                    )
                  }}
                />
              </th>
              <th className="table-cell">Mã phiếu</th>
              <th className="table-cell">Ngày yêu cầu</th>
              <th className="table-cell">Sinh viên</th>
              <th className="table-cell">Tên sách</th>
              <th className="table-cell">Bản sao / Kệ</th>
              <th className="table-cell">Trạng thái</th>
              <th className="table-cell">Lý do từ chối</th>
              <th className="table-cell">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr>
                <td colSpan={9} className="table-cell text-center text-slate-500">
                  Không tìm thấy phiếu mượn phù hợp
                </td>
              </tr>
            ) : (
              items.map((loan) => (
                <tr key={loan.MaPhieu} className="border-t border-slate-100">
                  <td className="table-cell">
                    <input
                      type="checkbox"
                      aria-label={`Chọn phiếu ${loan.MaPhieu}`}
                      checked={selected.includes(loan.MaPhieu)}
                      onChange={() => toggleSelected(loan.MaPhieu)}
                    />
                  </td>
                  <td className="table-cell font-medium text-slate-800">{loan.MaPhieu}</td>
                  <td className="table-cell">{String(loan.NgayYeuCau).slice(0, 10)}</td>
                  <td className="table-cell">
                    {loan.TenSV}
                    <span className="block text-xs text-slate-500">{loan.MaSV}</span>
                  </td>
                  <td className="table-cell">{loan.TenSach ?? '—'}</td>
                  <td className="table-cell">
                    {loan.MaBanSao ?? '—'}
                    <span className="block text-xs text-slate-500">
                      {loan.ViTriKe ?? ''}
                    </span>
                  </td>
                  <td className="table-cell">
                    <LoanStatusBadge status={loan.TrangThai} />
                  </td>
                  <td className="table-cell">{loan.LyDoTuChoi ?? '—'}</td>
                  <td className="table-cell">
                    <div className="flex flex-wrap gap-2">
                      {loan.TrangThai === 'ChoDuyet' && (
                        <button
                          className={LIGHT_BUTTON_CLASS}
                          disabled={busy}
                          onClick={() => openApprove(loan)}
                        >
                          Duyệt
                        </button>
                      )}
                      {loan.TrangThai === 'DangChuanBi' && (
                        <button
                          className={LIGHT_BUTTON_CLASS}
                          disabled={busy}
                          onClick={() => runSingle(loan, 'ready')}
                        >
                          Sẵn sàng
                        </button>
                      )}
                      {(loan.TrangThai === 'ChoDuyet' ||
                        loan.TrangThai === 'DangChuanBi') && (
                        <button
                          className={DANGER_BUTTON_CLASS}
                          disabled={busy}
                          onClick={() => openReject(loan)}
                        >
                          Từ chối
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="card-pad flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            className={LIGHT_BUTTON_CLASS}
            disabled={page <= 1}
            onClick={() => setPage((value) => Math.max(1, value - 1))}
          >
            Trước
          </button>
          <span className="text-sm text-slate-600">
            Trang {page} / {totalPages}
          </span>
          <button
            className={LIGHT_BUTTON_CLASS}
            disabled={page >= totalPages}
            onClick={() => setPage((value) => value + 1)}
          >
            Sau
          </button>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          Số dòng mỗi trang
          <select
            className="rounded-lg border border-slate-300 bg-slate-50 px-2 py-1 text-sm text-slate-700 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30"
            value={pageSize}
            onChange={(event) => {
              setPageSize(Number(event.target.value))
              setPage(1)
            }}
          >
            {[5, 10, 20, 50].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
      </div>

      {approveTarget && (
        <div
          className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
          aria-label="Duyệt phiếu mượn"
        >
          <div className="card modal-animate w-full max-w-md p-6">
            <h2 className="text-lg font-semibold text-slate-900">
              Duyệt phiếu {approveTarget.MaPhieu}
            </h2>
            <p className="mt-3 text-sm text-slate-600">
              Chọn hạn trả sách cho sinh viên {approveTarget.TenSV} (
              {approveTarget.MaSV}). Hạn trả được chốt tại đây và giữ nguyên khi
              bàn giao sách.
            </p>
            <label className="mt-4 block text-sm">
              <span className="field-label">Hạn trả sách</span>
              <input
                type="date"
                className={INPUT_CLASS}
                min={new Date().toISOString().slice(0, 10)}
                value={dueDate}
                onChange={(event) => {
                  setDueDate(event.target.value)
                  setApproveError('')
                }}
              />
            </label>
            {approveError && (
              <p role="alert" className="alert-error mt-3">
                {approveError}
              </p>
            )}
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                className={LIGHT_BUTTON_CLASS}
                disabled={busy}
                onClick={() => setApproveTarget(null)}
              >
                Hủy
              </button>
              <button
                type="button"
                className={BUTTON_CLASS}
                disabled={busy}
                onClick={confirmApprove}
              >
                {busy ? 'Đang gửi...' : 'Xác nhận duyệt'}
              </button>
            </div>
          </div>
        </div>
      )}

      {rejectTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
          aria-label="Từ chối phiếu mượn"
        >
          <div className="card modal-animate w-full max-w-md p-6">
            <h2 className="text-lg font-semibold text-slate-900">
              Từ chối phiếu {rejectTarget.MaPhieu}
            </h2>
            <p className="mt-3 text-sm text-slate-600">
              Lý do từ chối sẽ được gửi thông báo cho sinh viên. Vui lòng nhập rõ lý do.
            </p>
            <label className="mt-4 block text-sm">
              <span className="field-label">Lý do từ chối</span>
              <textarea
                rows={4}
                className={INPUT_CLASS}
                value={rejectReason}
                onChange={(event) => {
                  setRejectReason(event.target.value)
                  setRejectError('')
                }}
              />
            </label>
            {rejectError && (
              <p role="alert" className="alert-error mt-3">
                {rejectError}
              </p>
            )}
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                className={LIGHT_BUTTON_CLASS}
                disabled={busy}
                onClick={() => setRejectTarget(null)}
              >
                Hủy
              </button>
              <button
                type="button"
                className={DANGER_BUTTON_CLASS}
                disabled={busy}
                onClick={confirmReject}
              >
                {busy ? 'Đang gửi...' : 'Xác nhận từ chối'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
