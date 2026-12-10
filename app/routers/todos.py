"""待办接口。全部要求登录，且全部通过 service 层按 owner_id 过滤。"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import Todo, User
from ..schemas import TodoIn, TodoOut, TodoPatch
from ..services import create_todo, delete_todo, list_todos, set_todo_done

router = APIRouter(prefix="/api/todos", tags=["todos"])


@router.get("", response_model=list[TodoOut])
def index(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Todo]:
    return list_todos(db, user.id)


@router.post("", response_model=TodoOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: TodoIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Todo:
    return create_todo(db, user.id, payload.content)


@router.patch("/{todo_id}", response_model=TodoOut)
def update(
    todo_id: int,
    payload: TodoPatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Todo:
    return set_todo_done(db, user.id, todo_id, payload.done)


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    todo_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    delete_todo(db, user.id, todo_id)
