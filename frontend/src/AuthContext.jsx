import { useEffect, useMemo, useState } from 'react'
import { supabase, tenantFor } from './supabase'
import { AuthContext } from './auth'

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(Boolean(supabase))

  useEffect(() => {
    let mounted = true
    if (!supabase) {
      return undefined
    }
    supabase.auth
      .getSession()
      .then(({ data, error }) => {
        if (mounted) {
          setSession(error ? null : data.session)
          setLoading(false)
        }
      })
      .catch(() => {
        if (mounted) setLoading(false)
      })
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession)
      setLoading(false)
    })
    return () => {
      mounted = false
      subscription.unsubscribe()
    }
  }, [])

  const value = useMemo(
    () => ({
      session,
      loading,
      tenantId: session ? tenantFor(session) : null,
      signOut: () => supabase?.auth.signOut(),
    }),
    [loading, session],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
