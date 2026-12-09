from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(pattern=r"^/(body|query|path|header)(/([^~/]|~[01])*)*$")
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class APIError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    details: list[ErrorDetail]
