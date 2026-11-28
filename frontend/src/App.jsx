import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Navbar from './components/Navbar'
import { homePathForRole, useAuth } from './context/AuthContext'
import LoginPage from './pages/LoginPage'
import ApprovalsPage from './pages/librarian/ApprovalsPage'
import CounterPage from './pages/librarian/CounterPage'
import OverduePage from './pages/librarian/OverduePage'
import WarehousePage from './pages/librarian/WarehousePage'
import UsersPage from './pages/admin/UsersPage'
import BookSearchPage from './pages/student/BookSearchPage'
import BookDetailPage from './pages/student/BookDetailPage'
import MyLoansPage from './pages/student/MyLoansPage'

const STUDENT_ROLES = ['SinhVien']
const STAFF_ROLES = ['ThuThu', 'Admin']
const ADMIN_ROLES = ['Admin']

function Loading() {
  return <p className="p-8 text-center text-slate-500">Đang tải...</p>
}

function ProtectedShell({ allowedRoles, children }) {
  const { token, user, loading } = useAuth()
  const location = useLocation()

  if (loading) return <Loading />
  if (!token || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (!allowedRoles.includes(user.role)) {
    return <Navigate to={homePathForRole(user.role)} replace />
  }
  return (
    <div className="flex min-h-screen flex-col bg-surface text-slate-800">
      <Navbar />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
        {children}
      </main>
      <footer className="border-t border-slate-200 bg-white py-4">
        <p className="mx-auto max-w-6xl px-4 text-center text-xs text-slate-400 sm:px-6">
          Hệ thống Quản lý Thư viện Đại học — Cổng thông tin tra cứu &amp; mượn sách
        </p>
      </footer>
    </div>
  )
}

function LoginRoute() {
  const { token, user, loading } = useAuth()
  if (loading) return <Loading />
  if (token && user) return <Navigate to={homePathForRole(user.role)} replace />
  return <LoginPage />
}

function RootRedirect() {
  const { token, user, loading } = useAuth()
  if (loading) return <Loading />
  return (
    <Navigate to={token && user ? homePathForRole(user.role) : '/login'} replace />
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path="/login" element={<LoginRoute />} />
      <Route
        path="/student/books"
        element={
          <ProtectedShell allowedRoles={STUDENT_ROLES}>
            <BookSearchPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/student/books/:id"
        element={
          <ProtectedShell allowedRoles={STUDENT_ROLES}>
            <BookDetailPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/student/loans"
        element={
          <ProtectedShell allowedRoles={STUDENT_ROLES}>
            <MyLoansPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/librarian/approvals"
        element={
          <ProtectedShell allowedRoles={STAFF_ROLES}>
            <ApprovalsPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/librarian/counter"
        element={
          <ProtectedShell allowedRoles={STAFF_ROLES}>
            <CounterPage />
          </ProtectedShell>
        }
      />
      <Route
        path="/librarian/overdue"
        element={
          <ProtectedShell allowedRoles={STAFF_ROLES}>
            <OverduePage />
          </ProtectedShell>
        }
      />
      <Route
        path="/librarian/warehouse"
        element={
          <ProtectedShell allowedRoles={STAFF_ROLES}>
            <WarehousePage />
          </ProtectedShell>
        }
      />
      <Route
        path="/admin/users"
        element={
          <ProtectedShell allowedRoles={ADMIN_ROLES}>
            <UsersPage />
          </ProtectedShell>
        }
      />
      <Route path="*" element={<RootRedirect />} />
    </Routes>
  )
}
