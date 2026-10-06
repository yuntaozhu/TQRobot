import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";
import { RobotProvider } from "@/components/RobotProvider";

export const metadata: Metadata = {
  title: "tanqiBot",
  description: "探奇课堂 · 连接小布米",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <RobotProvider>
          <AppShell>{children}</AppShell>
        </RobotProvider>
      </body>
    </html>
  );
}
