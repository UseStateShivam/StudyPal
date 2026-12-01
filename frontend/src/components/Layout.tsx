import React, { useState } from 'react';
import { NavLink, useNavigate, Link } from 'react-router-dom';
import {
  BookOpen,
  Home,
  Library,
  Layers,
  Search,
  CheckSquare,
  BarChart3,
  Compass,
  LogOut,
  Menu,
  X,
  Upload,
} from 'lucide-react';
import { useCourses } from '../context/CourseContext';

interface LayoutProps {
  children: React.ReactNode;
}

export const Layout: React.FC<LayoutProps> = ({ children }) => {
  const navigate = useNavigate();
  const { courses, activeCourse, setActiveCourseId } = useCourses();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const userStr = localStorage.getItem('studypal_user');
  const user = userStr ? JSON.parse(userStr) : null;
  const initials = (user?.display_name || user?.email || 'S')
    .split(/\s+/)
    .slice(0, 2)
    .map((s: string) => s[0]?.toUpperCase() || '')
    .join('');

  const handleLogout = () => {
    localStorage.removeItem('studypal_token');
    localStorage.removeItem('studypal_user');
    localStorage.removeItem('studypal_active_course_id');
    navigate('/login');
  };

  const navItems = [
    { label: 'Overview', path: '/dashboard', icon: Home },
    { label: 'Library & Books', path: '/courses', icon: Library },
    { label: 'Topic Map', path: '/topics', icon: Layers },
    { label: 'Search Book', path: '/search', icon: Search },
    { label: 'Practice Quiz', path: '/quiz', icon: CheckSquare },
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

      {/* User Footer */}
      <div className="p-3.5 border-t border-hairline bg-rail">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-8 h-8 rounded-full bg-surface border border-hairline text-xs font-semibold text-ink flex items-center justify-center shrink-0">
              {initials}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-semibold text-ink truncate">
                {user?.display_name || 'Student'}
              </p>
              <p className="text-[11px] text-ink-subtle truncate">
                {user?.email || 'demo@studypal.edu'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            className="p-1.5 text-ink-subtle hover:text-red-700 hover:bg-surface rounded-md transition"
          >
            <LogOut className="w-4 h-4" />
          </button>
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
                  </span>
                )}
              </div>
            ) : (
              <span className="text-sm text-ink-muted">No course selected</span>
            )}
          </div>

          <Link
            to="/courses"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-md bg-cobalt-700 hover:bg-cobalt-800 text-white transition shrink-0"
          >
            <Upload className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Upload Book / Notes</span>
            <span className="sm:hidden">Upload</span>
          </Link>
        </header>

        {/* Page Container */}
        <main className="flex-1 p-5 md:p-8">
          <div className="max-w-5xl mx-auto">{children}</div>
        </main>
      </div>
    </div>
  );
};
