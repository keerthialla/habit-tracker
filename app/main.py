from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Date, func
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import date, timedelta
from typing import Optional
import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./habits.db")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# --- Models ---

class Habit(Base):
    __tablename__ = "habits"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    created_at = Column(Date, default=date.today)


class Completion(Base):
    __tablename__ = "completions"
    id = Column(Integer, primary_key=True, index=True)
    habit_id = Column(Integer, nullable=False, index=True)
    completed_on = Column(Date, nullable=False)


Base.metadata.create_all(bind=engine)


# --- Schemas ---

class HabitCreate(BaseModel):
    name: str

class HabitOut(BaseModel):
    id: int
    name: str
    created_at: date
    completed_today: bool
    streak: int

    class Config:
        from_attributes = True


# --- Helpers ---

def get_streak(db, habit_id: int) -> int:
    """Count consecutive days ending today (or yesterday if not yet done today)."""
    today = date.today()
    streak = 0
    check_date = today

    while True:
        exists = db.query(Completion).filter(
            Completion.habit_id == habit_id,
            Completion.completed_on == check_date
        ).first()
        if exists:
            streak += 1
            check_date -= timedelta(days=1)
        else:
            if check_date == today:
                check_date -= timedelta(days=1)
                continue
            break

    return streak


def enrich_habit(db, habit: Habit) -> HabitOut:
    today = date.today()
    completed_today = db.query(Completion).filter(
        Completion.habit_id == habit.id,
        Completion.completed_on == today
    ).first() is not None
    streak = get_streak(db, habit.id)
    return HabitOut(
        id=habit.id,
        name=habit.name,
        created_at=habit.created_at,
        completed_today=completed_today,
        streak=streak,
    )


# --- App ---

app = FastAPI(title="Habit Tracker")


@app.get("/api/habits")
def list_habits():
    db = SessionLocal()
    try:
        habits = db.query(Habit).order_by(Habit.id).all()
        return [enrich_habit(db, h) for h in habits]
    finally:
        db.close()


@app.post("/api/habits", status_code=201)
def create_habit(body: HabitCreate):
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Name cannot be empty")
    db = SessionLocal()
    try:
        habit = Habit(name=body.name.strip(), created_at=date.today())
        db.add(habit)
        db.commit()
        db.refresh(habit)
        return enrich_habit(db, habit)
    finally:
        db.close()


@app.delete("/api/habits/{habit_id}", status_code=204)
def delete_habit(habit_id: int):
    db = SessionLocal()
    try:
        habit = db.query(Habit).filter(Habit.id == habit_id).first()
        if not habit:
            raise HTTPException(status_code=404, detail="Habit not found")
        db.query(Completion).filter(Completion.habit_id == habit_id).delete()
        db.delete(habit)
        db.commit()
    finally:
        db.close()


@app.post("/api/habits/{habit_id}/complete")
def toggle_complete(habit_id: int):
    db = SessionLocal()
    try:
        habit = db.query(Habit).filter(Habit.id == habit_id).first()
        if not habit:
            raise HTTPException(status_code=404, detail="Habit not found")
        today = date.today()
        existing = db.query(Completion).filter(
            Completion.habit_id == habit_id,
            Completion.completed_on == today
        ).first()
        if existing:
            db.delete(existing)
            db.commit()
        else:
            db.add(Completion(habit_id=habit_id, completed_on=today))
            db.commit()
        return enrich_habit(db, habit)
    finally:
        db.close()


# --- Serve frontend ---

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return FileResponse("static/index.html")