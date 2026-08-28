import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

export const supabase =
  url && publishableKey
    ? createClient(url, publishableKey, {
        auth: {
          persistSession: true,
          autoRefreshToken: true,
          detectSessionInUrl: true,
        },
      })
    : null

export async function authenticatedSession() {
  if (!supabase) throw new Error('Supabase authentication is not configured')
  const { data, error } = await supabase.auth.getSession()
  if (error || !data.session) throw new Error('Authentication required')
  return data.session
}

export function tenantFor(session) {
  return session.user.app_metadata?.default_tenant_id || session.user.id
}
