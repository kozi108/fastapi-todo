"""注册 / 登录 / 登出 / 会话。"""


def register(client, username="alice", password="secret123"):
    return client.post("/auth/register", json={"username": username, "password": password})


def test_register_creates_account_and_logs_in(client):
    res = register(client)
    assert res.status_code == 201
    assert res.json()["username"] == "alice"

    # 注册成功后 Cookie 已经种下，/auth/me 直接可用
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "alice"


def test_duplicate_username_conflicts(client):
    assert register(client).status_code == 201
    again = register(client, username="alice", password="another123")
    assert again.status_code == 409


def test_username_is_case_insensitive(client):
    assert register(client, username="Alice").status_code == 201
    assert register(client, username="alice").status_code == 409


def test_login_success_and_wrong_password(client):
    register(client, username="bob", password="secret123")
    client.post("/auth/logout")

    ok = client.post("/auth/login", json={"username": "bob", "password": "secret123"})
    assert ok.status_code == 200
    assert client.get("/auth/me").status_code == 200

    bad = client.post("/auth/login", json={"username": "bob", "password": "wrong-pass"})
    assert bad.status_code == 401


def test_login_error_does_not_reveal_whether_account_exists(client):
    register(client, username="carol", password="secret123")
    client.post("/auth/logout")

    wrong_password = client.post("/auth/login", json={"username": "carol", "password": "nope-123"})
    no_such_user = client.post("/auth/login", json={"username": "nobody", "password": "nope-123"})

    assert wrong_password.status_code == no_such_user.status_code == 401
    # 提示文案必须完全一致，否则等于告诉攻击者账号是否存在
    assert wrong_password.json()["detail"] == no_such_user.json()["detail"]


def test_short_password_rejected(client):
    res = client.post("/auth/register", json={"username": "dave", "password": "123"})
    assert res.status_code == 422


def test_invalid_username_rejected(client):
    res = client.post("/auth/register", json={"username": "a b!", "password": "secret123"})
    assert res.status_code == 422


def test_logout_clears_session(client):
    register(client)
    assert client.get("/auth/me").status_code == 200
    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401
