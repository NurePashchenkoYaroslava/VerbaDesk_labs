from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator


class IssueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        stripped_length = len(value.strip())
        if stripped_length < 3 or stripped_length > 120:
            raise ValueError("Title must be between 3 and 120 characters after strip()")
        return value.strip()

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Description must not be empty after strip()")
        return value.strip()


class IssueResponse(BaseModel):
    id: int
    title: str
    description: str
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]
    priority: Literal["Low", "Normal", "High", "Critical"] | None
    assignee_id: int | None
    author_id: int
    created_at: str
