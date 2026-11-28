import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import endpoints from '../api/endpoints'
import { TOKEN_KEY, UNAUTHORIZED_EVENT } from '../api/client'

const AuthContext = createContext(null)

export function homePathForRole(role) {
  return role === 'SinhVien' ? '/student/books' : '/librarian/approvals'
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY))
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(Boolean(localStorage.getItem(TOKEN_KEY)))

  const clearAuth = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setUser(null)
    setLoading(false)
  }, [])

  useEffect(() => {
    window.addEventListener(UNAUTHORIZED_EVENT, clearAuth)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, clearAuth)
  }, [clearAuth])

  useEffect(() => {
    if (!token) {
      setLoading(false)
      return undefined
    }
    let active = true
    endpoints
      .me()
      .then((response) => {
        if (active) setUser(response.data)
      })
      .catch(() => {
        if (active) clearAuth()
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [token, clearAuth])

  const login = useCallback(async (email, password) => {
    const response = await endpoints.login(email, password)
    const profile = response.data.user
    localStorage.setItem(TOKEN_KEY, response.data.access_token)
    setToken(response.data.access_token)
    setUser(profile)
    setLoading(false)
    return profile
  }, [])

  const logout = useCallback(() => clearAuth(), [clearAuth])

  const value = useMemo(
    () => ({
      token,
      user,
      loading,
      login,
      logout,
      isAuthenticated: Boolean(token && user),
      role: user?.role ?? null,
      isStudent: user?.role === 'SinhVien',
      isStaff: user?.role === 'ThuThu' || user?.role === 'Admin',
      isAdmin: user?.role === 'Admin',
    }),
    [token, user, loading, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth phải được dùng bên trong AuthProvider')
  return context
}
