import client from './client'

// Single source of truth for API calls. Feature tickets add their endpoints here.
export const endpoints = {
  health: () => client.get('/health', { baseURL: '' }),
  login: (email, password) => client.post('/auth/login', { email, password }),
  register: (payload) => client.post('/students/register', payload),
  me: () => client.get('/auth/me'),

  // Ticket 03: catalog search and detail.
  searchBooks: (params) => client.get('/books', { params }),
  getBook: (maDauSach) => client.get(`/books/${encodeURIComponent(maDauSach)}`),
  // Ticket 04: borrow request submission.
  submitBorrow: (maDauSach) => client.post('/loans', { ma_dau_sach: maDauSach }),
  // Ticket 05: my loans, self-cancel and notifications.
  myLoans: () => client.get('/loans/my'),
  cancelLoan: (maPhieu) => client.post(`/loans/${encodeURIComponent(maPhieu)}/cancel`),
  myNotifications: () => client.get('/notifications/my'),
  markNotificationRead: (maTb) => client.put(`/notifications/${maTb}/read`),

  // Ticket 06: librarian approvals.
  listLoans: (params) => client.get('/loans', { params }),
  approveLoan: (maPhieu, hanTra) =>
    client.post(`/loans/${encodeURIComponent(maPhieu)}/approve`, {
      han_tra: hanTra,
    }),
  readyLoan: (maPhieu) => client.post(`/loans/${encodeURIComponent(maPhieu)}/ready`),
  rejectLoan: (maPhieu, lyDoTuChoi) =>
    client.post(`/loans/${encodeURIComponent(maPhieu)}/reject`, {
      ly_do_tu_choi: lyDoTuChoi,
    }),
  bulkLoanAction: (maPhieuList, action) =>
    client.post('/loans/bulk-action', { ma_phieu_list: maPhieuList, action }),
  // Ticket 07: counter handover verification.
  handoverLoan: (maPhieu, maSv, maBanSao) =>
    client.post(`/loans/${encodeURIComponent(maPhieu)}/handover`, {
      ma_sv: maSv,
      ma_ban_sao: maBanSao,
    }),
  // Ticket 08: counter returns, fine preview and payment confirmation.
  lookupReturn: (maSv, maBanSao) =>
    client.get('/loans/counter/lookup', {
      params: { ma_sv: maSv, ma_ban_sao: maBanSao },
    }),
  processReturn: (payload) => client.post('/loans/counter/return', payload),
  payFine: (maPhieu, maBanSao) =>
    client.post(
      `/loans/${encodeURIComponent(maPhieu)}/items/${encodeURIComponent(maBanSao)}/pay`,
    ),

  // Ticket 09: overdue tracking and escalation filter.
  overdueLoans: (params) => client.get('/loans/overdue', { params }),
  // Fine collection: unpaid list plus the total debt of the filter.
  finesList: (params) => client.get('/loans/fines', { params }),
  fineHistory: () => client.get('/loans/fines/history'),

  // Student self-service: card status, card requests and self-payment.
  myCard: () => client.get('/students/me/card'),
  requestCard: (sdt) => client.post('/students/me/card-request', { sdt }),
  myFines: () => client.get('/students/me/fines'),
  selfPayFine: (maPhieu, maBanSao) =>
    client.post(
      `/students/me/fines/${encodeURIComponent(maPhieu)}/${encodeURIComponent(maBanSao)}/pay`,
    ),
  myPayments: () => client.get('/students/me/payments'),

  // Ticket 10: warehouse CRUD, inventory report and warehouse table.
  warehouseReport: () => client.get('/books/inventory/report'),
  warehouseItems: ({ search, page, page_size }) =>
    client.get('/books/inventory/items', { params: { search, page, page_size } }),
  createBook: (payload) => client.post('/books', payload),
  updateBook: (maDauSach, payload) =>
    client.put(`/books/${encodeURIComponent(maDauSach)}`, payload),
  deleteBook: (maDauSach) =>
    client.delete(`/books/${encodeURIComponent(maDauSach)}`),
  createCopy: (maDauSach, payload) =>
    client.post(`/books/${encodeURIComponent(maDauSach)}/copies`, payload),
  updateCopy: (maBanSao, payload) =>
    client.put(`/books/copies/${encodeURIComponent(maBanSao)}`, payload),
  deleteCopy: (maBanSao) =>
    client.delete(`/books/copies/${encodeURIComponent(maBanSao)}`),

  // Ticket 11: dual-format Excel/CSV import and downloadable template.
  importTemplate: () =>
    client.get('/books/import/template', { responseType: 'blob' }),
  importBooks: (file) => {
    const form = new FormData()
    form.append('file', file)
    return client.post('/books/import', form)
  },

  // Ticket 12: admin accounts, warehouse audit log and manual jobs.
  adminStudents: () => client.get('/admin/students'),
  createStudent: (payload) => client.post('/admin/students', payload),
  updateStudent: (maSv, payload) =>
    client.put(`/admin/students/${encodeURIComponent(maSv)}`, payload),
  adminStaff: () => client.get('/admin/staff'),
  createStaff: (payload) => client.post('/admin/staff', payload),
  updateStaff: (maTt, payload) =>
    client.put(`/admin/staff/${encodeURIComponent(maTt)}`, payload),
  adminLogs: (params) => client.get('/admin/logs', { params }),
  runAdminJobs: () => client.post('/admin/jobs/run'),
  adminCardRequests: (params) =>
    client.get('/admin/card-requests', { params }),
  approveCardRequest: (maYeuCau) =>
    client.post(`/admin/card-requests/${maYeuCau}/approve`),
  rejectCardRequest: (maYeuCau) =>
    client.post(`/admin/card-requests/${maYeuCau}/reject`),
}

export default endpoints
