import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import endpoints from '../api/endpoints'
import { homePathForRole, useAuth } from '../context/AuthContext'

const ROLE_LABELS = {
  SinhVien: 'Sinh viên',
  ThuThu: 'Thủ thư',
  Admin: 'Quản trị viên',
}

const STUDENT_LINKS = [
  { to: '/student/books', label: 'Tra cứu sách' },
  { to: '/student/loans', label: 'Phiếu mượn của tôi' },
]

const STAFF_LINKS = [
  { to: '/librarian/approvals', label: 'Duyệt yêu cầu' },
  { to: '/librarian/counter', label: 'Quầy giao dịch' },
  { to: '/librarian/overdue', label: 'Sách quá hạn' },
  { to: '/librarian/warehouse', label: 'Kho sách' },
]

const ADMIN_LINKS = [{ to: '/admin/users', label: 'Người dùng' }]

function formatNotificationTime(value) {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? '' : parsed.toLocaleString('vi-VN')
}

function initialsFor(name) {
  const parts = String(name ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (parts.length === 0) return '?'
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
}

export default function Navbar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [bellOpen, setBellOpen] = useState(false)
  const isStudent = user?.role === 'SinhVien'

  useEffect(() => {
    if (!isStudent) {
      setNotifications([])
      setUnreadCount(0)
      return undefined
    }
    let active = true
    endpoints
      .myNotifications()
      .then((response) => {
        if (active) {
          setNotifications(response.data.items)
          setUnreadCount(response.data.unread_count)
        }
      })
      .catch(() => {
        if (active) setNotifications([])
      })
    return () => {
      active = false
    }
  }, [isStudent])

  async function handleNotificationClick(notification) {
    setBellOpen(false)
    if (notification.DaDoc) return
    try {
      await endpoints.markNotificationRead(notification.MaTB)
      setNotifications((current) =>
        current.map((item) =>
          item.MaTB === notification.MaTB ? { ...item, DaDoc: true } : item,
        ),
      )
      setUnreadCount((count) => Math.max(0, count - 1))
    } catch {
      // Keep the badge unchanged when the server refuses the update.
    }
  }

  const links =
    user?.role === 'SinhVien'
      ? STUDENT_LINKS
      : [
          ...STAFF_LINKS,
          ...(user?.role === 'Admin' ? ADMIN_LINKS : []),
        ]

  function handleLogout() {
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <header className="sticky top-0 z-40 bg-primary text-white shadow-sm">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <Link
          to={homePathForRole(user?.role)}
          className="flex items-center gap-3"
        >
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-white/20 bg-white/15">
            <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="2"
                d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"
              />
            </svg>
          </div>
          <div>
            <div className="text-base font-bold leading-tight tracking-tight sm:text-lg">
              THƯ VIỆN ĐẠI HỌC
            </div>
            <div className="hidden text-[11px] text-blue-200 sm:block">
              Cổng thông tin tra cứu &amp; mượn sách
            </div>
          </div>
        </Link>

        <nav className="hidden items-center gap-1 md:flex">
          {links.map((link) => {
            const active = location.pathname === link.to
            return (
              <Link
                key={link.to}
                to={link.to}
                className={`rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                  active
                    ? 'bg-white/15 text-white'
                    : 'text-blue-100 hover:bg-white/10 hover:text-white'
                }`}
              >
                {link.label}
              </Link>
            )
          })}
        </nav>

        <div className="flex items-center gap-2.5">
          {isStudent && (
            <div className="relative">
              <button
                type="button"
                aria-label="Thông báo"
                aria-expanded={bellOpen}
                onClick={() => setBellOpen((value) => !value)}
                className="relative flex h-9 w-9 items-center justify-center rounded-lg border border-white/20 bg-white/10 text-lg transition hover:bg-white/20"
              >
                🔔
                {unreadCount > 0 && (
                  <span className="absolute -right-2 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-400 px-1 text-[10px] font-bold text-slate-900">
                    {unreadCount > 9 ? '9+' : unreadCount}
                  </span>
                )}
              </button>
              {bellOpen && (
                <div className="absolute right-0 z-50 mt-2 w-80 rounded-lg border border-slate-200 bg-white p-2 text-slate-800 shadow-xl">
                  <p className="px-2 py-1 text-sm font-semibold">Thông báo</p>
                  {notifications.length === 0 ? (
                    <p className="px-2 py-4 text-center text-sm text-slate-500">
                      Không có thông báo nào.
                    </p>
                  ) : (
                    <ul className="max-h-80 divide-y divide-slate-200 overflow-y-auto">
                      {notifications.map((notification) => (
                        <li key={notification.MaTB}>
                          <button
                            type="button"
                            onClick={() => handleNotificationClick(notification)}
                            className={`w-full px-2 py-3 text-left transition hover:bg-slate-50 ${
                              notification.DaDoc ? '' : 'bg-primary-light'
                            }`}
                          >
                            <p className="text-sm font-medium">{notification.TieuDe}</p>
                            <p className="mt-1 text-xs text-slate-600">
                              {notification.NoiDung}
                            </p>
                            <p className="mt-1 text-[11px] text-slate-400">
                              {formatNotificationTime(notification.ThoiGian)} ·{' '}
                              {notification.DaDoc ? 'Đã đọc' : 'Chưa đọc'}
                            </p>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="flex items-center gap-2.5 rounded-lg border border-white/15 bg-white/10 px-3 py-1.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-300 text-xs font-bold text-primary">
              {initialsFor(user?.full_name)}
            </div>
            <div className="hidden leading-tight sm:block">
              <div className="text-xs font-semibold sm:text-sm">{user?.full_name}</div>
              <div className="text-[11px] text-blue-200">
                {user?.user_id ? `Mã: ${user.user_id}` : ROLE_LABELS[user?.role] ?? user?.role}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg border border-white/20 px-3 py-1.5 text-xs font-semibold transition hover:bg-white/15"
          >
            Đăng xuất
          </button>
        </div>
      </div>
    </header>
  )
}
