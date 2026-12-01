import { useCallback, useEffect, useRef, useState } from 'react'
import endpoints from '../../api/endpoints'

const INPUT_CLASS = 'input-field'
const SCAN_INPUT_CLASS = 'input-field border-primary/40 py-3 font-mono text-lg tracking-wider'
const BUTTON_CLASS = 'btn-primary'
const LIGHT_BUTTON_CLASS = 'btn-secondary'
const TAB_CLASS =
  'rounded-lg px-4 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-100'

function messageOf(error, fallback) {
  return error.response?.data?.detail?.message || fallback
}

export default function CounterPage() {
  const [tab, setTab] = useState('handover')
  const [loans, setLoans] = useState([])
  const [maPhieu, setMaPhieu] = useState('')
  const [maSv, setMaSv] = useState('')
  const [maBanSao, setMaBanSao] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const svInputRef = useRef(null)
  const copyInputRef = useRef(null)

  // Ticket 08: return-counter state.
  const [returnSv, setReturnSv] = useState('')
  const [returnCopy, setReturnCopy] = useState('')
  const [lookup, setLookup] = useState(null)
  const [condition, setCondition] = useState('NguyenVen')
  const [note, setNote] = useState('')
  const [returnResult, setReturnResult] = useState(null)
  const [returnError, setReturnError] = useState('')
  const [returnNotice, setReturnNotice] = useState('')
  const [returnBusy, setReturnBusy] = useState(false)

  const loadLoans = useCallback(async () => {
    try {
      const response = await endpoints.listLoans({
        status: 'SanSangNhan',
        page: 1,
        page_size: 50,
      })
      const items = response.data.items
      setLoans(items)
      setMaPhieu((current) =>
        items.some((item) => item.MaPhieu === current)
          ? current
          : (items[0]?.MaPhieu ?? ''),
      )
    } catch (requestError) {
      setError(messageOf(requestError, 'Không tải được danh sách phiếu sẵn sàng nhận.'))
    }
  }, [])

  useEffect(() => {
    loadLoans()
  }, [loadLoans])

  const selectedLoan = loans.find((loan) => loan.MaPhieu === maPhieu)

  async function submitHandover(event) {
    event.preventDefault()
    const scannedSv = maSv.trim()
    const scannedCopy = maBanSao.trim()
    if (!maPhieu || !scannedSv || !scannedCopy) return

    setError('')
    setNotice('')
    setBusy(true)
    try {
      const response = await endpoints.handoverLoan(maPhieu, scannedSv, scannedCopy)
      setNotice(
        `Đã bàn giao phiếu ${response.data.MaPhieu}. Hạn trả: ${response.data.HanTra}.`,
      )
      setMaSv('')
      setMaBanSao('')
      await loadLoans()
      svInputRef.current?.focus()
    } catch (requestError) {
      const code = requestError.response?.data?.detail?.code
      setError(
        messageOf(requestError, 'Không thể bàn giao sách. Vui lòng thử lại.'),
      )
      if (code === 'BOOK_MISMATCH' || code === 'STUDENT_MISMATCH') {
        copyInputRef.current?.focus()
      } else if (code === 'INVALID_STATE' || code === 'LOAN_NOT_FOUND') {
        await loadLoans()
      }
    } finally {
      setBusy(false)
    }
  }

  // shortcut: compensation rates mirror backend config; update here if the rates change.
  const conditionFee = lookup
    ? Math.trunc(lookup.GiaBia * (condition === 'HuHong' ? 0.5 : condition === 'Mat' ? 1 : 0))
    : 0
  const totalFee = lookup ? lookup.OverdueFine + conditionFee : 0

  async function scanForReturn(event) {
    event.preventDefault()
    const scannedSv = returnSv.trim()
    const scannedCopy = returnCopy.trim()
    if (!scannedSv || !scannedCopy) return

    setReturnError('')
    setReturnNotice('')
    setLookup(null)
    setReturnResult(null)
    setReturnBusy(true)
    try {
      const response = await endpoints.lookupReturn(scannedSv, scannedCopy)
      setLookup(response.data)
      setCondition('NguyenVen')
      setNote('')
    } catch (requestError) {
      setReturnError(messageOf(requestError, 'Không tìm thấy phiếu mượn đang mở.'))
    } finally {
      setReturnBusy(false)
    }
  }

  async function confirmReturn() {
    if (!lookup) return
    setReturnError('')
    setReturnNotice('')
    setReturnBusy(true)
    try {
      const response = await endpoints.processReturn({
        ma_phieu: lookup.MaPhieu,
        ma_ban_sao: lookup.MaBanSao,
        condition,
        note: note.trim() || undefined,
      })
      setReturnResult(response.data)
      setReturnNotice(
        response.data.TienPhat > 0
          ? `Đã trả sách. Tổng tiền phạt: ${response.data.TienPhat.toLocaleString('vi-VN')}đ.`
          : 'Đã trả sách. Không phát sinh phí.',
      )
    } catch (requestError) {
      setReturnError(messageOf(requestError, 'Không thể xác nhận trả sách. Vui lòng thử lại.'))
    } finally {
      setReturnBusy(false)
    }
  }

  async function confirmPayment() {
    if (!lookup) return
    setReturnError('')
    setReturnBusy(true)
    try {
      const response = await endpoints.payFine(
        returnResult?.MaPhieu ?? lookup.MaPhieu,
        returnResult?.MaBanSao ?? lookup.MaBanSao,
      )
      setReturnResult((current) => ({ ...(current ?? lookup), ...response.data }))
      setReturnNotice('Đã xác nhận thanh toán tiền phạt/đền bù.')
    } catch (requestError) {
      setReturnError(messageOf(requestError, 'Không thể xác nhận thanh toán. Vui lòng thử lại.'))
    } finally {
      setReturnBusy(false)
    }
  }

  return (
    <section className="space-y-5">
      <div>
        <h1 className="page-title">Quầy giao dịch</h1>
        <p className="page-subtitle">
          Quét mã sinh viên và mã bản sao để bàn giao sách cho sinh viên.
        </p>
      </div>

      <div className="card flex gap-2 p-2">
        <button
          type="button"
          className={`${TAB_CLASS} ${tab === 'handover' ? 'bg-primary-light text-primary' : ''}`}
          onClick={() => setTab('handover')}
        >
          Bàn giao sách
        </button>
        <button
          type="button"
          className={`${TAB_CLASS} ${tab === 'return' ? 'bg-primary-light text-primary' : ''}`}
          onClick={() => setTab('return')}
        >
          Nhận trả sách
        </button>
      </div>

      {tab === 'handover' ? (
        <div className="space-y-5">
          {error && (
            <div role="alert" className="alert-error flex-col">
              <p className="font-bold">⚠️ {error}</p>
              <p className="mt-1 text-sm">
                Vui lòng kiểm tra lại phiếu mượn và quét lại mã bản sao.
              </p>
            </div>
          )}
          {notice && (
            <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
              {notice}
            </p>
          )}

          <form className="card-pad enter-top space-y-5" onSubmit={submitHandover}>
            <label className="block text-sm">
              <span className="field-label">Phiếu sẵn sàng nhận</span>
              <select
                className={INPUT_CLASS}
                value={maPhieu}
                onChange={(event) => {
                  setMaPhieu(event.target.value)
                  setError('')
                  setNotice('')
                }}
              >
                {loans.length === 0 && <option value="">Không có phiếu nào</option>}
                {loans.map((loan) => (
                  <option key={loan.MaPhieu} value={loan.MaPhieu}>
                    {loan.MaPhieu} — {loan.TenSV} — {loan.TenSach}
                  </option>
                ))}
              </select>
            </label>

            {selectedLoan && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
                <p>
                  Sinh viên: <strong>{selectedLoan.TenSV}</strong> ({selectedLoan.MaSV})
                </p>
                <p className="mt-1">
                  Bản sao đã đặt: <strong>{selectedLoan.MaBanSao}</strong> · Vị trí kệ:{' '}
                  {selectedLoan.ViTriKe ?? '—'}
                </p>
              </div>
            )}

            <div className="grid gap-4 rounded-lg border border-primary/20 bg-primary-light p-4 md:grid-cols-2">
              <label className="block text-sm">
                <span className="field-label">
                  Mã sinh viên (quét)
                </span>
                <input
                  ref={svInputRef}
                  autoFocus
                  required
                  autoComplete="off"
                  className={SCAN_INPUT_CLASS}
                  placeholder="Quét mã SV, nhấn Enter"
                  value={maSv}
                  onChange={(event) => {
                    setMaSv(event.target.value)
                    setError('')
                  }}
                />
              </label>
              <label className="block text-sm">
                <span className="field-label">
                  Mã bản sao (quét)
                </span>
                <input
                  ref={copyInputRef}
                  required
                  autoComplete="off"
                  className={SCAN_INPUT_CLASS}
                  placeholder="Quét mã bản sao, nhấn Enter"
                  value={maBanSao}
                  onChange={(event) => {
                    setMaBanSao(event.target.value)
                    setError('')
                  }}
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <button type="submit" className={BUTTON_CLASS} disabled={busy || !maPhieu}>
                {busy ? 'Đang bàn giao...' : 'Xác nhận bàn giao'}
              </button>
              <button
                type="button"
                className={LIGHT_BUTTON_CLASS}
                onClick={() => {
                  setMaSv('')
                  setMaBanSao('')
                  setError('')
                  setNotice('')
                  svInputRef.current?.focus()
                }}
              >
                Xóa mã đã quét
              </button>
              <span className="text-sm text-slate-500">
                {loans.length} phiếu đang sẵn sàng nhận
              </span>
            </div>
          </form>
        </div>
      ) : (
        <section className="space-y-5">
          <form className="card-pad enter-top space-y-4" onSubmit={scanForReturn}>
            <h2 className="text-lg font-semibold text-slate-900">
              Quét mã để nhận trả sách
            </h2>
            <div className="grid gap-4 rounded-lg border border-primary/20 bg-primary-light p-4 md:grid-cols-2">
              <label className="block text-sm">
                <span className="field-label">
                  Mã sinh viên (quét)
                </span>
                <input
                  autoFocus
                  required
                  autoComplete="off"
                  className={SCAN_INPUT_CLASS}
                  placeholder="Quét mã SV, nhấn Enter"
                  value={returnSv}
                  onChange={(event) => {
                    setReturnSv(event.target.value)
                    setReturnError('')
                  }}
                />
              </label>
              <label className="block text-sm">
                <span className="field-label">
                  Mã bản sao (quét)
                </span>
                <input
                  required
                  autoComplete="off"
                  className={SCAN_INPUT_CLASS}
                  placeholder="Quét mã bản sao, nhấn Enter"
                  value={returnCopy}
                  onChange={(event) => {
                    setReturnCopy(event.target.value)
                    setReturnError('')
                  }}
                />
              </label>
            </div>
            <button
              type="submit"
              className={BUTTON_CLASS}
              disabled={returnBusy || !returnSv.trim() || !returnCopy.trim()}
            >
              {returnBusy && !lookup ? 'Đang tra cứu...' : 'Tra cứu phiếu mượn'}
            </button>
          </form>

          {returnError && (
            <div role="alert" className="alert-error flex-col">
              <p className="font-bold">⚠️ {returnError}</p>
              <p className="mt-1 text-sm">
                Vui lòng kiểm tra lại mã sinh viên và mã bản sao.
              </p>
            </div>
          )}
          {returnNotice && (
            <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
              {returnNotice}
            </p>
          )}

          {lookup && (
            <div className="card-pad enter-bottom space-y-4">
              <h2 className="text-lg font-semibold text-slate-900">
                Thông tin phiếu mượn
              </h2>
              <div className="grid gap-2 text-sm text-slate-700 md:grid-cols-2">
                <p>Mã phiếu: <strong>{lookup.MaPhieu}</strong></p>
                <p>
                  Sinh viên: <strong>{lookup.TenSV}</strong> ({lookup.MaSV})
                </p>
                <p>Đầu sách: <strong>{lookup.TenSach}</strong></p>
                <p>Mã bản sao: <strong>{lookup.MaBanSao}</strong></p>
                <p>Hạn trả: <strong>{lookup.HanTra ?? '—'}</strong></p>
                <p>Số ngày quá hạn: <strong>{lookup.OverdueDays}</strong></p>
                <p>Giá bìa: <strong>{lookup.GiaBia.toLocaleString('vi-VN')}đ</strong></p>
              </div>
              <p
                className={`status-pill ${
                  lookup.IsCardExpired
                    ? 'bg-amber-100 text-amber-800'
                    : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    lookup.IsCardExpired ? 'bg-amber-500' : 'bg-emerald-500'
                  }`}
                  aria-hidden="true"
                />
                {lookup.IsCardExpired
                  ? 'Thẻ hết hạn - Có tính phí quá hạn'
                  : 'Thẻ còn hạn - Miễn phí quá hạn'}
              </p>

              <div className="grid gap-4 rounded-lg border border-primary/20 bg-primary-light p-4 md:grid-cols-2">
                <label className="block text-sm">
                  <span className="field-label">
                    Tình trạng sách khi trả
                  </span>
                  <select
                    className={INPUT_CLASS}
                    value={condition}
                    disabled={Boolean(returnResult)}
                    onChange={(event) => setCondition(event.target.value)}
                  >
                    <option value="NguyenVen">Nguyên vẹn</option>
                    <option value="HuHong">Hư hỏng</option>
                    <option value="Mat">Mất</option>
                  </select>
                </label>
                <label className="block text-sm">
                  <span className="field-label">
                    Ghi chú (không bắt buộc)
                  </span>
                  <input
                    className={INPUT_CLASS}
                    placeholder="Ghi chú tình trạng sách"
                    value={note}
                    disabled={Boolean(returnResult)}
                    onChange={(event) => setNote(event.target.value)}
                  />
                </label>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
                <p>Phí quá hạn: {lookup.OverdueFine.toLocaleString('vi-VN')}đ</p>
                <p>Phí đền bù: {conditionFee.toLocaleString('vi-VN')}đ</p>
                <p className="mt-1 text-base font-semibold text-slate-900">
                  Tổng phí dự kiến: {totalFee.toLocaleString('vi-VN')}đ
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  className={BUTTON_CLASS}
                  disabled={returnBusy || Boolean(returnResult)}
                  onClick={confirmReturn}
                >
                  Xác nhận trả sách
                </button>
                {returnResult?.TrangThaiPhat === 'ChuaThanhToan' && (
                  <button
                    type="button"
                    className={LIGHT_BUTTON_CLASS}
                    disabled={returnBusy}
                    onClick={confirmPayment}
                  >
                    Xác nhận đã thanh toán
                  </button>
                )}
              </div>

              {returnResult && (
                <p className="text-sm text-slate-600">
                  Trạng thái trả: <strong>{returnResult.TrangThaiTra}</strong> · Trạng thái
                  phạt: <strong>{returnResult.TrangThaiPhat}</strong> · Tổng tiền phạt:{' '}
                  <strong>{returnResult.TienPhat.toLocaleString('vi-VN')}đ</strong>
                </p>
              )}
            </div>
          )}
        </section>
      )}
    </section>
  )
}
