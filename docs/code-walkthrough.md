# 今日待办 · FastAPI 版代码全链路走读

> 目的：把代码按「一条请求怎么流动」串起来，而不是按文件逐个念。
> 读法建议：先看第 1 节建立全景，再按第 3 节顺序打开文件，用第 9 节自测。
> 文中行号均对应当前工作区文件，改动后可能偏移。

---

## 1. 全景：一条请求经过哪几层

界面不复杂，复杂的是「一个点击从浏览器到数据库、再原样回来」。先把这条线记住，后面每一节都是在放大其中一段。

```
浏览器  app/static/app.js
  └─ fetch('/api/todos', {method:'PATCH', body:{done:true}})
        │  Cookie: todo_session=eyJhbGciOi...
        │
        └─ HTTPS ──► uvicorn（run.py：读 PORT、绑 0.0.0.0）
                       │
                       └─ FastAPI  app/main.py 装配路由
                            │
                            ├─ app/routers/todos.py   只收参数、声明依赖、调 service
                            │    │
                            │    ├─ app/deps.py        Cookie → 解 JWT → 查 User
                            │    └─ app/services.py    唯一碰 SQL 的地方，查询自带 owner_id
                            │         │
                            │         └─ app/models.py  User 1—N Todo
                            │              │
                            │              └─ SQLAlchemy ──► data/todo.db（SQLite 文件）
                            │
                            └─ 响应：Pydantic 按 TodoOut 白名单序列化 → JSON
```

这几层各只干一件事，这是整份文档的主线：

| 层 | 文件 | 只负责 | 明确不负责 |
| --- | --- | --- | --- |
| 启动 | `run.py` | 读 `PORT`、绑 `0.0.0.0`、采信代理头 | 任何业务 |
| 装配 | `main.py` / `config.py` / `db.py` | 建 app、建表、建引擎与 Session | 任何业务 |
| 认人 | `deps.py` | 从 Cookie 认出「当前是哪个用户」 | 任何业务 |
| 入口 | `routers/*.py` | 收参数、声明依赖、调 service | 业务判断 |
| 规则 | `services.py` | 查重、哈希校验、`owner_id` 过滤、提交事务 | 序列化、HTTP 形状 |
| 形状 | `models.py` / `schemas.py` | 表结构、接口字段与校验 | 业务判断 |
| 界面 | `static/app.js` | 状态 → DOM，发请求，失败回滚 | 任何鉴权判断 |

**一句话记忆**：`run.py` 起进程，`main.py` 装零件，`deps.py` 认人，`services.py` 守门，`models.py` 定形状，`app.js` 画界面。数据往下的路上，只有 `services.py` 能碰 SQL——所以它也是唯一的安全边界。

---

## 2. 两条链路的总时序

### 2.1 注册（`POST /auth/register`）

| # | 位置 | 发生了什么 |
| --- | --- | --- |
| 1 | uvicorn | 接收 TCP 连接，解析为 ASGI 请求，转给 FastAPI |
| 2 | `routers/auth.py:57` | 路由匹配，进入 `register()` |
| 3 | `schemas.py:8` | 请求体绑定成 `RegisterIn`，Pydantic 做长度/字符校验 + 账号统一转小写 |
| 4 | `db.py:33` | `Depends(get_db)` 执行 `get_db()` 生成器，产出一个 `Session` |
| 5 | `services.py:21` | `register_user()`：查重 → 算哈希 → 插库 → 提交 |
| 6 | `security.py:38` | `hash_password()`：随机盐 + scrypt，产出 `scrypt$n$r$p$salt$hash` |
| 7 | `services.py:37` | `db.commit()`；并发同名由唯一索引拦成 `IntegrityError` → 409 |
| 8 | `services.py:43` | `db.refresh(user)`：把数据库生成的 id 读回来 |
| 9 | `security.py:76` | `create_session_token()`：签一个 HS256 JWT，载荷 `sub/typ/iat/exp` |
| 10 | `auth.py:46` | `set_cookie`：HttpOnly + SameSite=Lax + Secure 自适应 |
| 11 | `schemas.py:29` | `response_model=UserOut` 只序列化 `id/username`，**哈希不外泄** |
| 12 | `db.py:38` | 请求结束，生成器 `finally` 里 `db.close()`，连接归还 |

### 2.2 勾选完成（`PATCH /api/todos/{id}`）

| # | 位置 | 发生了什么 |
| --- | --- | --- |
| 1 | `static/app.js:325` | **先把内存里的 `done` 翻转并重绘**（乐观更新，界面立刻响应） |
| 2 | `static/app.js:328` | `request('/api/todos/'+id, {method:'PATCH', body:{done}})` |
| 3 | `routers/todos.py:29` | 路由匹配；`todo_id` 走路径参数类型转换（非整数直接 422） |
| 4 | `deps.py:22` | `get_current_user`：Cookie → JWT 解码 → 查 User → 注入 `user` |
| 5 | `services.py:86` | `_get_own_todo()`：`WHERE id=? AND owner_id=?` |
| 6 | `services.py:88` | 不是自己的一律 **404**（不是 403，见 §5.3） |
| 7 | `services.py:98` | 改 `done`，同时维护 `done_at` |
| 8 | `services.py:100` | `commit()` + `refresh()`，返回最新行 |
| 9 | `static/app.js:331` | 若返回 error（含 404/401），把 `done` **翻回去**并重绘 |

