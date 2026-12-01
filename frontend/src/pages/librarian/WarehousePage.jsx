import { useCallback, useEffect, useRef, useState } from 'react'
import endpoints from '../../api/endpoints'
import { useAuth } from '../../context/AuthContext'

const STATUS_LABELS = {
  CoTheMuon: 'Có thể mượn',
  DangGiuCho: 'Đang giữ chỗ',
  DangMuon: 'Đang mượn',
  BaoTri: 'Bảo trì',
  BiHong: 'Hư hỏng',
  Mat: 'Mất',
}

const COPY_STATUSES = Object.keys(STATUS_LABELS)
const INPUT_CLASS = 'input-field'
const BUTTON_CLASS = 'btn-primary'
const LIGHT_BUTTON_CLASS = 'btn-secondary'
const DANGER_BUTTON_CLASS =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-red-300 bg-white px-4 py-2.5 text-sm font-medium text-red-600 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60'

function statusLabel(status) {
  return STATUS_LABELS[status] ?? status
}

function messageOf(error, fallback) {
  return error.response?.data?.detail?.message || fallback
}

function Modal({ title, onClose, children }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]">
      <div className="card modal-animate max-h-[85vh] w-full max-w-2xl overflow-y-auto p-6">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
          <button type="button" className={LIGHT_BUTTON_CLASS} onClick={onClose}>
            Đóng
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      {children}
    </label>
  )
}

function BookForm({ book, onSubmit, onCancel }) {
  const editing = Boolean(book)
  const [form, setForm] = useState({
    bnb_id: book?.BNB_ID ?? '',
    ten_sach: book?.TenSach ?? '',
    ten_tac_gia: book?.TenTacGia ?? '',
    nha_xuat_ban: book?.NhaXuatBan ?? '',
    ngon_ngu: book?.NgonNgu ?? 'English',
    nam_xuat_ban: book?.NamXuatBan ?? '',
    gia_bia: book?.GiaBia ?? '',
    so_luong_ban_sao: 0,
    vi_tri_ke: 'A1-01',
  })
  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }))
  const numberOrNull = (value) => (value === '' ? null : Number(value))

  function handleSubmit(event) {
    event.preventDefault()
    const common = {
      ten_sach: form.ten_sach,
      ten_tac_gia: form.ten_tac_gia,
      nha_xuat_ban: form.nha_xuat_ban || null,
      ngon_ngu: form.ngon_ngu,
      nam_xuat_ban: numberOrNull(form.nam_xuat_ban),
      gia_bia: numberOrNull(form.gia_bia),
    }
    onSubmit(
      editing
        ? common
        : {
            ...common,
            bnb_id: form.bnb_id,
            so_luong_ban_sao: Number(form.so_luong_ban_sao),
            vi_tri_ke: form.vi_tri_ke,
          },
    )
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-4 sm:grid-cols-2">
      {!editing && (
        <Field label="Mã BNB">
          <input
            required
            className={INPUT_CLASS}
            value={form.bnb_id}
            onChange={(event) => set('bnb_id', event.target.value)}
          />
        </Field>
      )}
      <Field label="Tên sách">
        <input
          required
          className={INPUT_CLASS}
          value={form.ten_sach}
          onChange={(event) => set('ten_sach', event.target.value)}
        />
      </Field>
      <Field label="Tác giả">
        <input
          required
          className={INPUT_CLASS}
          value={form.ten_tac_gia}
          onChange={(event) => set('ten_tac_gia', event.target.value)}
        />
      </Field>
      <Field label="Nhà xuất bản">
        <input
          className={INPUT_CLASS}
          value={form.nha_xuat_ban}
          onChange={(event) => set('nha_xuat_ban', event.target.value)}
        />
      </Field>
      <Field label="Ngôn ngữ">
        <input
          className={INPUT_CLASS}
          value={form.ngon_ngu}
          onChange={(event) => set('ngon_ngu', event.target.value)}
        />
      </Field>
      <Field label="Năm xuất bản">
        <input
          type="number"
          className={INPUT_CLASS}
          value={form.nam_xuat_ban}
          onChange={(event) => set('nam_xuat_ban', event.target.value)}
        />
      </Field>
      <Field label="Giá bìa (VNĐ)">
        <input
          type="number"
          min="0"
          className={INPUT_CLASS}
          value={form.gia_bia}
          onChange={(event) => set('gia_bia', event.target.value)}
        />
      </Field>
      {!editing && (
        <>
          <Field label="Số bản sao ban đầu">
            <input
              type="number"
              min="0"
              className={INPUT_CLASS}
              value={form.so_luong_ban_sao}
              onChange={(event) => set('so_luong_ban_sao', event.target.value)}
            />
          </Field>
          <Field label="Vị trí kệ">
            <input
              className={INPUT_CLASS}
              value={form.vi_tri_ke}
              onChange={(event) => set('vi_tri_ke', event.target.value)}
            />
          </Field>
        </>
      )}
      <div className="flex justify-end gap-2 sm:col-span-2">
        <button type="button" className={LIGHT_BUTTON_CLASS} onClick={onCancel}>
          Hủy
        </button>
        <button type="submit" className={BUTTON_CLASS}>
          {editing ? 'Lưu thay đổi' : 'Thêm đầu sách'}
        </button>
      </div>
    </form>
  )
}

