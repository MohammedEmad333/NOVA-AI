from pydantic import BaseModel


class Identifier(BaseModel):
    id: str


class Credential(Identifier):
    provider: str
    label: str
    free_tier_confirmed: bool
    available: bool
    billing_status: str
    billing_checked_at: int | None = None
    last_verified: int | None = None


class GoogleLinkStart(BaseModel):
    authorization_url: str


class Provider(Identifier):
    enabled: bool
    free_supported: bool
    free_tier_confirmation_required: bool
    free_policy: str


class Model(Identifier):
    credential_id: str
    last_verified: int
    credential_type: str
    streaming: bool | None = None
    provider: str
    remote_id: str
    capabilities: list[str]
    context_window: int | None
    pricing: str
    available: bool


class Catalog(BaseModel):
    models: list[str]
    verifiable_models: list[str]
    billing_status: str


class Conversation(Identifier):
    title: str
    created: int


class Message(Identifier):
    outcome: str
    role: str
    content: str
    created: int
    provider: str | None = None
    model: str | None = None


class Usage(Identifier):
    owner: str
    provider: str
    model: str
    latency_ms: int
    status: str
    input_tokens: int | None
    output_tokens: int | None
    created: int
