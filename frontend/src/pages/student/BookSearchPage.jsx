import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import endpoints from '../../api/endpoints'
import Pagination from '../../components/Pagination'
import { AvailabilityBadge } from '../../components/StatusBadge'

const PAGE_SIZE = 20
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

export default function BookSearchPage() {
  const [title, setTitle] = useState('')
  const [author, setAuthor] = useState('')
  const [availableOnly, setAvailableOnly] = useState(false)
  const [query, setQuery] = useState({ title: '', author: '', availableOnly: false })
  const [page, setPage] = useState(1)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    endpoints
      .searchBooks({
        title: query.title,
        author: query.author,
        available_only: query.availableOnly,
        page,
        page_size: PAGE_SIZE,
      })
      .then((response) => {
        if (active) setResult(response.data)
      })
      .catch(() => {
        if (active) setError('Không tải được danh sách sách. Vui lòng thử lại.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [query, page])

  function handleSubmit(event) {
    event.preventDefault()
    setPage(1)
    setQuery({ title, author, availableOnly })
  }

  function handleReset() {
    setTitle('')
    setAuthor('')
    setAvailableOnly(false)
    setPage(1)
    setQuery({ title: '', author: '', availableOnly: false })
  }

  const items = result?.items ?? []

  return (
    <section className="space-y-6">
      <div>
        <h1 className="page-title">Tra cứu tài liệu &amp; Yêu cầu mượn sách</h1>
        <p className="page-subtitle">
          Tìm kiếm sách theo tên sách hoặc tác giả, xem số lượng bản khả dụng.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="card-pad enter-top">
        <div className="grid gap-4 md:grid-cols-12 md:items-end">
          <div className="md:col-span-5">
            <label className="field-label" htmlFor="title">
              Tên sách
            </label>
            <div className="relative">
              <svg
                className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
                />
              </svg>
              <input
                id="title"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Nhập tên sách... (VD: ky thuat hoặc ktlt)"
                className="input-field pl-9"
              />
            </div>
          </div>
          <div className="md:col-span-5">
            <label className="field-label" htmlFor="author">
              Tác giả
            </label>
            <div className="relative">
              <svg
                className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
                />
              </svg>
              <input
                id="author"
                value={author}
                onChange={(event) => setAuthor(event.target.value)}
                placeholder="Nhập tên tác giả... (VD: haynes)"
                className="input-field pl-9"
              />
            </div>
          </div>
          <div className="md:col-span-2">
            <button type="submit" className="btn-primary w-full">
              <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
                />
              </svg>
              Tìm kiếm
            </button>
          </div>
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm text-slate-600">
          <input
            type="checkbox"
            checked={availableOnly}
            onChange={(event) => setAvailableOnly(event.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-primary focus:ring-primary"
          />
          Chỉ hiện sách còn bản có thể mượn
        </label>
      </form>

      {error && (
        <p role="alert" className="alert-error">
          {error}
        </p>
      )}

      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-600">
          Hiển thị{' '}
          <strong className="text-slate-900">{result?.total ?? 0}</strong> đầu sách phù hợp
        </p>
        <button
          type="button"
          onClick={handleReset}
          className="text-xs font-medium text-primary hover:underline"
        >
          Xóa bộ lọc
        </button>
      </div>

      {loading ? (
        <div className="card p-10 text-center text-sm text-slate-500">Đang tải...</div>
      ) : items.length === 0 ? (
        <div className="card p-10 text-center">
          <p className="text-sm text-slate-500">Không tìm thấy sách phù hợp</p>
          <button type="button" onClick={handleReset} className="btn-soft mt-3">
            Hiển thị tất cả sách
          </button>
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-2">
          {items.map((book) => (
            <article
              key={book.MaDauSach}
              className="card stagger-item flex gap-4 p-4 transition hover:border-blue-200 hover:shadow-md"
            >
              <div
                className={`flex aspect-[3/4] w-24 shrink-0 flex-col justify-between rounded-lg bg-gradient-to-br p-3 text-white shadow-sm sm:w-28 ${coverGradientFor(
                  book.MaDauSach,
                )}`}
              >
                <div className="text-[10px] font-semibold uppercase tracking-wider text-white/75">
                  {book.BNB_ID}
                </div>
                <div className="line-clamp-3 text-xs font-bold leading-snug">
                  {book.TenSach}
                </div>
                <div className="truncate text-[10px] text-white/80">
                  {book.TenTacGia}
                </div>
              </div>

              <div className="flex min-w-0 flex-1 flex-col justify-between">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <h3
                      className="truncate text-base font-bold leading-snug text-slate-900"
                      title={book.TenSach}
                    >
                      {book.TenSach}
                    </h3>
                    <AvailabilityBadge availableCopies={book.available_copies} />
                  </div>
                  <p className="mt-1 text-sm text-slate-600">
                    Tác giả:{' '}
                    <span className="font-medium text-slate-800">{book.TenTacGia}</span>
                  </p>
                  <div className="mt-3 space-y-1 text-xs text-slate-500">
                    <p>
                      Nhà xuất bản: <strong className="text-slate-700">{book.NhaXuatBan ?? '—'}</strong>
                    </p>
                    <p>
                      Năm xuất bản: <strong className="text-slate-700">{book.NamXuatBan ?? '—'}</strong> · Ngôn ngữ:{' '}
                      <strong className="text-slate-700">{book.NgonNgu}</strong>
                    </p>
                    <p>
                      Số lượng:{' '}
                      <strong
                        className={
                          book.available_copies > 0 ? 'text-primary' : 'text-red-600'
                        }
                      >
                        Còn {book.available_copies} / {book.total_copies} bản
                      </strong>
                    </p>
                  </div>
                </div>
                <div className="mt-4 flex justify-end border-t border-slate-100 pt-3">
                  <Link
                    to={`/student/books/${book.MaDauSach}`}
                    className="btn-soft"
                  >
                    Xem chi tiết →
                  </Link>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {result && (
        <div className="enter-bottom">
          <Pagination
            page={result.page}
            totalPages={result.total_pages}
            total={result.total}
            onPageChange={setPage}
          />
        </div>
      )}
    </section>
  )
}
