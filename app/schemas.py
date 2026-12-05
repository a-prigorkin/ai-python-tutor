"""Pydantic schemas."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.validation import as_utc, normalize_ollama_url

UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]
OllamaURL = Annotated[str, AfterValidator(normalize_ollama_url)]
LanguageCode = Literal["ru", "kk", "en"]


class HealthResponse(BaseModel):
    status: str
    app: str


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=4000)
    quick_action: str | None = Field(default=None, max_length=100)
    session_id: int | None = Field(default=None, gt=0)
    execution_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def require_message_or_execution(self):
        if not self.message.strip() and self.execution_id is None:
            raise ValueError("Сообщение не должно быть пустым.")
        return self


class ChatCodeBlockRead(BaseModel):
    language: str
    code: str


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Literal["user", "assistant"]
    content: str
    rendered_html: str
    code_blocks: list[ChatCodeBlockRead] = Field(default_factory=list)
    created_at: UTCDateTime


class ChatSessionSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime
    last_message_at: UTCDateTime | None = None
    message_count: int = 0


class ChatResponse(BaseModel):
    session_id: int
    session: ChatSessionSummaryRead
    user_message: ChatMessageRead
    assistant_message: ChatMessageRead


class ChatSessionDetailResponse(BaseModel):
    session: ChatSessionSummaryRead
    messages: list[ChatMessageRead]


class CodeRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=12000)

    @field_validator("code")
    @classmethod
    def strip_code(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Код не должен быть пустым.")
        return value


class CodeResponse(BaseModel):
    result_markdown: str
    result_html: str


class ExerciseGenerateRequest(BaseModel):
    topic: str = Field(default="Основы Python", max_length=100)
    difficulty: str = Field(default="Легко", max_length=50)

    @field_validator("topic", "difficulty")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не должно быть пустым.")
        return cleaned


class ExerciseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    difficulty: str
    topic: str
    hint: str
    created_at: UTCDateTime


class ExerciseGenerateResponse(BaseModel):
    exercise: ExerciseRead


class ExerciseCheckRequest(BaseModel):
    exercise_id: int = Field(..., gt=0)
    solution: str = Field(..., min_length=1, max_length=12000)

    @field_validator("solution")
    @classmethod
    def normalize_solution(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Решение не должно быть пустым.")
        return value


class ExerciseAttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exercise_id: int
    solution: str
    feedback_markdown: str
    feedback_html: str
    is_correct: bool
    created_at: UTCDateTime


class GeneratedExercise(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=8000)
    hint: str = Field(min_length=1, max_length=2000)


class ExerciseGrade(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)

    is_correct: StrictBool
    feedback_markdown: str = Field(min_length=1, max_length=12000)
    summary: str = Field(default="", max_length=1000)
    next_step: str = Field(default="", max_length=2000)


class ExerciseCheckResponse(BaseModel):
    attempt: ExerciseAttemptRead


class ProgressResponse(BaseModel):
    messages_count: int
    dialogs_count: int
    exercises_count: int
    completed_exercises_count: int
    correct_attempts_count: int
    solution_attempts_count: int
    code_runs_count: int
    successful_code_runs_count: int
    current_level: str
    recent_topics: list[str]


class SettingsRead(BaseModel):
    language: LanguageCode = "ru"
    student_name: str
    student_level: str
    learning_goal: str
    ollama_model: str
    ollama_base_url: str
    temperature: float
    max_tokens: int
    very_simple_mode: bool


class SettingsUpdateRequest(BaseModel):
    language: LanguageCode | None = None
    student_name: str = Field(..., min_length=1, max_length=100)
    student_level: str = Field(..., min_length=1, max_length=50)
    learning_goal: str = Field(..., min_length=1, max_length=255)
    ollama_model: str = Field(..., min_length=1, max_length=120)
    ollama_base_url: OllamaURL = Field(..., min_length=1, max_length=255)
    temperature: float = Field(..., ge=0.0, le=1.0)
    max_tokens: int = Field(..., ge=100, le=4000)
    very_simple_mode: bool

    @field_validator("student_name", "student_level", "learning_goal", "ollama_model", "ollama_base_url")
    @classmethod
    def normalize_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не должно быть пустым.")
        return cleaned


class SettingsResponse(BaseModel):
    settings: SettingsRead
    message: str


class ModelSelectionRequest(BaseModel):
    ollama_model: str = Field(..., min_length=1, max_length=120, pattern=r"\S")


class LanguageSelectionRequest(BaseModel):
    language: LanguageCode


class OllamaModelMemory(BaseModel):
    memory_bytes: int | None = Field(default=None, gt=0)
    source: Literal["loaded", "estimate", "unknown"]
    context_length: int


class OllamaModelsResponse(BaseModel):
    available: bool
    models: list[str]
    memory: dict[str, OllamaModelMemory] = Field(default_factory=dict)
    current_model: str
    message: str


class OllamaStatusResponse(BaseModel):
    available: bool
    model_exists: bool
    message: str


class PythonRunRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=12000)
    session_id: int | None = Field(default=None, gt=0)
    source: str = Field(default="workspace", min_length=1, max_length=40)

    @field_validator("code")
    @classmethod
    def normalize_python_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не должно быть пустым.")
        return value

    @field_validator("source")
    @classmethod
    def normalize_source(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Поле не должно быть пустым.")
        return value.strip()


class PythonCheckResponse(BaseModel):
    ok: bool
    blocked: bool
    message: str
    issues: list[str] = Field(default_factory=list)
    status: str = "ok"


class PythonRunResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int
    success: bool
    duration_ms: int
    blocked: bool = False
    message: str | None = None
    chat_prompt: str | None = None
    execution_id: int | None = None
    status: str = "completed"
