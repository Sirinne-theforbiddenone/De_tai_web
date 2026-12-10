import { useCallback, useEffect, useState } from 'react'
import endpoints from '../../api/endpoints'
import Pagination from '../../components/Pagination'

const INPUT_CLASS = 'input-field'
const BUTTON_CLASS = 'btn-primary'
const LIGHT_BUTTON_CLASS = 'btn-secondary'
const DANGER_BUTTON_CLASS =
  'inline-flex items-center justify-center gap-2 rounded-lg border border-red-300 bg-white px-4 py-2.5 text-sm font-medium text-red-600 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60'
const TH_CLASS = 'table-cell'
const TD_CLASS = 'table-cell'

const ROLE_LABELS = { ThuThu: 'Thủ thư', Admin: 'Quản trị viên' }
const SHIFT_LABELS = { Sang: 'Sáng', Chieu: 'Chiều', Full: 'Cả ngày' }
const ACTION_LABELS = {
  NhapMoi: 'Nhập mới',
  CapNhat: 'Cập nhật',
  BaoTri: 'Bảo trì',
  Import: 'Nhập file',
  Xoa: 'Xóa',
}

const CARD_STATUS_LABELS = {
  ChoDuyet: 'Chờ duyệt',
  DaDuyet: 'Đã duyệt',
  TuChoi: 'Bị từ chối',
}

function messageOf(error, fallback) {
  return error.response?.data?.detail?.message || fallback
}

function formatTime(value) {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? '' : parsed.toLocaleString('vi-VN')
}

function Modal({ title, onClose, children }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]">
      <div className="card modal-animate max-h-[85vh] w-full max-w-xl overflow-y-auto p-6">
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

