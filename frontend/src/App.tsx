import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Layout } from './components/Layout';
import { CourseProvider } from './context/CourseContext';
import { DashboardPage } from './features/dashboard/DashboardPage';
import { CoursesPage } from './features/courses/CoursesPage';
import { TopicsPage } from './features/topics/TopicsPage';
import { SearchPage } from './features/search/SearchPage';
import { QuizPage } from './features/quizzes/QuizPage';
import { ProgressPage } from './features/progress/ProgressPage';
import { RecommendationsPage } from './features/recommendations/RecommendationsPage';

const WorkspaceShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  return (
    <CourseProvider>
      <Layout>{children}</Layout>
    </CourseProvider>
  );
};

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Navigate to="/dashboard" replace />} />
        <Route
          path="/dashboard"
          element={
            <WorkspaceShell>
              <DashboardPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/courses"
          element={
            <WorkspaceShell>
              <CoursesPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/topics"
          element={
            <WorkspaceShell>
              <TopicsPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/search"
          element={
            <WorkspaceShell>
              <SearchPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/quiz"
          element={
            <WorkspaceShell>
              <QuizPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/progress"
          element={
            <WorkspaceShell>
              <ProgressPage />
            </WorkspaceShell>
          }
        />
        <Route
          path="/recommendations"
          element={
            <WorkspaceShell>
              <RecommendationsPage />
            </WorkspaceShell>
          }
        />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  );
};

export default App;
