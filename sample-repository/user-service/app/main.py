"""User Service - manages customer information."""
import sqlite3

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="User Service")

DB_PATH = "user_service.db"


class UserIn(BaseModel):
    name: str
    email: str


@app.post("/users")
def create_user(user: UserIn):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("INSERT INTO users (name, email) VALUES (?, ?)", (user.name, user.email))
    conn.commit()
    conn.close()
    return {"id": cur.lastrowid, "name": user.name, "email": user.email}


@app.get("/users/{user_id}")
def get_user(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT id, name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="user not found")
    return {"id": row[0], "name": row[1], "email": row[2]}