---

## 3. 建议的阅读顺序（约 1~2 小时）

不要按文件名字母序读。按「数据 → 契约 → 安全 → 规则 → 入口 → 装配 → 启动 → 前端」的顺序：

| 顺序 | 文件 | 读它要回答的问题 | 行数 |
| --- | --- | --- | --- |
| 1 | `app/models.py` | 数据长什么样？谁属于谁？ | 55 |
| 2 | `app/schemas.py` | 进出接口的字段与校验规则是什么？ | 59 |
| 3 | `app/security.py` | 密码怎么存？令牌怎么签、怎么验？ | 100 |
| 4 | `app/deps.py` | 「当前用户」从哪来？ | 35 |
| 5 | `app/services.py` | 业务规则都写在哪？ | 108 |
| 6 | `app/routers/auth.py` + `todos.py` | 有哪些接口？谁受保护？ | 143 |
| 7 | `app/main.py` + `config.py` + `db.py` | 这些东西怎么被装起来？ | 167 |
| 8 | `run.py`（根目录） | 装好的 app 怎么被启动？ | 26 |
| 9 | `app/static/app.js` | 界面怎么跟着数据变？ | 464 |
| 10 | `tests/conftest.py` + 两个测试文件 | 怎么证明上面都对？ | 184 |

`models.py` 先读是有原因的：**后面的每一层都是围绕这两个类在转**，先把 `User 1—N Todo` 记住，再读别的就不会飘。

---

## 4. 逐层拆解

### 4.1 `models.py` —— 数据层（55 行）

**两个类，一条关系。**

```python
class User(Base):            # 表 users
    id, username(unique+index), password_hash, created_at
    todos = relationship(..., cascade="all, delete-orphan", passive_deletes=True)

class Todo(Base):            # 表 todos
    id, owner_id(FK→users.id, ondelete="CASCADE", index), content, done, created_at, done_at
    owner = relationship(back_populates="todos")
```

四个值得记住的设计点：

1. **`unique=True, index=True` 同时出现**（第 22 行）。
   `unique` 保证账号不重；`index` 让「登录时按账号查人」走索引。很多人以为 `unique` 自带索引就够了——它确实会建唯一索引，但显式写 `index=True` 是为了让意图清楚，也避免某些方言上 `unique` 走的是约束而非索引。

2. **`ondelete="CASCADE"` 是数据库级联，`cascade="all, delete-orphan"` 是 ORM 级联**（第 29、40 行）。
   两者同时写不是冗余：`ondelete` 保证直接发 `DELETE FROM users` 也能清干净；ORM 层的 `cascade` 保证 `db.delete(user)` 时 SQLAlchemy 知道该连带处理。`passive_deletes=True` 告诉 ORM「别自己先 SELECT 一遍子记录，交给数据库」。

3. **`server_default="0"` 而不是 `default=False`**（第 43 行）。
   `default` 是 Python 侧默认值，只在 ORM 插入时生效；`server_default` 是 DDL 里的 `DEFAULT`，对直接执行的 SQL 也生效。两个都写，等于双保险。

4. **复合索引 `(owner_id, created_at)`**（第 54 行）。
   列表查询固定是「按人过滤 + 按时间倒序」，这个索引让过滤和排序共用一个索引，避免排序阶段。索引顺序不能反：`owner_id` 在前才能先把范围收窄到一个人。

### 4.2 `schemas.py` —— 接口契约（59 行）

这一层干三件事：**校验、归一化、序列化白名单**。

```python
class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9_\u4e00-\u9fa5]+$")
    password: str = Field(min_length=6, max_length=64)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()          # 第 16 行
```

- `Field(pattern=...)` 在**进入函数之前**就拦掉非法账号，`register()` 里不用写 if
- `normalize_username` 把 `Zhang` 和 `zhang` 归一成同一个账号，避免大小写造成「看起来重复注册了」
- `TodoIn.strip_and_check`（第 39 行）兜住「全是空格」的内容——前端已 trim，这里是第二道

`UserOut` / `TodoOut` 上的 `ConfigDict(from_attributes=True)`（第 30、54 行）是关键：
它让 Pydantic 能直接吃 ORM 对象。配合 `response_model`，**输出被限定成声明的字段**，`password_hash` 永远不会出现在响应里。这是「序列化白名单」而非「黑名单」，比手动 `pop` 可靠。

### 4.3 `security.py` —— 密码与令牌（100 行）

**密码：`hashlib.scrypt`，标准库，不引第三方。**

```python
return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"   # 第 48 行
```

五个要点：

