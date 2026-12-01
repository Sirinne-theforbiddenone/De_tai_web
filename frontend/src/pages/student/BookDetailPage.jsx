import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import endpoints from '../../api/endpoints'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge, { AvailabilityBadge } from '../../components/StatusBadge'

const COVER_GRADIENTS = [
  'from-blue-700 to-indigo-900',
  'from-rose-700 to-red-900',
  'from-emerald-600 to-teal-800',
  'from-slate-700 to-slate-900',
]

function coverGradientFor(id) {
  const code = String(id ?? '')
  let hash = 0
  for (let index = 0; index < code.length; index += 1) {
    hash = (hash * 31 + code.charCodeAt(index)) % 997
  }
  return COVER_GRADIENTS[hash % COVER_GRADIENTS.length]
}

export default function BookDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [book, setBook] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [borrowOpen, setBorrowOpen] = useState(false)
  const [borrowing, setBorrowing] = useState(false)
  const [borrowError, setBorrowError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    endpoints
      .getBook(id)
      .then((response) => {
        if (active) setBook(response.data)
      })
      .catch(() => {
        if (active) setError('Không tìm thấy sách hoặc không tải được thông tin.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [id])

  async function handleBorrowConfirm() {
    setBorrowing(true)
    setBorrowError('')
    try {
      await endpoints.submitBorrow(id)
      navigate('/student/loans')
    } catch (err) {
      setBorrowError(
        err.response?.data?.detail?.message ||
          'Không gửi được yêu cầu mượn sách. Vui lòng thử lại.',
      )
    } finally {
      setBorrowing(false)
    }
  }

  if (loading) {
    return <p className="p-8 text-center text-slate-500">Đang tải...</p>
  }
  if (error) {
    return (
      <section className="card-pad">
        <p role="alert" className="text-red-700">{error}</p>
        <Link to="/student/books" className="mt-4 inline-block text-sm font-medium text-primary hover:underline">
          ← Quay lại tra cứu sách
        </Link>
      </section>
    )
  }

  const outOfStock = book.available_copies === 0
  const metadata = [
    ['Mã đầu sách', book.MaDauSach],
    ['BNB ID', book.BNB_ID],
    ['Nhà xuất bản', book.NhaXuatBan ?? '—'],
    ['Năm xuất bản', book.NamXuatBan ?? '—'],
    ['Ngôn ngữ', book.NgonNgu],
    ['Giá bìa', `${book.GiaBia.toLocaleString('vi-VN')} đ`],
  ]

  return (
    <section className="space-y-6">
      <Link
        to="/student/books"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 transition hover:text-primary"
      >
        ← Quay lại danh sách
      </Link>

      <div className="card enter-top overflow-hidden">
        <div className="grid gap-8 p-6 sm:p-8 md:grid-cols-12">
          <div className="flex flex-col items-center md:col-span-4">
            <div
              className={`flex aspect-[3/4] w-full max-w-[240px] flex-col justify-between overflow-hidden rounded-lg bg-gradient-to-br p-6 text-white shadow-md ${coverGradientFor(
                book.MaDauSach,
              )}`}
            >
              <div className="border-b border-white/20 pb-2 text-xs font-semibold uppercase tracking-widest text-white/75">
                Thư viện Đại học
              </div>
              <div>
                <div className="text-xl font-bold leading-snug">{book.TenSach}</div>
                <div className="mt-2 text-xs text-white/80">{book.TenTacGia}</div>
              </div>
              <div className="font-mono text-[11px] text-white/70">
                {book.BNB_ID} · {book.NamXuatBan ?? '—'}
              </div>
            </div>
            <div className="mt-4 w-full max-w-[240px] rounded-lg border border-slate-200 bg-slate-50 p-3 text-center">
              <div className="text-xs font-semibold uppercase text-slate-500">
                Tình trạng kho
              </div>
              <div className="mt-0.5 text-sm font-bold text-slate-800">
                Còn {book.available_copies} / {book.total_copies} bản
              </div>
            </div>
          </div>

          <div className="flex flex-col justify-between md:col-span-8">
            <div>
              <div className="mb-2 flex flex-wrap items-center gap-2.5">
                <AvailabilityBadge availableCopies={book.available_copies} />
                <span className="rounded bg-slate-100 px-2 py-1 font-mono text-xs text-slate-500">
                  Mã sách: {book.MaDauSach}
                </span>
              </div>

              <h1 className="text-2xl font-bold leading-tight text-slate-900 sm:text-3xl">
                {book.TenSach}
              </h1>
              <p className="mt-1 text-base text-slate-600">
                Tác giả: <span className="font-semibold text-slate-800">{book.TenTacGia}</span>
              </p>

              <dl className="my-5 grid grid-cols-2 gap-4 rounded-lg border border-slate-200/80 bg-slate-50 p-4 text-sm sm:grid-cols-3">
                {metadata.map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-xs text-slate-500">{label}</dt>
                    <dd className="mt-0.5 font-semibold text-slate-800">{value}</dd>
                  </div>
                ))}
                <div>
                  <dt className="text-xs text-slate-500">Số bản khả dụng</dt>
                  <dd
                    className={`mt-0.5 font-bold ${outOfStock ? 'text-red-600' : 'text-primary'}`}
                  >
                    Còn {book.available_copies} bản
                  </dd>
                  <dd className="mt-0.5 text-[11px] text-slate-400">
                    (Không tính sách hỏng/bảo trì)
                  </dd>
                </div>
              </dl>
            </div>

            <div className="border-t border-slate-200 pt-5">
              {outOfStock && (
                <div role="status" className="alert-error mb-4">
                  <svg className="mt-0.5 h-5 w-5 shrink-0 text-red-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  <div>
                    <span className="font-semibold">Sách hiện tại đã hết bản mượn (Luồng A1).</span>
                    <p className="mt-0.5 text-xs text-red-600">
                      Vui lòng chọn đầu sách khác hoặc quay lại sau khi có sinh viên trả sách.
                    </p>
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={outOfStock}
                  onClick={() => {
                    setBorrowError('')
                    setBorrowOpen(true)
                  }}
                  className="btn-primary px-6 py-3"
                >
                  <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  Yêu cầu mượn sách
                </button>
                <Link to="/student/books" className="btn-secondary px-5 py-3">
                  Quay lại
                </Link>
              </div>
              <ConfirmModal
                open={borrowOpen}
                title="Xác nhận mượn sách"
                message={`Bạn có chắc muốn gửi yêu cầu mượn "${book.TenSach}"?`}
                confirmLabel="Gửi yêu cầu"
                busy={borrowing}
                error={borrowError}
                onConfirm={handleBorrowConfirm}
                onCancel={() => setBorrowOpen(false)}
              />
            </div>
          </div>
        </div>
      </div>

      <div className="card enter-bottom overflow-hidden">
        <h2 className="border-b border-slate-200 px-6 py-4 text-base font-bold text-slate-900">
          Bản sao trong kho
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead className="table-head">
              <tr>
                <th className="px-6 py-3">Mã bản sao</th>
                <th className="px-6 py-3">Vị trí kệ</th>
                <th className="px-6 py-3">Tình trạng</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {book.copies.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-6 py-6 text-center text-sm text-slate-500">
                    Chưa có bản sao nào.
                  </td>
                </tr>
              ) : (
                book.copies.map((copy) => (
                  <tr key={copy.MaBanSao} className="transition hover:bg-slate-50/70">
                    <td className="table-cell font-mono text-xs font-semibold text-slate-700">
                      {copy.MaBanSao}
                    </td>
                    <td className="table-cell text-slate-600">{copy.ViTriKe}</td>
                    <td className="table-cell">
                      <StatusBadge status={copy.TinhTrang} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
