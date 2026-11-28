export default function Pagination({ page, totalPages, total, unit = 'đầu sách', onPageChange }) {
  const currentPage = Math.max(page, 1)
  const lastPage = Math.max(totalPages, 1)

  return (
    <div className="card flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <span className="text-sm text-slate-600">
        Tổng <strong className="text-slate-900">{total}</strong> {unit} · Trang{' '}
        <strong className="text-slate-900">{currentPage}</strong> / {lastPage}
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={currentPage <= 1}
          onClick={() => onPageChange(currentPage - 1)}
          className="btn-secondary px-3 py-1.5 text-xs"
        >
          ← Trước
        </button>
        <button
          type="button"
          disabled={currentPage >= lastPage}
          onClick={() => onPageChange(currentPage + 1)}
          className="btn-secondary px-3 py-1.5 text-xs"
        >
          Tiếp →
        </button>
      </div>
    </div>
  )
}