1. **每个用户独立随机盐**（`secrets.token_bytes(16)`），彩虹表失效；两个用户设同一个密码，哈希也不同。
2. **参数存进字符串**（`n/r/p` 在哈希串里）。将来把 `SCRYPT_N` 从 2¹⁴ 调到 2¹⁵，老用户仍能按老参数验证——这是可演进的哈希格式，比「全局常量」强。
3. **`verify_password` 从存储串里读参数**（第 59-66 行），不是读模块常量。这一点很容易被忽略：如果读常量，改强度那天所有老密码全部失效。
4. **`hmac.compare_digest` 恒定时间比较**（第 68 行）。`==` 在第一个不同字节就返回，理论上可被计时推断。
5. **`dummy_verify()`**（第 71 行）。账号不存在时也跑一次完整哈希，让「不存在」和「密码错」耗时接近，避免按响应时间枚举账号。`DUMMY_HASH` 在模块加载时算一次（第 100 行），不是每次登录现算。

**令牌：HS256 JWT，放在 HttpOnly Cookie 里。**

```python
payload = {"sub": str(user_id), "typ": "session", "iat": now, "exp": now + ttl}   # 第 78 行
```

- `sub` 用字符串：JWT 规范要求 `sub` 是字符串，转 int 在解码侧做
- `typ` 是自定义字段，用来区分「会话令牌」和「别的用途令牌」，防止令牌混用
- `read_session_token`（第 87 行）把**所有异常收敛成 `None`**：过期、签名错、格式错、类型不对，一律当未登录。调用方只需要判 `None`
- 默认 TTL 7 天（`TOKEN_TTL_MINUTES=10080`）

### 4.4 `deps.py` —— 认人（35 行）

```python
def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(settings.cookie_name)   # 第 23 行
    if not token: raise UNAUTHENTICATED
    user_id = read_session_token(token)
    if user_id is None: raise UNAUTHENTICATED
    user = db.get(User, user_id)                        # 第 31 行
    if user is None: raise UNAUTHENTICATED              # 令牌有效但人没了
    return user
```

三种失败路径**统一返回同一个 401 对象**（第 16 行预先构造好的 `UNAUTHENTICATED`）：
- 没带 Cookie
- Cookie 无效/过期/伪造
- 令牌有效但用户已被删

统一的好处是前端只需处理一种情况；坏处是调试时看不出具体原因（日志里才有）。

> ⚠️ **这是本项目最容易出错的地方**：每个需要身份的接口都必须显式写
> `user: User = Depends(get_current_user)`。漏一个，那个接口就是公开的，
> 任何人都能读到全部用户的任务。鉴权不是框架自动给的，是每次声明出来的。
> `tests/test_todos.py` 里"未登录访问返回 401"这条测试，就是在锁这个行为。

### 4.5 `services.py` —— 规则（108 行）

**这一层是整个项目的安全边界。** 所有 `owner_id` 过滤都在这一个文件里，路由永远不会自己拼查询。

```python
def list_todos(db, owner_id):
    return list(db.scalars(
        select(Todo)
        .where(Todo.owner_id == owner_id)                      # 第 72 行 ← 隔离就靠这一行
        .order_by(Todo.created_at.desc(), Todo.id.desc())       # 第 73 行
    ))
```

**排序为什么要加 `id.desc()` 做第二排序键？**
SQLite 的 `CURRENT_TIMESTAMP` 只到**秒**。测试里连续插三条任务，`created_at` 完全一样。只按时间排序，三条的顺序由数据库决定，不稳定，测试会偶发失败。加上 `id DESC` 就有了确定的先后。这是「排序要有唯一 tie-breaker」的典型场景，生产库也一样该加。

**`authenticate()` 的两处刻意设计**（第 47-62 行）：

```python
user = db.scalar(select(User).where(User.username == username))
if user is None:
    dummy_verify()                                # 补一次哈希，抹平耗时差
    raise HTTPException(401, "账号或密码不正确")    # 文案与密码错完全一致
if not verify_password(password, user.password_hash):
    raise HTTPException(401, "账号或密码不正确")    # 同一句话
```

对照 `register_user()`（第 33 行）：注册时**明确告诉**用户「该账号已被注册」，因为注册接口必须让人知道换个名字。而登录接口绝不能泄漏「这个账号存不存在」。

**`_get_own_todo()` 返回 404 而不是 403**（第 89-92 行），两个理由：
1. 403 等于承认「这条记录存在，只是不属于你」，等于泄漏了 id 是否存在
2. 前端正是靠 404 决定回滚（见 §6.3）

**事务边界**：`commit()` 只在 service 里调，路由层不碰。`register_user` 用 `try/except IntegrityError` 包住 `commit`，并发注册同名时应用层查重可能同时通过，最终由唯一索引拦住，转成 409。

### 4.6 `routers/` —— 入口（143 行）

**路由只做三件事：收参数、声明依赖、调 service。** 不写业务判断。

```python
@router.patch("/{todo_id}", response_model=TodoOut)
def update(todo_id: int, payload: TodoPatch,
           user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Todo:
    return set_todo_done(db, user.id, todo_id, payload.done)      # 一行
```

`user.id` 是**从令牌里来的**，不是从请求体里来的——这一点很重要。如果让前端传 `owner_id`，等于把隔离权交给客户端，改个请求就能写别人的数据。

`auth.py` 里的 Cookie 三件套：

