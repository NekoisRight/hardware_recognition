# -*- coding: utf-8 -*-
"""Pydantic 请求模型。"""

from typing import List, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=48)
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChange(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=24)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field('', max_length=32)
    role: str = Field('user', pattern='^(user|admin)$')


class UserUpdate(BaseModel):
    display_name: Optional[str] = Field(None, max_length=32)
    role: Optional[str] = Field(None, pattern='^(user|admin)$')
    status: Optional[str] = Field(None, pattern='^(active|disabled)$')
    password: Optional[str] = Field(None, min_length=6, max_length=128)


class SamplePredictRequest(BaseModel):
    sample_id: str = Field(..., max_length=16)
    mode: str = Field('detect', pattern='^(detect|ocr|segment|compare)$')
    model_key: str = Field('', max_length=48)


class ModelUpdate(BaseModel):
    enabled: Optional[bool] = None
    name: Optional[str] = Field(None, max_length=48)
    note: Optional[str] = Field(None, max_length=200)


class QuizAnswer(BaseModel):
    id: str = Field(..., max_length=64)
    choice: str = Field(..., max_length=32)


class QuizSubmit(BaseModel):
    token: str = Field(..., min_length=10)
    answers: List[QuizAnswer] = Field(default_factory=list)
    duration_ms: int = Field(0, ge=0, le=3_600_000)
