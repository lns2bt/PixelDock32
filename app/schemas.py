from pydantic import BaseModel, Field, SecretStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    username: str
    password: SecretStr


class PasswordChangeRequest(BaseModel):
    current_password: SecretStr
    new_password: SecretStr


class ModuleConfigBase(BaseModel):
    enabled: bool
    duration_seconds: int = Field(ge=1, le=300)
    sort_order: int
    settings: dict = Field(default_factory=dict)


class ModuleConfigUpdate(ModuleConfigBase):
    name: str | None = Field(default=None, min_length=1, max_length=100)


class ModuleEnabledUpdate(BaseModel):
    enabled: bool


class ModuleCreate(BaseModel):
    kind: str = Field(pattern="^(clock|btc|weather|textbox|bitmap|animations|asset)$")
    name: str = Field(min_length=1, max_length=100)
    settings: dict = Field(default_factory=dict)
    duration_seconds: int = Field(default=10, ge=1, le=300)
    enabled: bool = True


class ModuleOrder(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=128)


class ModuleConfigResponse(ModuleConfigBase):
    id: int
    key: str
    name: str

    class Config:
        from_attributes = True


class ManualTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=64)
    seconds: int = Field(default=8, ge=1, le=120)
    font_size: str = Field(default="normal", pattern="^(small|normal)$")
    color: str = Field(default="#f0f0f0", pattern="^#?[0-9a-fA-F]{6}$")
    x_offset: int = Field(default=0, ge=-16, le=16)
    y_offset: int = Field(default=0, ge=-4, le=4)


class DrawRequest(BaseModel):
    pixels: list[list[int]]
    seconds: int = Field(default=8, ge=1, le=7200)


class BrightnessRequest(BaseModel):
    brightness: int = Field(ge=0, le=255)