| 属性 | 值 | 防什么 |
| --- | --- | --- |
| `httponly` | True | JS 读不到 → XSS 拿不到令牌 |
| `samesite` | `lax` | 跨站 POST 不带 Cookie → 挡住大部分 CSRF |
| `secure` | 按协议自适应 | 只在 HTTPS 回传 → 防明文链路被截 |

`_cookie_secure()`（第 30 行）的三态设计值得单独记：

```python
mode = settings.cookie_secure_mode        # auto | 1 | 0
if mode in {"1","true",...}: return True
if mode in {"0","false",...}: return False
return _is_https(request)                  # auto
```

`_is_https()`（第 17 行）先看 `X-Forwarded-Proto` 再看 `request.url.scheme`。
原因：反向代理终结 TLS 后转发给 uvicorn，uvicorn 看到的 scheme 仍是 `http`，真实协议只在头里。

**为什么不能写死 `secure=True`**：本地 http 调试时浏览器不会回传带 `Secure` 的 Cookie，你会「登录成功但立刻掉线」，很难查。
**为什么不能写死 `False`**：线上 https 下 Cookie 可能被明文请求带走。
「auto」让两种环境都不用改代码——这个设计我在本地实测过：直接注册的 `Set-Cookie` 没有 `Secure`，带上 `X-Forwarded-Proto: https` 后自动有了。

`logout`（第 82 行）删 Cookie 时把 `path/httponly/samesite/secure` 全部对齐，否则部分浏览器不认这条删除指令——这是真实存在的坑。

### 4.7 `main.py` / `config.py` / `db.py` —— 装配（167 行）

**`main.py` 只有 47 行，但有两个顺序陷阱：**

```python
app.include_router(auth.router)      # 第 36 行
app.include_router(todos.router)      # 第 37 行
@app.get("/api/health") ...           # 第 40 行
app.mount("/", StaticFiles(...))      # 第 47 行 ← 必须最后
```

`StaticFiles` 挂在 `/` 会接走所有未匹配路径。放前面会把 `/api/*`、`/docs` 一起吞掉，表现为「接口 404 但文件都在」。**顺序就是路由优先级。**

`lifespan`（第 22 行）里 `Base.metadata.create_all()`：启动时建表。
诚实说明：这是演示做法，真实项目要 Alembic 迁移，否则改字段只能删库重建。

**`config.py` 的三处「不能想当然」：**

1. **`DATA_DIR` 用绝对路径**（第 15 行）：
   `Path(__file__).resolve().parent.parent / "data"`。如果写 `"./todo.db"`，从不同目录启动就会连到另一个空库，表现为「数据莫名消失」。

2. **`JWT_SECRET` 绝不退回硬编码默认值**（第 25-50 行）。优先级：
   `环境变量 JWT_SECRET` > `data/.jwt_secret` 文件 > 随机生成 48 字节并落盘。
   为什么这条最关键：token 是用这个密钥签的，密钥一旦随源码公开，**任何人都能签出 `sub=任意user_id` 的合法 token，直接绕过登录**。早期版本用了固定默认值，这是必须在上线前修掉的。

3. **`cookie_secure_mode` 三态**（第 70 行），见 §4.6。

**`db.py` 只有 39 行，但每行都有缘由：**

```python
if settings.database_url.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)          # 第 12 行
connect_args = {"check_same_thread": False} if ... else {}   # 第 17 行
engine = create_engine(url, connect_args=..., echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
```

- **mkdir**：SQLite 不会自动创建父目录，目录不存在直接报 `unable to open database file`。放在 `db.py` 而不是 `main.py`，是为了让测试、脚本直接 import 也能用
- **`check_same_thread=False`**：SQLite 默认禁止跨线程复用连接，FastAPI 的同步路由跑在线程池里，必须关掉。换 PostgreSQL 后这两行自然失效
- **`expire_on_commit=False`**：默认 `True` 时，`commit()` 后所有对象属性失效，再访问会触发额外 SELECT（`db.refresh` 就是干这个的）。关掉它减少一次无谓查询
- **`get_db` 用 `yield`**（第 33 行）：FastAPI 的生成器依赖，`yield` 前是准备，`finally` 是清理。等价于 `with SessionLocal() as db:` 但跨了函数边界

> 一个容易忽略的细节：`get_db` 里**没有 rollback**。
> service 抛 `HTTPException` 时事务未提交，`db.close()` 会释放连接并回滚未提交事务——
> 这是 SQLAlchemy Session 的语义，不是「忘了写 rollback」。

### 4.8 `run.py` —— 启动入口（26 行）

```python
uvicorn.run("app.main:app",
            host=os.getenv("HOST", "0.0.0.0"),        # 必须 0.0.0.0
            port=int(os.getenv("PORT", "8000")),       # 端口由平台注入
            proxy_headers=True, forwarded_allow_ips="*")
```

三件事，少一件发布后就打不开：
- **读 `PORT`**：容器环境不给你固定端口，写死 8000 会连不上
- **绑 `0.0.0.0`**：绑 `127.0.0.1` 只有容器内部能访问
- **`proxy_headers=True`**：让 uvicorn 采信 `X-Forwarded-Proto`，`_is_https()` 才能判对协议

