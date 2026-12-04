import React, { useState, useEffect } from 'react';
import { NavLink, Link } from 'react-router-dom';
import {
  BookOpen,
  Home,
  Library,
  Layers,
  Search,
  CheckSquare,
  BarChart3,
  Compass,
  Menu,
  X,
  Upload,
  Plus,
  AlertTriangle,
} from 'lucide-react';
import { useCourses } from '../context/CourseContext';
import { api } from '../lib/api';

interface LayoutProps {
  children: React.ReactNode;
}

export const Layout: React.FC<LayoutProps> = ({ children }) => {
  const { courses, activeCourse, setActiveCourseId } = useCourses();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [isEphemeralDb, setIsEphemeralDb] = useState(false);

  useEffect(() => {
    api
      .get<{ is_ephemeral?: boolean }>('/health/ready')
      .then((res) => {
        if (res.data?.is_ephemeral) {
          setIsEphemeralDb(true);
        }
      })
      .catch(() => {});
  }, []);

  const navItems = [
    { label: 'Overview', path: '/dashboard', icon: Home },
    { label: 'Courses & PDFs', path: '/courses', icon: Library },
    { label: 'Extracted Topics', path: '/topics', icon: Layers },
    { label: 'Take Quiz', path: '/quiz', icon: CheckSquare },
    { label: 'Search Content', path: '/search', icon: Search },
    { label: 'Mastery Progress', path: '/progress', icon: BarChart3 },
    { label: 'Revision Plan', path: '/recommendations', icon: Compass },
  ];

  const SidebarContent = (
    <div className="flex flex-col justify-between h-full">
      <div>
        {/* Brand */}
        <div className="h-14 flex items-center justify-between px-5 border-b border-hairline">
          <Link to="/dashboard" className="flex items-center gap-2.5 text-ink">
            <span className="w-7 h-7 rounded-md bg-cobalt-700 text-white flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </span>
            <span className="font-serif font-semibold text-lg tracking-tight">StudyPal</span>
          </Link>
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            className="md:hidden p-1 text-ink-subtle hover:text-ink"
            aria-label="Close menu"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Navigation */}
        <nav className="p-3 space-y-0.5">
          {navItems.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              onClick={() => setMobileNavOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2 rounded-md text-[13.5px] font-medium transition ${
                  isActive
                    ? 'bg-surface text-ink border border-hairline shadow-sm'
                    : 'text-ink-muted hover:text-ink hover:bg-surface/60 border border-transparent'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon
                    className={`w-4 h-4 shrink-0 ${isActive ? 'text-cobalt-700' : 'text-ink-subtle'}`}
                  />
                  <span>{item.label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* Workspace Status Footer */}
      <div className="p-3.5 border-t border-hairline bg-rail">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="w-8 h-8 rounded-full bg-cobalt-700 text-white text-xs font-semibold flex items-center justify-center shrink-0">
            SP
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold text-ink truncate">StudyPal Engine</p>
            <p className="text-[11px] text-ink-subtle truncate">Academic Study &amp; BKT Platform</p>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-paper text-ink flex">
      {/* Desktop Rail */}
      <aside className="hidden md:flex md:w-60 bg-rail border-r border-hairline flex-col shrink-0 sticky top-0 h-screen">
        {SidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <div className="w-64 bg-rail border-r border-hairline h-full">{SidebarContent}</div>
          <div
            className="flex-1 bg-ink/25"
            onClick={() => setMobileNavOpen(false)}
          />
        </div>
      )}

      {/* Workspace Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Persistent Top Course Context Bar */}
        <header className="h-14 bg-surface border-b border-hairline px-4 md:px-8 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="md:hidden p-1.5 rounded-md border border-hairline text-ink-muted hover:text-ink"
              aria-label="Open menu"
            >
              <Menu className="w-4 h-4" />
            </button>

            {courses.length > 0 ? (
              <div className="flex items-center gap-2.5 min-w-0">
                <label
                  htmlFor="global-course-select"
                  className="text-xs font-medium text-ink-subtle hidden sm:inline shrink-0"
                >
                  Course:
                </label>
                <select
                  id="global-course-select"
                  value={activeCourse?.id || ''}
                  onChange={(e) => setActiveCourseId(e.target.value)}
                  className="max-w-[220px] sm:max-w-xs px-2.5 py-1.5 text-sm font-medium bg-paper border border-hairline rounded-md text-ink focus:outline-none focus:border-cobalt-600 truncate"
                >
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>

                {activeCourse && (
                  <span className="hidden lg:inline-flex items-center gap-2 text-xs text-ink-subtle font-mono tabular-nums pl-2 border-l border-hairline">
                    <span>{activeCourse.document_count || 0} files</span>
                    <span>·</span>
                    <span>{activeCourse.chunk_count || 0} passages</span>
                    <span>·</span>
                    <span>{activeCourse.topic_count || 0} topics</span>
                    <span>·</span>
                    <span>{activeCourse.question_count || 0} quiz Qs</span>
                  </span>
                )}
              </div>
            ) : (
              <span className="text-sm text-ink-muted">No course selected</span>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Link
              to="/courses?new=1"
              className="hidden sm:inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-md border border-hairline bg-paper hover:bg-rail text-ink transition"
            >
              <Plus className="w-3.5 h-3.5 text-cobalt-700" />
              New Course
            </Link>
            <Link
              to="/courses"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-md bg-cobalt-700 hover:bg-cobalt-800 text-white transition"
            >
              <Upload className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Upload PDFs</span>
              <span className="sm:hidden">Upload</span>
            </Link>
          </div>
        </header>

        {/* Page Container */}
        <main className="flex-1 p-5 md:p-8">
          {isEphemeralDb && (
            <div className="max-w-6xl mx-auto mb-5 p-3.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-950 text-xs flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">
                  Serverless Ephemeral Mode Detected (No Persistent Database Configured)
                </p>
                <p className="text-amber-900 mt-0.5 leading-relaxed">
                  This deployment is currently using container-local <code>/tmp</code> SQLite, so courses and PDFs
                  will vanish when requests hit different Vercel containers. Connect a free PostgreSQL database
                  (<code>DATABASE_URL</code> or <code>POSTGRES_URL</code> in Vercel Environment Variables) so
                  courses, PDFs, topics, and quizzes persist permanently across requests.
                </p>
              </div>
            </div>
          )}
          <div className="max-w-6xl mx-auto">{children}</div>
        </main>
      </div>
    </div>
  );
};