function CopyForm({ copy, onSubmit, onCancel }) {
  const editing = Boolean(copy)
  const [form, setForm] = useState({
    vi_tri_ke: copy?.ViTriKe ?? '',
    tinh_trang: copy?.TinhTrang ?? 'CoTheMuon',
  })

  function handleSubmit(event) {
    event.preventDefault()
    onSubmit(
      editing
        ? form
        : { vi_tri_ke: form.vi_tri_ke, tinh_trang: form.tinh_trang }
    )
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-4">
      <Field label="Vị trí kệ">
        <input
          required
          className={INPUT_CLASS}
          value={form.vi_tri_ke}
          onChange={(event) => setForm({ ...form, vi_tri_ke: event.target.value })}
        />
      </Field>
      <Field label="Tình trạng">
        <select
          className={INPUT_CLASS}
          value={form.tinh_trang}
          onChange={(event) => setForm({ ...form, tinh_trang: event.target.value })}
        >
          {COPY_STATUSES.map((status) => (
            <option key={status} value={status}>
              {statusLabel(status)}
            </option>
          ))}
        </select>
      </Field>
      <div className="flex justify-end gap-2">
        <button type="button" className={LIGHT_BUTTON_CLASS} onClick={onCancel}>
          Hủy
        </button>
        <button type="submit" className={BUTTON_CLASS}>
          {editing ? 'Lưu thay đổi' : 'Thêm bản sao'}
        </button>
      </div>
    </form>
  )
}

