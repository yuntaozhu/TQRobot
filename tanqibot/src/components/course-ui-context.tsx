"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";

interface CourseUiValue {
  courseFullscreen: boolean;
  setCourseFullscreen: (next: boolean) => void;
}

const CourseUiContext = createContext<CourseUiValue>({
  courseFullscreen: false,
  setCourseFullscreen: () => {},
});

export function CourseUiProvider({ children }: { children: React.ReactNode }) {
  const [courseFullscreen, setCourseFullscreenState] = useState(false);
  const setCourseFullscreen = useCallback((next: boolean) => {
    setCourseFullscreenState(next);
  }, []);
  const value = useMemo(
    () => ({ courseFullscreen, setCourseFullscreen }),
    [courseFullscreen, setCourseFullscreen]
  );
  return <CourseUiContext.Provider value={value}>{children}</CourseUiContext.Provider>;
}

export function useCourseUi(): CourseUiValue {
  return useContext(CourseUiContext);
}