---

## 5. 关键机制专题

### 5.1 依赖注入到底在做什么

Python 视角对照，这是最容易一次讲通的部分：

| FastAPI | Python 等价物 |
| --- | --- |
| `db: Session = Depends(get_db)` | 函数参数 + 调用方负责构造 |
| `get_db` 里 `yield` | `with` 上下文管理器（`try/finally`） |
| `Depends(get_current_user)` | 装饰器 + 参数注入，在函数体执行前跑完 |
| `app.dependency_overrides[get_db] = ...` | `unittest.mock.patch`，测试里换实现 |

`get_current_user` 自己也依赖 `get_db`——**依赖可以嵌套**。FastAPI 会先解析 `get_db`，把 Session 传给 `get_current_user`，再把 User 传给路由函数。同一个请求里 `get_db` 只执行一次（默认缓存），所以两个 `Depends` 拿到的是**同一个 Session**。

这一点有实际意义：路由里 `user` 是从这个 Session 查出来的，`set_todo_done` 用的也是这个 Session，两者在同一个事务里。

### 5.2 为什么 Cookie 而不是 `Authorization: Bearer`

| | HttpOnly Cookie（现方案） | Authorization 头 |
| --- | --- | --- |
| XSS 能否偷到 | 不能，JS 读不到 | 能，`localStorage` 可读 |
| CSRF 风险 | 有，需 `SameSite` 挡 | 无，浏览器不会自动加头 |
| 跨域 | 麻烦，要 CORS + `credentials` | 简单 |
| 移动端/第三方调用 | 麻烦 | 简单 |

这个项目前后端同源、单体部署，Cookie 是更合适的选择：**用 CSRF 风险换 XSS 免疫**，而 CSRF 可以用 `SameSite=Lax` 基本挡住（本项目所有写操作都是 POST/PATCH/DELETE，`Lax` 下跨站不会带 Cookie）。

> 诚实边界：**没有 CSRF token**，完全依赖 `SameSite`。
> 老浏览器不支持 `SameSite` 时这层保护会失效。要更严格就加 double-submit token。

### 5.3 404 与 403 的选择（面试高频）

```
GET /api/todos/999  （999 是别人的）
  ├─ 返回 403：「存在，但不属于你」→ 攻击者可遍历 id 探测数据量
  └─ 返回 404：「不存在」          → 无法区分「没有」和「不是你的」
```

选 404。代价是**你自己调试时也分不清**，所以这条路只在 service 内部注释里说明，接口层不区分。

### 5.4 乐观更新与精确回滚

三个写操作都遵循同一套模式：

```
① 改内存 → ② render() 立刻反映 → ③ 发请求 → ④ 失败则改回去 → ⑤ render()
```

`toggleTodo`（`app.js:317`）：

```js
var next = !todo.done;
todo.done = next;  render();                       // ①②

var res = await request('/api/todos/' + id, {method:'PATCH', body:{done: next}});

if (res.error) { todo.done = !next; render(); ... }  // ④⑤
```

`removeTodo`（`app.js:339`）比它多一步——**记住原索引**：

```js
var removed = todos[index];
todos.splice(index, 1); render();
// 失败时：
todos.splice(index, 0, removed);   // 插回原位置，不是 push 到末尾
```

用 `push` 也能「恢复」，但那条任务会跑到列表最后，用户会看到顺序错乱。这是「回滚要精确」的细节。

**为什么前端只判 `res.error` 就够了？** 因为后端已经把「不存在」和「不是你的」统一成 404（§5.3），前端不需要再区分「返回空」和「改失败」。**语义被后端统一了，前端就只剩一个分支**——这是把判断收口到 service 层的直接收益。反过来看：如果后端在越权时返回 200 + 空结果，前端就必须自己判断「我明明发了一条，为什么没有变化」，回滚逻辑会立刻复杂一倍。

### 5.5 数据不变量（Invariants）

无论哪条代码路径，下面几条永远成立：

1. `todos.owner_id` 一定指向一个存在的用户（FK 约束）
2. 任何返回给用户的 todo，其 `owner_id` 必然等于当前用户 id（service 层每条查询都带 `WHERE owner_id`）
3. `content` 非空、非纯空白（前端 trim + Pydantic 二次校验 + NOT NULL）
4. `done=true` 时 `done_at` 有值，`done=false` 时 `done_at` 为 NULL（`services.py:99` 同步维护）
5. 列表顺序：`created_at DESC, id DESC`，新任务在最上
6. 删除用户 → 其所有任务级联删除（`ondelete=CASCADE`）

第 4 条目前没有数据库约束兜底（只有代码保证）。真要严格，可以加 `CHECK ((done AND done_at IS NOT NULL) OR (NOT done AND done_at IS NULL))`。

---

## 6. 前端这一侧（`app/static/app.js`，464 行）

### 6.1 五个状态变量，界面完全由它们决定

```js
var session = null;   // {id, username} | null   ← 登录态
var todos = [];       // 界面唯一数据源
var mode = 'login';   // 'login' | 'register'
var adding = false;   // 防重复提交
var toastTimer = null;
```

