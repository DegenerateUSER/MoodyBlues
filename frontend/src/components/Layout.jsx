import { Outlet, NavLink } from 'react-router-dom'
import {
  HiOutlineChatBubbleLeftRight,
  HiOutlineCog6Tooth,
  HiOutlineBookOpen,
  HiOutlineClipboardDocumentList,
} from 'react-icons/hi2'
import { useAuth } from '../AuthContext'

const navItems = [
  { to: '/', icon: HiOutlineChatBubbleLeftRight, label: 'Chat' },
  { to: '/settings', icon: HiOutlineCog6Tooth, label: 'Settings' },
  { to: '/knowledge', icon: HiOutlineBookOpen, label: 'Knowledge' },
  { to: '/logs', icon: HiOutlineClipboardDocumentList, label: 'Logs' },
]

export default function Layout() {
  const { signOut } = useAuth()

  return (
    <div className="flex h-screen bg-base-100">
      {/* Sidebar */}
      <aside className="w-56 flex-shrink-0 bg-base-200 flex flex-col border-r border-base-300">
        {/* Logo */}
        <div className="p-4 border-b border-base-300">
          <h1 className="text-xl font-bold text-primary flex items-center gap-2">
            <span className="text-2xl">🎙️</span>
            MoodyBlues
          </h1>
          <p className="text-xs text-base-content/50 mt-1">Azure Voice Assistant</p>
        </div>

        {/* Navigation */}
        <nav className="flex-1 p-2 space-y-1">
          {navItems.map(({ to, icon: Icon, label }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-primary/10 text-primary'
                    : 'text-base-content/70 hover:bg-base-300 hover:text-base-content'
                }`
              }
            >
              <Icon className="w-5 h-5" />
              {label}
            </NavLink>
          ))}
        </nav>

        {/* Footer */}
        <div className="p-3 border-t border-base-300 space-y-2">
          <button className="btn btn-ghost btn-xs w-full" onClick={signOut}>
            Sign out
          </button>
          <div className="text-xs text-base-content/40 text-center">
            v1.0.0
          </div>
        </div>
      </aside>

      {/* Main content area */}
      <main className="flex-1 flex flex-col overflow-hidden">
        <Outlet />
      </main>
    </div>
  )
}
