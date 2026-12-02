from pydantic import BaseModel


class Identifier(BaseModel):
    id: str


class Credential(Identifier):
    provider: str
    label: str


class Provider(Identifier):
    enabled: bool


class Model(Identifier):
    provider: str
    remote_id: str
    capabilities: list[str]
    context_window: int | None
    pricing: str
    available: bool


class Catalog(BaseModel):
    models: list[str]


class Conversation(Identifier):
    title: str
    created: int


class Message(Identifier):
    role: str
    content: str
    created: int


class Usage(Identifier):
    owner: str
    provider: str
    model: str
    latency_ms: int
    status: str
    input_tokens: int | None
    output_tokens: int | None
    created: int
