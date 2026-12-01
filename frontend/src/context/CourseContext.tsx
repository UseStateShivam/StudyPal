import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { api } from '../lib/api';
import { Course } from '../types';

interface CourseContextValue {
  courses: Course[];
  activeCourse: Course | null;
  setActiveCourseId: (courseId: string) => void;
  loadingCourses: boolean;
  refreshCourses: (preferredId?: string) => Promise<void>;
}

const CourseContext = createContext<CourseContextValue>({
  courses: [],
  activeCourse: null,
  setActiveCourseId: () => {},
  loadingCourses: false,
  refreshCourses: async () => {},
});

const STORAGE_KEY = 'studypal_active_course_id';

export const CourseProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [courses, setCourses] = useState<Course[]>([]);
  const [activeCourseId, setActiveCourseIdState] = useState<string | null>(() =>
    localStorage.getItem(STORAGE_KEY)
  );
  const [loadingCourses, setLoadingCourses] = useState(true);

  const setActiveCourseId = useCallback((id: string) => {
    setActiveCourseIdState(id);
    localStorage.setItem(STORAGE_KEY, id);
  }, []);

  const refreshCourses = useCallback(async (preferredId?: string) => {
    const token = localStorage.getItem('studypal_token');
    if (!token) {
      setCourses([]);
      setLoadingCourses(false);
      return;
    }

    try {
      setLoadingCourses(true);
      const res = await api.get<Course[]>('/courses');
      const list = res.data;
      setCourses(list);

      if (list.length === 0) {
        setActiveCourseIdState(null);
        localStorage.removeItem(STORAGE_KEY);
        return;
      }

      const candidateId = preferredId || localStorage.getItem(STORAGE_KEY);
      const match = candidateId ? list.find((c) => c.id === candidateId) : undefined;
      const chosen = match ? match.id : list[0].id;
      setActiveCourseIdState(chosen);
      localStorage.setItem(STORAGE_KEY, chosen);
    } catch (e) {
      console.error('Failed to load courses:', e);
    } finally {
      setLoadingCourses(false);
    }
  }, []);

  useEffect(() => {
    refreshCourses();
  }, [refreshCourses]);

  const activeCourse = courses.find((c) => c.id === activeCourseId) || courses[0] || null;

  return (
    <CourseContext.Provider
      value={{
        courses,
        activeCourse,
        setActiveCourseId,
        loadingCourses,
        refreshCourses,
      }}
    >
      {children}
    </CourseContext.Provider>
  );
};

export function useCourses() {
  return useContext(CourseContext);
}
