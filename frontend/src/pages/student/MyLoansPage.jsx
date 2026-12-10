import { useCallback, useEffect, useState } from 'react'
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
  const [data, setData] = useState({ active: [], history: [], tong_no: 0 })
  const [card, setCard] = useState(null)
  const [fines, setFines] = useState([])
  const [payments, setPayments] = useState([])
  const [tab, setTab] = useState('active')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [cancelTarget, setCancelTarget] = useState(null)
  const [cancelling, setCancelling] = useState(false)
  const [cancelError, setCancelError] = useState('')
  // Card request dialog.
  const [cardOpen, setCardOpen] = useState(false)
  const [phone, setPhone] = useState('')
  const [cardBusy, setCardBusy] = useState(false)
  const [cardError, setCardError] = useState('')
  // Simulated bank transfer.
  const [payTarget, setPayTarget] = useState(null)
  const [payBusy, setPayBusy] = useState(false)
  const [payError, setPayError] = useState('')
  const [payNotice, setPayNotice] = useState('')

  // ******************************************************************
  // Purpose: Reload everything the page shows after an action changes state:
  //          loans, card status, unpaid fines and the payment history.
  // Inputs: None.
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  const refresh = useCallback(async () => {
    const [loans, cardRes, finesRes, payRes] = await Promise.all([
      endpoints.myLoans(),
      endpoints.myCard(),
      endpoints.myFines(),
      endpoints.myPayments(),
    ])
    setData(loans.data)
    setCard(cardRes.data)
    setFines(finesRes.data)
    setPayments(payRes.data)
  }, [])

  useEffect(() => {
    let active = true
    refresh()
      .catch(() => {
        if (active) setError('Không tải được danh sách sách đã mượn.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [refresh])

  async function handleCancelConfirm() {
    setCancelling(true)
    setCancelError('')
    try {
      await endpoints.cancelLoan(cancelTarget.MaPhieu)
      await refresh()
      setCancelTarget(null)
    } catch (err) {
      setCancelError(
        err.response?.data?.detail?.message || 'Không hủy được yêu cầu. Vui lòng thử lại.'
      )
    } finally {
      setCancelling(false)
    }
  }

  // ******************************************************************
  // Purpose: Submit a library-card request with the phone number the card needs.
  // Inputs: None; the form state supplies the phone number.
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  async function confirmCardRequest() {
    if (!phone.trim()) {
      setCardError('Vui lòng nhập số điện thoại để tạo thẻ.')
      return
    }
    setCardBusy(true)
    setCardError('')
    try {
      await endpoints.requestCard(phone.trim())
      setCardOpen(false)
      await refresh()
    } catch (err) {
      setCardError(
        err.response?.data?.detail?.message || 'Không gửi được yêu cầu cấp thẻ.'
      )
    } finally {
      setCardBusy(false)
    }
  }

  // ******************************************************************
  // Purpose: Run the simulated bank transfer for one unpaid fine and refresh the
  //          debt, fine list and payment history afterwards.
  // Inputs: None; payTarget holds the fine being settled.
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  async function confirmSelfPay() {
    setPayBusy(true)
    setPayError('')
    try {
      const response = await endpoints.selfPayFine(
        payTarget.MaPhieu,
        payTarget.MaBanSao,
      )
      setPayNotice(
        `Đã thanh toán ${response.data.TienPhat.toLocaleString('vi-VN')}đ cho phiếu ${payTarget.MaPhieu}.`,
      )
      setPayTarget(null)
      await refresh()
    } catch (err) {
      setPayError(
        err.response?.data?.detail?.message || 'Không thực hiện được thanh toán.'
      )
    } finally {
      setPayBusy(false)
    }
  }

  if (loading) return <p className="p-8 text-center text-slate-500">Đang tải...</p>

  const loans = tab === 'active' ? data.active : data.history

  return (
    <section className="space-y-6">
      <div>
        <h1 className="page-title">Phiếu mượn của tôi</h1>
        <p className="page-subtitle">
          Theo dõi tiến trình yêu cầu mượn, thẻ thư viện và các khoản phạt của bạn.
        </p>
      </div>

      {error && (
        <p role="alert" className="alert-error">
          {error}
        </p>
      )}

      {payNotice && (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
          {payNotice}
        </p>
      )}

      {card && (
        <div className="card-pad enter-top">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-slate-900">Thẻ thư viện</h2>
              <p className="mt-1 text-sm text-slate-600">
                Hạn sử dụng: {formatDate(card.NgayHetHanThe)}
                {card.SDT ? ` · SĐT: ${card.SDT}` : ''}
              </p>
            </div>
            {card.PendingRequestId ? (
              <span className="status-pill bg-amber-100 text-amber-800">
                Đang chờ duyệt cấp thẻ
              </span>
            ) : card.IsExpired ? (
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  setPhone(card.SDT ?? '')
                  setCardError('')
                  setCardOpen(true)
                }}
              >
                Yêu cầu cấp thẻ
              </button>
            ) : (
              <span className="status-pill bg-emerald-100 text-emerald-800">
                Thẻ còn hạn
              </span>
            )}
          </div>
        </div>
      )}

      {data.tong_no > 0 && (
        <p className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          Bạn đang nợ tiền phạt:{' '}
          <strong>{data.tong_no.toLocaleString('vi-VN')}đ</strong>. Bạn có thể nộp
          trực tuyến bên dưới hoặc tại quầy thủ thư.
        </p>
      )}

      {fines.length > 0 && (
        <div className="card enter-bottom overflow-x-auto">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 text-sm">
            <span className="font-semibold text-slate-900">
              Phạt chưa thanh toán
            </span>
            <span className="text-slate-600">{fines.length} khoản</span>
          </div>
          <table className="w-full text-left text-sm">
            <thead className="table-head">
              <tr>
                <th className="table-cell">Sách</th>
                <th className="table-cell">Hạn trả</th>
                <th className="table-cell">Số tiền</th>
                <th className="table-cell">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {fines.map((fine) => (
                <tr
                  key={`${fine.MaPhieu}-${fine.MaBanSao}`}
                  className="border-t border-slate-100"
                >
                  <td className="table-cell">
                    {fine.TenSach ?? '—'}
                    <span className="block text-xs text-slate-500">
                      {fine.MaPhieu}
                    </span>
                  </td>
                  <td className="table-cell">{formatDate(fine.HanTra)}</td>
                  <td className="table-cell font-semibold text-red-600">
                    {fine.TienPhat.toLocaleString('vi-VN')}đ
                  </td>
                  <td className="table-cell">
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={payBusy}
                      onClick={() => {
                        setPayError('')
                        setPayTarget(fine)
                      }}
                    >
                      Nộp phạt
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
        <button
          type="button"
          onClick={() => setTab('payments')}
          className={`px-4 py-2 text-sm font-medium ${
            tab === 'payments'
              ? 'border-b-2 border-primary text-primary'
              : 'text-slate-500 hover:text-slate-800'
          }`}
        >
          Lịch sử nộp phạt
        </button>
      </div>

      {tab === 'payments' ? (
        <div className="card enter-bottom overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="table-head">
              <tr>
                <th className="table-cell">Ngày nộp</th>
                <th className="table-cell">Sách</th>
                <th className="table-cell">Số tiền</th>
                <th className="table-cell">Phương thức</th>
                <th className="table-cell">Người thu</th>
              </tr>
            </thead>
            <tbody>
              {payments.length === 0 ? (
                <tr>
                  <td colSpan={5} className="table-cell text-center text-slate-500">
                    Chưa có khoản thanh toán nào trong 15 ngày gần nhất.
                  </td>
                </tr>
              ) : (
                payments.map((payment) => (
                  <tr
                    key={`${payment.MaPhieu}-${payment.MaBanSao}`}
                    className="border-t border-slate-100"
                  >
                    <td className="table-cell">
                      {formatDate(payment.NgayThanhToan)}
                    </td>
                    <td className="table-cell">
                      {payment.TenSach ?? '—'}
                      <span className="block text-xs text-slate-500">
                        {payment.MaPhieu}
                      </span>
                    </td>
                    <td className="table-cell font-semibold text-slate-900">
                      {payment.TienPhat.toLocaleString('vi-VN')}đ
                    </td>
                    <td className="table-cell">
                      {payment.PhuongThuc === 'ChuyenKhoan'
                        ? 'Chuyển khoản'
                        : 'Tiền mặt'}
                    </td>
                    <td className="table-cell">
                      {payment.TenTT ?? 'Sinh viên tự nộp'}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : loans.length === 0 ? (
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

      {cardOpen && (
        <div
          className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Yêu cầu cấp thẻ thư viện"
        >
          <div className="card modal-animate w-full max-w-md p-6">
            <h2 className="text-lg font-bold text-slate-900">
              Yêu cầu cấp thẻ thư viện
            </h2>
            <p className="mt-2 text-sm text-slate-600">
              Thẻ hiện đã hết hạn. Điền đủ thông tin để thủ thư tạo thẻ mới.
            </p>
            <dl className="mt-4 space-y-1 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-600">Mã sinh viên</dt>
                <dd className="font-medium">{card?.MaSV}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-600">Họ tên</dt>
                <dd className="font-medium">{card?.TenSV}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-600">Email</dt>
                <dd className="font-medium">{card?.Email}</dd>
              </div>
            </dl>
            <label className="field-label mt-4" htmlFor="card_phone">
              Số điện thoại
            </label>
            <input
              id="card_phone"
              className="input-field"
              placeholder="VD: 0901234567"
              value={phone}
              onChange={(event) => {
                setPhone(event.target.value)
                setCardError('')
              }}
            />
            {cardError && (
              <p role="alert" className="alert-error mt-3">
                {cardError}
              </p>
            )}
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                className="btn-secondary"
                disabled={cardBusy}
                onClick={() => setCardOpen(false)}
              >
                Hủy
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={cardBusy}
                onClick={confirmCardRequest}
              >
                {cardBusy ? 'Đang gửi...' : 'Gửi yêu cầu'}
              </button>
            </div>
          </div>
        </div>
      )}

      {payTarget && (
        <div
          className="modal-backdrop fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Chuyển khoản thanh toán phạt"
        >
          <div className="card modal-animate w-full max-w-md p-6">
            <h2 className="text-lg font-bold text-slate-900">
              Chuyển khoản ngân hàng
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Giao dịch mô phỏng — không phát sinh tiền thật.
            </p>
            <dl className="mt-4 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">
              <div className="flex justify-between">
                <dt className="text-slate-600">Ngân hàng</dt>
                <dd className="font-medium">Ngân hàng Mô phỏng LMS</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-600">Số tài khoản</dt>
                <dd className="font-mono">LMS-THUVIEN-0001</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-600">Nội dung</dt>
                <dd className="font-mono">{payTarget.MaPhieu}</dd>
              </div>
              <div className="flex justify-between border-t border-slate-200 pt-2">
                <dt className="font-semibold text-slate-900">Số tiền</dt>
                <dd className="font-bold text-red-600">
                  {payTarget.TienPhat.toLocaleString('vi-VN')}đ
                </dd>
              </div>
            </dl>
            {payError && (
              <p role="alert" className="alert-error mt-3">
                {payError}
              </p>
            )}
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                className="btn-secondary"
                disabled={payBusy}
                onClick={() => setPayTarget(null)}
              >
                Hủy
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={payBusy}
                onClick={confirmSelfPay}
              >
                {payBusy ? 'Đang xử lý...' : 'Xác nhận chuyển khoản'}
              </button>
            </div>
          </div>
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