**没有框架，所以「状态 → 界面」的同步完全靠手写的 `render()`。**
规则很简单：**任何改动 `todos` 的地方，紧接着必须调 `render()`**。全文搜索 `render()` 就能看出所有界面更新点。

### 6.2 `request()` —— 统一错误归口的适配层（第 61 行）

这是整个前端最重要的 26 行：

```js
async function request(path, options) {
  var init = { method: opts.method || 'GET', credentials: 'same-origin', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; ...}

  var res;
  try { res = await fetch(path, init); }
  catch (err) { return { data: null, error: { kind: 'network' } }; }   // fetch 只在网络层抛

  var data = null;
  if (res.status !== 204) { try { data = await res.json(); } catch { data = null; } }

  if (!res.ok) return { data: null, error: { status: res.status, message: pickMessage(data) } };
  return { data: data, error: null };
}
```

它返回 `{data, error}` 而不抛异常，是刻意的**错误归口**：网络断了、401、404、422 校验失败、500，全部在 `request()` 里被压成同一个形状。上层四个数据函数因此只写 `if (res.error)` 一个分支，错误提示、回滚、重绘的逻辑各写一次就够。

这就是**适配器模式**：把「fetch + HTTP 状态码 + 可能抛异常」这种多形态接口，包成「永远返回对象」的单形态，让调用方不必到处写 try/catch。将来换请求库、加统一重试、加埋点，都只改这一个函数——**一处收口，四处受益**。

三个细节：
- `credentials: 'same-origin'`：同源请求带 Cookie。同源其实默认就带，显式写是为了意图清楚
- **`res.status !== 204` 才解析 body**：DELETE 返回 204 无 body，`res.json()` 会抛异常
- `pickMessage()`（第 47 行）专门处理 FastAPI 的 422：`detail` 是数组，取第一条并剥掉 `"Value error, "` 前缀

### 6.3 四个数据函数

| 函数 | 行 | 网络前 | 网络后 |
| --- | --- | --- | --- |
| `loadTodos` | 271 | 清错误 | 整体替换 `todos`，`render()` |
| `addTodo` | 283 | 空内容拦截 + `adding` 锁 | `unshift` 到头部，用服务端返回的对象而非本地拼的 |
| `toggleTodo` | 317 | 翻转 + `render()` | 失败翻回 + `render()` |
| `removeTodo` | 339 | `splice` + `render()` | 失败按原索引 `splice` 插回 |

`addTodo` 用 `res.data` 而不是自己构造对象（第 306 行）：**服务端返回的才是真相**（含数据库生成的 id 和 `created_at`）。自己拼一个假 id 会导致后续 `toggle` 打不中。

### 6.4 `start()` —— 启动顺序（第 407 行）

```js
renderToday();  render();  bindEvents();

var res = await request('/auth/me');       // 用 401 判断有没有登录态
if (res.error || !res.data) { showAuthView(); return; }
session = res.data;
await enterApp();                          // showTodoView() + loadTodos()
```

**用 `/auth/me` 而不是读一个本地标记**：登录态的真相在 Cookie 里，而 HttpOnly 的 Cookie 前端读不到——这正好是它的安全属性。所以必须问服务端一句「我是谁」。

**会话失效只在一个地方处理**：任何请求返回 401，`request()` 的调用方都会走 `handleAuthLost()`（第 265 行）——清空 `session` 和 `todos`、切回登录页。不需要额外注册监听、不需要轮询，靠「下一次请求」发现失效。好处是逻辑只有一条路径；代价是用户在你身边坐了 7 天不动，界面看着还像登录着，直到下一次点击。

顺带一个启动顺序的细节：`bindEvents()` 在 `start()` 里同步调用（第 410 行），此时 DOM 已经存在、`session` 还是 `null`。事件处理函数里只用 `session` 的当前值，不在绑定时捕获快照，所以「先绑事件、后拿到身份」不会出错——这也是为什么 `render()` 必须先跑一次：它要先把「未登录」的界面画出来。

---

## 7. 测试是怎么设计的（184 行，14 个用例）

### 7.1 三个关键手法

**① 每个测试一个独立临时库**
```python
@pytest.fixture()
def engine(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    ...
    Base.metadata.create_all(bind=eng)
```
`tmp_path` 是 pytest 给每个用例新建的目录，用完即弃。用例之间不可能互相污染。

**② 用 `dependency_overrides` 换掉数据库**
```python
app.dependency_overrides[get_db] = override_get_db
```
这是 FastAPI 的官方测试姿势：不动一行业务代码，只把「数据库从哪来」换掉。
而且**这恰好证明了依赖注入的价值**——`get_db` 是一个可替换的接缝。

**③ `TestClient(app)` 不加 `with`**
```python
yield lambda: TestClient(app)      # 注意不是 with TestClient(app)
```
带 `with` 会触发 `lifespan`，于是 `create_all` 在项目目录里建出生产用的 `data/todo.db`。
测试不该有副作用，所以绕开 lifespan，由 fixture 自己在临时库上建表。

`client_factory` 返回一个工厂而不是单个客户端，是为了**造两个客户端共用一个库**——测隔离必须两个身份。

