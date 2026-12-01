import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { AuthResponse } from '../../types';
import { BookOpen, ArrowRight, Lock, Mail, User as UserIcon } from 'lucide-react';

export const AuthPage: React.FC = () => {
  const [isRegister, setIsRegister] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      if (isRegister) {
        const res = await api.post<AuthResponse>('/auth/register', {
          email,
          password,
          display_name: displayName.trim() || email.split('@')[0],
        });
        localStorage.setItem('studypal_token', res.data.access_token);
        localStorage.setItem('studypal_user', JSON.stringify(res.data.user));
        navigate('/dashboard');
      } else {
        const params = new URLSearchParams();
        params.append('username', email);
        params.append('password', password);
        const res = await api.post<AuthResponse>('/auth/login', params, {
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        });
        localStorage.setItem('studypal_token', res.data.access_token);
        localStorage.setItem('studypal_user', JSON.stringify(res.data.user));
        navigate('/dashboard');
      }
    } catch (err) {
      setError(getApiErrorMessage(err, 'Authentication failed. Please verify your credentials.'));
    } finally {
      setLoading(false);
    }
  };

  const handleFillDemo = () => {
    setIsRegister(false);
    setEmail('demo@studypal.edu');
    setPassword('StudyPalDemo2026!');
    setError(null);
  };

  return (
    <div className="min-h-screen bg-paper text-ink grid grid-cols-1 lg:grid-cols-12">
      {/* Left Editorial Column */}
      <div className="lg:col-span-6 bg-rail border-b lg:border-b-0 lg:border-r border-hairline px-8 py-12 lg:px-16 lg:py-16 flex flex-col justify-between">
        <div>
          <div className="inline-flex items-center gap-2.5">
            <span className="w-8 h-8 rounded-md bg-cobalt-700 text-white flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </span>
            <span className="font-serif text-xl font-semibold tracking-tight text-ink">StudyPal</span>
          </div>

          <div className="mt-12 max-w-md">
            <p className="text-xs font-mono uppercase tracking-widest text-ink-subtle mb-3">
              Course Reader &amp; Mastery Studio
            </p>
            <h1 className="font-serif text-3xl sm:text-4xl font-medium tracking-tight text-ink leading-[1.15]">
              Turn full textbooks and course notes into a structured study plan.
            </h1>
            <p className="mt-4 text-sm text-ink-muted leading-relaxed">
              Upload entire PDF books or lecture packets. StudyPal indexes every page locally, groups related
              concepts, builds verifiable practice quizzes from your text, and tracks topic mastery over time.
            </p>
          </div>
        </div>

        <ol className="mt-10 lg:mt-0 space-y-3.5 text-sm border-t border-hairline pt-8 max-w-md">
          <li className="flex items-start gap-3">
            <span className="font-mono text-xs text-cobalt-700 font-semibold mt-0.5">01</span>
            <span className="text-ink-muted">
              <strong className="text-ink font-medium">Upload books &amp; PDFs</strong> — page-preserving extraction up to 150 MB with table of contents reader.
            </span>
          </li>
          <li className="flex items-start gap-3">
            <span className="font-mono text-xs text-cobalt-700 font-semibold mt-0.5">02</span>
            <span className="text-ink-muted">
              <strong className="text-ink font-medium">Search exact citations</strong> — hybrid lexical &amp; semantic retrieval anchored to page numbers.
            </span>
          </li>
          <li className="flex items-start gap-3">
            <span className="font-mono text-xs text-cobalt-700 font-semibold mt-0.5">03</span>
            <span className="text-ink-muted">
              <strong className="text-ink font-medium">Test &amp; track mastery</strong> — book-extracted quizzes paired with Bayesian Knowledge Tracing.
            </span>
          </li>
        </ol>
      </div>

      {/* Right Auth Form Column */}
      <div className="lg:col-span-6 flex items-center justify-center px-6 py-12 sm:px-12">
        <div className="w-full max-w-md bg-surface border border-hairline rounded-lg p-7 sm:p-9 shadow-sm">
          <div className="mb-6">
            <h2 className="font-serif text-2xl font-medium text-ink">
              {isRegister ? 'Create student account' : 'Sign in to your workspace'}
            </h2>
            <p className="text-xs text-ink-subtle mt-1">
              {isRegister
                ? 'Start a new library to upload your books and lecture notes.'
                : 'Access your courses, uploaded books, and quiz history.'}
            </p>
          </div>

          {error && (
            <div className="mb-4 px-3.5 py-2.5 bg-red-50 border border-red-200 rounded-md text-red-800 text-xs leading-relaxed">
              {error}
            </div>
          )}

          <form className="space-y-4" onSubmit={handleSubmit}>
            {isRegister && (
              <div>
                <label className="block text-xs font-medium text-ink-muted mb-1.5">Full Name</label>
                <div className="relative">
                  <UserIcon className="w-4 h-4 absolute left-3 top-2.5 text-ink-subtle" />
                  <input
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Rivera"
                    className="w-full pl-9 pr-3 py-2 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:outline-none focus:border-cobalt-600 focus:bg-surface transition"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-ink-muted mb-1.5">Email Address</label>
              <div className="relative">
                <Mail className="w-4 h-4 absolute left-3 top-2.5 text-ink-subtle" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="student@university.edu"
                  className="w-full pl-9 pr-3 py-2 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:outline-none focus:border-cobalt-600 focus:bg-surface transition"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-ink-muted mb-1.5">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 absolute left-3 top-2.5 text-ink-subtle" />
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 6 characters"
                  className="w-full pl-9 pr-3 py-2 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:outline-none focus:border-cobalt-600 focus:bg-surface transition"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full flex justify-center items-center py-2.5 px-4 rounded-md text-sm font-semibold text-white bg-cobalt-700 hover:bg-cobalt-800 transition disabled:opacity-50"
            >
              {loading ? 'Signing in...' : (
                <>
                  <span>{isRegister ? 'Create Account' : 'Sign In'}</span>
                  <ArrowRight className="ml-2 w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between text-xs pt-4 border-t border-hairline">
            <button
              type="button"
              onClick={() => {
                setIsRegister(!isRegister);
                setError(null);
              }}
              className="font-medium text-cobalt-700 hover:underline"
            >
              {isRegister ? 'Already have an account? Sign in' : 'Need an account? Register'}
            </button>

            <button
              type="button"
              onClick={handleFillDemo}
              className="text-ink-subtle hover:text-ink underline"
            >
              Fill demo account
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
