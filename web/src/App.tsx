import { NavLink, Route, Routes } from 'react-router'
import { JobPage } from './pages/JobPage'
import { NewAdPage } from './pages/NewAdPage'
import { RulesPage } from './pages/RulesPage'
import { RunPage } from './pages/RunPage'
import { RunsPage } from './pages/RunsPage'

const nav = ({ isActive }: { isActive: boolean }) =>
  `rounded-lg px-3 py-1.5 text-sm ${isActive ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-white'}`

export default function App() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-zinc-800 bg-zinc-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1600px] items-center gap-4 px-6 py-3">
          <NavLink to="/" className="text-lg font-bold tracking-tight">
            ad<span className="text-brand-400">forge</span>
          </NavLink>
          <nav className="flex gap-1">
            <NavLink to="/" end className={nav}>Runs</NavLink>
            <NavLink to="/new" className={nav}>New ad</NavLink>
            <NavLink to="/rules" className={nav}>Rules</NavLink>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-[1600px] px-6 py-8">
        <Routes>
          <Route path="/" element={<RunsPage />} />
          <Route path="/new" element={<NewAdPage />} />
          <Route path="/runs/:name" element={<RunPage />} />
          <Route path="/jobs/:id" element={<JobPage />} />
          <Route path="/rules" element={<RulesPage />} />
          <Route path="*" element={<p className="text-zinc-400">Page not found.</p>} />
        </Routes>
      </main>
    </div>
  )
}
