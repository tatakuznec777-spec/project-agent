# -*- coding: utf-8 -*-
"""Pydantic-схемы API."""
from datetime import date, datetime

from pydantic import BaseModel, Field


# --- Auth (учитель) ---
class RegisterIn(BaseModel):
    login: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class LoginIn(BaseModel):
    login: str
    password: str


class TokenOut(BaseModel):
    token: str
    login: str


# --- Проекты ---
class ProjectCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=4000)
    requirements: str = Field(default="", max_length=4000)
    structure: str = Field(default="", max_length=8000)
    deadline: date | None = None


class ProjectOut(BaseModel):
    id: int
    title: str
    description: str
    requirements: str
    structure: str
    deadline: date | None
    token: str
    created_at: datetime

    class Config:
        from_attributes = True


class StudentOut(BaseModel):
    id: int
    nickname: str
    last_active: datetime | None

    class Config:
        from_attributes = True


# --- Вход ученика ---
class JoinIn(BaseModel):
    token: str  # токен проекта из ссылки
    nickname: str = Field(min_length=1, max_length=64)


class JoinOut(BaseModel):
    student_token: str
    project: ProjectOut
    nickname: str


# --- Чат ---
class ChatIn(BaseModel):
    stage_key: str = Field(default="goal", max_length=32)
    message: str = Field(min_length=1, max_length=2000)


class ChatOut(BaseModel):
    reply: str
    quotas: dict


# --- Этапы ---
class StageStatusIn(BaseModel):
    stage_key: str = Field(max_length=32)
    status: str = Field(pattern="^(not_started|in_progress|done)$")


# --- Саммари учителя ---
class SummaryIn(BaseModel):
    student_id: int


# --- Черновик ---
class DraftIn(BaseModel):
    content: str = Field(max_length=100_000)


class DraftOut(BaseModel):
    content: str
    version: int
    updated_at: datetime | None = None

    class Config:
        from_attributes = True
