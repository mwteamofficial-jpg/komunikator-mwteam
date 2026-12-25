import random
import sqlite3
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()

conn = sqlite3.connect("komunikator.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, gg_number INTEGER UNIQUE)")
cursor.execute("CREATE TABLE IF NOT EXISTS contacts (owner_number INTEGER, contact_number INTEGER, alias TEXT)")
cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender INTEGER,
        recipient INTEGER,
        msg_type TEXT DEFAULT 'text',
        content TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
""")
conn.commit()

active_connections = {}

def get_or_create_user(email: str) -> int:
    cursor.execute("SELECT gg_number FROM users WHERE email = ?", (email,))
    row = cursor.fetchone()
    if row:
        return row[0]
    while True:
        new_number = random.randint(100000, 999999)
        cursor.execute("SELECT 1 FROM users WHERE gg_number = ?", (new_number,))
        if not cursor.fetchone():
            cursor.execute("INSERT INTO users (email, gg_number) VALUES (?, ?)", (email, new_number))
            conn.commit()
            return new_number

@app.post("/login")
def login(email: str):
    return {"email": email, "number": get_or_create_user(email)}

@app.post("/add_contact")
def add_contact(owner_number: int, contact_number: int, alias: str):
    cursor.execute("SELECT 1 FROM users WHERE gg_number = ?", (contact_number,))
    if not cursor.fetchone():
        return {"status": "error", "message": "Taki numer nie istnieje!"}
    cursor.execute("INSERT INTO contacts VALUES (?, ?, ?)", (owner_number, contact_number, alias))
    conn.commit()
    return {"status": "ok"}

@app.get("/contacts/{owner_number}")
def get_contacts(owner_number: int):
    cursor.execute("SELECT contact_number, alias FROM contacts WHERE owner_number = ?", (owner_number,))
    return [
        {"number": num, "alias": alias, "online": num in active_connections}
        for num, alias in cursor.fetchall()
    ]

@app.get("/history/{user1}/{user2}")
def get_history(user1: int, user2: int):
    cursor.execute("""
        SELECT sender, msg_type, content FROM messages
        WHERE (sender = ? AND recipient = ?) OR (sender = ? AND recipient = ?)
        ORDER BY id ASC LIMIT 60
    """, (user1, user2, user2, user1))
    return [{"from": r[0], "type": r[1], "content": r[2]} for r in cursor.fetchall()]

@app.websocket("/ws/{user_number}")
async def websocket_endpoint(websocket: WebSocket, user_number: int):
    await websocket.accept()
    active_connections[user_number] = websocket
    try:
        while True:
            data = await websocket.receive_json()
            recipient = int(data["to"])
            msg_type = data.get("type", "text")
            content = data["content"]

            cursor.execute(
                "INSERT INTO messages (sender, recipient, msg_type, content) VALUES (?, ?, ?, ?)",
                (user_number, recipient, msg_type, content)
            )
            conn.commit()

            if recipient in active_connections:
                await active_connections[recipient].send_json({
                    "from": user_number,
                    "type": msg_type,
                    "content": content
                })
    except WebSocketDisconnect:
        active_connections.pop(user_number, None)