function AccountForm({ mode, account, onSubmit, onCancel }) {
  const staff = mode === 'staff'
  const editing = Boolean(account)
  const [form, setForm] = useState({
    id: account?.MaSV ?? account?.MaTT ?? '',
    ten: account?.TenSV ?? account?.TenTT ?? '',
    email: account?.Email ?? '',
    sdt: account?.SDT ?? '',
    password: '',
    ngay_het_han_the: account?.NgayHetHanThe ?? '',
    ca_truc: account?.CaTruc ?? 'Sang',
    vai_tro: account?.VaiTro ?? 'ThuThu',
  })
  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }))

  function handleSubmit(event) {
    event.preventDefault()
    const payload = {
      [staff ? 'ten_tt' : 'ten_sv']: form.ten,
      email: form.email,
      sdt: form.sdt || null,
    }
    if (form.password) payload.password = form.password
    if (staff) {
      payload.ca_truc = form.ca_truc
      payload.vai_tro = form.vai_tro
      if (!editing) payload.ma_tt = form.id
    } else {
      payload.ngay_het_han_the = form.ngay_het_han_the
      if (!editing) payload.ma_sv = form.id
    }
    onSubmit(payload)
  }

  return (
    <form onSubmit={handleSubmit} className="grid gap-4 sm:grid-cols-2">
      <Field label={staff ? 'Mã nhân viên' : 'Mã sinh viên'}>
        <input
          required
          disabled={editing}
          className={INPUT_CLASS}
          value={form.id}
          onChange={(event) => set('id', event.target.value)}
        />
      </Field>
      <Field label="Họ tên">
        <input
          required
          className={INPUT_CLASS}
          value={form.ten}
          onChange={(event) => set('ten', event.target.value)}
        />
      </Field>
      <Field label="Email">
        <input
          required
          type="email"
          className={INPUT_CLASS}
          value={form.email}
          onChange={(event) => set('email', event.target.value)}
        />
      </Field>
      <Field label="Điện thoại">
        <input
          className={INPUT_CLASS}
          value={form.sdt}
          onChange={(event) => set('sdt', event.target.value)}
        />
      </Field>
      <Field label={editing ? 'Mật khẩu mới (để trống nếu giữ nguyên)' : 'Mật khẩu'}>
        <input
          required={!editing}
          type="password"
          className={INPUT_CLASS}
          value={form.password}
          onChange={(event) => set('password', event.target.value)}
        />
      </Field>
      {staff ? (
        <>
          <Field label="Vai trò">
            <select
              className={INPUT_CLASS}
              value={form.vai_tro}
              onChange={(event) => set('vai_tro', event.target.value)}
            >
              {Object.entries(ROLE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Ca trực">
            <select
              className={INPUT_CLASS}
              value={form.ca_truc}
              onChange={(event) => set('ca_truc', event.target.value)}
            >
              {Object.entries(SHIFT_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
        </>
      ) : (
        <Field label="Hạn thẻ thư viện">
          <input
            required
            type="date"
            className={INPUT_CLASS}
            value={form.ngay_het_han_the}
            onChange={(event) => set('ngay_het_han_the', event.target.value)}
          />
        </Field>
      )}
      <div className="flex justify-end gap-2 sm:col-span-2">
        <button type="button" className={LIGHT_BUTTON_CLASS} onClick={onCancel}>
          Hủy
        </button>
        <button type="submit" className={BUTTON_CLASS}>
          {editing ? 'Lưu thay đổi' : 'Tạo tài khoản'}
        </button>
      </div>
    </form>
  )
}

export default function UsersPage() {
  const [tab, setTab] = useState('students')
  const [students, setStudents] = useState([])
  const [staff, setStaff] = useState([])
  const [logs, setLogs] = useState({ items: [], total: 0, total_pages: 1 })
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [modal, setModal] = useState(null)
  const [running, setRunning] = useState(false)
  const [cardRequests, setCardRequests] = useState([])

  const loadStudents = useCallback(async () => {
    try {
      const response = await endpoints.adminStudents()
      setStudents(response.data)
    } catch (loadError) {
      setError(messageOf(loadError, 'Không tải được danh sách sinh viên.'))
    }
  }, [])

  const loadStaff = useCallback(async () => {
    try {
      const response = await endpoints.adminStaff()
      setStaff(response.data)
    } catch (loadError) {
      setError(messageOf(loadError, 'Không tải được danh sách nhân viên.'))
    }
  }, [])

  const loadLogs = useCallback(async () => {
    try {
      const response = await endpoints.adminLogs({ page, page_size: 10 })
      setLogs(response.data)
    } catch (loadError) {
      setError(messageOf(loadError, 'Không tải được nhật ký kho.'))
    }
  }, [page])

  // ******************************************************************
  // Purpose: Load the library-card request queue for admin review.
  // Inputs: None.
  // Returns: None; the result replaces the request state.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  const loadCardRequests = useCallback(async () => {
    try {
      const response = await endpoints.adminCardRequests()
      setCardRequests(response.data)
      setError('')
    } catch (loadError) {
      setError(messageOf(loadError, 'Không tải được yêu cầu cấp thẻ.'))
    }
  }, [])

  useEffect(() => {
    if (tab === 'students') loadStudents()
    else if (tab === 'staff') loadStaff()
    else if (tab === 'cards') loadCardRequests()
    else loadLogs()
  }, [tab, loadStudents, loadStaff, loadCardRequests, loadLogs])

  function switchTab(nextTab) {
    setTab(nextTab)
    setPage(1)
    setError('')
    setNotice('')
  }

  async function saveAccount(payload) {
    const mode = modal.mode
    const id = modal.account?.[mode === 'staff' ? 'MaTT' : 'MaSV']
    const request =
      mode === 'staff'
        ? id
          ? endpoints.updateStaff(id, payload)
          : endpoints.createStaff(payload)
        : id
          ? endpoints.updateStudent(id, payload)
          : endpoints.createStudent(payload)
    try {
      await request
      setModal(null)
      setNotice('Đã lưu tài khoản thành công.')
      setError('')
      if (mode === 'staff') loadStaff()
      else loadStudents()
    } catch (saveError) {
      setError(messageOf(saveError, 'Không lưu được tài khoản.'))
    }
  }

  async function toggleActive(account) {
    const request =
      tab === 'staff'
        ? endpoints.updateStaff(account.MaTT, { is_active: !account.is_active })
        : endpoints.updateStudent(account.MaSV, { is_active: !account.is_active })
    try {
      await request
      setNotice(
        account.is_active
          ? `Đã khóa tài khoản ${account.MaSV ?? account.MaTT}.`
          : `Đã mở khóa tài khoản ${account.MaSV ?? account.MaTT}.`
      )
      setError('')
      if (tab === 'staff') loadStaff()
      else loadStudents()
    } catch (toggleError) {
      setError(messageOf(toggleError, 'Không thay đổi được trạng thái tài khoản.'))
    }
  }

  // ******************************************************************
  // Purpose: Approve or reject one card request and refresh the queue.
  // Inputs: maYeuCau: Request id being decided.
  //         action: Either "approve" or "reject".
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  async function decideCard(maYeuCau, action) {
    try {
      await (action === 'approve'
        ? endpoints.approveCardRequest(maYeuCau)
        : endpoints.rejectCardRequest(maYeuCau))
      setNotice(
        action === 'approve'
          ? `Đã duyệt và cấp thẻ cho yêu cầu #${maYeuCau}.`
          : `Đã từ chối yêu cầu #${maYeuCau}.`,
      )
      setError('')
      loadCardRequests()
    } catch (cardError) {
      setError(messageOf(cardError, 'Không xử lý được yêu cầu cấp thẻ.'))
    }
  }

  async function triggerJobs() {    setRunning(true)
    try {
      const response = await endpoints.runAdminJobs()
      setNotice(
        `Đã chạy tác vụ: ${response.data.reminders_created} nhắc nhở, ${response.data.loans_deleted} phiếu được dọn dẹp.`
      )
      setError('')
    } catch (jobError) {
      setError(messageOf(jobError, 'Không chạy được tác vụ bảo trì.'))
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title">Quản lý người dùng</h1>
          <p className="page-subtitle">
            Quản lý tài khoản sinh viên, nhân viên và xem nhật ký kho.
          </p>
        </div>
        <button
          type="button"
          className={LIGHT_BUTTON_CLASS}
          onClick={triggerJobs}
          disabled={running}
        >
          {running ? 'Đang chạy...' : 'Chạy tác vụ bảo trì'}
        </button>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {notice && (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {notice}
        </p>
      )}

      <div className="card enter-top flex flex-wrap gap-2 p-2">
        {[
          ['students', 'Sinh viên'],
          ['staff', 'Nhân viên'],
          ['cards', 'Yêu cầu cấp thẻ'],
          ['logs', 'Nhật ký kho'],
        ].map(([value, label]) => (
          <button
            key={value}
            type="button"
            onClick={() => switchTab(value)}
            className={
              tab === value ? BUTTON_CLASS : LIGHT_BUTTON_CLASS
            }
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'students' && (
        <section className="card-pad enter-bottom">
          <div className="mb-3 flex justify-end">
            <button
              type="button"
              className={BUTTON_CLASS}
              onClick={() => setModal({ mode: 'students' })}
            >
              Thêm sinh viên
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead className="table-head">
                <tr>
                  <th className={TH_CLASS}>Mã SV</th>
                  <th className={TH_CLASS}>Họ tên</th>
                  <th className={TH_CLASS}>Email</th>
                  <th className={TH_CLASS}>Hạn thẻ</th>
                  <th className={TH_CLASS}>Trạng thái</th>
                  <th className={TH_CLASS}>Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {students.map((student) => (
                  <tr key={student.MaSV}>
                    <td className={TD_CLASS}>{student.MaSV}</td>
                    <td className={TD_CLASS}>{student.TenSV}</td>
                    <td className={TD_CLASS}>{student.Email}</td>
                    <td className={TD_CLASS}>{student.NgayHetHanThe}</td>
                    <td className={TD_CLASS}>
                      <span
                        className={`status-pill ${
                          student.is_active
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            student.is_active ? 'bg-emerald-500' : 'bg-slate-400'
                          }`}
                          aria-hidden="true"
                        />
                        {student.is_active ? 'Đang hoạt động' : 'Đã khóa'}
                      </span>
                    </td>
                    <td className={TD_CLASS}>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className={LIGHT_BUTTON_CLASS}
                          onClick={() =>
                            setModal({ mode: 'students', account: student })
                          }
                        >
                          Sửa
                        </button>
                        <button
                          type="button"
                          className={
                            student.is_active ? DANGER_BUTTON_CLASS : LIGHT_BUTTON_CLASS
                          }
                          onClick={() => toggleActive(student)}
                        >
                          {student.is_active ? 'Khóa' : 'Mở khóa'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {students.length === 0 && (
              <p className="py-6 text-center text-sm text-slate-500">
                Không có sinh viên nào.
              </p>
            )}
          </div>
        </section>
      )}

      {tab === 'staff' && (
        <section className="card-pad enter-bottom">
          <div className="mb-3 flex justify-end">
            <button
              type="button"
              className={BUTTON_CLASS}
              onClick={() => setModal({ mode: 'staff' })}
            >
              Thêm nhân viên
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead className="table-head">
                <tr>
                  <th className={TH_CLASS}>Mã TT</th>
                  <th className={TH_CLASS}>Họ tên</th>
                  <th className={TH_CLASS}>Email</th>
                  <th className={TH_CLASS}>Vai trò</th>
                  <th className={TH_CLASS}>Ca trực</th>
                  <th className={TH_CLASS}>Trạng thái</th>
                  <th className={TH_CLASS}>Thao tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {staff.map((member) => (
                  <tr key={member.MaTT}>
                    <td className={TD_CLASS}>{member.MaTT}</td>
                    <td className={TD_CLASS}>{member.TenTT}</td>
                    <td className={TD_CLASS}>{member.Email}</td>
                    <td className={TD_CLASS}>
                      {ROLE_LABELS[member.VaiTro] ?? member.VaiTro}
                    </td>
                    <td className={TD_CLASS}>
                      {SHIFT_LABELS[member.CaTruc] ?? member.CaTruc ?? '—'}
                    </td>
                    <td className={TD_CLASS}>
                      <span
                        className={`status-pill ${
                          member.is_active
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            member.is_active ? 'bg-emerald-500' : 'bg-slate-400'
                          }`}
                          aria-hidden="true"
                        />
                        {member.is_active ? 'Đang hoạt động' : 'Đã khóa'}
                      </span>
                    </td>
                    <td className={TD_CLASS}>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className={LIGHT_BUTTON_CLASS}
                          onClick={() => setModal({ mode: 'staff', account: member })}
                        >
                          Sửa
                        </button>
                        <button
                          type="button"
                          className={
                            member.is_active ? DANGER_BUTTON_CLASS : LIGHT_BUTTON_CLASS
                          }
                          onClick={() => toggleActive(member)}
                        >
                          {member.is_active ? 'Khóa' : 'Mở khóa'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {staff.length === 0 && (
              <p className="py-6 text-center text-sm text-slate-500">
                Không có nhân viên nào.
              </p>
            )}
          </div>
        </section>
      )}

      {tab === 'logs' && (
        <section className="enter-bottom space-y-3">
          <div className="card-pad overflow-x-auto">
            <table className="w-full border-collapse">
              <thead className="table-head">
                <tr>
                  <th className={TH_CLASS}>Thời gian</th>
                  <th className={TH_CLASS}>Loại thao tác</th>
                  <th className={TH_CLASS}>Nhân viên</th>
                  <th className={TH_CLASS}>Bản sao</th>
                  <th className={TH_CLASS}>Ghi chú</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {logs.items.map((log) => (
                  <tr key={log.MaQuanLy}>
                    <td className={TD_CLASS}>{formatTime(log.ThoiGian)}</td>
                    <td className={TD_CLASS}>
                      {ACTION_LABELS[log.LoaiThaoTac] ?? log.LoaiThaoTac}
                    </td>
                    <td className={TD_CLASS}>{log.MaTT ?? '—'}</td>
                    <td className={TD_CLASS}>{log.MaBanSao ?? '—'}</td>
                    <td className={TD_CLASS}>{log.GhiChu ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {logs.items.length === 0 && (
              <p className="py-6 text-center text-sm text-slate-500">
                Không có nhật ký nào.
              </p>
            )}
          </div>
          <Pagination
            page={page}
            totalPages={logs.total_pages}
            total={logs.total}
            unit="bản ghi"
            onPageChange={setPage}
          />
        </section>
      )}

      {tab === 'cards' && (
        <section className="card-pad enter-bottom overflow-x-auto">
          <table className="w-full border-collapse">
            <thead className="table-head">
              <tr>
                <th className={TH_CLASS}>Ngày yêu cầu</th>
                <th className={TH_CLASS}>Mã SV</th>
                <th className={TH_CLASS}>Họ tên</th>
                <th className={TH_CLASS}>Email</th>
                <th className={TH_CLASS}>SĐT</th>
                <th className={TH_CLASS}>Trạng thái</th>
                <th className={TH_CLASS}>Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {cardRequests.length === 0 ? (
                <tr>
                  <td colSpan={7} className={TD_CLASS}>
                    Không có yêu cầu cấp thẻ nào.
                  </td>
                </tr>
              ) : (
                cardRequests.map((request) => (
                  <tr key={request.MaYeuCau}>
                    <td className={TD_CLASS}>{formatTime(request.NgayYeuCau)}</td>
                    <td className={TD_CLASS}>{request.MaSV}</td>
                    <td className={TD_CLASS}>{request.TenSV}</td>
                    <td className={TD_CLASS}>{request.Email}</td>
                    <td className={TD_CLASS}>{request.SDT ?? '—'}</td>
                    <td className={TD_CLASS}>
                      {CARD_STATUS_LABELS[request.TrangThai] ?? request.TrangThai}
                    </td>
                    <td className={TD_CLASS}>
                      {request.TrangThai === 'ChoDuyet' && (
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            className={BUTTON_CLASS}
                            onClick={() => decideCard(request.MaYeuCau, 'approve')}
                          >
                            Duyệt
                          </button>
                          <button
                            type="button"
                            className={LIGHT_BUTTON_CLASS}
                            onClick={() => decideCard(request.MaYeuCau, 'reject')}
                          >
                            Từ chối
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </section>
      )}

      {modal && (
        <Modal
          title={
            modal.account
              ? modal.mode === 'staff'
                ? 'Sửa nhân viên'
                : 'Sửa sinh viên'
              : modal.mode === 'staff'
                ? 'Thêm nhân viên'
                : 'Thêm sinh viên'
          }
          onClose={() => setModal(null)}
        >
          <AccountForm
            mode={modal.mode}
            account={modal.account}
            onSubmit={saveAccount}
            onCancel={() => setModal(null)}
          />
        </Modal>
      )}
    </div>
  )
}
