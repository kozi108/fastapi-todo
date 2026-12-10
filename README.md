# 今日待办 · FastAPI 版

一个单进程就能跑完的待办应用：前端零框架零构建，后端 FastAPI + SQLAlchemy，账号密码登录，数据落 SQLite（改一行可换 PostgreSQL）。

三个特点：

1. **登录**用账号 + 密码，`hashlib.scrypt` 加盐哈希，JWT 放在 HttpOnly Cookie 里
2. **隔离**全靠 `services.py` 里的 `WHERE owner_id = ?`，越权统一返回 404
3. **部署**一个 `python run.py` 就够，静态文件由 FastAPI 顺便托管，不需要 Nginx

## 想读懂代码，先看这份

[`docs/code-walkthrough.md`](docs/code-walkthrough.md) —— 不按文件逐个念，而是跟着一条请求从
浏览器走到数据库：启动链路 → 注册时序 → 鉴权 → 数据隔离 → 前端乐观更新 → 测试设计，
最后附 15 道自测题（带答案）和「讲的时候要主动说的 8 条边界」。

## 跑起来

```bash
cd fastapi-todo
python -m venv .venv
# 本地开发装 dev 依赖（含 pytest）
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
# 上线只需运行时依赖：pip install -r requirements.txt

.venv/Scripts/python.exe run.py          # 默认 8000，绑 0.0.0.0
# PORT=9000 .venv/Scripts/python.exe run.py   # 换端口
```

打开 http://127.0.0.1:8000/ ，点「立即注册」建个账号就能用。
接口文档在 http://127.0.0.1:8000/docs （FastAPI 自动生成，可直接调）。

跑测试：

```bash
.venv/Scripts/python.exe -m pytest -q
# 14 passed
```

## 目录

```
fastapi-todo/
├── run.py               启动入口：读 PORT、绑 0.0.0.0（发布必需）
├── app/
│   ├── main.py          应用装配：挂路由、建表、托管前端静态文件
│   ├── config.py        配置（环境变量），数据库地址、令牌密钥、密码策略
│   ├── db.py            engine / SessionLocal / Base / get_db 依赖
│   ├── models.py        ORM 模型：User、Todo（一对多）
│   ├── schemas.py       Pydantic 出入参校验
│   ├── security.py      scrypt 密码哈希、JWT 会话令牌
│   ├── deps.py          get_current_user：从 Cookie 解出当前用户
│   ├── services.py      业务逻辑（注册、登录、待办增删改查）
│   ├── routers/
│   │   ├── auth.py      注册 / 登录 / 登出 / me
│   │   └── todos.py     待办 CRUD
│   └── static/          index.html、styles.css、app.js（前端）
├── data/                运行时生成：todo.db、.jwt_secret（不进版本库）
├── tests/
│   ├── conftest.py      临时库 + 多客户端工厂（测数据隔离用）
│   ├── test_auth.py     注册、登录、文案一致性、参数校验
│   └── test_todos.py    CRUD、排序、跨账号隔离
├── docs/
│   └── code-walkthrough.md  全链路代码走读：按请求流动顺序讲，含 15 道自测题
├── requirements.txt     运行时依赖（发布装这个）
├── requirements-dev.txt 开发依赖（+pytest、httpx）
└── .env.example
```

## 发布到平台

发布平台对项目有三个硬要求，这个项目都已满足：

| 要求 | 本项目怎么做的 |
| --- | --- |
| 监听 `PORT` 环境变量 | `run.py` 里 `int(os.getenv("PORT", "8000"))` |
| 绑定 `0.0.0.0` | `run.py` 默认 host 就是 `0.0.0.0`，否则外面访问不到 |
| 依赖能装出来 | `requirements.txt` 四个包，沙箱自动 `pip install` |

发布参数：

- `language`: `python`
- `startCmd`: `python run.py`
- `port`: `8000`

**两个必须知道的取舍**（不是 bug，是沙箱形态决定的）：

