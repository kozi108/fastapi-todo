"""启动入口：监听 PORT 环境变量，绑定 0.0.0.0。

为什么单独要这个文件：
发布平台（以及绝大多数容器环境）不会给你固定端口，而是注入一个 PORT
并要求服务绑定 0.0.0.0，否则外面访问不到。直接 `uvicorn app.main:app`
会把端口写死成 8000 且只绑 127.0.0.1，于是发布后打不开。

本地跑：          python run.py            （默认 8000）
发布环境：        平台注入 PORT，直接 python run.py
换端口：          PORT=9000 python run.py
"""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        # 反向代理会终结 TLS 再转发过来，这两项让 uvicorn 采信 X-Forwarded-Proto，
        # auth.py 里的 _is_https() 才能判断出真实协议并决定 Cookie 要不要加 Secure。
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
