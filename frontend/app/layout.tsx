// 根布局：定义整站共用的 <html>/<body> 结构与元信息。
// Next.js App Router 会自动把 page.tsx 渲染到这里的 {children} 位置。
import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "业务助手",
  description: "可切换外壳的 RAG 业务助手",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