export default function WarehousePage() {
  const { isAdmin } = useAuth()
  const [report, setReport] = useState({ by_status: {}, by_shelf: {} })
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [bookModal, setBookModal] = useState(null)
  const [copyModal, setCopyModal] = useState(null)
  const [copiesOf, setCopiesOf] = useState(null)
  const [confirmTarget, setConfirmTarget] = useState(null)
  const [importFile, setImportFile] = useState(null)
  const [importing, setImporting] = useState(false)
  const [importReport, setImportReport] = useState(null)
  const fileInputRef = useRef(null)

  const loadReport = useCallback(async () => {
    try {
      const response = await endpoints.warehouseReport()
      setReport(response.data)
    } catch (requestError) {
      setError(messageOf(requestError, 'Không tải được thống kê kho sách.'))
    }
  }, [])

  const loadItems = useCallback(async () => {
    try {
      const response = await endpoints.warehouseItems({
        search,
        page,
        page_size: pageSize,
      })
      setItems(response.data.items)
      setTotal(response.data.total)
      setTotalPages(response.data.total_pages)
    } catch (requestError) {
      setError(messageOf(requestError, 'Không tải được danh sách sách.'))
    }
  }, [search, page, pageSize])

  useEffect(() => {
    loadReport()
  }, [loadReport])

  useEffect(() => {
    loadItems()
  }, [loadItems])

  async function refresh() {
    await Promise.all([loadReport(), loadItems()])
  }

  async function runMutation(task, successMessage) {
    setError('')
    setNotice('')
    try {
      await task()
      setNotice(successMessage)
      await refresh()
      return true
    } catch (requestError) {
      setError(messageOf(requestError, 'Thao tác không thành công.'))
      return false
    }
  }

  async function submitBook(payload) {
    const success = await runMutation(
      () =>
        bookModal.book
          ? endpoints.updateBook(bookModal.book.MaDauSach, payload)
          : endpoints.createBook(payload),
      bookModal.book ? 'Đã cập nhật đầu sách.' : 'Đã thêm đầu sách.',
    )
    if (success) setBookModal(null)
  }

  async function submitCopy(payload) {
    const success = await runMutation(
      () =>
        copyModal.copy
          ? endpoints.updateCopy(copyModal.copy.MaBanSao, payload)
          : endpoints.createCopy(copyModal.maDauSach, payload),
      copyModal.copy ? 'Đã cập nhật bản sao.' : 'Đã thêm bản sao.',
    )
    if (success) {
      setCopyModal(null)
      setCopiesOf(null)
    }
  }

  async function confirmDelete() {
    const target = confirmTarget
    const task = () =>
      target.kind === 'book'
        ? endpoints.deleteBook(target.id)
        : endpoints.deleteCopy(target.id)
    const success = await runMutation(
      task,
      target.kind === 'book' ? 'Đã xóa đầu sách.' : 'Đã xóa bản sao.',
    )
    if (success) {
      setConfirmTarget(null)
      if (target.kind === 'copy') setCopiesOf(null)
    }
  }

  async function downloadTemplate() {
    setError('')
    try {
      const response = await endpoints.importTemplate()
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.download = 'LMS_Import_Template.xlsx'
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (requestError) {
      setError(messageOf(requestError, 'Không tải được tệp mẫu.'))
    }
  }

  async function uploadImport() {
    if (!importFile) return
    setImporting(true)
    setError('')
    setNotice('')
    setImportReport(null)
    try {
      const response = await endpoints.importBooks(importFile)
      const result = response.data
      setImportReport(result)
      setNotice(
        `Nhập xong: ${result.imported_books} đầu sách, ${result.imported_copies} bản sao, ${result.skipped_duplicates} bản trùng.`,
      )
      setImportFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
      await refresh()
    } catch (requestError) {
      setError(messageOf(requestError, 'Nhập dữ liệu không thành công.'))
    } finally {
      setImporting(false)
    }
  }

  const statusCounts = report.by_status ?? {}
  const cards = [
    { label: 'Tổng đầu sách', value: report.total_titles ?? 0 },
    { label: 'Tổng bản sao', value: report.total_copies ?? 0 },
    { label: 'Có thể mượn', value: statusCounts.CoTheMuon ?? 0 },
    {
      label: 'Đang mượn / giữ chỗ',
      value: (statusCounts.DangMuon ?? 0) + (statusCounts.DangGiuCho ?? 0),
    },
  ]

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title">Quản lý kho sách</h1>
          <p className="page-subtitle">
            Thêm, chỉnh sửa và kiểm tra tình trạng đầu sách và bản sao.
          </p>
        </div>
        <button className={BUTTON_CLASS} onClick={() => setBookModal({ book: null })}>
          + Thêm đầu sách
        </button>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {notice && (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
          {notice}
        </p>
      )}

      <div className="card-pad enter-top">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold text-slate-900">Nhập sách hàng loạt</h2>
            <p className="mt-1 text-sm text-slate-600">
              Hỗ trợ tệp .xlsx (mẫu nội bộ) hoặc .csv (định dạng dữ liệu BNB).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className={LIGHT_BUTTON_CLASS}
              onClick={downloadTemplate}
            >
              Tải tệp mẫu Excel
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.csv"
              className="text-sm text-slate-600"
              onChange={(event) => setImportFile(event.target.files?.[0] ?? null)}
            />
            <button
              type="button"
              className={BUTTON_CLASS}
              disabled={!importFile || importing}
              onClick={uploadImport}
            >
              {importing ? 'Đang nhập...' : 'Nhập dữ liệu'}
            </button>
          </div>
        </div>
        {importReport && (
          <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
            <div className="flex flex-wrap gap-4 text-sm text-slate-700">
              <span>Đầu sách nhập: <strong>{importReport.imported_books}</strong></span>
              <span>Bản sao nhập: <strong>{importReport.imported_copies}</strong></span>
              <span>
                Bản trùng bỏ qua: <strong>{importReport.skipped_duplicates}</strong>
              </span>
              <span>Lỗi: <strong>{importReport.errors.length}</strong></span>
            </div>
            {importReport.errors.length > 0 && (
              <table className="w-full border-collapse text-sm">
                <thead className="table-head">
                  <tr>
                    <th className="table-cell">Dòng</th>
                    <th className="table-cell">Lý do</th>
                  </tr>
                </thead>
                <tbody>
                  {importReport.errors.map((item) => (
                    <tr key={item.row} className="border-t border-slate-100">
                      <td className="table-cell">{item.row}</td>
                      <td className="table-cell text-red-700">{item.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((card) => (
          <div key={card.label} className="card p-4">
            <p className="text-sm text-slate-500">{card.label}</p>
            <p className="mt-1 text-2xl font-semibold text-slate-900">{card.value}</p>
          </div>
        ))}
      </div>

      <div className="card-pad flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium text-slate-700">Tình trạng kho:</span>
        {COPY_STATUSES.map((status) => (
          <span key={status} className="status-pill bg-slate-100 text-slate-600">
            <span className="h-1.5 w-1.5 rounded-full bg-primary" aria-hidden="true" />
            {statusLabel(status)}: {statusCounts[status] ?? 0}
          </span>
        ))}
      </div>

      <div className="card-pad">
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            setPage(1)
            setSearch(searchInput.trim())
          }}
        >
          <input
            className={`${INPUT_CLASS} max-w-md`}
            placeholder="Tìm theo tên sách, tác giả hoặc viết tắt"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
          />
          <button type="submit" className={BUTTON_CLASS}>
            <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
            Tìm kiếm
          </button>
          <button
            type="button"
            className={LIGHT_BUTTON_CLASS}
            onClick={() => {
              setSearchInput('')
              setSearch('')
              setPage(1)
            }}
          >
            Xóa tìm kiếm
          </button>
          <span className="ml-auto text-sm text-slate-500">
            Tổng: {total} đầu sách
          </span>
        </form>
      </div>

      <div className="card enter-bottom overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead className="table-head">
            <tr>
              <th className="table-cell">Tên sách</th>
              <th className="table-cell">Tác giả</th>
              <th className="table-cell">BNB</th>
              <th className="table-cell">NXB</th>
              <th className="table-cell">Năm</th>
              <th className="table-cell">Giá bìa</th>
              <th className="table-cell">Bản sao</th>
              <th className="table-cell">Có thể mượn</th>
              <th className="table-cell">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr>
                <td colSpan={9} className="table-cell text-center text-slate-500">
                  Không tìm thấy sách phù hợp
                </td>
              </tr>
            ) : (
              items.map((book) => (
                <tr key={book.MaDauSach} className="border-t border-slate-100">
                  <td className="table-cell font-medium text-slate-800">{book.TenSach}</td>
                  <td className="table-cell">{book.TenTacGia}</td>
                  <td className="table-cell">{book.BNB_ID}</td>
                  <td className="table-cell">{book.NhaXuatBan || '—'}</td>
                  <td className="table-cell">{book.NamXuatBan ?? '—'}</td>
                  <td className="table-cell">{book.GiaBia.toLocaleString('vi-VN')}đ</td>
                  <td className="table-cell">{book.total_copies}</td>
                  <td className="table-cell">{book.available_copies}</td>
                  <td className="table-cell">
                    <div className="flex flex-wrap gap-2">
                      <button
                        className={LIGHT_BUTTON_CLASS}
                        onClick={() => setBookModal({ book })}
                      >
                        Sửa
                      </button>
                      <button
                        className={LIGHT_BUTTON_CLASS}
                        onClick={() => setCopiesOf(book)}
                      >
                        Bản sao ({book.copies.length})
                      </button>
                      {isAdmin && (
                        <button
                          className={DANGER_BUTTON_CLASS}
                          onClick={() =>
                            setConfirmTarget({
                              kind: 'book',
                              id: book.MaDauSach,
                              name: book.TenSach,
                            })
                          }
                        >
                          Xóa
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

      {bookModal && (
        <Modal
          title={bookModal.book ? 'Chỉnh sửa đầu sách' : 'Thêm đầu sách'}
          onClose={() => setBookModal(null)}
        >
          <BookForm
            book={bookModal.book}
            onSubmit={submitBook}
            onCancel={() => setBookModal(null)}
          />
        </Modal>
      )}

      {copyModal && (
        <Modal
          title={copyModal.copy ? 'Chỉnh sửa bản sao' : 'Thêm bản sao'}
          onClose={() => setCopyModal(null)}
        >
          <CopyForm
            copy={copyModal.copy}
            onSubmit={submitCopy}
            onCancel={() => setCopyModal(null)}
          />
        </Modal>
      )}

      {copiesOf && (
        <Modal title={`Bản sao của: ${copiesOf.TenSach}`} onClose={() => setCopiesOf(null)}>
          <div className="mb-4 flex justify-end">
            <button
              className={BUTTON_CLASS}
              onClick={() => setCopyModal({ maDauSach: copiesOf.MaDauSach, copy: null })}
            >
              + Thêm bản sao
            </button>
          </div>
          <table className="w-full border-collapse text-sm">
            <thead className="table-head">
              <tr>
                <th className="table-cell">Mã bản sao</th>
                <th className="table-cell">Vị trí kệ</th>
                <th className="table-cell">Tình trạng</th>
                <th className="table-cell">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {copiesOf.copies.length === 0 ? (
                <tr>
                  <td colSpan={4} className="p-4 text-center text-slate-500">
                    Chưa có bản sao nào
                  </td>
                </tr>
              ) : (
                copiesOf.copies.map((copy) => (
                  <tr key={copy.MaBanSao} className="border-t border-slate-100">
                    <td className="table-cell">{copy.MaBanSao}</td>
                    <td className="table-cell">{copy.ViTriKe}</td>
                    <td className="table-cell">{statusLabel(copy.TinhTrang)}</td>
                    <td className="table-cell">
                      <div className="flex gap-2">
                        <button
                          className={LIGHT_BUTTON_CLASS}
                          onClick={() =>
                            setCopyModal({ maDauSach: copiesOf.MaDauSach, copy })
                          }
                        >
                          Sửa
                        </button>
                        {isAdmin && (
                          <button
                            className={DANGER_BUTTON_CLASS}
                            onClick={() =>
                              setConfirmTarget({
                                kind: 'copy',
                                id: copy.MaBanSao,
                                name: copy.MaBanSao,
                              })
                            }
                          >
                            Xóa
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </Modal>
      )}

      {confirmTarget && (
        <Modal title="Xác nhận xóa" onClose={() => setConfirmTarget(null)}>
          <p className="text-sm text-slate-700">
            Bạn có chắc muốn xóa {confirmTarget.name}? Hành động này không thể hoàn tác
            và sẽ được ghi vào nhật ký kho.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <button
              className={LIGHT_BUTTON_CLASS}
              onClick={() => setConfirmTarget(null)}
            >
              Hủy
            </button>
            <button className={DANGER_BUTTON_CLASS} onClick={confirmDelete}>
              Xác nhận xóa
            </button>
          </div>
        </Modal>
      )}
    </section>
  )
}
