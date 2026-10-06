import type { Metadata } from "next";
import "./globals.css";
import { RobotProvider } from "@/components/RobotProvider";

export const metadata: Metadata = {
  title: "tanqiBot2 · 旧固件",
  description: "探奇课堂 · 连接小布米（旧固件 2 轴）",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <RobotProvider>{children}</RobotProvider>
      </body>
    </html>
  );
}
