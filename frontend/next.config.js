/** @type {import('next').NextConfig} */
const nextConfig = {
  // standalone 输出：Docker 多阶段构建只拷贝最小运行产物
  output: "standalone",
};

module.exports = nextConfig;
