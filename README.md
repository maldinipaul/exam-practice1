# 刷题工具 - 云端部署指南

## 方式一：Render（推荐，免费）

1. 打开 https://github.com 注册账号
2. 创建新仓库 → 上传 work/ 里的所有文件
3. 打开 https://render.com → 用 GitHub 登录
4. New Web Service → 连接你的仓库
5. 设置：
   - Start Command: `gunicorn app:app`
   - Python Version: 3.11
6. 点 Deploy，等 5 分钟完成

## 方式二：Zeabur（国内访问快）

同样连 GitHub，选 Zeabur 一键部署，国内速度快。
```
https://zeabur.com
```

部署后你的链接就是：`https://你的项目名.onrender.com`
所有人只要有链接就能打开刷题。
需要帮助随时说。