1. **容器重建会丢数据。** 沙箱只给一个 HTTP 端口，旁边没有数据库服务，所以数据落在 `data/todo.db` 这个文件里。它跟着容器走——不重新部署就在，重新部署就回到空库。长期存数据得换 PostgreSQL（改 `DATABASE_URL` 一行，ORM 代码不动），但那样就不能发在这个沙箱里了。
2. **重新部署会让所有人掉线。** JWT 密钥没配环境变量时自动生成在 `data/.jwt_secret`，容器重建后密钥变了，旧 token 全部失效。要避免就在平台侧显式注入 `JWT_SECRET`。

## 接口

| 方法 | 路径 | 说明 | 未登录 |
| --- | --- | --- | --- |
| POST | `/auth/register` | 注册并直接登录（种 Cookie） | 201 |
| POST | `/auth/login` | 登录 | 200 |
| POST | `/auth/logout` | 登出（清 Cookie） | 200 |
| GET | `/auth/me` | 当前用户，前端用它判断登录态 | 401 |
| GET | `/api/todos` | 自己的任务列表，按创建时间倒序 | 401 |
| POST | `/api/todos` | 新增，`{"content": "..."}` | 401 |
| PATCH | `/api/todos/{id}` | 改完成状态，`{"done": true}` | 401 |
| DELETE | `/api/todos/{id}` | 删除 | 401 |
| GET | `/api/health` | 健康检查 | 200 |

## 数据模型

```
users                          todos
├── id            主键          ├── id            主键
├── username      唯一索引      ├── owner_id      外键 → users.id (ON DELETE CASCADE)
├── password_hash 加盐哈希      ├── content       非空
└── created_at                  ├── done          默认 false
                               ├── created_at    默认 now()
                               └── done_at       可空
索引：ix_users_username(unique)、ix_todos_owner_id、
      ix_todos_owner_created(owner_id, created_at)
```

一条待办必然属于一个用户；删用户时任务级联删除，靠数据库约束而不是应用层循环。

## 几个刻意的实现细节（也是面试可以讲的点）

1. **密码不存明文，也不用裸 sha256**：`hashlib.scrypt`（标准库，无需第三方依赖）每用户独立随机盐，参数和盐一起存在字符串里，将来调强度能兼容老数据。
2. **恒定时间比较**：`hmac.compare_digest` 而不是 `==`，避免通过响应时间逐字节猜哈希。
3. **防账号枚举**：账号不存在时也跑一次哈希（`dummy_verify`），并让「账号不存在」和「密码错」返回**完全同一句提示**，测试里有专门一条用例锁住这个行为。
4. **越权返回 404 而不是 403**：403 等于告诉对方「这条数据存在，只是不属于你」。
5. **前端靠 `res.error` 决定回滚**：后端把「不存在」和「不是你的」都归成 404，前端就只剩一个失败分支，乐观更新的回滚逻辑不用分情况写。
6. **删用户级联删任务**：`ForeignKey(ondelete="CASCADE")` + 关系上的 `cascade="all, delete-orphan"`。
7. **`StaticFiles` 必须最后 mount**：挂在 `/` 上会接管所有路径，放前面会把 `/api/*` 一起吞掉。
8. **测试用多客户端工厂**：`client_factory` 造两个共用同一个临时库的客户端，专门验证 alice 改不动 bob 的数据。
9. **JWT 密钥不设固定默认值**：没配环境变量时生成随机密钥写到 `data/.jwt_secret`。这一步不能省——源码一旦公开，硬编码的密钥等于把「签发任意用户 token」的能力一起发出去了。
10. **Cookie 的 `Secure` 按协议自适应**：反向代理终结 TLS 后再转发，uvicorn 看到的是 http，真实协议在 `X-Forwarded-Proto` 里。所以先读这个头，默认 `auto` 让本地 http 和线上 https 共用一份代码，不用改配置。

## 已知限制

- 建表用 `Base.metadata.create_all`，只适合演示；真实项目要上 Alembic 迁移
- 登录接口没有失败次数限制，可加滑动窗口或验证码兜底
- 单进程 SQLite，写入并发有限；要上量换 PostgreSQL（改 `DATABASE_URL` 即可，ORM 代码不动）
- 没有实现「改密码 / 找回密码」
- Cookie 用 `samesite=lax` 挡了大部分 CSRF，但没有 CSRF token；跨站表单提交场景若要更严格需补 token
