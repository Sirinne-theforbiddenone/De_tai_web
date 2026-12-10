import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import endpoints from '../api/endpoints'
import { homePathForRole, useAuth } from '../context/AuthContext'

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [maSv, setMaSv] = useState('')
  const [tenSv, setTenSv] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const isRegister = mode === 'register'

  // ******************************************************************
  // Purpose: Authenticate an existing account and route the user to the home
  //          screen of their role.
  // Inputs: event: Submit event of the login form.
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    if (!email.trim() || !password) {
      setError('Vui lòng nhập đầy đủ email và mật khẩu.')
      return
    }
    setSubmitting(true)
    try {
      const profile = await login(email.trim(), password)
      navigate(homePathForRole(profile.role), { replace: true })
    } catch (requestError) {
      const message = requestError.response?.data?.detail?.message
      setError(
        typeof message === 'string' && message
          ? message
          : 'Email hoặc mật khẩu không đúng.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  // ******************************************************************
  // Purpose: Create a new student account from the public form, then sign in
  //          with the same credentials so the student lands on their page and
  //          can request a library card.
  // Inputs: event: Submit event of the registration form.
  // Returns: None.
  // Author: Sirinne
  // last modified:
  // ******************************************************************
  async function handleRegister(event) {
    event.preventDefault()
    setError('')
    if (!maSv.trim() || !tenSv.trim() || !email.trim() || password.length < 6) {
      setError('Vui lòng nhập đủ thông tin và mật khẩu tối thiểu 6 ký tự.')
      return
    }
    setSubmitting(true)
    try {
      await endpoints.register({
        ma_sv: maSv.trim(),
        ten_sv: tenSv.trim(),
        email: email.trim(),
        password,
      })
      const profile = await login(email.trim(), password)
      navigate(homePathForRole(profile.role), { replace: true })
    } catch (requestError) {
      const message = requestError.response?.data?.detail?.message
      setError(
        typeof message === 'string' && message
          ? message
          : 'Không tạo được tài khoản. Vui lòng thử lại.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-surface px-4">
      <form
        onSubmit={isRegister ? handleRegister : handleSubmit}
        className="card enter-top w-full max-w-md p-8"
      >
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-primary text-white shadow-sm">
            <svg
              className="h-5 w-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="2"
                d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"
              />
            </svg>
          </div>
          <div>
            <h1 className="page-title">
              {isRegister ? 'Đăng ký tài khoản' : 'Đăng nhập thư viện'}
            </h1>
            <p className="page-subtitle">
              {isRegister
                ? 'Tạo tài khoản sinh viên, sau đó gửi yêu cầu cấp thẻ thư viện.'
                : 'Sử dụng email và mật khẩu tài khoản thư viện của bạn.'}
            </p>
          </div>
        </div>

        {error && (
          <p role="alert" className="alert-error mt-4">
            {error}
          </p>
        )}

        {isRegister && (
          <>
            <label className="field-label mt-6" htmlFor="ma_sv">
              Mã sinh viên
            </label>
            <input
              id="ma_sv"
              value={maSv}
              onChange={(event) => setMaSv(event.target.value)}
              className="input-field"
              placeholder="VD: SV001"
            />
            <label className="field-label mt-4" htmlFor="ten_sv">
              Họ và tên
            </label>
            <input
              id="ten_sv"
              value={tenSv}
              onChange={(event) => setTenSv(event.target.value)}
              className="input-field"
              placeholder="Nguyễn Văn A"
            />
          </>
        )}

        <label className="field-label mt-4" htmlFor="email">
          Email
        </label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="input-field"
          placeholder="name@email.com"
        />

        <label className="field-label mt-4" htmlFor="password">
          Mật khẩu
        </label>
        <input
          id="password"
          type="password"
          autoComplete={isRegister ? 'new-password' : 'current-password'}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          className="input-field"
          placeholder={isRegister ? 'Tối thiểu 6 ký tự' : 'Nhập mật khẩu'}
        />

        <button type="submit" disabled={submitting} className="btn-primary mt-6 w-full">
          {submitting
            ? isRegister
              ? 'Đang tạo tài khoản...'
              : 'Đang đăng nhập...'
            : isRegister
              ? 'Tạo tài khoản'
              : 'Đăng nhập'}
        </button>

        <button
          type="button"
          className="mt-4 w-full text-center text-sm font-medium text-primary hover:underline"
          onClick={() => {
            setMode(isRegister ? 'login' : 'register')
            setError('')
          }}
        >
          {isRegister
            ? 'Đã có tài khoản? Đăng nhập'
            : 'Chưa có tài khoản? Đăng ký'}
        </button>
      </form>
    </div>
  )
}
