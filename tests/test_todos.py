"""待办的增删改查，以及最关键的：跨账号数据隔离。"""


def register(client, username, password="secret123"):
    res = client.post("/auth/register", json={"username": username, "password": password})
    assert res.status_code == 201


def test_requires_login(client):
    assert client.get("/api/todos").status_code == 401
    assert client.post("/api/todos", json={"content": "偷偷加一条"}).status_code == 401


def test_crud_flow(client):
    register(client, "alice")

    created = client.post("/api/todos", json={"content": "买牛奶"})
    assert created.status_code == 201
    todo_id = created.json()["id"]
    assert created.json()["done"] is False

    listed = client.get("/api/todos")
    assert [t["content"] for t in listed.json()] == ["买牛奶"]

    toggled = client.patch(f"/api/todos/{todo_id}", json={"done": True})
    assert toggled.status_code == 200
    assert toggled.json()["done"] is True

    assert client.delete(f"/api/todos/{todo_id}").status_code == 204
    assert client.get("/api/todos").json() == []


def test_blank_content_rejected(client):
    register(client, "alice")
    assert client.post("/api/todos", json={"content": "   "}).status_code == 422
    assert client.post("/api/todos", json={"content": ""}).status_code == 422


def test_newest_first(client):
    register(client, "alice")
    for text in ["第一", "第二", "第三"]:
        assert client.post("/api/todos", json={"content": text}).status_code == 201
    contents = [t["content"] for t in client.get("/api/todos").json()]
    assert contents == ["第三", "第二", "第一"]


def test_users_cannot_see_or_touch_each_others_todos(client_factory):
    alice = client_factory()
    bob = client_factory()
    register(alice, "alice")
    register(bob, "bob")

    created = alice.post("/api/todos", json={"content": "alice 的私事"})
    todo_id = created.json()["id"]

    # 看不到
    assert bob.get("/api/todos").json() == []

    # 改不了：返回 404 而不是 403，不暴露这个 id 是否存在
    assert bob.patch(f"/api/todos/{todo_id}", json={"done": True}).status_code == 404
    # 删不了
    assert bob.delete(f"/api/todos/{todo_id}").status_code == 404

    # alice 的数据没被影响
    assert len(alice.get("/api/todos").json()) == 1


def test_delete_missing_todo_returns_404(client):
    register(client, "alice")
    assert client.delete("/api/todos/9999").status_code == 404
