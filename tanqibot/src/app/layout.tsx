import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";
import { CourseUiProvider } from "@/components/course-ui-context";
import { RobotProvider } from "@/components/RobotProvider";
import { ShellUiProvider } from "@/components/shell-ui-context";

export const metadata: Metadata = {
  title: "tanqiBot",
  description: "探奇课堂 · 连接小布米",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <RobotProvider>
          <CourseUiProvider>
            <ShellUiProvider>
              <AppShell>{children}</AppShell>
            </ShellUiProvider>
          </CourseUiProvider>
        </RobotProvider>
      </body>
    </html>
  );
}