### 7.2 测试覆盖的清单（挑几条说明意图）

| 用例 | 在锁什么行为 |
| --- | --- |
| 重复账号 → 409 | 唯一索引 + 应用层提示都生效 |
| `Zhang` 注册后再注册 `zhang` → 409 | 归一化真的生效 |
| 错误密码与不存在账号 → **同一句提示** | 防账号枚举，文案不能分叉 |
| 短密码 → 422 | Pydantic 校验在路由之前 |
| 空内容 / 纯空格 → 422 | 前端 trim 之外的第二道 |
| 列表最新在前 | `created_at DESC, id DESC` 的 tie-breaker |
| alice 改 bob 的任务 → 404 | 越权不报 403 |
| 未登录访问 → 401 | 每个接口都真的声明了 `Depends` |

**注意最后一条的价值**：它是唯一能自动发现「新增接口忘了加鉴权」的测试。如果没有它，将来加一个 `GET /api/todos/all` 忘了写 `Depends`，测不出来。

---

## 8. 九个设计取舍：为什么是这么选的

每个选择都有代价。把「选了什么 / 还有什么选项 / 代价是什么」一起记住，比只记住结论更抗追问。

| # | 决策点 | 选了什么 | 别的选项 | 代价 / 补丁 |
| --- | --- | --- | --- | --- |
| 1 | 后端框架 | FastAPI | Flask / Django / 手写 WSGI | 生态与现成组件比 Django 少；换来 Pydantic 校验、依赖注入、自动 OpenAPI 文档 |
| 2 | 数据访问 | SQLAlchemy 2.0 声明式 | 裸 `sqlite3` / 字符串拼 SQL | 多一层抽象、性能略损；换来类型化查询、关系与级联声明、无 SQL 注入面 |
| 3 | 数据库 | SQLite 文件 | PostgreSQL / MySQL | 单写锁、重部署清空；换来零运维、随进程带走 |
| 4 | 登录方式 | 账号 + 密码（scrypt） | 手机验证码 / OAuth / 微信扫码 | 要自己承担密码安全责任；换来零第三方依赖、离线可用 |
| 5 | 会话载体 | HttpOnly Cookie 里的 JWT | `Authorization: Bearer` / 服务端 session 表 | 跨域与第三方调用麻烦、有 CSRF 面；换来 XSS 拿不到令牌、服务端无状态 |
| 6 | 用户隔离 | 应用层 `WHERE owner_id = ?` | 数据库 RLS | 靠人写、可能漏；换来与任何数据库兼容，且逻辑都在一个文件里可审 |
| 7 | 越权响应 | 404 | 403 | 自己调试时分不清「不存在」和「不是你的」；换来不泄漏 id 存在性 |
| 8 | 前端 | 纯 JS（vanilla）+ 手写 `render()` | React / Vue / 构建工具链 | 状态同步靠自觉、无组件复用；换来零构建、单文件、部署即拖入 static |
| 9 | 静态托管 | `StaticFiles` 挂 `/` | Nginx / 独立 CDN | 静态与接口抢同一进程、无缓存头；换来一个进程就是完整应用 |

前六条构成一条清晰的边界：**框架只管把请求送到函数，安不安全全在 `deps.py` + `services.py` 这两个文件里**。第 6 条尤其要想明白——RLS 是「数据库替你守门，写错了也不漏」，应用层过滤是「你自己守门，写对了才不漏」。后者更灵活（能换库、能做复杂业务判断），但必须靠两件事兜住：service 层所有查询统一入口，以及测试里那条「alice 改 bob 的任务 → 404」。

---

## 9. 自测：能答上来就算吃透了

答案在文末，先自己答。

1. `get_db` 为什么用 `yield` 而不是 `return`？
2. `RegisterIn` 里 `password` 已经有 `min_length=6`，`services.register_user` 里为什么又判一次长度？
3. `verify_password` 为什么从存储串里读 `n/r/p`，而不是读模块常量 `SCRYPT_N`？
4. `list_todos` 的 `order_by` 为什么要有 `id.desc()`？
5. 用户 A 改用户 B 的任务，为什么返回 404 而不是 403？代价是什么？
6. `main.py` 里 `app.mount("/", ...)` 为什么必须放在最后一行？
7. `expire_on_commit=False` 解决什么问题？
8. 本地 http 调试时，Cookie 的 `Secure` 为什么不能写死 `True`？
9. `request()` 返回 `{data, error}` 而不抛异常，是为了什么？
10. `removeTodo` 回滚时为什么用 `splice(index, 0, removed)` 而不是 `push`？
11. `data/todo.db` 丢了和 `data/.jwt_secret` 丢了，分别是什么后果？
12. 为什么 `password_hash` 不会出现在任何响应里？
13. 如果 `JWT_SECRET` 泄漏了，攻击者具体能做什么？
14. 为什么测试里 `TestClient(app)` 不加 `with`？
15. 如果要加「全部任务」的统计接口，最容易犯的错是什么？

---

## 10. 已知边界（讲的时候要主动说）

诚实比完美更能加分。这些是真实存在的取舍，不是 bug：

