"""轻量身份：不做密码，填一次姓名/工号存 Cookie。

作用是任务归属、清理归属、使用统计——共享服务器上「谁传的」必须能查，
不然磁盘满了不知道该删谁的。
"""

import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from ..store import db

router = APIRouter()
COOKIE = "pdfhub_uid"


class LoginIn(BaseModel):
    name: str
    emp_no: str = ""
    dept: str = ""


def require_user(request: Request) -> dict:
    uid = request.cookies.get(COOKIE)
    if not uid:
        raise HTTPException(status_code=401, detail="请先填写姓名后再使用")
    user = db.get_user(uid)
    if not user:
        raise HTTPException(status_code=401, detail="身份已失效，请重新填写")
    return {"uid": uid, **user}


@router.post("/session")
def login(body: LoginIn, response: Response):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写姓名")
    uid = uuid.uuid4().hex
    db.upsert_user(uid, name[:40], (body.emp_no or "").strip()[:20], (body.dept or "").strip()[:40])
    response.set_cookie(COOKIE, uid, max_age=365 * 86400, httponly=True, samesite="lax")
    return {"uid": uid, "name": name}


@router.get("/me")
def me(request: Request):
    user = require_user(request)
    return {"uid": user["uid"], "name": user["name"],
            "emp_no": user["emp_no"], "dept": user["dept"]}