1. **重新部署丢数据**：SQLite 在容器里，容器重建即清空。生产换 PostgreSQL 只改 `DATABASE_URL`。
2. **重新部署全员掉线**：JWT 密钥在容器重建后重新生成，旧 token 全失效。要在部署环境显式注入 `JWT_SECRET`。
3. **没有 CSRF token**：依赖 `SameSite=Lax`，老浏览器不支持该属性时这层保护失效。
4. **令牌无法主动吊销**：登出只是删 Cookie，被窃的 token 在 7 天 TTL 内仍有效。要吊销需要服务端黑名单或改为有状态会话。
5. **`PATCH` 其实是「必须带 done」**：`TodoPatch` 里 `done: bool` 是必填。真正的部分更新应写 `done: bool | None = None` 再判 `None`。
6. **`create_all` 不是迁移**：改字段只能删库重建。真实项目用 Alembic。
7. **没有限流**：登录接口可以被暴力尝试。生产需要 IP / 账号维度的速率限制。
8. **业务数据未加密**：密码是哈希的，但待办内容是明文存在 SQLite 里。隔离靠访问控制，不是加密。

---

## 附：自测题答案

1. **`yield` 让「清理」有机会执行。** `return` 之后函数就结束了，`db.close()` 没地方放。`yield` 前后分别对应「请求前准备」和「请求后清理」，FastAPI 保证 `finally` 一定跑，即使路由抛异常。
2. **两道防线的职责不同。** schema 的 `min_length` 是**接口约定**，返回 422 并指出字段位置；service 的检查是**领域规则**，保护「不经过 HTTP 层直接调用 service」的路径（脚本、后续内部调用）。实际请求里 schema 先拦，service 那段几乎不会触发。
3. **为了兼容老数据。** 存储串里带着当初算哈希用的参数。将来调高强度（2¹⁴ → 2¹⁵），老用户仍按自己的参数验证，不用强制改密码。读常量的话，改参数那天所有老密码同时失效。
4. **因为时间精度不够。** SQLite 的 `CURRENT_TIMESTAMP` 只到秒，同一秒内插入的多条记录 `created_at` 完全相同，只按时间排序结果不稳定。加 `id DESC` 提供确定的先后，测试才不会偶发失败。
5. **避免泄漏记录是否存在。** 403 等于承认「这条存在但不是你的」。代价是调试时无法从状态码区分「不存在」和「越权」，只能看日志。
6. **因为 `StaticFiles` 挂在 `/` 会接走所有未匹配路径。** 它放在前面会把 `/api/*`、`/docs` 一起吞掉，表现为接口 404。路由按注册顺序匹配，顺序即优先级。
7. **避免 commit 之后多余的 SELECT。** 默认 `True` 时 `commit()` 会让所有对象属性过期，再访问任一属性都会触发一次查询来刷新。关掉后对象保持可用，只在需要数据库生成值时才显式 `refresh()`。
8. **因为浏览器不会回传带 `Secure` 的 Cookie 到 http 地址。** 结果是「登录显示成功，但下一个请求就是未登录」，看起来像登录 bug，很难查。反过来线上 https 不带 `Secure`，Cookie 可能在明文请求中被带走——所以用 auto 按协议判断。
9. **为了把六种失败收成一个分支。** 网络异常、401、404、422、500 全被压成 `{data:null, error:{...}}`，上层四个函数只写 `if (res.error)`。将来换请求库、加重试、加埋点，也只改这一个函数——错误处理一处收口，调用点全部受益。
10. **因为位置是用户能感知的信息。** 用 `push` 插回末尾，任务会跑到列表最后，顺序错乱。`splice(index, 0, removed)` 插回原位置，界面看起来像什么都没发生。
11. **丢 `todo.db`**：所有账号和任务消失，重新部署即等于清库。**丢 `.jwt_secret`**：所有已发出的 token 立刻失效，全部用户被踢回登录页，但数据还在（会重新生成一个密钥）。
12. **因为 `response_model` + `from_attributes` 是白名单序列化。** Pydantic 只输出模型里声明的字段，`UserOut` 只有 `id/username`，`password_hash` 根本没有出现的机会。这比「输出全部再 pop 掉敏感字段」的黑名单可靠。
13. **能伪造任意用户的会话，完全绕过密码。** `read_session_token` 只验签名，签名用这个密钥算。拿到密钥就能自己签一个 `{"sub": "1"}` 的 token 塞进 Cookie，`deps.py` 查库发现 id=1 存在就放行——密码哈希再强也没用。所以 `config.py` 宁可随机生成并落盘，也绝不退回源码里的默认值；生产还应从环境变量注入，并定期轮换（轮换即全员重新登录）。
14. **因为带 `with` 会触发 `lifespan`。** `lifespan` 里 `create_all` 会在项目目录建出生产用的 `data/todo.db`，测试产生副作用。绕开它，由 fixture 在临时库上自己建表。
15. **忘记声明 `Depends(get_current_user)`**，于是接口变成公开的，任何人能读全部用户的任务。其次是漏写 `WHERE owner_id`——同样会串号。这两点是「应用层守门」最危险的地方，防线只有两道：service 层统一入口 + 那条越权测试。
